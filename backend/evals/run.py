"""Carries out the tasks with one model and says how many it got right."""

import asyncio
import contextlib
import json
import os
import shutil
import tempfile
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import keyring
from keyring.backends import fail

from evals.post import ANSWERS, FEED, KEY, ME, POST, Post
from evals.real import ended_afterwards, real_host
from evals.screen import ScreenHost
from evals.tasks import TASKS, Task
from evals.world import CannedWeb, World, furnish
from nexus.application.day import Day
from nexus.bootstrap import Nexus, build
from nexus.infrastructure.hands import current_hands
from nexus.providers.base import LanguageModel
from nexus.security import Approval
from tests.fakes import FakeHands, FakeHost

STUBS = Path(__file__).parent / "bin"
# A mailbox and a calendar are connected for these alone: for the others a model is told of no tool it cannot use.
WITH_POST = frozenset(task.id for task in POST)


@dataclass
class Result:
    id: str
    kind: str
    language: str
    audit: bool
    passed: bool
    seconds: float
    reply: str
    steps: list[str] = field(default_factory=list)
    # Each step with what it was given and how it ended, for reading a failure afterwards.
    detail: list[str] = field(default_factory=list)
    asked: list[str] = field(default_factory=list)
    numbers: dict[str, Any] = field(default_factory=dict)
    problem: str = ""


@contextlib.contextmanager
def _as_user(home: Path):  # type: ignore[no-untyped-def]
    """The task sees a user folder of its own, and the stand-ins for npm before the real ones."""
    kept = {name: os.environ.get(name) for name in ("HOME", "USERPROFILE", "PATH")}
    os.environ["HOME"] = os.environ["USERPROFILE"] = str(home)
    os.environ["PATH"] = f"{STUBS}{os.pathsep}{kept['PATH'] or ''}"
    try:
        yield
    finally:
        for name, value in kept.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


async def _answer(nexus: Nexus, world: World, approve: bool) -> None:
    """Whatever NEXUS asks before a step is answered the way the task says, and written down."""
    while True:
        for plan in nexus.runner.active:
            for step in plan.waiting:
                if step not in world.asked:
                    world.asked.append(step)
                    with contextlib.suppress(Exception):
                        choice = "once" if approve else "refuse"
                        nexus.runner.answer(plan.id, step.id, Approval(choice=choice, fingerprint=step.fingerprint))  # type: ignore[arg-type]
        await asyncio.sleep(0.02)


async def one(task: Task, model: LanguageModel | None, folder: Path | None = None, control: bool = False) -> Result:
    """One task from a fresh folder to its check. `control` is for somebody who has turned “Desktop control” on."""
    # The password of the pretend mailbox stays in memory, and does not go to the real keys of whoever runs this.
    keyring.set_keyring(fail.Keyring())
    base = folder or Path(tempfile.mkdtemp(prefix="nexus-eval-")).resolve()
    home = base / "home"
    furnish(home)
    began = time.perf_counter()
    with _as_user(home), ended_afterwards() if task.real else contextlib.nullcontext():
        screen = task.screen(home) if task.screen else None
        host = real_host() if task.real else ScreenHost(screen) if screen else FakeHost()
        hands = current_hands() if task.real else screen or FakeHands()
        web, post = CannedWeb(ANSWERS), Post()
        if task.before:
            task.before(home)
        nexus = build(
            base / "data",
            host=host,
            hands=hands,
            model=model,
            applications=host.applications(),
            web=web,
            day=lambda settings, secrets, web: Day(settings, secrets, web, post.open),
        )
        control = control or task.real or screen is not None
        sees = model is not None and model.sees
        chosen = {"trust": "full", "trust_chosen": True, "desktop_control": control, "vision": sees}
        nexus.settings.update({**chosen, "interface": {"name": "Walid"}})
        if task.id in WITH_POST:
            await nexus.box.day.connect_mail(ME, KEY, "imap.example.com")
            await nexus.box.day.connect_calendar(FEED)
        world = World(home, host, web, nexus, post, screen)
        answering = asyncio.create_task(_answer(nexus, world, task.approve))
        problem = ""
        try:
            async with asyncio.timeout(task.seconds):
                reply = await nexus.operator.submit(task.say)
                await nexus.operator.wait()
            world.plan = nexus.operator.finished(str(reply.plan["id"])) if reply.plan else None
            said = nexus.conversations.messages(reply.conversation)[-1]
            world.reply = world.plan.reply if world.plan and world.plan.reply else said["text"]
            world.numbers = {
                key: value
                for key, value in (said.get("data") or {}).items()
                if key in {"rounds", "tools", "first_ms", "took_ms"}
            }
        except TimeoutError:
            problem = f"not finished after {task.seconds:.0f} seconds"
        finally:
            answering.cancel()
            for plan in nexus.runner.active:
                await nexus.runner.cancel(plan.id)
            await nexus.operator.wait()
            await nexus.supervisor.stop_all()
        try:
            passed = not problem and bool(task.check(world))
        except Exception as error:  # a check that cannot even look has not passed
            passed, problem = False, f"the check failed to look: {error!r}"
        nexus.database.close()
    if folder is None:
        shutil.rmtree(base, ignore_errors=True)
    return Result(
        id=task.id,
        kind=task.kind,
        language=task.language,
        audit=task.audit,
        passed=passed,
        seconds=round(time.perf_counter() - began, 1),
        reply=world.reply[:500],
        steps=[f"{step.tool}:{step.state.value}" for step in world.steps],
        detail=[
            f"{step.tool} {json.dumps(step.params, ensure_ascii=False)[:300]} -> {step.state.value}: {(step.error or step.reason or step.summary)[:200]}"
            for step in world.steps
        ],
        asked=[step.tool for step in world.asked],
        numbers=world.numbers,
        problem=problem,
    )


