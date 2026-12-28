"""Speaking into a phone: what is heard, how long NEXUS waits, what a word may allow, and the answer as sound."""

import asyncio
import io
import json
import wave
from collections.abc import AsyncIterator
from typing import Any

import httpx
import numpy as np
import pytest

from nexus.bootstrap import Nexus
from nexus.domain.plan import StepState
from nexus.phone import speech as speech_module
from nexus.phone.speech import LONGEST, Said, Speech
from nexus.security.policy import NeedsAHand
from nexus.voice.engine import Heard
from nexus.voice.hearing import RATE, VoiceError
from tests.desk import Desk
from tests.fakes import FakeHost, FakePhone
from tests.test_phone_door import Visit
from tests.test_phone_link import Desk as Link
from tests.test_phone_orders import paired, waits, words

ORDER = "k3J9x_-0Qw8eRt5y"
SOUND = np.zeros(16_000, "<i2").tobytes()


# -- through the door -----------------------------------------------------------------------------


@pytest.fixture
async def visit() -> AsyncIterator[Visit]:
    desk = Link()
    desk.picture = {"computer": "DESKTOP-Walid", "said": []}
    await desk.link.turn_on()
    found = Visit(desk)
    yield found
    await found.client.aclose()
    await desk.close()


@pytest.fixture
async def phone(visit: Visit) -> FakePhone:
    found = FakePhone()
    await visit.pair(found, may=("order",))
    return found


async def test_an_order_is_spoken_and_what_was_heard_is_done(visit: Visit, phone: FakePhone) -> None:
    answer = await visit.send(phone, f"/speak/{ORDER}/48000", SOUND)
    assert (answer.status_code, answer.json()) == (200, {"state": "taken", "heard": "open the report"})
    assert visit.desk.orders.given == [("Walid's iPhone", ORDER, "open the report")]
    assert visit.desk.speech.sounds == [(phone.id, ORDER, len(SOUND), 48000)]


async def test_at_a_pause_the_phone_is_told_how_long_to_wait_and_the_sound_is_sent_once(
    visit: Visit, phone: FakePhone
) -> None:
    pause = await visit.send(phone, f"/pause/{ORDER}/44100", SOUND)
    assert pause.json() == {"heard": "open the report", "wait": 1.2} and visit.desk.orders.given == []
    done = await visit.send(phone, f"/speak/{ORDER}/44100", b"")
    assert done.json() == {"state": "taken", "heard": "open the report"} and len(visit.desk.speech.sounds) == 1
    # What was heard belongs to that order. Another one has said nothing yet.
    other = await visit.send(phone, "/speak/another-order-of-it/44100", b"")
    assert other.json() == {"state": "nothing"} and len(visit.desk.orders.given) == 1


@pytest.mark.parametrize(
    ("said", "state"),
    [
        (Said("", None, 0), "nothing"),
        (Said("wait", "quiet", 0), "nothing"),
        (Said("go to sleep", "sleep", 0), "bye"),
        (Said("turn off", "away", 0), "bye"),
    ],
)
async def test_what_is_no_order_gives_none(visit: Visit, phone: FakePhone, said: Said, state: str) -> None:
    visit.desk.speech.said = said
    answer = await visit.send(phone, f"/speak/{ORDER}/48000", SOUND)
    assert answer.json() == {"state": state} and visit.desk.orders.given == []


async def test_a_phone_that_may_only_watch_is_not_listened_to(visit: Visit, phone: FakePhone) -> None:
    assert visit.desk.link.allow(phone.id, [])

    async def never() -> AsyncIterator[bytes]:
        raise AssertionError("the sound was read")
        yield b""

    for path in (f"/speak/{ORDER}/48000", f"/pause/{ORDER}/48000"):
        refused = await visit.client.post(path, content=never(), headers=phone.header("POST", path, SOUND))
        assert (refused.status_code, refused.json()) == (403, {"error": "permission"})
        assert (await visit.client.post(path, content=never())).status_code == 401
    assert (await visit.send(phone, "/listen", {})).status_code == 403
    path = f"/sound/{ORDER}/0"
    assert (await visit.client.get(path, headers=phone.header("GET", path))).status_code == 403
    assert visit.desk.speech.sounds == [] and visit.desk.speech.expected == 0


