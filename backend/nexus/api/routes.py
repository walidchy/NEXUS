"""Every route, in the order of the screens. Each body is typed and refuses unknown fields."""

import asyncio
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from nexus import __version__
from nexus.application import diagnostics
from nexus.application.ahead import Mark, ahead
from nexus.application.day import PAGES
from nexus.application.runner import public
from nexus.application.updates import UpdateError
from nexus.bootstrap import Nexus
from nexus.domain.language.known import program_of
from nexus.domain.lifecycle import transitions
from nexus.domain.workflow import AutomationError, Workflow
from nexus.infrastructure import permissions, sound
from nexus.infrastructure.calendars import CalendarError
from nexus.infrastructure.database import RestoreError
from nexus.infrastructure.detect import git_state
from nexus.infrastructure.hosts import Application, HostError
from nexus.infrastructure.machine import Machine
from nexus.infrastructure.mailbox import MailboxError
from nexus.infrastructure.permissions import Permission
from nexus.infrastructure.web import WebError
from nexus.phone.link import LinkError, May, View
from nexus.providers import ModelError
from nexus.providers.choice import sensible
from nexus.providers.ollama import Ollama
from nexus.security import Approval, Forbidden, Mismatch
from nexus.tools.base import ToolError
from nexus.voice.engine import VoiceError
from nexus.voice.recorder import heard_is_kept

router = APIRouter()


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


def nexus(request: Request) -> Nexus:
    app: Nexus = request.app.state.nexus
    return app


def _found[T](value: T | None, what: str) -> T:
    if value is None:
        raise HTTPException(404, f"This {what} does not exist any more.")
    return value


# -- the assistant ----------------------------------------------------------------------------


@router.get("/state", tags=["assistant"])
async def state(request: Request) -> dict[str, Any]:
    """Everything a window needs when it opens."""
    app = nexus(request)
    return {
        "version": __version__,
        "phase": app.operator.lifecycle.phase,
        "transitions": transitions(),
        "machine": Machine.describe(),
        "vitals": app.monitor.latest.model_dump(),
        "plans": [public(plan) for plan in app.runner.active],
        "runs": [run.view().model_dump(mode="json") for run in app.supervisor.runs],
        "settings": app.settings.current.model_dump(mode="json"),
        "mind": await app.mind.status(),
        "voice": {**app.voice.status(), "native": sound.available()},
        "assistant": app.assistant.view.model_dump(mode="json"),
        "phone": app.phone.view.model_dump(mode="json"),
        "notifications": app.notifications.recent(30),
        "first_run": not app.projects.all()
        and not app.settings.current.file_roots
        and not app.settings.current.interface.name,
    }


class Order(Body):
    # Long enough for a letter to translate or the output of a program that failed.
    text: str = Field(min_length=1, max_length=20_000)
    conversation: str | None = Field(default=None, max_length=40)
    channel: Literal["typed", "voice"] = "typed"


@router.post("/orders", tags=["assistant"])
async def order(request: Request, body: Order) -> dict[str, Any]:
    """Read an order, plan it and begin. The plan goes on after the answer."""
    request.app.state.guard.order()
    reply = await nexus(request).operator.submit(body.text, body.conversation, body.channel)
    return reply.model_dump(mode="json")


@router.post("/orders/preview", tags=["assistant"])
async def preview(request: Request, body: Order) -> dict[str, Any]:
    """The plan an order would lead to. Nothing runs."""
    return public(await asyncio.to_thread(nexus(request).operator.preview, body.text))


@router.post("/stop", tags=["assistant"])
async def emergency_stop(request: Request) -> dict[str, int]:
    """Cancels every plan, stops everything NEXUS started, and makes it stop talking."""
    app = nexus(request)
    plans, programs = await app.operator.halt()
    app.assistant.hush()
    return {"plans": plans, "programs": programs}


@router.get("/conversations", tags=["assistant"])
async def conversations(request: Request) -> list[dict[str, Any]]:
    """The latest conversations."""
    return nexus(request).conversations.recent()


@router.get("/conversations/{id}", tags=["assistant"])
async def conversation(request: Request, id: str) -> list[dict[str, Any]]:
    """The messages of one conversation."""
    return nexus(request).conversations.messages(id)


@router.delete("/conversations", tags=["assistant"])
async def forget_conversations(request: Request) -> dict[str, int]:
    """Delete every conversation, with its messages and the plans that came from it. One whose plan is still at work stays."""
    return {"removed": nexus(request).forget_conversations()}


@router.delete("/conversations/{id}", tags=["assistant"], status_code=204)
async def forget_conversation(request: Request, id: str) -> None:
    """Delete a conversation and its messages."""
    if not nexus(request).conversations.remove(id):
        raise HTTPException(404, "This conversation does not exist any more.")


# -- plans ------------------------------------------------------------------------------------


@router.get("/plans", tags=["plans"])
async def plans(
    request: Request,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    before: str | None = None,
    state: str | None = None,
) -> list[dict[str, Any]]:
    """Plans, the newest first."""
    app = nexus(request)
    live = {plan.id: plan for plan in app.runner.active}
    return [public(live.get(plan.id, plan)) for plan in app.plans.recent(limit, before, state)]


@router.get("/plans/{id}", tags=["plans"])
async def plan(request: Request, id: str) -> dict[str, Any]:
    """One plan with its steps and their evidence."""
    app = nexus(request)
    return public(_found(app.runner.find(id) or app.plans.get(id), "plan"))


