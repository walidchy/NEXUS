"""NEXUS when nobody touches it: it rests, hears its name, answers, listens on, and rests again.

    off ─ sleeping ─ listening ─ hearing ─ thinking ─ speaking ─ listening … sleeping

The microphone belongs to the service, so all of this works while the window is closed. While it rests, sound
passes through two small detectors and is gone. The large models are loaded when NEXUS is called and dropped a
few minutes after the last word.
"""

import asyncio
import contextlib
import itertools
import logging
import re
import time
from collections import deque
from collections.abc import AsyncIterator, Callable, Coroutine, Sequence
from enum import StrEnum
from typing import Any, Literal, get_args

import numpy as np
from pydantic import BaseModel
from rapidfuzz import fuzz

from nexus.application.bus import Bus
from nexus.application.operator import KEEP_ON, Operator
from nexus.application.runner import Runner
from nexus.application.say import say
from nexus.domain.language.text import fold, sentences_of
from nexus.domain.language.tongue import language_of
from nexus.domain.language.types import Language
from nexus.domain.plan import Plan, Risk, StepState
from nexus.infrastructure.shell import Shell
from nexus.infrastructure.sound import BLOCK, RATE, Loudspeaker, Microphone, Pcm, SoundError, Wave
from nexus.security.policy import Approval, Mismatch
from nexus.settings import SettingsStore, Voice, WakePhrase
from nexus.voice import chimes
from nexus.voice.claps import Claps
from nexus.voice.commands import LANGUAGES, Word, command_of
from nexus.voice.engine import Session, VoiceEngine, VoiceError, after_wake_word, is_call
from nexus.voice.recorder import Recorder
from nexus.voice.wake import Ears, Head, Heard, Listener

log = logging.getLogger(__name__)

_BLOCK_SECONDS = BLOCK / RATE
_KEPT = 9  # blocks from just before, 0.72 s: the order may follow the name at once
_PAST = 32  # blocks, 2.6 s: what the hearing reads when the detector is not sure that it was called
_LOOKS, _LOOKS_IN = 6, 600.0  # how often it may do that, and in how many seconds: a television would ask all day
_PATIENCE = 0.55  # seconds in which an order may follow the name, before NEXUS greets
_NAME_ONLY = 0.36  # seconds of speech after the call that are the end of the name, and nothing else
_A_WORD = 0.65  # seconds of speech after the call that can be one word at most: “stop”, “louder”
_GRACE = 0.3  # seconds past the patience in which a name that ended late may still go quiet
_TAIL = 0.5  # seconds in which the room still holds the voice of NEXUS, after the loudspeaker let go of it
_ANSWER_WITHIN = 25.0  # how long a question of NEXUS stays open
# How easily the name and two claps wake it, from 0 (careful) to 1 (keen), and the seconds in which a second call
# is not heard: an echo of the first, or the same claps once more. They were three sliders until 0.5. Nobody can
# tell what "0.45" does to a room, so they are what the measurements of `scripts/wake` were made with.
WAKE_SENSITIVITY = 0.5
CLAP_SENSITIVITY = 0.5
WAKE_COOLDOWN = 2.0
_OPEN = 8.0  # seconds after a call or an answer in which NEXUS listens on, and an order needs no name
_STAY = 120.0  # seconds of silence that end a conversation it was told to keep open
_BY_FORM = 5  # sentences in a row that are taken for how they are put alone: a television asks questions too
_OWN_WORDS = 15.0  # seconds in which a sentence that sounds like its own is taken for its echo
_SILENT = 4.0  # seconds without a block of sound, after which an open microphone is taken for lost
_LOUDER, _FASTER = 0.15, 0.15  # one step of “speak louder” and of “speak faster”
_QUICK = 1.3  # a plan that takes longer than this is announced
_REST = 180.0  # seconds without a word, after which the large models leave the memory
_AGAIN = 5.0  # seconds before a lost microphone is tried again
_LONG_AGO = 3 * 3600.0
_OPENINGS = ("wake.yes", "wake.here", "wake.listening")
_PARTS = ("morning", "day", "evening")


class Mode(StrEnum):
    OFF = "off"
    SLEEPING = "sleeping"
    LISTENING = "listening"
    HEARING = "hearing"
    THINKING = "thinking"
    SPEAKING = "speaking"
    ERROR = "error"


_AWAKE = frozenset({Mode.LISTENING, Mode.HEARING, Mode.THINKING, Mode.SPEAKING})
# The user asked to be told these at this moment. What NEXUS finds out by itself waits near the bell.
_ASKED_FOR = frozenset({"reminder", "briefing"})

Detectors = Callable[[Voice, Sequence[str], bool], tuple[Any, Any]]
By = Literal["phrase", "claps", "shortcut", "button", ""]


class View(BaseModel):
    """Everything the interface shows about the voice."""

    mode: Mode = Mode.OFF
    by: By = ""
    phrase: str = ""
    heard: str = ""
    said: str = ""
    language: str = "en"
    conversation: str | None = None
    asking: str | None = None
    problem: str = ""
    # Whether sound reaches NEXUS at all, whatever it does with it.
    microphone: bool = False
    # The conversation does not end by itself: only “go to sleep” ends it.
    staying: bool = False


class Trial(BaseModel):
    """A count of what was heard, so the user can see how well it works in this room."""

    phrases: dict[str, int] = {}
    claps: int = 0
    seconds: float = 0.0
    loudest: float = -90.0
    quietest: float = 0.0


