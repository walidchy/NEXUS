"""What a phone that may see is shown: built field by field, with nothing that slipped in."""

from typing import Any

from nexus.bootstrap import Nexus
from nexus.phone.sight import Sight


def _sight(nexus: Nexus) -> Sight:
    return Sight(nexus.monitor, nexus.runner, nexus.operator, nexus.assistant, nexus.conversations)


async def test_the_picture_has_these_fields_and_no_others(nexus: Nexus) -> None:
    picture = _sight(nexus).now()
    assert set(picture) == {"computer", "voice", "phase", "vitals", "plans", "said"}
    assert set(picture["vitals"]) == {"cpu", "memory", "disk", "battery", "charging"}
    assert (picture["voice"], picture["phase"], picture["plans"], picture["said"]) == ("off", "idle", [], [])
    assert all(isinstance(picture["vitals"][name], int) for name in ("cpu", "memory", "disk"))


async def test_the_last_lines_of_the_conversation_are_shown_short_and_without_secrets(nexus: Nexus) -> None:
    sight = _sight(nexus)
    chat = nexus.conversations.open()
    for number in range(9):
        nexus.conversations.add(chat, "user", f"question {number}")
    nexus.conversations.add(
        chat, "nexus", "The password is hunter2hunter2, and the token ghp_abcdefghijklmnopqrstuvwxyz0123456789."
    )
    nexus.conversations.add(chat, "nexus", "x" * 2000)
    said = sight.now()["said"]
    assert len(said) == 6 and said[0] == {"by": "user", "text": "question 5"}
    assert "hunter2" not in str(said) and "ghp_" not in str(said) and "[hidden]" in said[-2]["text"]
    assert len(said[-1]["text"]) == 600 and said[-1]["text"].endswith("…")


async def test_the_lines_are_read_again_only_when_told(nexus: Nexus) -> None:
    sight = _sight(nexus)
    chat = nexus.conversations.open()
    nexus.conversations.add(chat, "user", "first")
    assert [line["text"] for line in sight.now()["said"]] == ["first"]
    nexus.conversations.add(chat, "nexus", "second")
    assert [line["text"] for line in sight.now()["said"]] == ["first"]
    sight.forget()
    assert [line["text"] for line in sight.now()["said"]] == ["first", "second"]


async def test_a_running_plan_is_shown_by_its_titles_and_states_only(nexus: Nexus, shop: str) -> None:
    sight = _sight(nexus)
    seen: list[dict[str, Any]] = []
    nexus.runner.on_change = lambda _plan: seen.append(sight.now())
    await nexus.operator.submit("open chrome")
    await nexus.operator.wait()
    plans = [picture["plans"] for picture in seen if picture["plans"]]
    assert plans, "The plan was never seen while it ran"
    plan = plans[0][0]
    assert set(plan) == {"request", "state", "steps"} and plan["request"] == "open chrome"
    assert all(set(step) == {"title", "state"} for step in plan["steps"])
    # Nothing of what a step holds inside reaches a phone.
    assert "fingerprint" not in str(plans) and "params" not in str(plans) and "undo" not in str(plans)
