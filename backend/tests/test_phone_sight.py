"""What a phone is shown: built field by field, with nothing that slipped in."""

import asyncio
from typing import Any

from nexus.bootstrap import Nexus
from nexus.phone.sight import Sight
from nexus.security.policy import Approval
from tests.desk import Desk

PHONE = {"id": "phone_0123456789ab", "name": "Walid's iPhone"}
MAY = frozenset({"see", "order"})


def _sight(nexus: Nexus) -> Sight:
    return Sight(
        nexus.monitor,
        nexus.runner,
        nexus.operator,
        nexus.assistant,
        nexus.conversations,
        nexus.phone.orders.thread,
    )


# -- a phone that only watches --------------------------------------------------------------------


async def test_the_picture_has_these_fields_and_no_others(nexus: Nexus) -> None:
    picture = _sight(nexus).now()
    assert set(picture) == {"computer", "orders", "voice", "phase", "vitals", "plans", "said"}
    assert set(picture["vitals"]) == {"cpu", "memory", "disk", "battery", "charging"}
    assert (picture["voice"], picture["phase"], picture["plans"], picture["said"]) == ("off", "idle", [], [])
    assert picture["orders"] is False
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


async def test_what_was_announced_makes_room_for_what_came_of_it(nexus: Nexus) -> None:
    sight = _sight(nexus)
    reply = await nexus.operator.submit("open chrome")
    assert [line["text"] for line in sight.now()["said"]] == ["open chrome"], "the plan itself says that it runs"
    await nexus.operator.wait()
    said = [line["text"] for line in sight.now()["said"]]
    assert said == ["open chrome", "Done. Google Chrome is open."]
    assert len(nexus.conversations.messages(reply.conversation)) == 3, "the conversation itself keeps every line"


async def test_a_question_makes_room_for_what_came_of_it(nexus: Nexus, shop: str) -> None:
    sight = _sight(nexus)
    await nexus.operator.submit("start the backend of shop")
    async with asyncio.timeout(5):
        while not (nexus.runner.active and nexus.runner.active[0].waiting):
            await asyncio.sleep(0.01)
    assert sight.now()["said"][-1]["text"] == "I need your permission first."
    plan = nexus.runner.active[0]
    step = plan.waiting[0]
    nexus.runner.answer(plan.id, step.id, Approval(choice="refuse", fingerprint=step.fingerprint))
    await nexus.operator.wait()
    said = [line["text"] for line in sight.now()["said"]]
    assert len(said) == 2 and said[1] != "I need your permission first."


async def test_a_sentence_that_went_on_is_shown_as_it_ended(nexus: Nexus) -> None:
    sight = _sight(nexus)
    chat = nexus.conversations.open()
    line = nexus.conversations.add(chat, "user", "what is the weather like")
    assert [said["text"] for said in sight.now()["said"]] == ["what is the weather like"]
    nexus.conversations.rewrite(line["id"], "what is the weather like in Rabat", "en")
    assert [said["text"] for said in sight.now()["said"]] == ["what is the weather like in Rabat"]
    assert nexus.conversations.rewrite("msg_gone", "x", "en") is None


async def test_a_new_line_is_shown_at_the_next_look_and_a_deleted_conversation_is_gone(nexus: Nexus) -> None:
    sight = _sight(nexus)
    chat = nexus.conversations.open()
    nexus.conversations.add(chat, "user", "first")
    assert [line["text"] for line in sight.now()["said"]] == ["first"]
    nexus.conversations.add(chat, "nexus", "second")
    assert [line["text"] for line in sight.now()["said"]] == ["first", "second"]
    nexus.conversations.remove(chat)
    assert sight.now()["said"] == []


async def test_a_line_is_made_ready_for_a_phone_once(nexus: Nexus, monkeypatch: Any) -> None:
    """The secrets are looked for with some thirty patterns, and a picture may be made twice a second."""
    from nexus.phone import sight as module

    read: list[str] = []
    redact = module.redact
    monkeypatch.setattr(module, "redact", lambda text: (read.append(text), redact(text))[1])
    sight = _sight(nexus)
    chat = nexus.conversations.open()
    nexus.conversations.add(chat, "nexus", "The answer.")
    for _ in range(5):
        sight.now()
        sight.now("phone_0123456789ab", MAY)
    assert read.count("The answer.") == 2, "once as a short line, and once whole"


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


# -- a phone that gives orders --------------------------------------------------------------------


async def test_a_phone_that_gives_orders_reads_whole_answers_with_their_lines(nexus: Nexus) -> None:
    chat = nexus.conversations.open()
    nexus.conversations.add(chat, "user", "how do I make tea?")
    nexus.conversations.add(
        chat,
        "nexus",
        "**Tea**\n\n\n1. Boil water.\n2. Wait `4` minutes.\n\nThe token is ghp_abcdefghijklmnopqrstuvwxyz0123456789.",
    )
    nexus.conversations.add(chat, "nexus", "word " * 1200)
    picture = _sight(nexus).now(PHONE["id"], MAY)
    assert set(picture) == {
        "computer",
        "orders",
        "voice",
        "phase",
        "vitals",
        "plans",
        "said",
        "may",
        "writing",
        "ends",
        "hears",
    }
    asked, answer, long = picture["said"]
    assert (asked["by"], asked["text"]) == ("user", "how do I make tea?") and asked["id"].startswith("msg_")
    assert answer["text"].startswith("Tea\n\n1. Boil water.\n2. Wait 4 minutes.\n\nThe token is")
    assert "ghp_" not in answer["text"]
    assert len(long["text"]) == 4000 and long["text"].endswith("…")