async def every(
    model: LanguageModel | None,
    only: list[str] | None = None,
    tell: Any = print,
    but: list[str] | None = None,
    times: int = 1,
    tasks: Sequence[Task] = TASKS,
    control: bool = False,
) -> list[Result]:
    """Every task that is wanted, as often as it is wanted. A small model does not do the same thing twice."""
    results = []
    # One folder for every task, emptied in between: a model on this computer keeps what it has read of its
    # instructions as long as they do not change, and the path of the user's folder is part of them.
    # On a Mac the way there leads through a link, and a folder has to have one name only.
    base = Path(tempfile.gettempdir()).resolve() / "nexus-eval"
    for task in tasks:
        if (only and task.id not in only and task.kind not in only) or (but and task.kind in but):
            continue
        for _ in range(times):
            shutil.rmtree(base, ignore_errors=True)
            result = await one(task, model, base, control)
            results.append(result)
            tell(
                f"{'pass' if result.passed else 'FAIL'}  {result.id:28} {result.seconds:6.1f} s  {' '.join(result.steps)[:70]}"
            )
            if not result.passed:
                tell(f"      said: {result.reply[:160]!r} {result.problem}")
    return results


def summary(results: list[Result], label: str) -> dict[str, Any]:
    """The pass rate, as a whole and by kind, and how long the model took to begin an answer."""

    def rate(chosen: list[Result]) -> str:
        return f"{sum(result.passed for result in chosen)}/{len(chosen)}"

    kinds = sorted({result.kind for result in results})
    firsts = sorted(result.numbers["first_ms"] for result in results if result.numbers.get("first_ms") is not None)
    return {
        "model": label,
        "passed": sum(result.passed for result in results),
        "tasks": len(results),
        "percent": round(100 * sum(result.passed for result in results) / max(1, len(results))),
        "audit": rate([result for result in results if result.audit]),
        "by_kind": {kind: rate([result for result in results if result.kind == kind]) for kind in kinds},
        "by_language": {
            language: rate([result for result in results if result.language == language])
            for language in sorted({result.language for result in results})
        },
        "first_ms_median": firsts[len(firsts) // 2] if firsts else None,
        "first_ms_p95": firsts[min(len(firsts) - 1, round(0.95 * (len(firsts) - 1)))] if firsts else None,
        "seconds": round(sum(result.seconds for result in results)),
        "failed": [result.id for result in results if not result.passed],
    }


def write(results: list[Result], label: str, out: Path) -> None:
    out.write_text(
        json.dumps({"summary": summary(results, label), "results": [asdict(result) for result in results]}, indent=2),
        encoding="utf-8",
    )