@router.post("/plans/{id}/steps/{step}/answer", tags=["plans"], status_code=204)
async def answer(request: Request, id: str, step: str, body: Approval) -> None:
    """Allow or refuse a step. The fingerprint must be the one that was shown."""
    try:
        nexus(request).runner.answer(id, step, body)
    except Mismatch as error:
        raise HTTPException(409, str(error)) from error


@router.post("/plans/{id}/cancel", tags=["plans"], status_code=204)
async def cancel(request: Request, id: str) -> None:
    """Stop a plan. What is done stays done."""
    if not await nexus(request).runner.cancel(id):
        raise HTTPException(409, "This plan has already ended.")


@router.post("/plans/{id}/steps/{step}/undo", tags=["plans"])
async def undo(request: Request, id: str, step: str) -> dict[str, str]:
    """Take back a finished step, when its tool can."""
    app = nexus(request)
    found = _found(app.plans.get(id), "plan")
    target = _found(next((item for item in found.steps if item.id == step), None), "step")
    try:
        outcome = await app.runner.undo(found, target)
    except (ToolError, Forbidden) as error:
        raise HTTPException(409, str(error)) from error
    return {"summary": outcome.summary}


# -- the machine ------------------------------------------------------------------------------


@router.get("/machine", tags=["machine"])
async def machine(request: Request) -> dict[str, Any]:
    """This computer and its last two minutes."""
    app = nexus(request)
    return {
        "machine": Machine.describe(),
        "history": [vitals.model_dump(exclude={"cores"}) for vitals in app.monitor.history],
        "latest": app.monitor.latest.model_dump(),
    }


class Windows(Body):
    hidden: int = Field(ge=0, le=9)


@router.put("/machine/windows", tags=["machine"], status_code=204)
async def windows(request: Request, body: Windows) -> None:
    """How many windows of NEXUS are open and not on the screen. For them alone nothing is measured every second."""
    nexus(request).monitor.windows_hidden(body.hidden)


@router.get("/machine/applications", tags=["machine"])
async def applications(request: Request) -> list[dict[str, Any]]:
    """The programs NEXUS can open, and which well-known program each one is, if any."""
    found = []
    for app in nexus(request).box.applications:
        known = program_of(app.file, app.package, app.name)
        found.append({"id": app.id, "name": app.name, "program": known.id if known else None})
    return found


@router.get("/machine/permissions", tags=["machine"])
async def permissions_given() -> list[Permission]:
    """What macOS asks its user before a program may do it, and whether the answer was yes. Elsewhere there is nothing."""
    return await asyncio.to_thread(permissions.permissions)


@router.post("/machine/permissions/{id}", tags=["machine"])
async def ask_for_permission(id: permissions.Id) -> list[Permission]:
    """Let macOS put its question. The answer is given to macOS, and never here."""
    await asyncio.to_thread(permissions.ask, id)
    return await asyncio.to_thread(permissions.permissions)


@router.get("/machine/processes", tags=["machine"])
async def processes(
    request: Request,
    by: Literal["cpu", "memory"] = "cpu",
    limit: Annotated[int, Query(ge=1, le=200)] = 40,
) -> list[dict[str, Any]]:
    """Programs, grouped by name."""
    rows = await asyncio.to_thread(nexus(request).monitor.machine.processes, limit, by)
    return [row.model_dump() for row in rows]


@router.get("/machine/nexus", tags=["machine"])
async def own(request: Request) -> list[dict[str, Any]]:
    """What NEXUS itself takes at this moment: its service, the models that run here, and its window."""
    parts = await asyncio.to_thread(nexus(request).monitor.machine.own)
    return [part.model_dump() for part in parts]


@router.get("/machine/ports", tags=["machine"])
async def ports(request: Request) -> list[dict[str, Any]]:
    """Who listens on which port."""
    app = nexus(request)
    rows = await asyncio.to_thread(app.monitor.machine.ports)
    owned = {
        port: run.label for run in app.supervisor.runs if run.alive for port in await asyncio.to_thread(run.listening)
    }
    return [{**row.model_dump(), "started_by_nexus": owned.get(row.port)} for row in rows]


@router.get("/machine/history", tags=["machine"])
async def machine_history(request: Request, since: str) -> list[dict[str, Any]]:
    """Stored readings since a moment."""
    return nexus(request).metrics.since(since)


# -- projects ---------------------------------------------------------------------------------


@router.get("/projects", tags=["projects"])
async def projects(request: Request) -> list[dict[str, Any]]:
    """Known projects with the state of their repository."""
    app = nexus(request)
    found = app.projects.all()
    states = await asyncio.gather(*(asyncio.to_thread(git_state, Path(project.path)) for project in found))
    return [
        {**project.model_dump(mode="json"), "git": state, "exists": Path(project.path).is_dir()}
        for project, state in zip(found, states, strict=True)
    ]


class Folder(Body):
    path: str = Field(min_length=1, max_length=1000)


@router.post("/projects/scan", tags=["projects"])
async def scan(request: Request, body: Folder) -> list[dict[str, Any]]:
    """Looks for projects under a folder. Files are read, nothing is executed."""
    app = nexus(request)
    root = Path(body.path).expanduser()
    if not root.is_dir():
        raise HTTPException(422, "This folder does not exist.")
    if root == Path(root.anchor):
        raise HTTPException(422, "Choose a folder, not a whole drive.")
    found = await asyncio.to_thread(app.scan, root)
    roots = app.settings.current.project_roots
    if found and str(root) not in roots:
        app.settings.update({"project_roots": [*roots, str(root)]})
    app.audit.write("projects.scanned", {"folder": str(root), "found": len(found)})
    return found


