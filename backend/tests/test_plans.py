"""Plans: their shape, their order, their failures and their way back."""

import asyncio
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from nexus.bootstrap import Nexus
from nexus.domain.lifecycle import IllegalTransition, Lifecycle, Phase, transitions
from nexus.domain.plan import Evidence, PlanState, Risk, Step, StepState, order
from nexus.security.policy import Approval, Mismatch


def step(id: str, *needs: str) -> Step:
    return Step(
        id=id, tool="x", params={}, title=id, needs=list(needs), risk=Risk.LOW, scope="", scope_label="", fingerprint=""
    )


# -- what is shown ------------------------------------------------------------------------------


def test_a_name_that_is_written_backwards_is_shown_as_it_is_written() -> None:
    """`invoice[turn around]fdp.exe` looks like `invoiceexe.pdf` on a screen. A question must show the real end."""
    asked = Step(
        id="s1",
        tool="files.open",
        params={"path": "invoice\u202efdp.exe"},
        title="Open invoice\u202efdp.exe",
        risk=Risk.LOW,
        scope="",
        scope_label="invoice\u202efdp.exe in Downloads",
        fingerprint="",
    )
    assert asked.title == "Open invoicefdp.exe"
    assert asked.scope_label == "invoicefdp.exe in Downloads"
    # The file itself keeps its name: it is the one that is opened.
    assert asked.params == {"path": "invoice\u202efdp.exe"}

    # What is written into a step while it runs is shown later, and is treated the same.
    asked.summary, asked.error = "Opened invoice\u202efdp.exe", "No program opens \u2066exe\u2069 files"
    asked.evidence = [Evidence(ok=True, label="The window of \u202egpj.exe is open", detail="\u200bC:\\tmp")]
    assert (asked.summary, asked.error) == ("Opened invoicefdp.exe", "No program opens exe files")
    assert (asked.evidence[0].label, asked.evidence[0].detail) == ("The window of gpj.exe is open", "C:\\tmp")


def test_writing_that_is_only_itself_is_left_alone() -> None:
    arabic, family = "حل ليا كروم", "\U0001f468\u200d\U0001f469\u200d\U0001f467"
    said = step("s1")
    said.summary = f"{arabic}\n{family}\tété"
    assert said.summary == f"{arabic}\n{family}\tété"


# -- order ------------------------------------------------------------------------------------


@given(st.integers(1, 12), st.data())
def test_every_step_comes_after_what_it_needs(size: int, data: st.DataObject) -> None:
    steps = [
        step(f"s{n}", *data.draw(st.sets(st.sampled_from([f"s{m}" for m in range(n)] or ["-"]), max_size=3)) - {"-"})
        for n in range(size)
    ]
    done: set[str] = set()
    for found in order(data.draw(st.permutations(steps))):
        assert set(found.needs) <= done
        done.add(found.id)
    assert len(done) == size


def test_a_circle_is_refused() -> None:
    with pytest.raises(ValueError, match="wait for each other"):
        order([step("a", "b"), step("b", "a")])


def test_a_missing_step_is_refused() -> None:
    with pytest.raises(ValueError, match="does not exist"):
        order([step("a", "ghost")])


# -- lifecycle --------------------------------------------------------------------------------


def test_the_lifecycle_of_the_specification() -> None:
    life = Lifecycle()
    for phase in ("listening", "understanding", "planning", "awaiting_approval", "executing", "verifying", "completed"):
        assert life.to(Phase(phase))
    assert not life.to(Phase.COMPLETED)


def test_a_skipped_phase_is_an_error() -> None:
    with pytest.raises(IllegalTransition):
        Lifecycle().to(Phase.EXECUTING)


def test_every_phase_can_be_left_and_reached() -> None:
    table = transitions()
    assert all(table.values())
    assert set(table) == {target for targets in table.values() for target in targets}


# -- planning ---------------------------------------------------------------------------------