@pytest.mark.parametrize(
    ("path", "body", "code"),
    [
        (f"/speak/{ORDER}/47999", SOUND, 404),
        (f"/speak/{ORDER}/", SOUND, 404),
        ("/speak/short/48000", SOUND, 404),
        (f"/speak/{ORDER}/48000", b"x" * (LONGEST + 1), 413),
        (f"/pause/{ORDER}/48000", b"x" * (LONGEST + 1), 413),
    ],
)
async def test_a_sound_of_the_wrong_kind_is_refused(
    visit: Visit, phone: FakePhone, path: str, body: bytes, code: int
) -> None:
    assert (await visit.send(phone, path, body)).status_code == code and visit.desk.speech.sounds == []


async def test_a_sound_that_was_changed_on_its_way_is_not_heard(visit: Visit, phone: FakePhone) -> None:
    path = f"/speak/{ORDER}/48000"
    changed = await visit.client.post(path, content=b"x" + SOUND[1:], headers=phone.header("POST", path, SOUND))
    assert changed.status_code == 401 and visit.desk.speech.sounds == []


async def test_a_computer_without_a_hearing_says_so(visit: Visit, phone: FakePhone) -> None:
    visit.desk.speech.problem = VoiceError("Hearing is not installed.")
    for path in (f"/speak/{ORDER}/48000", f"/pause/{ORDER}/48000"):
        answer = await visit.send(phone, path, SOUND)
        assert (answer.status_code, answer.json()) == (503, {"error": "deaf"})


async def test_the_answer_is_fetched_piece_by_piece(visit: Visit, phone: FakePhone) -> None:
    visit.desk.speech.parts = [b"RIFF one", b"RIFF two"]

    async def fetch(number: int) -> httpx.Response:
        path = f"/sound/{ORDER}/{number}"
        return await visit.client.get(path, headers=phone.header("GET", path))

    first, second, last = [await fetch(number) for number in range(3)]
    assert (first.content, second.content) == (b"RIFF one", b"RIFF two") and last.json() == {"state": "over"}
    assert first.headers["content-type"] == "application/octet-stream"


async def test_the_hearing_is_made_ready_when_somebody_begins_to_speak(visit: Visit, phone: FakePhone) -> None:
    assert (await visit.send(phone, "/listen", {})).json() == {"state": "ready"}
    assert visit.desk.speech.expected == 1


async def test_only_this_page_may_use_the_microphone(visit: Visit) -> None:
    allowed = (await visit.client.get("/")).headers["permissions-policy"]
    assert "microphone=(self)" in allowed and "camera=()" in allowed and "geolocation=()" in allowed


# -- what is heard --------------------------------------------------------------------------------


class Ears:
    """The voice engine, with words instead of models. A sound of it says which text it is, by its length."""

    def __init__(self, text: str = "", chance: float | None = 0.9) -> None:
        self.text, self.chance = text, chance
        self.heard: list[np.ndarray[Any, Any]] = []
        self.spoken: list[tuple[str, str]] = []
        self.installed = {"ears": True, "voice": True}

    def status(self) -> dict[str, Any]:
        return self.installed

    def reads(self, text: str) -> bool:
        return text.startswith("open")

    def begun(self, text: str) -> bool:
        return text == "create a folder"

    async def ending(self, samples: np.ndarray[Any, Any]) -> float | None:
        return self.chance

    async def transcribe(self, samples: np.ndarray[Any, Any], name: str = "") -> Heard:
        self.heard.append(samples)
        return Heard(self.text, "en", len(samples) / RATE)

    async def sound(self, text: str, language: str) -> tuple[np.ndarray[Any, Any], int]:
        self.spoken.append((text, language))
        return np.zeros(240, np.float32), 24_000


def speaking(nexus: Nexus, ears: Ears) -> Speech:
    """The speech of this NEXUS, with these ears."""
    made = Speech(ears, nexus.settings, nexus.operator, nexus.runner, nexus.phone.orders, nexus.assistant)  # type: ignore[arg-type]
    return made


def tone(rate: int, seconds: float = 1.0, pitch: float = 440) -> bytes:
    return (np.sin(2 * np.pi * pitch * np.arange(int(rate * seconds)) / rate) * 16_000).astype("<i2").tobytes()