class TaskEdit(Body):
    argv: list[str] = Field(min_length=1, max_length=40)
    folder: str = Field(min_length=1, max_length=1000)
    port: int | None = Field(default=None, ge=1, le=65535)


@router.put("/projects/{id}/tasks/{role}", tags=["projects"])
async def edit_task(
    request: Request,
    id: str,
    role: Literal["backend", "frontend", "worker", "tests"],
    body: TaskEdit,
) -> dict[str, Any]:
    """Change how a part of a project is started."""
    app = nexus(request)
    project = _found(app.projects.get(id), "project")
    folder, home = Path(body.folder).resolve(), Path(project.path).resolve()
    if folder != home and home not in folder.parents:
        raise HTTPException(422, "The folder has to be inside the project.")
    edited = _found(app.projects.edit_task(id, role, body.argv, str(folder), body.port), "project")
    app.audit.write("project.edited", {"project": id, "role": role, "command": body.argv})
    return edited.model_dump(mode="json")


@router.delete("/projects/{id}", tags=["projects"], status_code=204)
async def remove_project(request: Request, id: str) -> None:
    """Forgets the project. Its files are not touched."""
    if not nexus(request).projects.remove(id):
        raise HTTPException(404, "This project does not exist any more.")


@router.get("/runs/{id}/output", tags=["projects"])
async def output(request: Request, id: str) -> dict[str, Any]:
    """What a supervised program printed."""
    run = _found(nexus(request).supervisor.get(id), "program")
    return {"run": run.view().model_dump(mode="json"), "lines": list(run.log)}


# -- knowledge --------------------------------------------------------------------------------


@router.get("/knowledge", tags=["knowledge"])
async def knowledge(request: Request) -> dict[str, Any]:
    """Indexed folders and their documents."""
    app = nexus(request)
    return {
        **await asyncio.to_thread(app.knowledge.stats),
        "documents": await asyncio.to_thread(app.knowledge.listing),
    }


@router.post("/knowledge/folders", tags=["knowledge"], status_code=202)
async def add_folder(request: Request, body: Folder) -> dict[str, Any]:
    """Allow a folder and begin to read it."""
    app = nexus(request)
    root = Path(body.path).expanduser().resolve()
    if not root.is_dir() or root == Path(root.anchor) or root == Path.home():
        raise HTTPException(422, "Choose one folder. NEXUS does not index a whole drive or home folder.")
    roots = app.settings.current.file_roots
    if str(root) not in roots:
        app.settings.update({"file_roots": [*roots, str(root)]})
        app.audit.write("knowledge.folder_added", {"folder": str(root)})
    _index(app, request)
    return app.knowledge.stats()


@router.delete("/knowledge/folders", tags=["knowledge"])
async def remove_folder(request: Request, path: str) -> dict[str, Any]:
    """Forget a folder and everything read from it."""
    app = nexus(request)
    left = [root for root in app.settings.current.file_roots if root != path]
    app.bus.publish("settings.changed", app.settings.update({"file_roots": left}))
    await app.knowledge.index()
    return app.knowledge.stats()


@router.post("/knowledge/index", tags=["knowledge"], status_code=202)
async def reindex(request: Request) -> dict[str, Any]:
    """Read the folders again. Unchanged files are skipped."""
    app = nexus(request)
    _index(app, request)
    return app.knowledge.stats()


def _index(app: Nexus, request: Request) -> None:
    tasks: set[asyncio.Task[Any]] = request.app.state.tasks
    task = asyncio.create_task(app.knowledge.index(), name="index")
    tasks.add(task)
    task.add_done_callback(tasks.discard)


@router.get("/knowledge/search", tags=["knowledge"])
async def search(
    request: Request,
    q: Annotated[str, Query(min_length=1, max_length=400)],
    limit: Annotated[int, Query(ge=1, le=30)] = 10,
) -> list[dict[str, Any]]:
    """Passages that match, each with its file and line."""
    return await nexus(request).knowledge.search(q, limit)


# -- memory -----------------------------------------------------------------------------------


@router.get("/memories", tags=["memory"])
async def memories(request: Request, q: str = "", type: str | None = None) -> list[dict[str, Any]]:
    """Memories, the most useful first."""
    return nexus(request).memory.recall(q, limit=200, type=type, touch=False)


class NewMemory(Body):
    content: str = Field(min_length=1, max_length=1000)


@router.post("/memories", tags=["memory"], status_code=201)
async def remember(request: Request, body: NewMemory) -> dict[str, Any]:
    """Keep something. Passwords and keys are refused."""
    try:
        return nexus(request).memory.learn(body.content, source="you")
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


class MemoryEdit(Body):
    content: str | None = Field(default=None, min_length=1, max_length=1000)
    importance: float | None = Field(default=None, ge=0, le=1)
    pinned: bool | None = None


@router.patch("/memories/{id}", tags=["memory"])
async def edit_memory(request: Request, id: str, body: MemoryEdit) -> dict[str, Any]:
    """Correct or pin a memory."""
    try:
        return _found(nexus(request).memory.edit(id, body.content, body.importance, body.pinned), "memory")
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.delete("/memories/{id}", tags=["memory"], status_code=204)
async def forget(request: Request, id: str) -> None:
    """Delete a memory."""
    if not nexus(request).memory.remove(id):
        raise HTTPException(404, "This memory does not exist any more.")