def test_preparing_a_project(nexus: Nexus, shop: str) -> None:
    (Path(nexus.projects.get(shop).path) / ".env").write_text("DATABASE_URL=postgresql://me:pw@localhost:5544/shop\n")
    nexus.scan(Path(nexus.projects.get(shop).path).parent)
    plan = nexus.operator.preview("prepare shop, check PostgreSQL, start the backend and open my project")
    assert [found.tool for found in plan.steps] == [
        "service.start",
        "task.start",
        "task.start",
        "web.open",
        "project.open",
    ]
    service, backend, frontend, page, editor = plan.steps
    assert backend.needs == [service.id]
    assert frontend.needs == [backend.id]
    assert page.needs == [frontend.id]
    assert editor.needs == []


def test_the_same_step_is_planned_once(nexus: Nexus) -> None:
    plan = nexus.operator.preview("check redis and start redis and check redis")
    assert [found.tool for found in plan.steps] == ["service.start"]


def test_a_part_the_project_does_not_have(nexus: Nexus, shop: str) -> None:
    plan = nexus.operator.preview("start the worker of shop")
    assert plan.steps == []
    assert "no worker" in plan.unclear[0].detail


def test_restarting_stops_first(nexus: Nexus, shop: str) -> None:
    stop, start = nexus.operator.preview("restart the backend of shop").steps
    assert (stop.tool, start.tool) == ("task.stop", "task.start")
    assert start.needs == [stop.id]


# -- running ----------------------------------------------------------------------------------


async def test_a_real_environment_from_one_sentence(nexus: Nexus, drive, host, shop: str) -> None:
    plan = await drive("prepare shop")
    assert plan.state is PlanState.COMPLETED, [(s.title, s.state, s.error) for s in plan.steps]
    backend = next(found for found in plan.steps if found.params.get("role") == "backend")
    port = nexus.projects.get(shop).task("backend").port
    assert backend.evidence[0].label.endswith(f"listens on port {port}")
    assert backend.evidence[1].detail == "HTTP 200"
    assert host.opened[-1].endswith("shop") or host.opened[0].endswith("shop")
    assert f"The backend of Shop answers on port {port}." in plan.reply


async def test_doing_it_twice_changes_nothing(nexus: Nexus, drive, shop: str) -> None:
    await drive("start the backend of shop")
    again = await drive("start the backend of shop", choice="refuse")
    assert again.steps[-1].state is StepState.ALREADY
    assert len([run for run in nexus.supervisor.runs if run.alive]) == 1
    assert again.reply.startswith("Everything was already in place.")


async def test_a_failure_blocks_only_what_needs_it(nexus: Nexus, drive, host, shop: str) -> None:
    folder = nexus.projects.get(shop).path
    import sys

    nexus.projects.edit_task(shop, "backend", [sys.executable, "-c", "raise SystemExit('KeyError: PORT')"], folder, 1)
    plan = await drive("prepare shop")
    states = {f"{found.tool}:{found.params.get('role', '')}": found.state for found in plan.steps}
    assert states["task.start:backend"] is StepState.FAILED
    assert states["task.start:frontend"] is StepState.BLOCKED
    assert states["web.open:"] is StepState.BLOCKED
    assert states["project.open:"] is StepState.DONE
    failed = next(found for found in plan.steps if found.state is StepState.FAILED)
    assert "code 1" in failed.error
    assert "KeyError" in failed.hint
    assert plan.reply.startswith("1 of")


async def test_cancelling_keeps_what_is_done(nexus: Nexus) -> None:
    nexus.settings.update({"desktop_control": True})
    reply = await nexus.operator.submit("click Save draft")
    assert await nexus.runner.cancel(reply.plan["id"])
    await nexus.operator.wait()
    plan = nexus.plans.get(reply.plan["id"])
    assert plan.state is PlanState.CANCELLED
    assert plan.steps[0].state is StepState.CANCELLED
    assert nexus.operator.lifecycle.phase is Phase.IDLE