async def test_a_step_that_waits_is_shown_with_what_it_touches_and_whether_a_phone_may_allow_it(desk: Desk) -> None:
    file = desk.home / "Documents" / "old.txt"
    file.write_text("x")
    desk.nexus.settings.update({"trust": "ask"})
    sight = _sight(desk.nexus)

    async def asked(tool: str, params: dict[str, Any]) -> dict[str, Any]:
        desk.plays([(tool, params)], "Done.")
        plan = await desk.begin("see to my papers, would you?")
        await desk.until_asked(plan)
        (shown,) = sight.now(PHONE["id"], MAY)["plans"]
        found = desk.nexus.runner.find(plan)
        assert found is not None and shown["id"] == plan and shown["state"] == "waiting"
        (question,) = shown["asks"]
        assert (question["step"], question["seal"]) == (found.waiting[0].id, found.waiting[0].fingerprint)
        assert sight.now()["plans"][0].keys() == {"request", "state", "steps"}
        desk.answer(plan, "refuse")
        await desk.nexus.operator.wait()
        assert sight.now(PHONE["id"], MAY)["plans"] == []
        return question

    trash = await asked("files.trash", {"path": "Documents/old.txt"})
    assert trash["here"] is False and trash["touches"] == str(file) and trash["why"] == "Proposed by the language model"
    write = await asked("files.write", {"path": "Documents/new.txt", "text": "x"})
    assert write["here"] is True and set(write) == {"step", "title", "touches", "why", "covers", "seal", "here"}
    # One yes from a phone is for the other files there, too, and it says so. For the recycle bin it never is.
    assert (write["covers"], trash["covers"]) == ("Documents", "")


async def test_an_answer_is_shown_while_it_is_written_up_to_its_last_whole_word(desk: Desk) -> None:
    sight = _sight(desk.nexus)
    chat = desk.nexus.conversations.open()
    desk.nexus.conversations.add(chat, "user", "what is the token?")
    writing = desk.nexus.agent.writing
    assert sight.now(PHONE["id"], MAY)["writing"] == ""
    writing[chat] = "The **token** is ghp_abcdefghijklm"
    assert sight.now(PHONE["id"], MAY)["writing"] == "The token is"
    writing[chat] = "The **token** is ghp_abcdefghijklmnopqrstuvwxyz0123456789 and"
    shown = sight.now(PHONE["id"], MAY)["writing"]
    assert "ghp_" not in shown and "[hidden]" in shown
    assert "writing" not in sight.now()


async def test_the_words_of_the_model_are_there_while_it_works_and_gone_when_it_has_answered(desk: Desk) -> None:
    sight = _sight(desk.nexus)
    seen: list[str] = []
    async with desk.nexus.bus.subscribe() as queue:
        desk.plays("Tokyo is the capital of Japan. It has been since 1868.")
        await desk.ask("Which city is the capital of Japan, and since when?", "phone")
        while not queue.empty():
            seen.append(queue.get_nowait().type)
        await asyncio.sleep(0)
    assert "answer.piece" in seen and desk.nexus.agent.writing == {}
    assert sight.now(PHONE["id"], MAY)["said"][-1]["text"] == "Tokyo is the capital of Japan. It has been since 1868."


async def test_a_question_can_be_answered_with_one_touch(nexus: Nexus, shop: str) -> None:
    sight, orders = _sight(nexus), nexus.phone.orders

    async def choices(text: str) -> list[dict[str, str]]:
        await orders.give(PHONE, f"order-{text}", text)
        return sight.now(PHONE["id"], MAY)["said"][-1].get("choices", [])  # type: ignore[no-any-return]

    # "Did you mean…?", in the language of the question.
    assert await choices("des Mardoker") == [{"label": "Oui", "say": "Oui"}, {"label": "Non", "say": "Non"}]
    await choices("non")
    # Something that repeats, and is harmless.
    assert [choice["say"] for choice in await choices("kol nhar f 9 7el Spotify")] == ["Iyeh", "La"]
    assert nexus.automations.all() == []
    await choices("Iyeh")
    assert [row["enabled"] for row in nexus.automations.all()] == [True]
    assert "choices" not in sight.now(PHONE["id"], MAY)["said"][-1]
    # One that changes something each time is turned on at the computer, so no button promises more.
    assert await choices("every day at 10 make a folder called Photos on my desktop") == []


async def test_which_one_is_answered_by_its_name(nexus: Nexus, shop: str) -> None:
    folder = nexus.projects.get("shop")
    assert folder is not None
    await nexus.phone.orders.give(PHONE, "order-start-something", "start the project")
    last = _sight(nexus).now(PHONE["id"], MAY)["said"][-1]
    assert last["by"] == "nexus"
    for choice in last.get("choices", []):
        assert set(choice) == {"label", "say"} and choice["label"] in choice["say"]


async def test_a_phone_stays_in_its_own_conversation_while_the_desk_begins_another(nexus: Nexus) -> None:
    sight, orders = _sight(nexus), nexus.phone.orders
    await orders.give(PHONE, "order-good-morning", "bonjour")
    elsewhere = nexus.conversations.open(None, title="At the desk")
    nexus.conversations.add(elsewhere, "user", "at the desk")
    assert sight.now(PHONE["id"], MAY)["said"][0]["text"] == "bonjour"
    assert sight.now("phone_ffffffffffff", MAY)["said"][0]["text"] == "at the desk"
