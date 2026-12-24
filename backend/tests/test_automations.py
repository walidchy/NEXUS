import asyncio
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from nexus.application.automations import AutomationError
from nexus.bootstrap import Nexus
from nexus.domain.workflow import Workflow
from tests.test_system import vitals


def flow(*nodes: dict[str, Any], name: str = "Morning") -> Workflow:
    return Workflow.model_validate({"name": name, "nodes": nodes})


START = {"key": "start", "kind": "trigger", "config": {"starts": {"kind": "manual"}}}


def command(key: str, order: str, after: str = "start", **config: Any) -> dict[str, Any]:
    return {"key": key, "kind": "command", "config": {"command": order, **config}, "after": [after]}


async def finish(nexus: Nexus, id: str) -> dict[str, Any]:
    async with asyncio.timeout(30):
        while id in nexus.automations._running:
            await asyncio.sleep(0.01)
    return nexus.automations.history(id)[0]


def enable(nexus: Nexus, workflow: Workflow) -> str:
    id = nexus.automations.save(workflow)["id"]
    review = nexus.automations.review(id)
    nexus.automations.enable(id, [step["fingerprint"] for step in review["steps"]])
    return id


# -- the graph --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("nodes", "problem"),
    [
        ([command("a", "x", "a")], "needs something that starts it"),
        ([START, command("a", "x", "b"), command("b", "x", "a")], "circle"),
        ([START, command("a", "x", "ghost")], "does not exist"),
        ([START, {**command("a", "x"), "after": []}], "not connected"),
        ([START, {**START, "after": ["start"], "key": "t2"}], "cannot follow"),
        ([START, command("a", "x"), command("a", "y")], "same key"),
        ([START, command("a", "x", "start:yes")], "Only a condition"),
        ([START, command("a", "x", retries=99)], "retries"),
        (
            [START, {"key": "a", "kind": "command", "config": {"command": "x", "shell": "rm"}, "after": ["start"]}],
            "shell",
        ),
    ],
)
def test_impossible_graphs_are_refused(nodes: list[dict[str, Any]], problem: str) -> None:
    with pytest.raises(ValidationError, match=problem):
        flow(*nodes)


# -- running ----------------------------------------------------------------------------------


async def test_the_example_of_the_specification(nexus: Nexus, shop: str) -> None:
    """Check the machine, look at the projects, find what is unfinished, write a briefing."""
    id = enable(
        nexus,
        flow(
            START,
            command("health", "show my system health"),
            command("project", "check shop", "health"),
            {"key": "brief", "kind": "briefing", "config": {"language": "en"}, "after": ["project"]},
        ),
    )
    assert nexus.automations.start(id, "Started by you")
    run = await finish(nexus, id)
    assert run["state"] == "completed", run
    assert [node["state"] for node in run["nodes"].values()] == ["done"] * 4
    assert nexus.notifications.recent()[0]["kind"] == "briefing"


async def test_only_approved_steps_run_without_a_question(nexus: Nexus, host) -> None:
    id = enable(nexus, flow(START, command("music", "open Spotify")))
    nexus.automations.start(id, "Started by you")
    assert (await finish(nexus, id))["state"] == "completed"
    assert host.opened == ["spotify"]


async def test_a_change_turns_it_off(nexus: Nexus) -> None:
    id = enable(nexus, flow(START, command("music", "open Spotify")))
    changed = nexus.automations.save(flow(START, command("music", "open Google Chrome")), id)
    assert (changed["enabled"], changed["approved"]) == (False, [])


async def test_approving_something_else_is_refused(nexus: Nexus) -> None:
    id = nexus.automations.save(flow(START, command("music", "open Spotify")))["id"]
    with pytest.raises(AutomationError, match="Look at them again"):
        nexus.automations.enable(id, ["0" * 64])


@pytest.mark.parametrize(
    ("order", "problem"),
    [
        ("kill Spotify", "cannot be undone"),
        ("start the backend of Foobar", "not clear"),
        ("delete ~/.ssh/id_rsa", "not allowed"),
    ],
)
async def test_what_cannot_be_automated(nexus: Nexus, order: str, problem: str) -> None:
    id = nexus.automations.save(flow(START, command("a", order)))["id"]
    assert any(problem in found for found in nexus.automations.review(id)["problems"])
    with pytest.raises(AutomationError):
        nexus.automations.enable(id, [])


async def test_conditions_choose_a_branch(nexus: Nexus) -> None:
    check = {
        "key": "check",
        "kind": "condition",
        "config": {"reading": "disk", "above": True, "value": 0},
        "after": ["start"],
    }
    yes = {"key": "full", "kind": "notify", "config": {"text": "Some disk is used"}, "after": ["check:yes"]}
    no = {"key": "empty", "kind": "notify", "config": {"text": "Impossible"}, "after": ["check:no"]}
    id = enable(nexus, flow(START, check, yes, no))
    nexus.automations.start(id, "Started by you")
    run = await finish(nexus, id)
    assert (run["nodes"]["full"]["state"], run["nodes"]["empty"]["state"]) == ("done", "skipped")
    assert [row["title"] for row in nexus.notifications.recent()] == ["Some disk is used"]