async def test_nobody_answers(nexus: Nexus) -> None:
    nexus.settings.update({"desktop_control": True})
    nexus.runner._patience = 0.05
    reply = await nexus.operator.submit("click Save draft")
    await nexus.operator.wait()
    plan = nexus.plans.get(reply.plan["id"])
    assert plan.steps[0].error == "Nobody answered, so nothing was done."


async def test_the_interface_sees_every_phase(nexus: Nexus, drive) -> None:
    nexus.settings.update({"desktop_control": True})
    async with nexus.bus.subscribe() as queue:
        await drive("click Save draft")
        seen = [
            event.data["phase"]
            for event in [queue.get_nowait() for _ in range(queue.qsize())]
            if event.type == "phase.changed"
        ]
    assert seen == ["understanding", "planning", "awaiting_approval", "executing", "completed"] or seen == [
        "understanding", "planning", "awaiting_approval", "executing", "verifying", "completed",
    ]  # fmt: skip


async def test_a_crash_is_admitted_on_the_next_start(nexus: Nexus, drive) -> None:
    plan = await drive("open Spotify")
    plan.state, plan.steps[0].state = PlanState.RUNNING, StepState.RUNNING
    nexus.plans.save(plan)
    assert nexus.plans.interrupt_unfinished() == 1
    found = nexus.plans.get(plan.id)
    assert found.state is PlanState.INTERRUPTED
    assert found.steps[0].state is StepState.CANCELLED


async def test_every_attempt_is_in_the_audit_log_before_it_happens(nexus: Nexus, drive) -> None:
    nexus.settings.update({"desktop_control": True})
    plan = await drive("click Save draft")
    kinds = [entry.kind for entry in reversed(nexus.audit.read(plan=plan.id))]
    assert kinds == ["plan.created", "permission.granted", "step.started", "step.done"]


async def test_two_plans_at_once_do_not_mix(nexus: Nexus, drive) -> None:
    first, second = await asyncio.gather(drive("open Spotify"), drive("open Google Chrome"))
    assert {first.steps[0].params["app"], second.steps[0].params["app"]} == {"spotify", "google chrome"}
    assert first.state is second.state is PlanState.COMPLETED


# -- talking ----------------------------------------------------------------------------------


async def test_an_unclear_order_does_nothing(nexus: Nexus, host) -> None:
    reply = await nexus.operator.submit("start the backend of Foobar")
    assert reply.plan is None
    assert "left it alone" in reply.message["text"]
    assert reply.phase is Phase.FAILED
    assert host.started == []


async def test_undo_in_words(nexus: Nexus, drive, home: Path) -> None:
    await drive("create a folder called Reports in documents")
    assert (home / "Documents" / "Reports").is_dir()
    reply = await nexus.operator.submit("undo that")
    assert not (home / "Documents" / "Reports").exists()
    assert reply.message["text"].startswith("Undone.")


async def test_it_is_the_folder_that_was_just_made_and_not_the_place_it_went_to(nexus: Nexus, drive, host) -> None:
    """“Create a folder called Reports in documents”, “open it”: Documents was opened."""
    plan = await drive("create a folder called Reports in documents")
    reply = await nexus.operator.submit("open it", plan.conversation)
    await nexus.operator.wait()
    assert reply.plan is not None and reply.plan["steps"][0]["title"].endswith("Reports"), reply.plan["steps"]


@pytest.mark.parametrize("said", ["cancel that", "annule", "no, put it back", "رجعو كيف كان", "annuli"])
async def test_what_was_just_done_is_taken_back(nexus: Nexus, drive, home: Path, said: str) -> None:
    """“Nothing was done” was the answer to « annule », a moment after a file had been deleted."""
    plan = await drive("create a folder called Reports in documents")
    reply = await nexus.operator.submit(said, plan.conversation)
    assert not (home / "Documents" / "Reports").exists(), reply.message["text"]