class Assistant:
    def __init__(
        self,
        bus: Bus,
        settings: SettingsStore,
        engine: VoiceEngine,
        operator: Operator,
        runner: Runner,
        shell: Shell,
        microphone: Microphone,
        loudspeaker: Loudspeaker,
        detectors: "Detectors | None" = None,
        clock: Callable[[], float] = time.monotonic,
        recorder: Recorder | None = None,
    ) -> None:
        self._bus, self._settings, self._engine, self._operator, self._runner = bus, settings, engine, operator, runner
        # It is told what the voice hears, decides and does. It changes nothing of it.
        self._recorder = recorder or Recorder(None)
        self._shell, self._microphone, self._loudspeaker = shell, microphone, loudspeaker
        self._detectors, self._clock = detectors or self._real_detectors, clock
        self._ears = Ears()
        self.view = View()
        self.trial: Trial | None = None
        self._blocks: asyncio.Queue[Pcm] = asyncio.Queue(maxsize=50)
        self._recent: deque[Pcm] = deque(maxlen=_PAST)
        # Something like a call, until the hearing has read what it was, and the sound that came meanwhile.
        self._perhaps: Heard | None = None
        self._reading_call: asyncio.Task[None] | None = None
        self._meanwhile: list[Pcm] = []
        self._read_at: deque[float] = deque(maxlen=_LOOKS)
        self._listener: Any = None
        self._claps: Any = None
        self._tuned: tuple[Any, ...] = ()
        self._session: Session | None = None
        self._turn: asyncio.Task[None] | None = None
        self._until = self._greet_at = self._deaf_until = self._retry_at = 0.0
        self._last_word = -_LONG_AGO
        self._score: float | None = None
        self._last_wake = -_LONG_AGO
        self._own: list[tuple[float, float]] = []
        # Reminders that are due and a briefing at its hour, until nobody is speaking.
        self._to_tell: deque[dict[str, Any]] = deque()
        # Called, and not greeted yet. The end of the name is often heard as speech, which is no reason to stay silent.
        self._greeting_due = False
        # Between the last word of the user and the first sound of the answer, a second call changes nothing:
        # the answer is on its way.
        self._settling = False
        # What came in one breath with the name, read while the call is already being answered.
        self._reading: asyncio.Task[None] | None = None
        self._answering_call = False
        # The sentences a call is answered with, made before anybody calls.
        self._made: tuple[Any, ...] = ()
        self._making: asyncio.Task[None] | None = None
        self._look_at = 0.0
        self._openings = itertools.cycle(_OPENINGS)
        # One change at a time: a block of sound, a setting, or a request from the window.
        self._gate = asyncio.Lock()
        self._device: str | None = None
        self._block_at, self._silent = time.monotonic(), _SILENT
        self._meant_until = self._spoke_at = 0.0
        # A call is the address: what is said first after it is for NEXUS, whatever it is.
        self._invited = False
        self._shown_at = -_LONG_AGO
        self._voiced: deque[tuple[float, str]] = deque(maxlen=8)
        self._called_at = -_LONG_AGO
        # “Keep listening”, said in this conversation. It ends with the conversation.
        self._staying = False
        self._by_form = 0
        # The last answer, for “repeat that”, and the plan whose end NEXUS still has to tell.
        self._said: tuple[str, Language] | None = None
        self._watching: str | None = None
        self._leaving: asyncio.Task[None] | None = None

    # -- life ---------------------------------------------------------------------------------

    async def run(self) -> None:
        self._loop = asyncio.get_running_loop()
        try:
            async with self._bus.subscribe() as events:
                follow = asyncio.create_task(self._follow(events), name="voice settings")
                try:
                    async with self._gate:
                        await self._apply()
                    while True:
                        await self._beat()
                finally:
                    follow.cancel()
        finally:
            self._quit_turn()
            self._stop_reading()
            if self._making:
                self._making.cancel()
            self._microphone.close()
            with contextlib.suppress(SoundError):
                self._loudspeaker.stop()

    async def _follow(self, events: "asyncio.Queue[Any]") -> None:
        while True:
            event = await events.get()
            if event.type == "notification" and event.data["kind"] in _ASKED_FOR:
                self._to_tell.append(event.data)
            elif event.type in {"settings.changed", "downloads.changed"}:
                try:
                    async with self._gate:
                        await self._apply()
                except Exception:
                    log.exception("The voice settings could not be applied")

    async def _beat(self) -> None:
        """One block of sound, or half a second without any."""
        if self._to_tell and not self._awake and not self.trial and (self._turn is None or self._turn.done()):
            self._begin(self._remind(self._to_tell.popleft()))
        try:
            block = await asyncio.wait_for(self._blocks.get(), 0.5)
        except TimeoutError:
            await self._tick()
            return
        async with self._gate:
            try:
                await self._hear(block)
            except VoiceError as error:
                self._fail(str(error))
            except Exception:
                log.exception("The voice stopped for a moment")
                self._session = None
                self._change(Mode.SLEEPING if self._stays_open and self.view.microphone else Mode.OFF)

    async def _tick(self) -> None:
        now = self._clock()
        async with self._gate:
            if self.view.microphone and time.monotonic() - self._block_at > self._silent:
                # After the computer slept, or when a driver gives up, it stays open and gives nothing.
                self._fail("The microphone stopped giving sound.")
            elif self.view.mode is Mode.ERROR and now >= self._retry_at:
                await self._apply()
        await self._rest_models(now)

    async def _rest_models(self, now: float) -> None:
        resting = {Mode.SLEEPING, Mode.OFF, Mode.ERROR, Mode.LISTENING}
        if self.view.mode in resting and now - self._last_word > _REST:
            self._last_word = float("inf")
            await asyncio.to_thread(self._engine.release)

    # -- the microphone -----------------------------------------------------------------------

    @property
    def _stays_open(self) -> bool:
        voice = self._settings.current.voice
        return voice.microphone and (voice.wake_word or voice.claps)

    @property
    def _awake(self) -> bool:
        return self.view.mode in _AWAKE

    @property
    def _greets_aloud(self) -> bool:
        voice = self._settings.current.voice
        return voice.greeting and voice.speak and bool(self._engine.status()["voice"])

    async def _apply(self) -> None:
        """Make the microphone and the detectors fit the settings."""
        voice = self._settings.current.voice
        self._tune()
        if not voice.microphone:
            # Off means off, whatever was going on. Nothing that was heard is kept.
            self._quit_turn()
            self._stop_reading()
            self._session, self._staying, self._watching = None, False, None
            self._shut()
            self._change(Mode.OFF, problem="", heard="", said="", asking=None, microphone=False)
            return
        if self.view.microphone and voice.device != self._device:
            # Another microphone was chosen: the one that is open is not the one that was asked for.
            await self._open_microphone(self.view.mode)
        if self._awake or self.trial:
            self._change(self.view.mode)
            return
        if self._stays_open:
            await self._open_microphone(Mode.SLEEPING)
            self._make_ready()
        else:
            self._shut()
            self._change(Mode.OFF, problem="", microphone=False)

    def _tune(self) -> None:
        voice = self._settings.current.voice
        wanted = (voice.wake_word, voice.phrases, voice.claps)
        if wanted != self._tuned:
            self._tuned = wanted
            self._listener, self._claps = self._detectors(voice, voice.phrases if voice.wake_word else (), voice.claps)

    def _real_detectors(
        self, voice: Voice, phrases: Sequence[str], claps: bool
    ) -> tuple[Listener | None, Claps | None]:
        heads = self._engine.wake_heads() if phrases else []
        sure = thresholds(heads, phrases, WAKE_SENSITIVITY)
        listener = Listener(self._ears, heads, sure, dict.fromkeys(sure, _PERHAPS)) if heads else None
        return listener, Claps(CLAP_SENSITIVITY) if claps else None

    async def _open_microphone(self, mode: Mode) -> None:
        wanted = self._settings.current.voice.device
        if self.view.microphone and wanted == self._device:
            self._change(mode, problem="")
            return
        self._shut()
        for detector in (self._listener, self._claps):
            if detector:
                detector.forget()
        try:
            await asyncio.to_thread(self._microphone.open, wanted, self._arrived, self._lost)
        except SoundError as error:
            self._fail(str(error))
            return
        self._device, self._block_at = wanted, time.monotonic()
        self._change(mode, problem="", microphone=True)

    def _shut(self) -> None:
        """Close the microphone, and forget the sound that was on its way: the last second, and what waited."""
        self._microphone.close()
        while not self._blocks.empty():
            self._blocks.get_nowait()
        self._recent.clear()

    def _arrived(self, block: Pcm) -> None:
        """On the thread of the audio system."""
        with contextlib.suppress(RuntimeError):  # the loop has just ended
            self._loop.call_soon_threadsafe(self._keep, block)

    def _keep(self, block: Pcm) -> None:
        self._block_at = time.monotonic()
        if self._blocks.full():
            self._blocks.get_nowait()
        self._blocks.put_nowait(block)

    def _lost(self) -> None:
        """On the thread of the audio system: the microphone was unplugged, or its driver stopped."""

        def gone() -> None:
            self._leaving = asyncio.create_task(self._unplugged(), name="microphone lost")

        with contextlib.suppress(RuntimeError):
            self._loop.call_soon_threadsafe(gone)

    async def _unplugged(self) -> None:
        async with self._gate:
            self._fail("The microphone was disconnected.")

    def _fail(self, problem: str) -> None:
        self._quit_turn()
        self._stop_reading()
        self._session, self._staying, self._watching = None, False, None
        self._shut()
        self._retry_at = self._clock() + _AGAIN
        self._change(Mode.ERROR, problem=problem, microphone=False)

    def devices(self) -> list[str]:
        return self._microphone.devices()

    # -- hearing ------------------------------------------------------------------------------

    async def _hear(self, block: Pcm) -> None:
        if not self.view.microphone:
            return  # it was on its way when the microphone was closed
        now, mode = self._clock(), self.view.mode
        self._recorder.sound(block)
        if self.trial:
            await self._try(block)
            return
        if mode is Mode.SLEEPING or (mode in {Mode.LISTENING, Mode.HEARING} and now >= self._deaf_until):
            # The room, and never the voice of NEXUS: a call looks back at the last moments for what followed the name.
            self._recent.append(block)
            # Its name is a call whenever it is said, also in a conversation that is open already. Somebody who
            # hid the window, or was away, calls again and is answered again. Claps count while nobody speaks.
            called = await asyncio.to_thread(self._called, block, mode is not Mode.HEARING)
            # A second call right after the first is its echo, or the same claps once more.
            taken = bool(called) and now - self._called_at >= WAKE_COOLDOWN
            if called:
                score = self._score if called[0] == "phrase" else None
                self._recorder.note("call", by=called[0], phrase=called[1], score=score, taken=taken, during=mode.value)
            if called and taken:
                await self._wake(*called)
            elif mode is Mode.SLEEPING:
                self._look_again(block, now)
                self._recorder.rest()
                await self._rest_models(now)
                if now >= self._look_at:
                    # The evening is greeted with other words than the morning, and a name can change.
                    self._look_at = now + 60
                    self._make_ready()
            else:
                await self._listen(block, now)
        elif mode in {Mode.SPEAKING, Mode.THINKING}:
            interrupted = bool(self._listener) and await asyncio.to_thread(self._interrupted, block, now)
            if interrupted:
                taken = not self._settling
                self._recorder.note("call", by="phrase", phrase=self.view.phrase, taken=taken, during=mode.value)
            if interrupted and not self._settling:
                await self._wake("phrase", self.view.phrase, greet=False)

    def _called(self, block: Pcm, claps: bool = True) -> tuple[By, str] | None:
        heard: Heard | None = self._listener.hear(block) if self._listener else None
        clapped = bool(self._claps and self._claps.hear(block))
        self._perhaps = None if heard is None or heard.sure else heard
        if heard and heard.sure:
            self._score = round(float(heard.score), 3)
            return "phrase", heard.phrase
        return ("claps", "") if clapped and claps else None

    def _look_again(self, block: Pcm, now: float) -> None:
        """The detector heard something like a call. The hearing reads the last moments, and NEXUS wakes if it was
        one. This is what an accent, a distance or a loud room needs, and what a detector alone cannot give."""
        if self._reading_call and not self._reading_call.done():
            self._meanwhile.append(block)
            return
        heard, self._perhaps = self._perhaps, None
        often = len(self._read_at) == _LOOKS and now - self._read_at[0] < _LOOKS_IN
        if heard is None or often or now - self._called_at < WAKE_COOLDOWN or not self._engine.status()["ears"]:
            return
        self._read_at.append(now)
        self._last_word = now  # the hearing leaves the memory again after a while
        self._meanwhile = []
        past = list(self._recent)
        self._reading_call = asyncio.create_task(self._read_call(heard, past), name="second look")

    async def _read_call(self, heard: Heard, past: list[Pcm]) -> None:
        try:
            said = await self._engine.transcribe(np.concatenate(past).astype(np.float32) / np.float32(32768))
        except Exception:
            log.exception("What may have been a call could not be read")
            return
        # What was said in the room and was no call is told to nobody, the recorder included.
        called = is_call(said.text)
        self._recorder.note("second look", phrase=heard.phrase, score=heard.score, taken=called)
        async with self._gate:
            if called and self.view.mode is Mode.SLEEPING:
                await self._wake("phrase", heard.phrase, before=[*past[-_KEPT:], *self._meanwhile])
            self._meanwhile = []

    def _interrupted(self, block: Pcm, now: float) -> bool:
        """A call over the voice of NEXUS. Where NEXUS itself says something like it, nobody called."""
        heard: Heard | None = self._listener.hear(block)
        if heard is None or not heard.sure or any(begin <= now <= end for begin, end in self._own):
            return False
        return self.view.mode is Mode.THINKING or heard.score > 0.75

    async def _listen(self, block: Pcm, now: float) -> None:
        if self._session is None:
            self._session = await asyncio.to_thread(self._engine.session, "push")
        self._show_level(block)
        session = self._session
        change, finished = await asyncio.to_thread(session.feed, block.tobytes())
        if self._session is not session or self.view.mode not in {Mode.LISTENING, Mode.HEARING}:
            return  # the conversation moved on while this block was looked at
        if change:
            self._spoke_at = now
            self._change(Mode.HEARING)
            # After a rest, the large models are read while the user is still speaking.
            self._warm_soon()
        elif change is False and not finished:
            self._change(Mode.LISTENING)
            self._until = max(self._until, now + 3)
        answer = False
        if self._greet_at and now >= self._greet_at:
            # The patience is over. A quiet room after the name, or after the name and one short word, is answered.
            brief = session.after <= _A_WORD
            if brief and not session.talking:
                answer = True
            elif not brief or now >= self._greet_at + _GRACE:
                # Somebody says an order in the same breath as the name. What it is shows when it has been read.
                self._greet_at = 0.0
        elif self._greeting_due and not self._greet_at and change is False and not finished:
            # What followed the name was too short to be a word, and the hearing let it go.
            answer = True
        if answer:
            # Nothing has to be read to answer a call. What the hearing holds is the name. If more than its last
            # syllable came after it, a word such as “stop”, that is read while NEXUS answers, and obeyed.
            self._greet_at, self._greeting_due, self._session = 0.0, False, None
            more = session.after > _NAME_ONLY
            heard = [*finished, *await asyncio.to_thread(session.flush)] if more else []
            self._change(Mode.THINKING)
            self._begin(self._greet(np.concatenate(heard) if heard else None))
            return
        if finished:
            self._session = None
            self._begin(self._take(np.concatenate(finished), self._spoke_at))
        elif self.view.mode is Mode.LISTENING:
            if now >= self._until and not self._greet_at and not self._greeting_due:
                await self._sleep()
            else:
                await self._rest_models(now)

    # -- waking and resting -------------------------------------------------------------------

    async def wake(self, by: By, phrase: str = "", greet: bool = True) -> None:
        """Called by hand: from the window, the shortcut or the icon near the clock."""
        async with self._gate:
            await self._wake(by, phrase, greet)

    async def _wake(self, by: By, phrase: str = "", greet: bool = True, before: Sequence[Pcm] | None = None) -> None:
        """Called: show the interface, be ready to hear, and greet if nothing follows."""
        voice = self._settings.current.voice
        if not voice.microphone:
            raise VoiceError("The microphone is off. Turn it on in Settings.")
        now = self._clock()
        # The last sounds of the room are the name and what follows it. While NEXUS spoke or thought, none were kept.
        # The name is said into a silence or into a conversation, and what was kept is no older than either.
        if before is None:
            before = list(self._recent)[-_KEPT:] if by == "phrase" else []
        self._recent.clear()
        self._quit_turn()
        self._stop_reading()
        if by in {"phrase", "claps"}:
            # Every call is answered where the user can see it, and not only the first one of a conversation.
            self._show(called=True)
            self._recorder.clip()
        if now - self._last_wake > _LONG_AGO:
            self.view.conversation = None
        self._session = None
        await self._open_microphone(Mode.LISTENING)
        if self.view.mode is not Mode.LISTENING:
            return
        self._last_word = self._spoke_at = now
        if by in {"phrase", "claps"}:
            self._called_at = now
        self._change(Mode.LISTENING, by=by, phrase=phrase, heard="", said="", asking=self.view.asking, problem="")
        ears = bool(self._engine.status()["ears"])
        if not (greet and ears and self._greets_aloud):
            # Nothing else is about to say that the call was heard. Where a voice answers it, the room is left
            # quiet instead: a chime in the microphone would be taken for the next word of the user.
            self._chime(chimes.WAKE)
        self._deaf_until = 0.0
        self._until = self._meant_until = now + 2 + _OPEN
        self._invited = True
        if not ears:
            self._begin(self._explain_ears())
            return
        self._greet_at = now + _PATIENCE if greet and voice.greeting else 0.0
        self._greeting_due = bool(self._greet_at)
        self._warm_soon()
        for block in before:
            await self._listen(block, now)
        if self._session and self.view.mode in {Mode.LISTENING, Mode.HEARING}:
            self._session.mark()

    def _warm_soon(self) -> None:
        asyncio.get_running_loop().run_in_executor(None, self._warm)

    def _warm(self) -> None:
        """The large models are read from the disk while the user is still speaking: the hearing, which is needed
        first, then the voice, and then the model that thinks."""
        try:
            self._engine.warm()
        except Exception:
            log.exception("The large models could not be loaded")
        with contextlib.suppress(RuntimeError):  # the loop has just ended
            self._loop.call_soon_threadsafe(self._operator.expect)

    def _make_ready(self) -> None:
        """Have the answers to a call ready as sound, so the first one does not wait for the voice to be read."""
        voice, language = self._settings.current.voice, self._calls_in
        if not self._greets_aloud:
            return
        wanted = (language, self._settings.current.interface.name, voice.speaker, voice.speed, self._part_of_day())
        if wanted == self._made or (self._making and not self._making.done()):
            return
        self._made = wanted
        self._making = asyncio.create_task(self._make(language, wanted[-1]), name="voice ready")

    async def _make(self, language: Language, part: str) -> None:
        # The memory the voice takes for this is given back like after any conversation.
        if not self._awake and self._clock() - self._last_word > _REST:
            self._last_word = self._clock()
        try:
            for text in (*(self._greeting(language, opening) for opening in _OPENINGS), self._greeting(language, part)):
                if self._awake:
                    self._made = ()  # a conversation began: its own words come first, and the rest is made later
                    return
                for piece, _ in pieces(text):
                    await self._engine.prepare(piece, language.value)
        except Exception:
            self._made = ()
            log.exception("The answers to a call could not be made ahead")

    def _show(self, called: bool = False) -> None:
        """The small window, over whatever the user is doing: NEXUS was called, has taken an order, or speaks.

        The full window takes the keyboard, so it comes only when NEXUS is called.
        """
        if self._clock() - self._shown_at >= 1:
            # Asked for once: the greeting that follows a call would otherwise ask for it a second time.
            self._shown_at = self._clock()
            self._shell.summon("overlay")
            self._recorder.note("summon", view="overlay")

    async def sleep(self, away: bool = False) -> None:
        """The conversation is over, by a word or by hand. NEXUS waits for its name again. Told to turn off or to go
        `away`, it closes its windows as well."""
        async with self._gate:
            await self._sleep(away)

    async def _sleep(self, away: bool = False) -> None:
        was = self._awake
        self._quit_turn()
        self._stop_reading()
        self._session, self._own, self._greet_at, self._greeting_due = None, [], 0.0, False
        self._staying, self._watching, self._invited = False, None, False
        self.view.asking = None
        for detector in (self._listener, self._claps):
            if detector:
                detector.forget()
        if was:
            self._chime(chimes.SLEEP)
            self._last_word = self._clock()
            self._shell.dismiss(away)
        if self._stays_open:
            await self._open_microphone(Mode.SLEEPING)
        else:
            self._shut()
            self._change(Mode.OFF, microphone=False)

    def hush(self) -> None:
        """Interrupted by hand: be silent, and hear what the user wants instead."""
        if self.view.mode is Mode.SPEAKING:
            self._quit_turn()
            self._again()

    def _again(self, seconds: float | None = None) -> None:
        """Listen for what follows, without the wake phrase."""
        now = self._clock()
        self._session, self._own = None, []
        if self._listener:
            self._listener.forget()
        # Nothing takes its own voice out of the microphone yet. Until then it does not listen while the last of
        # that voice is still on its way out of the loudspeaker and through the room.
        tail = _TAIL + float(getattr(self._loudspeaker, "latency", 0.0))
        self._deaf_until = now + tail
        # A question of NEXUS stays open at least as long as it takes to think about it.
        self._meant_until = now + tail + max(seconds or 0.0, _OPEN)
        # Told to keep listening, it rests after two minutes of silence. Past the first seconds it needs its name.
        self._until = max(self._meant_until, now + _STAY) if self._staying else self._meant_until
        self._last_word = now
        self._change(Mode.LISTENING)

    def _carry_on(self) -> None:
        """What was heard was not for NEXUS. It listens on, for no longer than it would have."""
        self._session = None
        self._change(Mode.LISTENING)

    # -- a turn of the conversation -----------------------------------------------------------

    def _begin(self, turn: Coroutine[Any, Any, None]) -> None:
        self._quit_turn()
        self._turn = asyncio.create_task(self._carry(turn), name="voice turn")

    async def _carry(self, turn: Coroutine[Any, Any, None]) -> None:
        try:
            await turn
        except asyncio.CancelledError:
            raise
        except VoiceError as error:
            self._change(Mode.LISTENING, problem=str(error))
            self._again()
        except Exception:
            log.exception("A turn of the conversation failed")
            self._again()

    def _quit_turn(self) -> None:
        turn, self._turn = self._turn, None
        if turn and turn is not asyncio.current_task() and not turn.done():
            turn.cancel()

    async def _remind(self, note: dict[str, Any]) -> None:
        """NEXUS comes up by itself, because the user asked to be told at this moment.

        Nobody may be in the room, so it does not listen afterwards. The small window stays until it can be read.
        """
        text, language = note["title"], language_of(note["title"])
        if note["kind"] == "reminder":
            text = say("remind.due", language, text=text)
        if not self._settings.current.voice.speak or not self._engine.status()["voice"]:
            self._chime(chimes.WAKE)
        await self._speak(text, language)
        self._last_word = self._clock()  # the voice was loaded for this, and leaves the memory again
        async with self._gate:
            if self._stays_open:
                await self._open_microphone(Mode.SLEEPING)
            else:
                self._shut()
                self._change(Mode.OFF, microphone=False)

    async def _explain_ears(self) -> None:
        await self._speak(say("wake.no_ears", self._calls_in), self._calls_in)
        await self.sleep()

    def _set(self, changes: dict[str, Any]) -> None:
        """A setting changed by a word. The window and the icon near the clock learn it the usual way."""
        self._bus.publish("settings.changed", self._settings.update(changes))

    @property
    def _name(self) -> str:
        """What NEXUS was just called, for the hearing that reads the call. Two claps say no name."""
        if self.view.by != "phrase":
            return ""
        return "Nexus" if "nexus" in self.view.phrase else "Jarvis"

    @property
    def _language(self) -> Language:
        chosen = self._settings.current.interface.reply_in
        return Language(self.view.language) if chosen == "auto" else Language(chosen)

    @property
    def _calls_in(self) -> Language:
        """The language a call is answered in: the one that was chosen, or the one the user says they speak."""
        settings = self._settings.current
        if settings.interface.reply_in == "auto" and settings.voice.hears == "darija":
            return Language.DARIJA
        return self._language

    def _greeting(self, language: Language, part: str = "") -> str:
        """What a call is answered with. With a part of the day, the longer one of the first call in hours."""
        name = self._settings.current.interface.name
        named = f", {name}" if name else ""
        if part in _PARTS:
            return say(f"greet.{part}", language, name=named, fact=say("greet.ready", language))
        return say(part or next(self._openings), language, name=named)

    @staticmethod
    def _part_of_day() -> str:
        hour = time.localtime().tm_hour
        return "morning" if 5 <= hour < 12 else "day" if 12 <= hour < 18 else "evening"

    async def _greet(self, with_it: Wave | None = None) -> None:
        """Answer a call. `with_it` is the name and what was said in the same breath, still to be read."""
        now, language = self._clock(), self._calls_in
        text = self._greeting(language, self._part_of_day() if now - self._last_wake > _LONG_AGO else "")
        self._last_wake = now
        if with_it is not None:
            self._reading = asyncio.create_task(self._read(with_it), name="voice after the call")
        if self._greets_aloud and not self._engine.ready(pieces(text)[0][0], language.value):
            # The voice needs a moment for these words. Until then, a chime says that the call was heard.
            self._chime(chimes.WAKE)
        self._answering_call = True
        try:
            await self._speak(text, language)
        finally:
            self._answering_call = False
        self._again()

    async def _read(self, samples: Wave) -> None:
        """A word said in one breath with the name, such as “Jarvis, stop”, while the call is being answered."""
        mine = asyncio.current_task()
        try:
            heard = await self._engine.transcribe(samples, self._name)
        except VoiceError:
            return
        order, called = after_wake_word(heard.text)
        word = command_of(order) if order else None
        if called != "yes" or (word is None and not (order and self._engine.reads(order))):
            return  # the name and nothing else, or a sound of the room
        async with self._gate:
            if self._reading is not mine:
                return
            self._reading = None
            idle = self.view.mode is Mode.LISTENING and not (self._session and self._session.talking)
            if idle or self._answering_call:
                self._begin(self._act(order, heard.language, word))
            # Otherwise the user has gone on to something else, which counts.

    def _stop_reading(self) -> None:
        reading, self._reading = self._reading, None
        if reading and reading is not asyncio.current_task() and not reading.done():
            reading.cancel()

    async def _take(self, samples: Wave, began: float) -> None:
        self._stop_reading()
        self._change(Mode.THINKING)
        self._settling = True
        reading = self._clock()
        due, self._greeting_due = self._greeting_due, False
        try:
            heard = await self._engine.transcribe(samples, self._name if due else "")
        finally:
            self._settling = False
        self._recorder.note(
            "heard",
            seconds=round(len(samples) / RATE, 2),
            read_ms=round(1000 * (self._clock() - reading)),
            language=heard.language,
            **self._recorder.said(heard.text),
        )
        order, called = after_wake_word(heard.text)
        if called != "yes":
            order = heard.text
        word = command_of(order)
        if due and called != "yes" and word is None and len(order.split()) <= 2 and not self._engine.reads(order):
            # Right after the call, a word or two that mean nothing are the end of the name: “…vis”.
            order = ""
        if not order or word == "wake":
            # A cough, a door: nothing was asked. Its name and nothing more, or “wake up”: that is a call, and a
            # call is answered, also in a conversation that was open already.
            if due or called == "yes" or word == "wake":
                if not due:
                    self._show(called=True)
                self._recorder.note("decision", to_nexus=True, why="its name, and nothing else", did="greeting")
                await self._greet()
            else:
                self._recorder.note("decision", to_nexus=False, why="no words", did="nothing")
                self._carry_on()
            return
        named, soon = called == "yes", began <= self._meant_until
        invited = self._invited and (due or soon)
        known = "a word it knows" if word is not None else self._operator.meant(order)
        by_form = known == "a question" and not (named or invited)
        if self._echo(order):
            self._recorder.note("decision", to_nexus=False, why="its own words, come back", did="nothing")
            self._carry_on()
            return
        # The emergency stop is obeyed whenever it is heard, however long ago the last word for NEXUS was.
        listens = soon or word == "halt"
        if not (named or invited or (listens and known)) or (by_form and self._by_form >= _BY_FORM):
            # Not its name, not the first thing after a call, and neither an order it knows nor a question or a
            # request said while it listens on: it was said in the room, not to NEXUS. It is not answered, not shown
            # and not kept, and it does not make the conversation longer.
            self._recorder.note("decision", to_nexus=False, why="no name, and not said to it", did="nothing")
            self._carry_on()
            return
        why = (
            "its name"
            if named
            else "the first thing after a call"
            if invited
            else "an answer to its question"
            if self.view.asking
            else f"{known}, while it listens on"
        )
        self._invited, self._by_form = False, self._by_form + 1 if by_form else 0
        self._recorder.note("decision", to_nexus=True, why=why, did=f"word: {word}" if word else "order")
        await self._act(order, heard.language, word)

    def _echo(self, order: str) -> bool:
        """Whether this sentence is one that NEXUS said itself a moment ago, heard again through the room."""
        now, heard = self._clock(), fold(order)
        if len(heard) < 12:
            return False
        return any(now - at <= _OWN_WORDS and fuzz.partial_ratio(heard, said) >= 85 for at, said in self._voiced)

    async def _act(self, order: str, language: str, word: Word | None) -> None:
        """An order, or a word for NEXUS itself, that was heard and was meant for it."""
        self._last_wake = self._last_word = self._clock()
        self._change(Mode.THINKING, heard=order, language=language, said="")
        if word not in {"sleep", "away"}:
            self._show()
        asking, self.view.asking = self.view.asking, None
        if asking and word in {"yes", "no", "stop"} and (plan := self._runner.find(asking)):
            if word != "yes":
                await self._runner.cancel(plan.id)
            await self._see_through(plan.id, allowed=word == "yes")
        elif word in {"sleep", "away"}:
            await self.sleep(away=word == "away")
            return
        elif word == "wake":
            await self._greet()
            return
        elif word == "mute":
            await self._speak(say("wake.muted", self._language), self._language)
            self._set({"voice": {"microphone": False}})
            return
        elif word in {"stop", "no", "halt"} and self._operator.goes_down:
            # The computer is about to shut down, and that is what is to end.
            if word == "halt":
                await self._operator.halt()
            await self._order(KEEP_ON)
        elif word is not None and word not in {"yes", "no"}:
            await self._obey(word)
        else:
            await self._order(order)
        if self._watching and not self.view.asking:
            # It was interrupted while it worked, and the work went on. Its end is still to be told.
            await self._see_through(self._watching, announced=True)
        self._again(_ANSWER_WITHIN if self.view.asking else None)

    async def _obey(self, word: Word) -> None:
        """What is said to NEXUS itself and needs no plan: be quiet, stay, say it again, speak another way."""
        language, voice = self._language, self._settings.current.voice
        if word == "quiet":
            return  # it already is: the call that came before this word stopped its voice
        if word == "stop":
            stopped = [await self._runner.cancel(plan.id) for plan in self._runner.active]
            self._watching = None
            if not any(stopped):
                return
            text = say("cancelled", language, done="").strip()
        elif word == "halt":
            plans, programs = await self._operator.halt()
            self._watching = None
            text = (
                say("voice.halted", language, plans=plans, programs=programs)
                if plans or programs
                else say("voice.halted_nothing", language)
            )
        elif word == "stay":
            self._staying = True
            text = say("voice.staying", language)
        elif word == "again":
            if self._said:
                await self._speak(*self._said)
                return
            text = say("voice.nothing_said", language)
        elif word in {"louder", "softer"}:
            volume = round(min(1.0, max(0.15, voice.volume + (_LOUDER if word == "louder" else -_LOUDER))), 2)
            if volume == voice.volume:
                text = say("voice.loudest" if word == "louder" else "voice.softest", language)
            else:
                self._set({"voice": {"volume": volume}})
                text = say(f"voice.{word}", language)
        elif word in {"slower", "faster"}:
            speed = round(min(1.8, max(0.6, voice.speed + (_FASTER if word == "faster" else -_FASTER))), 2)
            if speed == voice.speed:
                text = say("voice.fastest" if word == "faster" else "voice.slowest", language)
            else:
                self._set({"voice": {"speed": speed}})
                text = say(f"voice.{word}", language)
        else:
            chosen = LANGUAGES[word]
            self._set({"interface": {"reply_in": chosen}})
            language = self._language
            text = say("voice.speaks_same" if chosen == "auto" else "voice.speaks", language)
        await self._speak(text, language)

    async def _order(self, text: str) -> None:
        reply = await self._operator.submit(text, self.view.conversation, "voice")
        self.view.conversation = reply.conversation
        language = Language(reply.message["language"])
        self._recorder.note("reply", plan=reply.plan is not None, letters=len(reply.message["text"]))
        if reply.plan is None:
            await self._speak(reply.message["text"], language, keep=True)
        else:
            await self._see_through(str(reply.plan["id"]))

    async def _see_through(self, id: str, allowed: bool = False, announced: bool = False) -> None:
        """Follow a plan to its end, or to the question only the user can answer."""
        self._watching = id
        started, announced, told, language = self._clock(), allowed or announced, 0, self._language
        while plan := self._runner.find(id):
            language = plan.language
            waiting = [step for step in plan.steps if step.state is StepState.WAITING]
            if waiting and allowed:
                if not self._allow(plan):
                    self._watching = None  # the screen has it now
                    await self._speak(say("wake.on_screen", plan.language, step=waiting[0].title), plan.language)
                    return
            elif waiting:
                steps = [step for step in plan.steps if step.decision == "ask" and step.state in _TO_COME]
                self._watching, self.view.asking = None, plan.id
                aloud = self._settings.current.trust != "ask"
                await self._speak(question(steps, plan.language, aloud), plan.language, keep=True)
                return
            elif any(self._operator.telling(id)[told:]):
                # The answer has begun. Whoever interrupts it now has heard enough of it.
                self._watching, announced = None, True
                told, over = await self._tell(id, plan.language, told)
                if over:
                    return
                self._watching = id
                self._change(Mode.THINKING)
            elif not announced and self._clock() - started > _QUICK:
                announced = True
                await self._speak(say("working", plan.language), plan.language)
                self._change(Mode.THINKING)
            await asyncio.sleep(0.08)
        if self._watching and any(self._operator.telling(id)[told:]):
            # It was whole before anybody looked.
            self._watching = None
            _, over = await self._tell(id, language, told)
            if over:
                return
        self._watching = None
        for _ in range(40):  # the last words are written just after the last step
            if done := self._operator.finished(id):
                await self._speak(done.reply, done.language, keep=True)
                return
            await asyncio.sleep(0.05)

    async def _tell(self, id: str, language: Language, told: int) -> tuple[int, bool]:
        """Say an answer while the model still writes it. Returns how far it got, and whether that was the end."""
        over = False

        async def words() -> AsyncIterator[str]:
            nonlocal told, over
            said: list[str] = []
            while True:
                ahead = self._operator.telling(id)
                if told < len(ahead):
                    piece = ahead[told]
                    told += 1
                    if piece is not None:
                        said.append(piece)
                        yield piece
                    elif said:
                        return  # a thought on the way to a tool: the answer is still to come
                elif done := self._operator.finished(id):
                    over = True
                    if rest := unsaid(" ".join(said), done.reply):
                        yield rest
                    return
                else:
                    await asyncio.sleep(0.03)

        await self._say(words(), language, keep=True)
        return told, over

    def _allow(self, plan: Plan) -> bool:
        """What a spoken yes may allow. A change needs a click, unless the user chose to be asked less."""
        for step in plan.steps:
            if step.decision == "ask" and step.state in _TO_COME and not step.allowed:
                try:
                    self._runner.answer(
                        plan.id, step.id, Approval(choice="once", fingerprint=step.fingerprint, channel="voice")
                    )
                except Mismatch:
                    if step.state is StepState.WAITING:
                        return False
        return True

    # -- speaking -----------------------------------------------------------------------------

    async def _speak(self, text: str, language: Language, keep: bool = False) -> None:
        async def words() -> AsyncIterator[str]:
            yield text

        await self._say(words(), language, keep)

    async def _say(self, words: AsyncIterator[str], language: Language, keep: bool = False) -> None:
        """Say it as it comes, and show each piece when it is heard: the words do not run ahead of the voice."""
        self._show()
        if not self._settings.current.voice.speak or not self._engine.status()["voice"]:
            # The answer is on the screen. Give the user a moment to read it.
            text = " ".join([part async for part in words])
            self._remember(text, language, keep)
            self._change(Mode.SPEAKING, said=text, language=language.value)
            await asyncio.sleep(min(3.0, 0.6 + len(text) / 60))
            return
        # Until its first sound NEXUS is still thinking, and a second call does not start it over.
        self._change(Mode.THINKING, said="")
        self._settling = True
        ready: asyncio.Queue[tuple[str, Wave, int] | Exception | None] = asyncio.Queue(maxsize=2)
        text = ""

        async def prepare() -> None:
            nonlocal text
            failed: Exception | None = None
            try:
                async for part in words:
                    before, text = text, f"{text} {part}".strip()
                    self._remember(text, language, keep)
                    for piece, end in pieces(part):
                        shown = f"{before} {part[:end]}".strip()
                        await ready.put((shown, *await self._engine.sound(piece, language.value)))
            except (VoiceError, SoundError) as error:
                failed = error
            await ready.put(failed)

        preparing = asyncio.create_task(prepare(), name="speech")
        whole = False
        try:
            while (made := await ready.get()) is not None:
                if isinstance(made, Exception):
                    raise made
                shown, sound, rate = made
                await self._play(sound, rate, shown, language)
            whole = True
        except SoundError as error:
            log.warning("%s", error)
        finally:
            self._settling = False
            preparing.cancel()
            self._own = []
            task = asyncio.current_task()
            if not whole and not (task and task.cancelling()):
                # The voice failed. The answer is not lost with it: all of it is on the screen.
                self._change(Mode.SPEAKING, said=text, language=language.value)

    def _remember(self, text: str, language: Language, keep: bool) -> None:
        """What it says, for its own echo, and an answer for “repeat that”."""
        if keep:
            self._said = (text, language)
        self._voiced.append((self._clock(), fold(text)))

    async def _play(self, sound: Wave, rate: int, said: str, language: Language) -> None:
        """One piece, and the words up to its end, shown at the moment its sound begins."""
        self._own = await asyncio.to_thread(self._like_a_call, sound, rate)
        over = asyncio.Event()

        def done() -> None:
            with contextlib.suppress(RuntimeError):
                self._loop.call_soon_threadsafe(over.set)

        begin = self._clock()
        self._own = [(begin + a - 0.2, begin + b + 0.9) for a, b in self._own]
        self._settling = False
        self._change(Mode.SPEAKING, said=said, language=language.value)
        self._bus.publish("voice.said", {"seconds": round(len(sound) / rate, 2), "levels": envelope(sound, rate)})
        self._recorder.note("audio", kind_of="speech", seconds=round(len(sound) / rate, 2))
        try:
            self._loudspeaker.play(sound, rate, self._settings.current.voice.volume, done)
            await over.wait()
        except asyncio.CancelledError:
            self._loudspeaker.stop()
            self._bus.publish("voice.said", {"seconds": 0, "levels": []})
            raise

    def _like_a_call(self, sound: Wave, rate: int) -> list[tuple[float, float]]:
        """The seconds in which NEXUS itself says something that sounds like a wake phrase."""
        if not self._listener:
            return []
        places = np.arange(0, len(sound) - 1, rate / RATE)
        heard = (np.interp(places, np.arange(len(sound)), sound) * 32767).astype(np.int16)
        silent = np.zeros(RATE * 2, np.int16)
        found: list[tuple[float, float]] = self._listener.where(
            np.concatenate([silent, heard, silent[: RATE // 2]]), offset=-2.0
        )
        return found

    def _chime(self, sound: Wave) -> None:
        voice = self._settings.current.voice
        if voice.chime and self.view.mode is not Mode.ERROR:
            self._recorder.note("audio", kind_of="chime")
            with contextlib.suppress(SoundError):
                self._loudspeaker.play(sound, chimes.RATE, voice.volume * 0.5, lambda: None)

    # -- telling ------------------------------------------------------------------------------

    def _change(self, mode: Mode, **changes: Any) -> None:
        if mode is not self.view.mode and {mode, self.view.mode} != {Mode.LISTENING, Mode.HEARING}:
            # The last moments of the room are kept for one purpose, the order that follows a call. They are
            # never older than the state NEXUS is in.
            self._recent.clear()
        changes.setdefault("staying", self._staying and mode in _AWAKE)
        after = self.view.model_copy(update={"mode": mode, **changes})
        if after.mode is not self.view.mode:
            self._recorder.note("mode", to=after.mode.value, was=self.view.mode.value)
        if after != self.view:
            self.view = after
            self._bus.publish("voice.changed", after)
            self._shell.microphone(after.microphone, after.mode.value)

    def _show_level(self, block: Pcm) -> None:
        self._bus.publish("voice.heard", {"levels": envelope(block.astype(np.float32) / 32768, RATE)})

    # -- trying it out ------------------------------------------------------------------------

    async def begin_trial(self) -> Trial:
        """Count instead of waking, until `end_trial`."""
        if not self._settings.current.voice.microphone:
            raise VoiceError("The microphone is off. Turn it on in Settings.")
        async with self._gate:
            self._quit_turn()
            self._session = None
            self.trial = Trial()
            voice = self._settings.current.voice
            self._try_tools = self._detectors(voice, get_args(WakePhrase), True)
            await self._open_microphone(Mode.SLEEPING)
            if not self.view.microphone:
                self.trial = None
                raise VoiceError(self.view.problem)
            return self.trial

    async def end_trial(self) -> Trial | None:
        async with self._gate:
            found, self.trial = self.trial, None
            await self._apply()
        return found

    async def _try(self, block: Pcm) -> None:
        trial = self.trial
        assert trial is not None
        listener, claps = self._try_tools
        heard = await asyncio.to_thread(listener.hear, block) if listener else None
        if heard and not heard.sure:
            heard = None  # counted here is what wakes it at once
        clapped = await asyncio.to_thread(claps.hear, block) if claps else False
        level = float(20 * np.log10(np.sqrt((block.astype(np.float64) ** 2).mean()) / 32768 + 1e-6))
        trial.seconds = round(trial.seconds + _BLOCK_SECONDS, 2)
        trial.loudest, trial.quietest = round(max(trial.loudest, level), 1), round(min(trial.quietest, level), 1)
        if heard:
            trial.phrases[heard.phrase] = trial.phrases.get(heard.phrase, 0) + 1
        if clapped:
            trial.claps += 1
        self._show_level(block)
        if heard or clapped or round(trial.seconds / _BLOCK_SECONDS) % 6 == 0:
            self._bus.publish("voice.trial", trial)


_TO_COME = (StepState.PENDING, StepState.WAITING)

# How sure the detector must be, from a careful to a keen ear. Chosen from the false alarms in scripts/wake.
_STRICT, _MIDDLE, _KEEN = 0.93, 0.8, 0.5
# From here on it may have been a call, and the hearing reads what was said.
_PERHAPS = 0.2


def thresholds(heads: list[Head], phrases: Sequence[str], sensitivity: float) -> dict[str, float]:
    level = float(np.interp(sensitivity, (0, 0.5, 1), (_STRICT, _MIDDLE, _KEEN)))
    names = [name for head in heads for name in head.names]
    return {name: level for name in names if name in phrases}


def question(steps: list[Any], language: Language, aloud: bool = False) -> str:
    """“I need your permission to…”, with the steps by their names. `aloud` says that a spoken yes will do."""
    final = [step for step in steps if step.risk is Risk.DESTRUCTIVE]
    if final and final[0] is steps[0] and not aloud:
        return say("wake.on_screen", language, step=final[0].title)
    titles = [step.title for step in steps[:2]]
    more = len(steps) - len(titles)
    listed = ", ".join(titles) if not more else f"{', '.join(titles)}, +{more}"
    return say("wake.ask", language, steps=listed)


_STOP, _COMMA = re.compile(r"(?<=[.!?…؟])\s+|\n+"), re.compile(r"(?<=[,;:])\s+")
# The first piece is what the user waits for. Making a sentence takes a moment however short it is, so a short
# answer is one piece. A longer one begins with its first sentence, and a long first sentence with its first clause.
_FIRST, _LONG, _ENOUGH, _JOINED = 40, 80, 16, 60


def pieces(text: str) -> list[tuple[str, int]]:
    """Short pieces and where each one ends in the text, so the first is heard while the next is prepared."""
    spans: list[list[int]] = []
    begin = 0
    for cut in [*(found.end() for found in _STOP.finditer(text)), len(text)]:
        if re.search(r"\w", text[begin:cut]):
            spans.append([begin, cut])
            begin = cut
    if not spans:
        return []
    head, rest = spans[0], spans[1:]
    comma = None
    if head[1] - head[0] > _LONG:
        comma = next((found.end() for found in _COMMA.finditer(text, head[0] + _ENOUGH, head[1] - _ENOUGH)), None)
    if comma:
        head, rest = [head[0], comma], [[comma, head[1]], *rest]
    else:
        while rest and len(text[head[0] : rest[0][1]].strip()) <= _FIRST:
            head = [head[0], rest.pop(0)[1]]
    joined = [head]
    for begin, end in rest:
        if len(joined) > 1 and len(text[joined[-1][0] : end].strip()) < _JOINED:
            joined[-1][1] = end
        else:
            joined.append([begin, end])
    ends = [begin + len(text[begin:end].rstrip()) for begin, end in joined]
    ends[-1] = len(text)
    return [(" ".join(text[begin:end].split()), end) for (begin, _), end in zip(joined, ends, strict=True)]


def unsaid(said: str, answer: str) -> str:
    """What is left to say of an answer. When NEXUS ends it in words of its own, only those sentences are new."""
    if answer.startswith(said):
        return answer[len(said) :].strip()
    return " ".join(sentence for sentence in sentences_of(answer) if sentence not in said)


def sentences(text: str) -> list[str]:
    return [piece for piece, _ in pieces(text)]


def envelope(sound: np.ndarray[Any, Any], rate: int) -> list[list[int]]:
    """Sixteen bands every 40 ms, from 0 to 99: what the core moves with."""
    size, step = 512 if rate <= RATE else 1024, rate // 25
    if len(sound) < size:
        sound = np.pad(sound, (0, size - len(sound)))
    starts = range(0, max(1, len(sound) - size + 1), step)
    frames = np.stack([sound[at : at + size] for at in starts]) * np.hanning(size)
    power = np.abs(np.fft.rfft(frames)) / size * 4
    edges = 80 * 75 ** (np.arange(17) / 16) / (rate / size)
    bands = [power[:, int(a) : max(int(a) + 1, int(np.ceil(b)))].mean(axis=1) for a, b in itertools.pairwise(edges)]
    loud = 20 * np.log10(np.stack(bands, axis=1) + 1e-6)
    return [[int(value) for value in row] for row in np.clip((loud + 74) / 48 * 99, 0, 99)]