@router.get("/memories/export", tags=["memory"])
async def export_memories(request: Request) -> Response:
    """Every memory as a JSON file."""
    return Response(
        nexus(request).memory.export(),
        media_type="application/json",
        headers={"content-disposition": 'attachment; filename="nexus-memories.json"'},
    )


# -- automations ------------------------------------------------------------------------------


@router.get("/automations", tags=["automations"])
async def automations(request: Request) -> list[dict[str, Any]]:
    """All automations with their next run."""
    return nexus(request).automations.all()


@router.post("/automations", tags=["automations"], status_code=201)
async def create_automation(request: Request, body: Workflow) -> dict[str, Any]:
    """Save a new one. It is off."""
    return nexus(request).automations.save(body)


class Begin(Body):
    workflow: Workflow
    approved: list[str] = Field(max_length=200)


@router.post("/automations/begin", tags=["automations"], status_code=201)
async def begin_automation(request: Request, body: Begin) -> dict[str, Any]:
    """Save one and turn it on at once, with exactly the steps that were shown with it."""
    try:
        return nexus(request).automations.begin(body.workflow, body.approved)
    except AutomationError as error:
        raise HTTPException(409, str(error)) from error


@router.put("/automations/{id}", tags=["automations"])
async def save_automation(request: Request, id: str, body: Workflow) -> dict[str, Any]:
    """Change one. It is turned off, because what was allowed has changed."""
    try:
        return nexus(request).automations.save(body, id)
    except AutomationError as error:
        raise HTTPException(404, str(error)) from error


@router.delete("/automations/{id}", tags=["automations"], status_code=204)
async def remove_automation(request: Request, id: str) -> None:
    """Delete an automation and its history."""
    if not nexus(request).automations.remove(id):
        raise HTTPException(404, "This automation does not exist any more.")


@router.get("/automations/{id}/review", tags=["automations"])
async def review_automation(request: Request, id: str) -> dict[str, Any]:
    """Every step it would take, with a fingerprint for each."""
    try:
        return await asyncio.to_thread(nexus(request).automations.review, id)
    except AutomationError as error:
        raise HTTPException(404, str(error)) from error


class Enable(Body):
    approved: list[str] = Field(max_length=200)


@router.post("/automations/{id}/enable", tags=["automations"])
async def enable_automation(request: Request, id: str, body: Enable) -> dict[str, Any]:
    """Turn it on with exactly the steps that were reviewed."""
    try:
        return nexus(request).automations.enable(id, body.approved)
    except AutomationError as error:
        raise HTTPException(409, str(error)) from error


@router.post("/automations/{id}/disable", tags=["automations"])
async def disable_automation(request: Request, id: str) -> dict[str, Any]:
    """Turn it off."""
    return _found(nexus(request).automations.disable(id), "automation")


@router.post("/automations/{id}/run", tags=["automations"], status_code=202)
async def run_automation(request: Request, id: str) -> dict[str, str]:
    """Run it now."""
    run = nexus(request).automations.start(id, "Started by you")
    if run is None:
        raise HTTPException(409, "This automation is already running.")
    return {"run": run}


@router.post("/automations/{id}/cancel", tags=["automations"], status_code=204)
async def cancel_automation(request: Request, id: str) -> None:
    """Stop the run in progress."""
    if not await nexus(request).automations.cancel(id):
        raise HTTPException(409, "This automation is not running.")


@router.get("/automations/{id}/runs", tags=["automations"])
async def automation_runs(request: Request, id: str) -> list[dict[str, Any]]:
    """Its last runs."""
    return nexus(request).automations.history(id)


# -- guardian ---------------------------------------------------------------------------------


@router.get("/guardian", tags=["guardian"])
async def guardian(request: Request) -> dict[str, Any]:
    """Standing permissions and tools."""
    app = nexus(request)
    disabled = app.planner.disabled
    return {
        "permissions": app.policy.granted(),
        "tools": [{**tool, "enabled": tool["name"] not in disabled} for tool in app.registry.describe()],
        "audit": {"entries": app.audit.count()},
    }


@router.delete("/guardian/permissions", tags=["guardian"])
async def revoke_all(request: Request) -> dict[str, int]:
    """Remove every standing permission."""
    app = nexus(request)
    removed = app.policy.revoke()
    app.audit.write("permission.revoked", {"all": True, "count": removed})
    return {"revoked": removed}


@router.delete("/guardian/permissions/{id}", tags=["guardian"], status_code=204)
async def revoke(request: Request, id: str) -> None:
    """Remove one standing permission."""
    app = nexus(request)
    if not app.policy.revoke(id):
        raise HTTPException(404, "This permission does not exist any more.")
    app.audit.write("permission.revoked", {"id": id})


class Switch(Body):
    enabled: bool


@router.put("/guardian/tools/{name}", tags=["guardian"])
async def switch_tool(request: Request, name: str, body: Switch) -> dict[str, Any]:
    """Turn a tool on or off."""
    app = nexus(request)
    if not app.tools.enable(name, body.enabled):
        raise HTTPException(404, "There is no tool with this name.")
    app.planner.disabled = app.tools.disabled()
    app.audit.write("tool.enabled" if body.enabled else "tool.disabled", {"tool": name})
    return {"name": name, "enabled": body.enabled}


