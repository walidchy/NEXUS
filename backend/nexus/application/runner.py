"""Runs a plan: independent steps side by side, dependent ones in order, each one verified.

For every step the order is fixed: is it already done, is it allowed, is it still the step that was
allowed, write down the intention, act, look at the machine, write down the result.
"""

import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any

from nexus.application.bus import Bus
from nexus.domain.clock import stamp
from nexus.domain.plan import FINISHED, SATISFIED, Evidence, Plan, PlanState, Risk, Step, StepState
from nexus.infrastructure.database.repositories import Plans
from nexus.security.audit import AuditTrail
from nexus.security.places import Forbidden
from nexus.security.policy import Approval, AtTheDesk, Mismatch, Policy, Scope, fingerprint
from nexus.tools.base import ORDERED_BY, Outcome, Params, Registry, Tool, Toolbox, ToolError

log = logging.getLogger(__name__)
APPROVAL_SECONDS = 15 * 60


class Runner:
    def __init__(
        self,
        registry: Registry,
        policy: Policy,
        audit: AuditTrail,
        plans: Plans,
        bus: Bus,
        box: Toolbox,
        patience: float = APPROVAL_SECONDS,
    ) -> None:
        self._registry, self._policy, self._audit, self._plans, self._bus, self._box = (
            registry,
            policy,
            audit,
            plans,
            bus,
            box,
        )
        self._patience = patience
        self._answers: dict[tuple[str, str], asyncio.Future[bool]] = {}
        self._active: dict[str, tuple[Plan, asyncio.Task[Any]]] = {}
        # What one yes covers until its task ends, by the plan: which kind of change, in which folder, and whether the
        # yes came from a phone.
        self._given: dict[str, set[tuple[str, Path, bool]]] = {}
        # Called after every change of a step, so the lifecycle can follow.
        self.on_change: Callable[[Plan], None] = lambda _plan: None
        # Called when a step that a phone asked for begins to wait for the yes that only the computer can give.
        self.on_desk: Callable[[], None] = lambda: None
        # Whether a phone, by its id, was allowed this besides giving orders.
        self.phone_may: Callable[[str, str], bool] = lambda _phone, _what: False

    @property
    def active(self) -> list[Plan]:
        return [plan for plan, _ in self._active.values()]

    def find(self, id: str) -> Plan | None:
        return self._active[id][0] if id in self._active else None

    # -- running a plan -----------------------------------------------------------------------

    async def run(self, plan: Plan) -> Plan:
        task = asyncio.current_task()
        assert task is not None
        self._active[plan.id] = (plan, task)
        plan.state = PlanState.RUNNING
        self._plans.save(plan)
        self._publish(plan)
        try:
            await self._drive(plan)
            plan.state = (
                PlanState.COMPLETED if all(step.state in SATISFIED for step in plan.steps) else PlanState.FAILED
            )
        except asyncio.CancelledError:
            self._close_open_steps(plan)
            plan.state = PlanState.CANCELLED
            self._audit.write("plan.cancelled", {"request": plan.request}, plan.id)
        finally:
            self._leave(plan)
        plan.finished_at = stamp()
        self._plans.save(plan)
        self._publish(plan)
        return plan

    def earlier(self, plan: Plan) -> list[Plan]:
        """What was done in this conversation before this plan, the newest first."""
        return [one for one in self._plans.of(plan.conversation) if one.id != plan.id]

    def lately(self, plan: Plan) -> list[Plan]:
        """What was done in every conversation before this plan, the newest first."""
        return [one for one in self._plans.recent(6) if one.id != plan.id]

    @contextlib.asynccontextmanager
    async def working(self, plan: Plan) -> AsyncIterator[None]:
        """Keep a plan whose steps are not known yet: a model adds them one by one, with `perform`.

        It counts as running from the first moment, so it can be asked about and cancelled while the
        model still thinks. It is stored once it has a step: a question that needed no tool is a
        conversation, and leaves no plan behind.
        """
        task = asyncio.current_task()
        assert task is not None
        self._active[plan.id] = (plan, task)
        plan.state = PlanState.RUNNING
        try:
            yield
        except asyncio.CancelledError:
            self._close_open_steps(plan)
            plan.state = PlanState.CANCELLED
            self._audit.write("plan.cancelled", {"request": plan.request}, plan.id)
        finally:
            self._leave(plan)
        plan.finished_at = stamp()

    def _leave(self, plan: Plan) -> None:
        self._active.pop(plan.id, None)
        self._given.pop(plan.id, None)
        for key in [key for key in self._answers if key[0] == plan.id]:
            self._answers.pop(key).cancel()

    async def perform(self, plan: Plan, step: Step) -> Step:
        """Add one step to a plan that is being worked on, and take it to its end."""
        plan.steps.append(step)
        self._plans.save(plan)
        self._publish(plan)
        await self._perform(plan, step)
        return step

    def close(self, plan: Plan, state: PlanState) -> None:
        """The end of a plan made with `working`, said by whoever made it."""
        if plan.state is not PlanState.CANCELLED:
            plan.state = state
        if plan.steps:
            self._plans.save(plan)
            self._publish(plan)

    async def _drive(self, plan: Plan) -> None:
        running: dict[str, asyncio.Task[None]] = {}
        try:
            while True:
                states = {step.id: step.state for step in plan.steps}
                for step in plan.steps:
                    if step.state is not StepState.PENDING or step.id in running:
                        continue
                    needs = [states[need] for need in step.needs]
                    if any(state in FINISHED and state not in SATISFIED for state in needs):
                        self._finish(
                            plan,
                            step,
                            StepState.BLOCKED,
                            error="A step before this one did not finish.",
                        )
                        states[step.id] = step.state
                    elif all(state in SATISFIED for state in needs):
                        running[step.id] = asyncio.create_task(self._perform(plan, step), name=f"{plan.id} {step.id}")
                if not running:
                    if any(step.state is StepState.PENDING for step in plan.steps):
                        continue  # blocking one step can block the next
                    return
                done, _ = await asyncio.wait(running.values(), return_when=asyncio.FIRST_COMPLETED)
                for id in [id for id, task in running.items() if task in done]:
                    running.pop(id).result()
        except asyncio.CancelledError:
            for task in running.values():
                task.cancel()
            await asyncio.gather(*running.values(), return_exceptions=True)
            raise

    # -- running a step -----------------------------------------------------------------------

    async def _perform(self, plan: Plan, step: Step) -> None:
        tool = self._registry.get(step.tool)
        params = self._registry.validate(step.tool, step.params)
        ORDERED_BY.set(plan.origin.phone)
        step.started_at, started = stamp(), time.perf_counter()
        step.attempts += 1
        try:
            if step.decision == "deny":
                self._audit.write(
                    "step.denied",
                    {"tool": step.tool, "scope": step.scope_label, "reason": step.reason},
                    plan.id,
                    step.id,
                )
                self._finish(plan, step, StepState.REFUSED, error=step.reason)
                return
            standing = await tool.satisfied(params, self._box)
            if standing:
                self._take(step, standing)
                self._finish(plan, step, StepState.ALREADY)
                return
            if step.decision == "ask" and not await self._ask(plan, step):
                self._finish(plan, step, StepState.REFUSED, error="You did not allow this step.")
                return
            if tool.window:
                # What a step in a window touches is looked up in that window, which may take its time to answer.
                await asyncio.to_thread(self._confirm_unchanged, plan, step, tool, params)
            else:
                self._confirm_unchanged(plan, step, tool, params)
            await self._act(plan, step, tool, params)
            step.data.setdefault("took_ms", round((time.perf_counter() - started) * 1000))
        except (ToolError, Forbidden, Mismatch) as error:
            if getattr(error, "absent", False):
                step.data["absent"] = True
            self._finish(plan, step, StepState.FAILED, error=str(error), hint=getattr(error, "hint", None))
        except TimeoutError:
            self._finish(
                plan,
                step,
                StepState.FAILED,
                error=f"This took longer than {tool.limit:.0f} seconds, so NEXUS stopped waiting.",
            )
        except asyncio.CancelledError:
            self._finish(plan, step, StepState.CANCELLED, error="Cancelled")
            raise
        except Exception:
            log.exception("%s failed", step.tool)
            self._finish(
                plan,
                step,
                StepState.FAILED,
                error="Something unexpected went wrong. The details are in the log.",
            )

    def _confirm_unchanged(self, plan: Plan, step: Step, tool: Tool[Any], params: Params) -> None:
        """The manifest, the folder or the link behind a step may have changed since it was shown."""
        scope: Scope = tool.scope(params, self._box)
        if scope.forbidden or fingerprint(step.tool, step.params, scope.key, plan.id, step.id) != step.fingerprint:
            raise Mismatch("What this step touches has changed since it was planned. Ask again to review it.")

    async def _act(self, plan: Plan, step: Step, tool: Tool[Any], params: Params) -> None:
        for attempt in range(tool.retries + 1):
            self._move(plan, step, StepState.RUNNING)
            # Written before acting: a crash in the middle still leaves a trace of the attempt.
            self._audit.write(
                "step.started",
                {
                    "tool": step.tool,
                    "params": step.params,
                    "scope": step.scope_label,
                    "why": step.reason,
                },
                plan.id,
                step.id,
            )
            if step.risk is not Risk.READ_ONLY:
                self._policy.used(step.tool, step.scope)
            try:
                async with asyncio.timeout(tool.limit):
                    outcome = await tool.run(params, self._box)
                self._move(plan, step, StepState.VERIFYING)
                async with asyncio.timeout(tool.limit + 100):
                    evidence = await tool.verify(params, self._box, outcome)
            except (ToolError, TimeoutError):
                if attempt < tool.retries:
                    await asyncio.sleep(0.5 * 2**attempt)
                    continue
                raise
            self._take(step, outcome, evidence)
            failed = next((item for item in evidence if not item.ok), None)
            if failed is None:
                self._finish(plan, step, StepState.DONE)
            else:
                self._finish(
                    plan,
                    step,
                    StepState.FAILED,
                    error=failed.label + (f". {failed.detail}" if failed.detail else ""),
                )
            return

    @staticmethod
    def _take(step: Step, outcome: Outcome, evidence: list[Evidence] | None = None) -> None:
        step.summary, step.evidence, step.told = outcome.summary, evidence or [], outcome.told
        step.picture = outcome.picture
        step.data = {**outcome.data, "facts": [fact.model_dump() for fact in outcome.facts]}
        step.undoable = outcome.undo is not None
        if outcome.undo is not None:
            step.data["undo"] = outcome.undo

    # -- permission ---------------------------------------------------------------------------

    async def _ask(self, plan: Plan, step: Step) -> bool:
        if step.allowed or self._covered(plan, step):
            return True
        answer: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        self._answers[(plan.id, step.id)] = answer
        self._move(plan, step, StepState.WAITING)
        if plan.origin.channel == "phone" and not self.from_afar(step, plan.origin.phone):
            self.on_desk()
        try:
            async with asyncio.timeout(self._patience):
                allowed = await answer
        except TimeoutError:
            raise ToolError("Nobody answered, so nothing was done.") from None
        finally:
            self._answers.pop((plan.id, step.id), None)
        if allowed:
            # It waits for nobody any more, though a window may take a second to be looked at once again before it acts.
            self._move(plan, step, StepState.RUNNING)
        return allowed

    def _covered(self, plan: Plan, step: Step) -> bool:
        """Whether a yes that was given for the whole task is for this step, too."""
        place = Path(step.within)
        for spreads, folder, afar in self._given.get(plan.id, ()):
            if step.spreads != spreads or (place != folder and folder not in place.parents):
                continue
            if not afar or self.from_afar(step):
                step.reason = "You allowed it for this whole task"
                return True
        return False

    def answer(self, plan_id: str, step_id: str, approval: Approval) -> None:
        """Called by the interface. Raises `Mismatch` when the answer does not fit the step.

        A step may be allowed before its turn, because the whole plan is on the screen. One that
        cannot be undone is only ever confirmed when it is about to run.
        """
        plan = self.find(plan_id)
        step = next((step for step in plan.steps if step.id == step_id), None) if plan else None
        waiting = self._answers.get((plan_id, step_id))
        early = step is not None and step.state is StepState.PENDING and step.decision == "ask" and not step.allowed
        if plan is None or step is None or not (early or (waiting and not waiting.done())):
            raise Mismatch("This step is not waiting for an answer.")
        if early and (step.risk is Risk.DESTRUCTIVE or approval.choice == "refuse"):
            raise Mismatch("This step is confirmed when its turn comes.")
        if approval.channel == "phone" and approval.choice != "refuse" and not self.from_afar(step, approval.phone):
            raise AtTheDesk("This step needs a yes at the computer.")
        scope = Scope(key=step.scope, label=step.scope_label, within=step.within)
        allowed = self._policy.accept(
            approval, step.fingerprint, step.tool, step.risk, scope, rememberable=step.rememberable
        )
        self._audit.write(
            "permission.granted" if allowed else "permission.refused",
            {
                "tool": step.tool,
                "scope": step.scope_label,
                "choice": approval.choice,
                **({"covers": f"{step.spreads} in {step.within}"} if approval.choice == "task" else {}),
                "channel": approval.channel,
                **({"device": approval.device} if approval.device else {}),
                "fingerprint": step.fingerprint,
            },
            plan_id,
            step_id,
        )
        if allowed and approval.choice == "task":
            afar = approval.channel == "phone"
            self._given.setdefault(plan_id, set()).add((step.spreads, Path(step.within), afar))
        if waiting:
            waiting.set_result(allowed)
        else:
            step.allowed = allowed
            self._publish(plan)

    def from_afar(self, step: Step, phone: str = "") -> bool:
        """Whether a phone may say yes to this step: it can be taken back, and stays in the user's own folders.

        A phone can be left on a table. What it allows by mistake has to be something that "undo that" repairs. What
        has left this computer never can: with strangers' words and private data in hand, that needs the desk. The
        exception is what this phone was allowed by name, at the desk: to switch the computer off.
        """
        tool = self._registry.get(step.tool)
        if needed := tool.from_a_phone(self._registry.validate(step.tool, step.params)):
            return self.phone_may(phone, needed)
        if step.risk is Risk.DESTRUCTIVE or (step.risk is Risk.SENSITIVE and type(tool).undo is Tool.undo):
            return False
        if step.careful and tool.sends:
            return False
        try:
            scope: Scope = tool.scope(self._registry.validate(step.tool, step.params), self._box)
        except (ToolError, Forbidden):
            return False
        return not scope.outside and not scope.forbidden

    # -- ending -------------------------------------------------------------------------------

    async def cancel(self, plan_id: str) -> bool:
        entry = self._active.get(plan_id)
        if entry is None:
            return False
        entry[1].cancel()
        return True

    async def stop_everything(self) -> int:
        """The emergency stop: no plan goes on, whatever it was doing."""
        entries = list(self._active.values())
        for _, task in entries:
            task.cancel()
        self._audit.write("emergency.stop", {"plans": [plan.id for plan, _ in entries]})
        return len(entries)

    async def undo(self, plan: Plan, step: Step) -> Outcome:
        if not step.undoable or step.state is not StepState.DONE:
            raise ToolError("This step cannot be undone.")
        outcome = await self._registry.get(step.tool).undo(step.data["undo"], self._box)
        step.state, step.undoable, step.summary = StepState.UNDONE, False, outcome.summary
        self._plans.record(plan.id, step)
        self._audit.write("step.undone", {"tool": step.tool, "summary": outcome.summary}, plan.id, step.id)
        self._publish(plan)
        return outcome

    def _close_open_steps(self, plan: Plan) -> None:
        for step in plan.steps:
            if step.state not in FINISHED:
                step.state, step.finished_at = StepState.CANCELLED, stamp()

    # -- telling ------------------------------------------------------------------------------

    def _move(self, plan: Plan, step: Step, state: StepState) -> None:
        step.state = state
        plan.state = PlanState.WAITING if plan.waiting else PlanState.RUNNING
        self._publish(plan)

    def _finish(
        self,
        plan: Plan,
        step: Step,
        state: StepState,
        error: str | None = None,
        hint: str | None = None,
    ) -> None:
        step.state, step.error, step.hint, step.finished_at = state, error, hint, stamp()
        if step.attempts:
            self._plans.record(plan.id, step)
            self._audit.write(
                f"step.{state.value}",
                {
                    "tool": step.tool,
                    "summary": step.summary,
                    "error": error,
                    "evidence": [f"{'ok' if item.ok else 'no'}: {item.label}" for item in step.evidence],
                },
                plan.id,
                step.id,
            )
        plan.state = PlanState.WAITING if plan.waiting else PlanState.RUNNING
        self._publish(plan)

    def _publish(self, plan: Plan) -> None:
        self.on_change(plan)
        self._bus.publish("plan.changed", public(plan))


def public(plan: Plan) -> dict[str, Any]:
    """The plan for the interface. What `undo` needs stays inside."""
    shown = plan.model_dump(mode="json")
    for step in shown["steps"]:
        step["data"] = {key: value for key, value in step["data"].items() if key != "undo"}
    return shown


Listener = Callable[[Plan], Awaitable[None]]