async def test_a_failure_stops_unless_told_otherwise(nexus: Nexus, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("nexus.tools.services.probe_service", _nothing)
    after = {"key": "note", "kind": "notify", "config": {"text": "after"}, "after": ["db"]}
    strict = enable(nexus, flow(START, command("db", "check redis"), after))
    nexus.automations.start(strict, "Started by you")
    run = await finish(nexus, strict)
    assert (run["state"], run["nodes"]["note"]["state"]) == ("failed", "skipped")
    relaxed = enable(nexus, flow(START, command("db", "check redis", on_failure="continue"), after, name="Relaxed"))
    nexus.automations.start(relaxed, "Started by you")
    assert (await finish(nexus, relaxed))["nodes"]["note"]["state"] == "done"


async def _nothing(service: str, label: str, port: int | None = None, limit: float = 2) -> Any:
    from nexus.domain.plan import Evidence

    return Evidence(ok=False, label=f"{label} does not answer")


async def test_retries_are_counted(nexus: Nexus, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("nexus.tools.services.probe_service", _nothing)
    real = asyncio.sleep
    monkeypatch.setattr("nexus.application.automations.asyncio.sleep", lambda _: real(0))
    id = enable(nexus, flow(START, command("db", "check redis", retries=2)))
    nexus.automations.start(id, "Started by you")
    assert (await finish(nexus, id))["nodes"]["db"]["attempts"] == 3


async def test_never_twice_at_once_and_never_in_a_loop(nexus: Nexus) -> None:
    id = enable(nexus, flow(START, command("music", "open Spotify")))
    assert nexus.automations.start(id, "a file changed")
    assert nexus.automations.start(id, "a file changed") is None
    await finish(nexus, id)
    assert nexus.automations.start(id, "a file changed") is None  # too soon after the last one
    assert nexus.automations.start(id, "Started by you")
    await finish(nexus, id)
    assert len(nexus.automations.history(id)) == 2


async def test_its_own_failures_do_not_start_it_again(nexus: Nexus, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("nexus.tools.services.probe_service", _nothing)
    on_failure = {"key": "start", "kind": "trigger", "config": {"starts": {"kind": "event", "event": "plan_failed"}}}
    id = enable(nexus, flow(on_failure, command("db", "check redis")))
    monkeypatch.setattr("nexus.application.automations.MIN_INTERVAL", __import__("datetime").timedelta(0))
    watcher = asyncio.create_task(nexus.automations._watch_events())
    await asyncio.sleep(0.05)
    nexus.automations.start(id, "Started by you")
    await finish(nexus, id)
    await asyncio.sleep(0.2)
    watcher.cancel()
    assert len(nexus.automations.history(id)) == 1


async def test_cancelling(nexus: Nexus) -> None:
    id = nexus.automations.save(flow(START, command("music", "open Spotify")))["id"]  # not enabled, so it asks
    nexus.automations.start(id, "Started by you")
    await asyncio.sleep(0.1)
    assert await nexus.automations.cancel(id)
    assert nexus.automations.history(id)[0]["state"] == "cancelled"
    assert nexus.runner.active == []


# -- starting ---------------------------------------------------------------------------------


async def test_a_reading_starts_it_once(nexus: Nexus, host) -> None:
    hot = {
        "key": "start",
        "kind": "trigger",
        "config": {"starts": {"kind": "threshold", "metric": "cpu", "value": 90, "hold_seconds": 10}},
    }
    id = enable(nexus, flow(hot, command("music", "open Spotify")))
    for second in range(0, 40, 5):
        nexus.automations.on_vitals(vitals(cpu=97, at=second))
    await finish(nexus, id)
    assert [run["cause"] for run in nexus.automations.history(id)] == ["cpu at 97%"]


async def test_a_new_file_starts_it(nexus: Nexus, tmp_path: Path) -> None:
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    files = {
        "key": "start",
        "kind": "trigger",
        "config": {"starts": {"kind": "file_change", "folder": str(inbox), "pattern": "*.pdf"}},
    }
    id = enable(
        nexus, flow(files, {"key": "tell", "kind": "notify", "config": {"text": "A PDF arrived"}, "after": ["start"]})
    )
    watcher = asyncio.create_task(nexus.automations._watch_files())
    await asyncio.sleep(0.6)
    (inbox / "a.txt").write_text("x")
    (inbox / "b.pdf").write_text("x")
    async with asyncio.timeout(15):
        while not nexus.automations.history(id):
            await asyncio.sleep(0.05)
    watcher.cancel()
    assert (await finish(nexus, id))["cause"] == "b.pdf changed"


async def test_time_starts_it(nexus: Nexus, monkeypatch: pytest.MonkeyPatch) -> None:
    every = {"key": "start", "kind": "trigger", "config": {"starts": {"kind": "schedule", "every_minutes": 1}}}
    id = enable(nexus, flow(every, {"key": "tell", "kind": "notify", "config": {"text": "tick"}, "after": ["start"]}))
    from datetime import timedelta

    monkeypatch.setattr("nexus.application.automations.next_time", lambda _, after: after + timedelta(seconds=0.2))
    watcher = asyncio.create_task(nexus.automations._watch_time())
    async with asyncio.timeout(10):
        while not nexus.automations.history(id):
            await asyncio.sleep(0.02)
    watcher.cancel()
    assert nexus.automations.history(id)[0]["cause"] == "Every 1 minutes"


async def test_pausing_stops_all_of_them(nexus: Nexus) -> None:
    hot = {
        "key": "start",
        "kind": "trigger",
        "config": {"starts": {"kind": "threshold", "metric": "cpu", "value": 90, "hold_seconds": 0}},
    }
    id = enable(nexus, flow(hot, command("music", "open Spotify")))
    nexus.settings.update({"automations_paused": True})
    nexus.automations.on_vitals(vitals(cpu=99))
    assert nexus.automations.history(id) == []