@router.get("/audit", tags=["guardian"])
async def audit(
    request: Request,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    before: int | None = None,
    plan: str | None = None,
    kind: str | None = None,
) -> list[dict[str, Any]]:
    """Entries of the sealed log, the newest first."""
    return [entry.model_dump() for entry in nexus(request).audit.read(limit, before, plan, kind)]


@router.get("/audit/verify", tags=["guardian"])
async def verify_audit(request: Request) -> dict[str, Any]:
    """Check that every entry follows the one before it."""
    return (await asyncio.to_thread(nexus(request).audit.verify)).model_dump()


@router.get("/audit/export", tags=["guardian"])
async def export_audit(request: Request) -> StreamingResponse:
    """The whole log as JSON lines."""
    return StreamingResponse(
        nexus(request).audit.export(),
        media_type="application/x-ndjson",
        headers={"content-disposition": 'attachment; filename="nexus-audit.jsonl"'},
    )


# -- notifications ----------------------------------------------------------------------------


@router.get("/notifications", tags=["notifications"])
async def notifications(request: Request) -> dict[str, Any]:
    """What was shown, and what is still to come."""
    app = nexus(request)
    return {"recent": app.notifications.recent(), "upcoming": app.reminders.upcoming()}


@router.post("/notifications/read", tags=["notifications"])
async def read_notifications(request: Request, id: str | None = None) -> dict[str, int]:
    """Mark one as read, or all of them."""
    return {"read": nexus(request).notifications.read(id)}


@router.delete("/notifications/{id}", tags=["notifications"], status_code=204)
async def remove_notification(request: Request, id: str) -> None:
    """Delete a notification or a reminder."""
    if not nexus(request).reminders.remove(id):
        raise HTTPException(404, "This notification does not exist any more.")


# -- settings ---------------------------------------------------------------------------------


@router.get("/settings", tags=["settings"])
async def settings(request: Request) -> dict[str, Any]:
    """The settings."""
    return nexus(request).settings.current.model_dump(mode="json")


@router.patch("/settings", tags=["settings"])
async def change_settings(request: Request, body: dict[str, Any]) -> dict[str, Any]:
    """Merge a partial change. One wrong value refuses all of it."""
    app = nexus(request)
    before = app.settings.current
    if "day" in body:
        raise HTTPException(422, "What belongs to the day is connected where it is tried first.")
    try:
        updated = app.settings.update(body)
    except ValueError as error:
        raise HTTPException(422, "One of these values is not allowed.") from error
    await app.mind.reconfigure()
    for name in ("vision", "desktop_control", "automations_paused"):
        if getattr(before, name) != getattr(updated, name):
            app.audit.write(f"settings.{name}", {"enabled": getattr(updated, name)})
    if before.voice.microphone != updated.voice.microphone:
        app.audit.write("settings.microphone", {"enabled": updated.voice.microphone})
    if before.retention != updated.retention:
        app.tidy()
    if before.trust != updated.trust:
        app.audit.write("settings.trust", {"before": before.trust, "now": updated.trust})
    if (kept := heard_is_kept(updated.keep_heard_until)) != heard_is_kept(before.keep_heard_until):
        # What is said in the room is written down from here on, or no longer. The sealed log says since when.
        app.audit.write("settings.keep_heard", {"enabled": kept})
    shell = ("shortcut", "stop_shortcut", "start_with_system")
    if any(getattr(before, name) != getattr(updated, name) for name in shell):
        app.configure_shell()
    app.bus.publish("settings.changed", updated)
    return updated.model_dump(mode="json")


@router.get("/mind", tags=["settings"])
async def mind(request: Request) -> dict[str, Any]:
    """Which model is chosen and whether it is ready."""
    return await nexus(request).mind.status()


@router.post("/mind/warm", tags=["assistant"], status_code=202)
async def warm(request: Request) -> dict[str, bool]:
    """Somebody is about to ask something. A model on this computer loads, and reads its instructions, now."""
    app = nexus(request)
    private = app.mind.thinks is not None and app.mind.thinks.private
    if private:
        app.keep(app.agent.warm(), "warm the model")
    return {"warming": private}


class Brain(Body):
    """Who thinks from now on. A service NEXUS knows needs only a key; an address and a model are for another one."""

    provider: Literal["claude", "openai", "gemini", "service", "ollama"]
    key: str = Field(default="", max_length=400)
    url: str = Field(default="", max_length=300)
    name: str = Field(default="", max_length=200)


@router.put("/mind", tags=["settings"])
async def choose_mind(request: Request, body: Brain) -> dict[str, Any]:
    """Save the service, its key and its model in one go, ask it one tiny question, and tell what came back."""
    app = nexus(request)
    try:
        found = await app.mind.choose(body.provider, body.key, body.url, body.name)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    chosen = app.settings.current.model
    app.audit.write("mind.chosen", {"provider": chosen.provider, "new_key": bool(body.key), "works": found["works"]})
    app.bus.publish("settings.changed", app.settings.current)
    return found


@router.post("/mind/again", tags=["settings"])
async def ask_mind_again(request: Request) -> dict[str, Any]:
    """Ask the chosen service one tiny question now, instead of leaving it alone for longer."""
    app = nexus(request)
    found = await app.mind.again()
    app.bus.publish("settings.changed", app.settings.current)
    return found


