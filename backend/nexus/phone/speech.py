"""What is said into a phone, and what is said back to it.

The sound of an order becomes text on this computer, by the same hearing as at the desk, and is then forgotten: it is
never written to a disk. How long a silence has to be before the sentence counts as finished is judged like there, too.
From then on it is an order like one that was typed on that phone. The answer is read to the phone in pieces, each of
them made when the phone asks for it, in the voice NEXUS has at the desk. The loudspeaker of the computer stays silent.
"""

import asyncio
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from typing import Literal, NamedTuple

import numpy as np

from nexus.application.operator import Operator, Reply
from nexus.application.runner import Runner
from nexus.application.say import say
from nexus.domain.language import Language
from nexus.domain.plan import StepState
from nexus.phone.orders import Orders
from nexus.settings import SettingsStore
from nexus.voice.assistant import Assistant, pieces, question, unsaid
from nexus.voice.commands import Word, command_of
from nexus.voice.ending import AT_ONCE, patience, without_done
from nexus.voice.engine import VoiceEngine, addressed
from nexus.voice.hearing import RATE, to_wav

# What a microphone of a phone may run at, and the longest order: half a minute at the highest of them.
RATES = (16_000, 22_050, 24_000, 32_000, 44_100, 48_000)
LONGEST = 30 * max(RATES) * 2
# Seconds a phone is kept waiting for the next words before it has to ask again.
_PATIENCE = 20.0
_REMEMBERED = 16


class Said(NamedTuple):
    """An order as it was heard, without the name of NEXUS and without the “safi” that ended it."""

    text: str
    # One of the few words that are said to NEXUS itself.
    word: Word | None
    # Seconds of silence after which it is finished.
    wait: float


@dataclass
class _Telling:
    """How much of one answer was made ready to be said."""

    language: str
    plan: str
    parts: list[str] = field(default_factory=list)
    # How many sentences of a model were taken, and which of them since its last thought on the way to a tool.
    taken: int = 0
    since: list[str] = field(default_factory=list)
    asked: set[str] = field(default_factory=set)
    over: bool = False

    def add(self, text: str) -> None:
        # The first words are waited for. Later ones are made while the ones before them are heard.
        room = {"room": 80} if self.parts else {}
        self.parts += [piece for piece, _ in pieces(text, **room)]


class Speech:
    def __init__(
        self,
        engine: VoiceEngine,
        settings: SettingsStore,
        operator: Operator,
        runner: Runner,
        orders: Orders,
        assistant: Assistant,
    ) -> None:
        self._engine, self._settings, self._assistant = engine, settings, assistant
        self._operator, self._runner, self._orders = operator, runner, orders
        self._told: OrderedDict[tuple[str, str], _Telling] = OrderedDict()
        # What each phone has said so far, and the order it belongs to.
        self._said: dict[str, tuple[str, Said]] = {}

    @property
    def hears(self) -> bool:
        return bool(self._engine.status()["ears"])

    def expect(self) -> None:
        """Somebody has begun to speak into a phone. What will be needed is read from the disk meanwhile."""
        self._assistant.expect()

    async def heard(self, phone: str, order: str, sound: bytes, rate: int) -> Said:
        """What was said until now: samples of 16 bits, one channel. It is kept until this phone says something else."""
        samples = np.frombuffer(sound[: len(sound) // 2 * 2], np.dtype("<i2")).astype(np.float32) / 32768
        said = Said("", None, AT_ONCE)
        if len(samples) >= rate // 4:
            self._assistant.lent()
            samples = await asyncio.to_thread(_at_rate, samples, rate)
            chance = await self._engine.ending(samples)
            heard = (await self._engine.transcribe(samples)).text
            text, called, _ = addressed(heard)
            text = text if called == "yes" else heard
            word = command_of(without_done(text)[0])
            whole, begun = self._engine.reads(text), self._engine.begun(text)
            wait = AT_ONCE if word or not text else patience(chance, text, whole, begun)
            said = Said(without_done(text)[0], word, wait)
            self._assistant.lent()
        self._said[phone] = order, said
        return said

    def last(self, phone: str, order: str) -> Said | None:
        """What was heard of this order, when the phone says that this was all of it."""
        known, said = self._said.get(phone, ("", None))
        return said if known == order else None

    async def piece(self, phone: str, order: str, number: int) -> bytes | Literal["wait", "asks", "over"]:
        """The words of an answer with this number, as sound. The same number gives the same words again. `asks`: a step
        waits for a yes, and all that can be said before it was said."""
        reply = self._orders.reply(phone, order)
        voice = self._settings.current.voice
        if reply is None or not voice.speak or not self._engine.status()["voice"]:
            return "over"
        telling = self._telling(phone, order, reply)
        until = asyncio.get_running_loop().time() + _PATIENCE
        while True:
            waits = self._go_on(telling, reply, phone)
            if number < len(telling.parts):
                break
            if telling.over or waits:
                return "over" if telling.over else "asks"
            if asyncio.get_running_loop().time() > until:
                return "wait"
            await asyncio.sleep(0.04)
        self._assistant.lent()
        return to_wav(*await self._engine.sound(telling.parts[number], telling.language))

    def _telling(self, phone: str, order: str, reply: Reply) -> _Telling:
        """What was told of this order. A yes that was said goes on with a plan of which a part was told already."""
        if (phone, order) not in self._told:
            plan = str(reply.plan["id"]) if reply.plan else ""
            before = next((other for other in reversed(self._told.values()) if plan and other.plan == plan), None)
            new = _Telling(reply.message["language"], plan)
            self._told[phone, order] = replace(before, parts=[], since=[]) if before else new
            while len(self._told) > _REMEMBERED:
                self._told.popitem(last=False)
        return self._told[phone, order]

    def _go_on(self, telling: _Telling, reply: Reply, phone: str) -> bool:
        """Take what can be said by now: the sentences of a model while it writes, a question, and the end. Returns
        whether a step waits for a yes."""
        if telling.over:
            return False
        if reply.plan is None:
            telling.add(reply.message["text"])
            telling.over = True
            return False
        id = telling.plan
        for sentence in self._operator.telling(id)[telling.taken :]:
            telling.taken += 1
            if sentence is None:
                telling.since.clear()  # a thought on the way to a tool: the answer is still to come
            else:
                telling.since.append(sentence)
                telling.add(sentence)
        if done := self._operator.finished(id):
            telling.language = done.language.value
            telling.add(unsaid(" ".join(telling.since), done.reply))
            telling.over = True
        elif plan := self._runner.find(id):
            waiting = [step for step in plan.steps if step.state is StepState.WAITING]
            if new := [step for step in waiting if step.id not in telling.asked]:
                telling.asked |= {step.id for step in new}
                here = [step for step in new if self._runner.from_afar(step, phone)]
                language = Language(telling.language)
                telling.add(question(here, language, aloud=True) if here else say("phone.at_desk", language))
            return bool(waiting)
        elif not self._operator.busy:
            telling.over = True
        return False


def _at_rate(sound: np.ndarray, rate: int) -> np.ndarray:
    """The same sound with as many samples a second as the hearing expects. What it could not hold is left out."""
    if rate == RATE:
        return sound
    size = round(len(sound) * RATE / rate)
    spectrum = np.fft.rfft(sound)[: size // 2 + 1]
    return np.asarray(np.fft.irfft(spectrum, size) * (size / len(sound)), dtype=np.float32)