@pytest.mark.parametrize("rate", [16_000, 22_050, 44_100, 48_000])
async def test_a_sound_keeps_its_pitch_and_its_length_at_the_speed_of_the_hearing(nexus: Nexus, rate: int) -> None:
    ears = Ears("open chrome")
    await speaking(nexus, ears).heard("phone", ORDER, tone(rate), rate)
    (samples,) = ears.heard
    assert samples.dtype == np.float32 and abs(len(samples) - RATE) <= 1
    assert abs(np.argmax(np.abs(np.fft.rfft(samples))) - 440) <= 1
    assert np.abs(samples[1000:-1000]).max() == pytest.approx(16_000 / 32_768, abs=0.02)


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("Open Chrome.", Said("Open Chrome.", None, 0.8)),
        ("Jarvis, open Chrome", Said("open Chrome", None, 0.8)),
        ("open chrome and", Said("open chrome and", None, 2.8)),
        ("open chrome safi", Said("open chrome", None, 0.0)),
        ("create a folder", Said("create a folder", None, 2.8)),
        ("Stop.", Said("Stop.", "stop", 0.0)),
        ("That's all.", Said("That's all.", "sleep", 0.0)),
        ("", Said("", None, 0.0)),
        ("Jarvis", Said("", None, 0.0)),
    ],
)
async def test_a_sentence_is_heard_as_at_the_desk(nexus: Nexus, text: str, said: Said) -> None:
    speech = speaking(nexus, Ears(text))
    assert await speech.heard("phone", ORDER, SOUND, 16_000) == said
    assert speech.last("phone", ORDER) == said
    assert speech.last("phone", "another") is None and speech.last("other", ORDER) is None


async def test_a_click_is_not_read(nexus: Nexus) -> None:
    ears = Ears("Thank you.")
    assert (await speaking(nexus, ears).heard("phone", ORDER, SOUND[:4_000], 16_000)).text == "" and ears.heard == []


# -- the answer -----------------------------------------------------------------------------------


async def aloud(nexus: Nexus, ears: Ears, phone: dict[str, Any], text: str, order: str = ORDER) -> list[str]:
    """Speak this order, and fetch all of its answer. Returns the words, and how it ended."""
    await nexus.phone.orders.give(phone, order, text, aloud=True)
    speech, before = nexus.phone.speech, len(ears.spoken)
    speech._engine = ears  # type: ignore[assignment]
    async with asyncio.timeout(20):
        for number in range(99):
            said = await speech.piece(str(phone["id"]), order, number)
            if isinstance(said, bytes):
                with wave.open(io.BytesIO(said)) as file:
                    assert (file.getframerate(), file.getnchannels(), file.getsampwidth()) == (24_000, 1, 2)
            elif said != "wait":
                return [*(text for text, _ in ears.spoken[before:]), said]
    raise AssertionError("it never ended")


async def test_an_answer_of_the_rules_is_read_to_the_phone(nexus: Nexus, host: FakeHost) -> None:
    ears, phone = Ears(), paired(nexus)
    assert await aloud(nexus, ears, phone, "open chrome") == ["Done. Google Chrome is open.", "over"]
    # The same number is the same words, for a phone that lost them on the way.
    assert isinstance(await nexus.phone.speech.piece(phone["id"], ORDER, 0), bytes)
    assert [text for text, _ in ears.spoken] == ["Done. Google Chrome is open."] * 2
    log = nexus.audit.read(1, kind="phone.order")[0]
    assert log.body["spoken"] is True
    assert nexus.assistant.view.said == "", "the loudspeaker of the computer stays silent"


async def test_the_answer_of_a_model_is_read_once_although_it_comes_in_parts(desk: Desk) -> None:
    ears, phone = Ears(), paired(desk.nexus)
    desk.plays("The capital of Japan is Tokyo. It has fourteen million people.")
    told = await aloud(desk.nexus, ears, phone, "tell me about the capital of Japan")
    assert told[-1] == "over"
    assert " ".join(told[:-1]) == "The capital of Japan is Tokyo. It has fourteen million people."


async def test_nobody_else_hears_the_answer_and_it_is_not_read_when_nexus_is_told_to_be_silent(nexus: Nexus) -> None:
    ears, phone, other = Ears(), paired(nexus), paired(nexus)
    await aloud(nexus, ears, phone, "open chrome")
    assert await nexus.phone.speech.piece(other["id"], ORDER, 0) == "over"
    nexus.settings.update({"voice": {"speak": False}})
    assert await nexus.phone.speech.piece(phone["id"], ORDER, 0) == "over"