@router.get("/mind/models", tags=["settings"])
async def mind_models(request: Request) -> list[str]:
    """The models of the chosen service that NEXUS can work with."""
    app = nexus(request)
    try:
        return sensible(app.settings.current.model.provider, await app.mind.models())
    except ModelError as error:
        raise HTTPException(503, str(error)) from error


@router.delete("/mind/key", tags=["settings"], status_code=204)
async def remove_key(request: Request) -> None:
    """Delete the key of the chosen service."""
    app = nexus(request)
    before = app.settings.current.model.provider
    await app.mind.forget_key()
    app.audit.write("secret.removed", {"provider": before})
    app.bus.publish("settings.changed", app.settings.current)


@router.get("/mind/ollama", tags=["settings"])
async def ollama_models(url: str = "") -> list[str]:
    """Models an Ollama server has."""
    model = Ollama(url, "")
    try:
        return await model.models()
    except ModelError as error:
        raise HTTPException(503, str(error)) from error
    finally:
        await model.close()


@router.get("/day", tags=["settings"])
async def day(request: Request) -> dict[str, Any]:
    """The mailbox, the calendars and the city that are connected, without anything secret."""
    return nexus(request).box.day.state()


@router.get("/day/ahead", tags=["assistant"])
async def day_ahead(request: Request) -> list[Mark]:
    """What stands in the next twenty-four hours: reminders, orders at an hour, and appointments that were read already."""
    app = nexus(request)
    return ahead(app.reminders, app.automations, app.box.day)


class NewMailbox(Body):
    address: str = Field(max_length=254)
    password: str = Field(max_length=200)
    # Only where the address does not say it.
    server: str = Field(default="", max_length=253)


@router.put("/day/mail", tags=["settings"])
async def connect_mail(request: Request, body: NewMailbox) -> dict[str, Any]:
    """Open the mailbox once. The password goes to the keyring of the system when it works, and nowhere when not."""
    app = nexus(request)
    try:
        unread = await app.box.day.connect_mail(body.address, body.password, body.server)
    except MailboxError as error:
        raise HTTPException(422, str(error)) from error
    app.audit.write("day.mail", {"connected": True})
    app.bus.publish("settings.changed", app.settings.current)
    return {**app.box.day.state(), "unread": unread}


@router.delete("/day/mail", tags=["settings"])
async def forget_mail(request: Request) -> dict[str, Any]:
    """Forget the mailbox and delete its password."""
    app = nexus(request)
    app.box.day.forget_mail()
    app.audit.write("day.mail", {"connected": False})
    app.bus.publish("settings.changed", app.settings.current)
    return app.box.day.state()


class NewCalendar(Body):
    address: str = Field(max_length=2000)


@router.post("/day/calendars", tags=["settings"], status_code=201)
async def connect_calendar(request: Request, body: NewCalendar) -> dict[str, Any]:
    """Read the calendar behind a secret address, and keep that address in the keyring when there is one."""
    app = nexus(request)
    try:
        added = await app.box.day.connect_calendar(body.address)
    except (CalendarError, WebError) as error:
        raise HTTPException(422, str(error)) from error
    app.audit.write("day.calendar", {"connected": True, "id": added["id"]})
    app.bus.publish("settings.changed", app.settings.current)
    return app.box.day.state()


@router.delete("/day/calendars/{id}", tags=["settings"])
async def forget_calendar(request: Request, id: str) -> dict[str, Any]:
    """Forget a calendar and delete its address."""
    app = nexus(request)
    app.box.day.forget_calendar(id)
    app.audit.write("day.calendar", {"connected": False, "id": id})
    app.bus.publish("settings.changed", app.settings.current)
    return app.box.day.state()


@router.post("/day/page/{which}", tags=["settings"], status_code=204)
async def open_page_of_the_day(request: Request, which: Literal["gmail", "icloud", "yahoo", "google-calendar"]) -> None:
    """Open the page where an app password is made, or where the secret address of a calendar stands."""
    try:
        await nexus(request).box.host.open_address(PAGES[which])
    except HostError as error:
        raise HTTPException(503, str(error)) from error


class NewPlace(Body):
    name: str = Field(max_length=80)


@router.put("/day/place", tags=["settings"])
async def choose_place(request: Request, body: NewPlace) -> dict[str, Any]:
    """The city whose weather is meant when none is named. An empty name forgets it."""
    app = nexus(request)
    try:
        await app.box.day.choose_place(body.name)
    except WebError as error:
        raise HTTPException(422, str(error)) from error
    app.bus.publish("settings.changed", app.settings.current)
    return app.box.day.state()


@router.get("/downloads", tags=["settings"])
async def downloads(request: Request) -> list[dict[str, Any]]:
    """Optional parts and where they stand."""
    return nexus(request).downloads.listing()


@router.post("/downloads/{pack}", tags=["settings"], status_code=202)
async def download(request: Request, pack: str) -> dict[str, Any]:
    """Get an optional part. Its digest is checked."""
    app = nexus(request)
    try:
        started = app.downloads.start(pack)
    except KeyError as error:
        raise HTTPException(404, "This download does not exist for this computer.") from error
    app.audit.write("download.started", {"pack": pack})
    return started.model_dump()