async def test_what_is_in_the_bin_is_said_to_be_there(nexus: Nexus, drive, home: Path) -> None:
    await drive("create a folder called Reports in documents")
    (home / "Documents" / "Reports" / "a.txt").write_text("a")
    plan = await drive("delete ~/Documents/Reports/a.txt", choice="once")
    reply = await nexus.operator.submit("undo that", plan.conversation)
    assert "recycle bin" in reply.message["text"]
    assert (home / "Documents" / "Reports").is_dir(), "nothing older is undone in its place"
    assert "Nothing was done" in (await nexus.operator.submit("never mind", plan.conversation)).message["text"]


async def test_repeat_and_review(nexus: Nexus, drive, host) -> None:
    await drive("open Spotify", choice="always")
    await nexus.operator.submit("do it again")
    await nexus.operator.wait()
    assert host.opened == ["spotify", "spotify"]
    reply = await nexus.operator.submit("what did you do?")
    assert "open Spotify (completed)" in reply.message["text"]


async def test_the_reply_follows_the_language(nexus: Nexus, drive) -> None:
    assert (await drive("ouvre Spotify")).reply == "C'est fait. Spotify est ouvert."
    assert (await drive("7ell Spotify")).reply == "Safi. Spotify me7loul."


async def test_an_order_with_a_schedule_is_offered_and_nothing_runs(nexus: Nexus, shop: str) -> None:
    reply = await nexus.operator.submit("every weekday at 9 prepare shop")
    assert reply.message["text"] == "Every weekday at 09:00: prepare shop. Shall I turn it on?"
    offer = reply.message["data"]["automation"]
    assert offer["when"] == "Every weekday at 09:00"
    assert "Start the backend of Shop" in [step["title"] for step in offer["steps"]]
    assert reply.plan is None
    assert nexus.automations.all() == []


# -- allowing before a step's turn --------------------------------------------------------------


async def test_a_whole_plan_can_be_allowed_while_it_waits_for_its_first_step(nexus: Nexus, shop: str) -> None:
    reply = await nexus.operator.submit("prepare shop")
    assert reply.plan is not None
    plan = nexus.runner.find(reply.plan["id"])
    assert plan is not None
    await asyncio.sleep(0.05)
    asked = [step for step in plan.steps if step.decision == "ask"]
    assert {step.state for step in asked} == {StepState.WAITING, StepState.PENDING}
    for step in asked:
        nexus.runner.answer(plan.id, step.id, Approval(choice="once", fingerprint=step.fingerprint))
    await nexus.operator.wait()
    assert plan.state is PlanState.COMPLETED


async def test_an_early_answer_must_fit_the_step(nexus: Nexus, shop: str) -> None:
    reply = await nexus.operator.submit("prepare shop")
    assert reply.plan is not None
    plan = nexus.runner.find(reply.plan["id"])
    assert plan is not None
    await asyncio.sleep(0.05)
    later = next(step for step in plan.steps if step.state is StepState.PENDING and step.decision == "ask")
    with pytest.raises(Mismatch):
        nexus.runner.answer(plan.id, later.id, Approval(choice="once", fingerprint="0" * 64))
    later.risk = Risk.DESTRUCTIVE
    with pytest.raises(Mismatch, match="when its turn comes"):
        nexus.runner.answer(plan.id, later.id, Approval(choice="once", fingerprint=later.fingerprint))
    assert not later.allowed
    await nexus.runner.cancel(plan.id)
    await nexus.operator.wait()


async def test_what_was_found_in_the_files_is_shown_below_the_answer(nexus: Nexus, drive, home: Path) -> None:
    (home / "Documents" / "lease.md").write_text("# Lease\n\nThe rent is due on the fifth.\n")
    plan = await drive("search my files for rent")
    assert plan.reply == "I found it in Lease: “The rent is due on the fifth.”"
    answer = nexus.conversations.messages(plan.conversation)[-1]
    (source,) = answer["data"]["sources"]
    assert (source["title"], source["excerpt"]["text"]) == ("Lease", "The rent is due on the fifth.")
    assert "body" not in source

    # Found by its name, the name is the answer.
    named = await drive("find lease")
    assert "sources" not in nexus.conversations.messages(named.conversation)[-1]["data"]