async def test_a_phone_is_kept_waiting_for_a_while_and_then_asks_again(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(speech_module, "_PATIENCE", 0.05)
    nexus, phone = desk.nexus, paired(desk.nexus)
    desk.model.slow = 0.4
    desk.plays("It is Tokyo.")
    nexus.phone.speech._engine = Ears()  # type: ignore[assignment]
    await nexus.phone.orders.give(phone, ORDER, "tell me about the capital of Japan", aloud=True)
    assert await nexus.phone.speech.piece(phone["id"], ORDER, 0) == "wait"
    await nexus.operator.wait()
    assert isinstance(await nexus.phone.speech.piece(phone["id"], ORDER, 0), bytes)


# -- a yes that is only said ----------------------------------------------------------------------


async def test_a_question_is_asked_aloud_and_a_word_allows_what_is_easy_to_undo(nexus: Nexus, shop: str) -> None:
    nexus.settings.update({"trust": "ask"})
    ears, phone = Ears(), paired(nexus)
    told = await aloud(nexus, ears, phone, "start the backend of shop")
    assert told[-1] == "asks" and "Start the backend of Shop" in " ".join(told)
    plan, step = await waits(nexus)
    assert step.risk.value == "low"
    told = await aloud(nexus, ears, phone, "yes", "the-order-with-the-yes")
    assert told[-1] == "over" and not any("permission" in text for text in told), "the question is not asked again"
    assert plan.steps[-1].state in {StepState.DONE, StepState.ALREADY}
    await nexus.supervisor.stop_all()


async def test_a_word_is_not_enough_for_a_change_and_a_touch_is(desk: Desk) -> None:
    nexus, ears, phone = desk.nexus, Ears(), paired(desk.nexus)
    nexus.settings.update({"trust": "ask"})
    desk.plays([("files.write", {"path": "Documents/plan.txt", "text": "tea"})], "It is written.")
    *question, state = await aloud(nexus, ears, phone, "please write tea into plan.txt in my documents for me")
    assert question and state == "asks"
    plan, step = await waits(nexus)
    told = await aloud(nexus, ears, phone, "yes", "the-order-with-the-yes")
    assert " ".join(told) == "A word is not enough for this one. Touch yes on the phone. over"
    assert step.state is StepState.WAITING and not (desk.home / "Documents" / "plan.txt").exists()
    nexus.phone.orders.answer(phone, plan.id, step.id, step.fingerprint, True)
    await nexus.operator.wait()
    assert (desk.home / "Documents" / "plan.txt").read_text() == "tea"
    # The answer to the first order goes on after its question.
    assert isinstance(await nexus.phone.speech.piece(phone["id"], ORDER, len(question)), bytes)
    assert ears.spoken[-1][0] == "It is written."


async def test_no_word_switches_the_computer_off(nexus: Nexus, host: FakeHost) -> None:
    ears, phone = Ears(), paired(nexus, "power")
    nexus.settings.update({"trust": "full"})
    assert (await aloud(nexus, ears, phone, "shut down the computer"))[-1] == "asks"
    plan, step = await waits(nexus)
    chat = nexus.phone.orders.thread(phone["id"])
    assert chat is not None
    await aloud(nexus, ears, phone, "yes", "the-order-with-the-yes")
    assert step.state is StepState.WAITING and host.controlled == []
    assert words(nexus, chat)[-1] == ("nexus", "A word is not enough for this one. Touch yes on the phone.")
    # The touch is what it needs.
    nexus.phone.orders.answer(phone, plan.id, step.id, step.fingerprint, True)
    await nexus.operator.wait()
    assert [action for action, _ in host.controlled] == ["shut down"]


async def test_what_only_the_desk_allows_is_said_to_be_there(desk: Desk) -> None:
    nexus, ears, phone = desk.nexus, Ears(), paired(desk.nexus)
    told = await aloud(nexus, ears, phone, "shut down the computer")
    assert told == ["This one needs a yes at the computer.", "asks"]


def test_needing_a_hand_is_a_yes_that_does_not_fit() -> None:
    from nexus.security.policy import Mismatch

    assert issubclass(NeedsAHand, Mismatch)


async def test_the_picture_says_whether_the_computer_can_hear(nexus: Nexus) -> None:
    ears, phone = Ears(), paired(nexus)
    nexus.phone.speech._engine = ears  # type: ignore[assignment]
    may = frozenset({"see", "order"})
    assert nexus.phone.sight(phone["id"], may)["hears"] is True
    ears.installed["ears"] = False
    assert nexus.phone.sight(phone["id"], may)["hears"] is False
    assert "hears" not in nexus.phone.sight(phone["id"], frozenset({"see"}))
    assert json.dumps(nexus.phone.sight(phone["id"], may))