@router.delete("/downloads/{pack}", tags=["settings"], status_code=204)
async def remove_download(request: Request, pack: str) -> None:
    """Stop or remove an optional part."""
    app = nexus(request)
    try:
        await app.mind.let_go(pack)
        await app.downloads.remove(pack)
    except KeyError as error:
        raise HTTPException(404, "This download does not exist for this computer.") from error


@router.get("/backups", tags=["settings"])
async def backups(request: Request) -> list[dict[str, Any]]:
    """Copies of the database."""
    return nexus(request).database.list_backups()


@router.post("/backups", tags=["settings"], status_code=201)
async def create_backup(request: Request) -> dict[str, str]:
    """Copy the database now."""
    path = await asyncio.to_thread(nexus(request).database.backup)
    return {"name": path.name}


@router.post("/backups/{name}/restore", tags=["settings"])
async def restore_backup(request: Request, name: str) -> dict[str, str]:
    """Replace the database by a copy."""
    app = nexus(request)
    if app.runner.active:
        raise HTTPException(409, "Wait until the current plan has ended.")
    try:
        safety = await asyncio.to_thread(app.database.restore, name)
    except RestoreError as error:
        raise HTTPException(422, str(error)) from error
    app.settings.reload()
    app.bus.publish("data.restored", {})
    return {"previous": safety.name}


# -- diagnostics ------------------------------------------------------------------------------


@router.get("/diagnostics", tags=["diagnostics"])
async def diagnose(request: Request) -> dict[str, Any]:
    """Every part and whether it works, the last order and its result, recent errors, processor and memory."""
    return await diagnostics.report(nexus(request))


@router.post("/diagnostics/export", tags=["diagnostics"], status_code=201)
async def export_diagnostics(request: Request) -> dict[str, Any]:
    """Write the report and the end of the log, without secrets or names, into the Downloads folder.

    The lines of the voice's flight recorder are put next to it. They hold words only if the user asked for that.
    """
    app = nexus(request)
    downloads = app.box.places.folders["downloads"]
    found = await diagnostics.report(app)
    try:
        target = await asyncio.to_thread(
            diagnostics.export,
            found,
            app.paths.logs / "nexus.log",
            downloads if downloads.is_dir() else app.paths.data / "diagnostics",
        )
    except OSError as error:
        raise HTTPException(507, f"The report could not be written: {error}") from error
    return {"path": str(target), "bytes": target.stat().st_size}


# -- updates ----------------------------------------------------------------------------------


@router.get("/updates", tags=["updates"])
async def update(request: Request) -> dict[str, Any]:
    """Where an update stands. Reading this never goes online."""
    return nexus(request).updates.view.model_dump()


@router.post("/updates/check", tags=["updates"])
async def check_update(request: Request) -> dict[str, Any]:
    """Ask GitHub for the latest release and its notes. Only when the user asks."""
    return (await nexus(request).updates.check()).model_dump()


@router.post("/updates/download", tags=["updates"], status_code=202)
async def download_update(request: Request) -> dict[str, Any]:
    """Fetch the installer and compare it with its published SHA-256. Progress comes as `update.changed`."""
    app = nexus(request)
    if app.updates.view.state not in {"available", "failed"} or not app.updates.view.latest:
        raise HTTPException(409, "Look for an update first.")
    app.keep(app.updates.download(), "update")
    return app.updates.view.model_dump()


class Confirmed(Body):
    version: str = Field(min_length=5, max_length=20)


@router.post("/updates/install", tags=["updates"], status_code=202)
async def install_update(request: Request, body: Confirmed) -> dict[str, Any]:
    """The user has confirmed this version: start its installer. NEXUS closes and comes back updated."""
    app = nexus(request)
    try:
        app.updates.install(body.version)
    except UpdateError as error:
        raise HTTPException(409, str(error)) from error
    app.audit.write(
        "update.installed", {"from": app.updates.view.current, "to": body.version, "sha256": app.updates.view.sha256}
    )
    return app.updates.view.model_dump()


# -- phone link -------------------------------------------------------------------------------
#
# What the window may do about phones. A phone itself never comes here: it has a door of its own, with a list
# of its own (`nexus.phone.door`).


def _phone(view: View) -> dict[str, Any]:
    return view.model_dump(mode="json")


@router.get("/phone", tags=["phone"])
async def phone(request: Request) -> dict[str, Any]:
    """Whether a phone can reach NEXUS, where, and which phones are paired."""
    return _phone(nexus(request).phone.view)


@router.post("/phone/on", tags=["phone"])
async def phone_on(request: Request) -> dict[str, Any]:
    """Open the door on the network this computer is on now. Only on that network, until it is turned off."""
    try:
        return _phone(await nexus(request).phone.turn_on())
    except LinkError as error:
        raise HTTPException(409, str(error)) from error


@router.post("/phone/network", tags=["phone"], status_code=204)
async def phone_network(request: Request) -> None:
    """Open the page of the Windows settings that says whether this network is private. The user changes it there."""
    page = Application(id="network", name="the settings of the network", path="ms-settings:network")
    try:
        await nexus(request).box.host.launch(page)
    except HostError as error:
        raise HTTPException(409, str(error)) from error


@router.post("/phone/off", tags=["phone"])
async def phone_off(request: Request) -> dict[str, Any]:
    """Close the door, and every connection through it, now. Paired phones stay paired."""
    return _phone(await nexus(request).phone.turn_off())


@router.post("/phone/welcome", tags=["phone"])
async def phone_welcome(request: Request) -> dict[str, Any]:
    """Offer the certificate to a phone that does not trust this computer yet, while a phone is being added."""
    try:
        return _phone(await nexus(request).phone.open_welcome())
    except LinkError as error:
        raise HTTPException(409, str(error)) from error


@router.delete("/phone/welcome", tags=["phone"])
async def phone_welcome_over(request: Request) -> dict[str, Any]:
    """Stop offering the certificate."""
    return _phone(await nexus(request).phone.close_welcome())


@router.post("/phone/pairing", tags=["phone"])
async def phone_pairing(request: Request) -> dict[str, Any]:
    """A new code for one phone. It counts once, for two minutes."""
    try:
        return _phone(nexus(request).phone.open_pairing())
    except LinkError as error:
        raise HTTPException(409, str(error)) from error


@router.delete("/phone/pairing", tags=["phone"])
async def phone_pairing_over(request: Request) -> dict[str, Any]:
    """Take the code back."""
    return _phone(nexus(request).phone.close_pairing())


class Answer(Body):
    yes: bool
    # What it may do besides watching.
    may: list[May] = Field(default_factory=list, max_length=4)


@router.post("/phone/pairing/answer", tags=["phone"])
async def phone_pairing_answer(request: Request, body: Answer) -> dict[str, Any]:
    """The answer of the desk to a phone that gave the code. Nothing else pairs a phone."""
    try:
        return _phone(nexus(request).phone.answer(body.yes, body.may))
    except LinkError as error:
        raise HTTPException(409, str(error)) from error


class PhoneMay(Body):
    may: list[May] = Field(max_length=4)


@router.patch("/phone/phones/{id}", tags=["phone"])
async def phone_may(request: Request, id: str, body: PhoneMay) -> dict[str, Any]:
    """Say what a paired phone may do besides watching. It is asked at every message, so it counts at once."""
    link = nexus(request).phone
    if not link.allow(id, body.may):
        raise HTTPException(404, "This phone is not paired any more.")
    return _phone(link.view)


@router.delete("/phone/phones/{id}", tags=["phone"], status_code=204)
async def phone_remove(request: Request, id: str) -> None:
    """Remove a phone. Its key is worth nothing from this moment, and what it had open is closed."""
    if not nexus(request).phone.remove(id):
        raise HTTPException(404, "This phone is not paired any more.")


class NewCertificate(Body):
    # Every phone has to trust this computer again. The window asks, and says so, before it sends this.
    confirmed: Literal[True]


@router.post("/phone/certificate", tags=["phone"])
async def phone_certificate(request: Request, body: NewCertificate) -> dict[str, Any]:
    """Make a new certificate. Every phone is removed, and has to trust this computer and be paired again."""
    return _phone(await nexus(request).phone.renew())


# -- voice ------------------------------------------------------------------------------------


class Speech(Body):
    text: str = Field(min_length=1, max_length=1200)
    language: Literal["en", "fr", "ary"] = "en"


@router.post("/voice/speak", tags=["voice"])
async def speak(request: Request, body: Speech) -> Response:
    """Say a text as a WAV file."""
    try:
        spoken = await nexus(request).voice.speak(body.text, body.language)
    except VoiceError as error:
        raise HTTPException(409, str(error)) from error
    return Response(spoken, media_type="audio/wav")


@router.get("/voice/devices", tags=["voice"])
async def devices(request: Request) -> list[str]:
    """The microphones of this computer."""
    try:
        return await asyncio.to_thread(nexus(request).assistant.devices)
    except sound.SoundError:
        return []


@router.post("/voice/listen", tags=["voice"], status_code=204)
async def listen(request: Request, by: Literal["button", "shortcut"] = "button") -> None:
    """Wake NEXUS by hand. It listens at once, without a greeting."""
    try:
        await nexus(request).assistant.wake(by, greet=False)
    except VoiceError as error:
        raise HTTPException(409, str(error)) from error


@router.post("/voice/rest", tags=["voice"], status_code=204)
async def rest(request: Request) -> None:
    """Stop listening and speaking, and wait for the next call."""
    await nexus(request).assistant.sleep()


@router.post("/voice/quiet", tags=["voice"], status_code=204)
async def quiet(request: Request) -> None:
    """Stop speaking, and listen."""
    nexus(request).assistant.hush()


@router.post("/voice/learn", tags=["voice"], status_code=204)
async def learn_voice(request: Request) -> None:
    """Learn the voice NEXUS belongs to, from three sentences read aloud. What is to be read is in the state of the voice."""
    try:
        await nexus(request).assistant.learn()
    except VoiceError as error:
        raise HTTPException(409, str(error)) from error


@router.delete("/voice/learn", tags=["voice"], status_code=204)
async def forget_voice(request: Request) -> None:
    """End the lesson. Without one, remove what NEXUS knows of the voice: nothing of it stays on this computer."""
    await nexus(request).assistant.unlearn()


@router.post("/voice/trial", tags=["voice"], status_code=201)
async def begin_trial(request: Request) -> dict[str, Any]:
    """Count wake phrases and claps instead of waking, to see how well this room works."""
    try:
        return (await nexus(request).assistant.begin_trial()).model_dump()
    except VoiceError as error:
        raise HTTPException(409, str(error)) from error


@router.delete("/voice/trial", tags=["voice"])
async def end_trial(request: Request) -> dict[str, Any]:
    """The counts of the trial that has just ended."""
    found = await nexus(request).assistant.end_trial()
    return found.model_dump() if found else {}
