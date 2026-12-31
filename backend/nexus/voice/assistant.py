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
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal, NamedTuple, get_args

import numpy as np
from pydantic import BaseModel
from rapidfuzz import fuzz

from nexus.application.bus import Bus
from nexus.application.operator import KEEP_ON, Operator, Reply
from nexus.application.runner import Runner
from nexus.application.say import say
from nexus.domain.language.numbers import in_figures
from nexus.domain.language.reminding import is_complete
from nexus.domain.language.text import asks_back, brief, sentences_of
from nexus.domain.language.tongue import language_of
from nexus.domain.language.types import Language
from nexus.domain.plan import Plan, Risk, StepState
from nexus.infrastructure.shell import Shell
from nexus.infrastructure.sound import BLOCK, RATE, Loudspeaker, Microphone, Pcm, SoundError, Wave
from nexus.security.policy import Approval, Choice, Mismatch
from nexus.settings import SettingsStore, Voice, WakePhrase
from nexus.voice import chimes
from nexus.voice.claps import Against, Claps
from nexus.voice.coming import Coming
from nexus.voice.commands import LANGUAGES, Word, command_of, sends_away
from nexus.voice.echo import Echo
from nexus.voice.ending import AT_ONCE, patience, without_done
from nexus.voice.engine import HALF_SURE, Session, VoiceEngine, VoiceError, addressed, after_wake_word, is_call
from nexus.voice.engine import Heard as Understood
from nexus.voice.owner import Numbers
from nexus.voice.recorder import Recorder
from nexus.voice.wake import Ears, Head, Heard, Listener

log = logging.getLogger(__name__)

_BLOCK_SECONDS = BLOCK / RATE
_KEPT = 9  # blocks from just before, 0.72 s: the order may follow the name at once
_PAST = 32  # blocks, 2.6 s: what the hearing reads when the detector is not sure that it was called
_LOOKS, _LOOKS_IN = 6, 600.0  # how often it may do that for something hardly like a call, and in how many seconds
_PATIENCE = 0.7  # seconds in which an order may follow the name, before NEXUS greets
_NAME_ONLY = 0.36  # seconds of speech after the call that are the end of the name, and nothing else
_A_WORD = 0.65  # seconds of speech after the call that can be one word at most: “stop”, “louder”
_GRACE = 0.3  # seconds past the patience in which a name that ended late may still go quiet
_ANSWER_WITHIN = 25.0  # how long a question of NEXUS stays open
# How easily two claps wake it, from 0 (careful) to 1 (keen), and the seconds in which a second call is not heard: an
# echo of the first, or the same claps once more. They were sliders until 0.5. Nobody can tell what "0.45" does to a
# room, so they are what the measurements of `scripts/wake` were made with.
CLAP_SENSITIVITY = 0.5
WAKE_COOLDOWN = 2.0
_OPEN = 45.0  # seconds after a call or an answer in which NEXUS listens on, and an order needs no name
_STAY = 300.0  # the same, once it was told to keep listening
_BY_FORM = 5  # sentences in a row that are taken for how they are put alone: a television asks questions too
_FAINT = 10.0  # decibels below the voice that talks with NEXUS, from which on a sentence is from somewhere else
# How loud a voice is that the detector of speech notices at once, and by how many decibels it is helped where the
# microphone hears its user softly. How softly is not known before the first word.
_CLEAR, _HELP, _AT_FIRST = -22.0, 18.0, -32.0
_SAME = 3.0  # seconds after a sentence was taken in which whoever speaks on is still saying it
_ONE_WORD = 1.6  # seconds of sound that hold a word or two, with the silence around them
_YIELDS = 8.0  # seconds that NEXUS waits with its answer, at most, while the user is speaking
_OWN_WORDS = 15.0  # seconds in which a sentence that sounds like its own is taken for its echo, if it began over it
_OVER = 1.0  # seconds after its last sound in which what begins may still be its own voice
_THE_SAME = 75  # from this likeness on, out of a hundred, two readings hold the same words
_HALF_A_WORD = 5  # letters from which on the beginning of a word of its own is one: “yes” does not begin “yesterday”
_WAS_DONE = re.compile(r"(?<=\w\w)ed\b")  # “I opened Chrome” comes back as “open Chrome”, which would be an order
# Somebody speaks while NEXUS does. How sure it has to be to stop for them, how long it waits for a first word when it
# stopped, and how many words may be a “stop” that the hearing did not understand.
_SOMEBODY, _NOBODY, _A_FEW = 0.93, 1.2, 2
_RINGS = 0.25  # seconds after it stopped in which the room may still hold its voice. Who speaks after that is no echo
_FOOLED = 2  # how often it may stop for its own voice, until it no longer stops before it knows what was said
# Seconds it goes back when it goes on, because nobody remembers half a word: to a pause that is not far, or this much.
_PAUSE_WITHIN, _BACK = 1.5, 0.6
_CALLED_WITHIN = 1.5  # seconds in which somebody must have spoken for a call over its voice to be theirs
# Seconds of the room that are compared with the voice of the owner, when something like a call was heard.
THE_CALL = 1.3
# Who calls begins to speak. What sounds like a call in the middle of a sentence is read before it counts: “arrêtez” was one,
# in a book that was read aloud. A call is over in so many seconds. In the time before it, again in seconds, the room has to
# be so many decibels quieter than the name was, or loud with something else than a voice.
_IS_OVER, _TIME_BEFORE, _NAME_TAKES, _QUIETER = 1.44, 0.64, 1.12, 10.0
# The detector may be sure before the name is over, and what is read has to end with it: so many seconds later.
_ITS_END = 0.2
# “Learn my voice”: how often a sentence may be read aloud again, and how long NEXUS waits for it.
_TRIES, _SAY_WITHIN = 4, 40.0
# The last seconds of a question for permission, “shall I?”: what it is for has been said, and a yes may follow. What is
# not made into sound yet is counted by its letters.
_SHALL_I, _A_LETTER = 1.5, 0.07
_SILENT = 4.0  # seconds without a block of sound, after which an open microphone is taken for lost
_LOUDER, _FASTER = 0.15, 0.15  # one step of “speak louder” and of “speak faster”
_WITHOUT_A_WORD = 7.0  # seconds after which a task that is still at work is said to be
# Seconds without a word, after which the large models leave the memory: soon where it is short, and otherwise only when
# nobody is likely to come back. To read them again takes longer than an answer. How often the memory is looked at.
_REST, _KEPT_FOR, _LOOK_AT_IT = 180.0, 1800.0, 30.0
_HURRIES = 20.0  # seconds after the last word for which Windows is still asked for the fast cores
_SETTLED = 25.0  # seconds after NEXUS has started, when the computer is done with what starts beside it
_AGAIN = 5.0  # seconds before a lost microphone is tried again
_LONG_AGO = 3 * 3600.0
_SAME_TALK = 12 * 3600.0  # seconds after the last word of a conversation in which a call goes on with it
_OPENINGS = ("wake.yes", "wake.here", "wake.listening")
_STILL_AT_IT = ("still.moment", "still.on_it", "still.longer")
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
# It hears the user while it thinks and works. While it speaks, it hears that somebody does, and stops for them.
_HEARS = frozenset({Mode.LISTENING, Mode.HEARING, Mode.THINKING})
# Words that end something. Said over the voice of NEXUS they are obeyed even when it says the same word itself.
_ENDS = frozenset({"stop", "quiet", "halt", "sleep", "away", "mute"})
_ITS_OWN = "its own words, come back"
# The user asked to be told these at this moment. What NEXUS finds out by itself waits near the bell.
_ASKED_FOR = frozenset({"reminder", "briefing"})

Detectors = Callable[[Voice, Sequence[str], bool], tuple[Any, Any]]
By = Literal["phrase", "claps", "shortcut", "button", ""]


class Lesson(BaseModel):
    """“Learn my voice”: the sentence that is to be read aloud now."""

    state: Literal["getting", "listening", "reading"] = "getting"
    sentence: str = ""
    step: int = 1
    of: int = 3
    # Why the last one has to be said again.
    problem: str = ""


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
    # Whether it knows the voice it belongs to, and the lesson in which it learns it.
    knows_you: bool = False
    lesson: Lesson | None = None


@dataclass(slots=True)
class Sentence:
    """What the user is saying, from the first sound to the silence after which NEXUS takes its turn.

    A pause ends nothing. What was said before it is read at once, and how that sounds and what it says tell how long
    to wait for more. Whoever goes on is heard with everything they have said so far."""

    began: float
    parts: list[Wave] = field(default_factory=list)
    # The moment of the last word, and the one in which NEXUS took its turn, on the clock of the assistant.
    ended: float = 0.0
    took: float = 0.0
    heard: Understood | None = None
    read_ms: int = 0
    chance: float | None = None
    # How long the silence has to be. Nobody knows before the words are read.
    wait: float = float("inf")
    # It goes on from one that was taken for NEXUS already: how many of the parts are from that half. What that half led
    # to, and what this one did.
    old: int = 0
    instead_of: Reply | None = None
    reply: Reply | None = None
    # What the screen said before, for a sentence that turns out not to be for NEXUS.
    shown: tuple[str, str] = ("", "")
    # It was said while NEXUS spoke.
    over: bool = False
    # What had been read when the user went on after a pause: of how many parts, and the words.
    before: tuple[int, str] = (0, "")

    @property
    def brief(self) -> bool:
        """It holds a word or two at most, with the silence around them."""
        return sum(map(len, self.parts)) <= _ONE_WORD * RATE


class Verdict(NamedTuple):
    """Whether something was said to NEXUS, and what it is."""

    to_nexus: bool
    why: str
    order: str = ""
    word: Word | None = None
    # Its name and nothing else, or “wake up”: a call.
    call: bool = False
    # Taken only for how it is put: a question, or a request.
    by_form: bool = False
    # It cannot have been meant as anything: its own words, or a yes to what was not asked yet.
    void: bool = False


class Trial(BaseModel):
    """A count of what was heard, so the user can see how well it works in this room."""

    phrases: dict[str, int] = {}
    claps: int = 0
    # What spoke against the last two sounds that were nearly two claps.
    missed: Against = ""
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
        echo: Echo | None = None,
        pace: Callable[[bool], object] = lambda fast: None,
        room: Callable[[], bool] = lambda: False,
    ) -> None:
        self._bus, self._settings, self._engine, self._operator, self._runner = bus, settings, engine, operator, runner
        # It is told what the voice hears, decides and does. It changes nothing of it.
        self._recorder = recorder or Recorder(None)
        self._shell, self._microphone, self._loudspeaker = shell, microphone, loudspeaker
        self._detectors, self._clock = detectors or self._real_detectors, clock
        # `pace` asks for the fast cores while somebody waits, and `room` says whether the models may stay in memory.
        self._pace, self._room, self._fast, self._room_until = pace, room, False, 0.0
        # `echo` takes its own voice out of what the microphone hears. Everything after it hears the room without it.
        self._ears, self._echo = Ears(), echo or Echo()
        self.view = View()
        self.trial: Trial | None = None
        # Each block of the microphone, with what the loudspeaker was given meanwhile.
        self._blocks: asyncio.Queue[tuple[Pcm, Wave]] = asyncio.Queue(maxsize=50)
        self._recent: deque[Pcm] = deque(maxlen=_PAST)
        # Something like a call, until the hearing has read what it was, and the sound that came meanwhile.
        self._perhaps: Heard | None = None
        self._later: tuple[Heard, float] | None = None
        self._reading_call: asyncio.Task[None] | None = None
        self._meanwhile: list[Pcm] = []
        self._read_at: deque[float] = deque(maxlen=_LOOKS)
        self._listener: Any = None
        self._claps: Any = None
        self._tuned: tuple[Any, ...] = ()
        self._session: Session | None = None
        self._turn: asyncio.Task[None] | None = None
        self._until = self._greet_at = self._retry_at = 0.0
        self._last_word = -_LONG_AGO
        self._score: float | None = None
        self._last_wake = -_LONG_AGO
        # The last moments that nobody has listened to, because NEXUS spoke or the room still held its voice.
        self._unheard: deque[Pcm] = deque(maxlen=_KEPT)
        self._somebody_at = self._quiet_at = -_LONG_AGO
        # Somebody spoke while NEXUS did, and it stopped. When that was, where in its sentence, and whether it may go on.
        self._stopped_at: float | None = None
        self._cut: float | None = None
        self._over_at = 0.0  # when the piece it says now will be over
        self._late = 0  # how often the sound card had waited for a piece, when that was last written down
        self._goes_on = asyncio.Event()
        self._goes_on.set()
        # How often it stopped in this answer and nobody had spoken to it, and how often since the start what it stopped
        # for was its own voice.
        self._went_on = self._fooled = 0
        # After it stopped for nothing once, it goes on speaking and only listens to what is said beside it. When somebody
        # began to, and whether what it stopped for in this answer was said by others to each other.
        self._beside: Session | None = None
        self._beside_at: float | None = None
        self._reading_beside: asyncio.Task[None] | None = None
        self._others = False
        # While the next sentence is still being made nothing is played, and any speech is somebody else's.
        self._between: Session | None = None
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
        self._opened: tuple[str, bool] | None = None
        # The microphone a second time, before the computer cleans its sound, for the claps. Nothing waits here for longer
        # than a second: what was clapped while NEXUS spoke is no call.
        self._plain: deque[Pcm] = deque(maxlen=round(1 / _BLOCK_SECONDS))
        self._has_plain, self._plain_waits = False, 0
        self._block_at, self._silent = time.monotonic(), _SILENT
        self._meant_until = self._spoke_at = self._held_until = 0.0
        # A call is the address: what is said first after it is for NEXUS, whatever it is.
        self._invited = False
        # The last answer ended with a question: what is said next is the answer to it, and needs no name.
        self._asks = False
        # What is being said right now, the reading of it, and the last sentence that was taken.
        self._sentence: Sentence | None = None
        self._weighing: asyncio.Task[None] | None = None
        self._taken: Sentence | None = None
        # How loud the voice is that talks with NEXUS, in decibels.
        self._level: float | None = None
        # How loud this microphone hears who speaks to NEXUS. That stays true after a conversation.
        self._as_heard = _AT_FIRST
        self._shown_at = -_LONG_AGO
        self._voiced: deque[tuple[float, str]] = deque(maxlen=8)
        self._called_at = -_LONG_AGO
        # “Keep listening”, said in this conversation. It ends with the conversation.
        self._staying = False
        # The answer that is being given is the last one: then NEXUS rests, or goes `away` with its windows.
        self._rests: Literal["", "sleep", "away"] = ""
        self._by_form = 0
        # The last answer, for “repeat that”, and the plans whose end NEXUS still has to tell.
        self._said: tuple[str, Language] | None = None
        self._watching: list[str] = []
        self._still = itertools.cycle(_STILL_AT_IT)
        # Called while it was at work: it says that it still is.
        self._nudged = False
        self._leaving: asyncio.Task[None] | None = None
        # “Learn my voice”: the lesson, and each sentence that was read aloud in it.
        self._lesson: asyncio.Task[None] | None = None
        self._read_aloud: asyncio.Queue[Wave] = asyncio.Queue()

    # -- life ---------------------------------------------------------------------------------

    async def run(self) -> None:
        self._loop = asyncio.get_running_loop()
        settling = asyncio.create_task(self._settle(), name="the files of the voice")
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
            settling.cancel()
            self._quit_turn()
            self._stop_reading()
            self._drop()
            if self._making:
                self._making.cancel()
            self._microphone.close()
            with contextlib.suppress(SoundError):
                self._loudspeaker.stop()

    async def _settle(self) -> None:
        """When the computer is done starting, the files of the large models are read through once, if there is room for
        the system to keep them near. The first call of a day waited for the disk."""
        await asyncio.sleep(_SETTLED)
        if self._hears and self._room():
            try:
                await asyncio.to_thread(self._engine.fetch)
            except Exception:
                log.exception("The files of the voice could not be read ahead")

    async def _follow(self, events: "asyncio.Queue[Any]") -> None:
        while True:
            event = await events.get()
            if event.type == "notification" and event.data["kind"] in _ASKED_FOR:
                self._to_tell.append(event.data)
            elif event.type == "nexus.rest" and self._awake:
                # The model was told, in other words than the ones in the list, that this is all. It may still say good night.
                self._rests = "away" if event.data["away"] or self._whole else "sleep"
            elif event.type in {"settings.changed", "downloads.changed"}:
                try:
                    async with self._gate:
                        await self._apply()
                except Exception:
                    log.exception("The voice settings could not be applied")

    async def _beat(self) -> None:
        """One block of sound, or half a second without any."""
        free = not (self._awake or self.trial or self.view.lesson)
        if self._to_tell and free and (self._turn is None or self._turn.done()):
            self._begin(self._remind(self._to_tell.popleft()))
        try:
            block, far = await asyncio.wait_for(self._blocks.get(), 0.5)
        except TimeoutError:
            await self._tick()
            return
        async with self._gate:
            try:
                await self._hear(block, far)
            except VoiceError as error:
                self._fail(str(error))
            except Exception:
                log.exception("The voice stopped for a moment")
                self._session = None
                self._drop()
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
        silent, resting = now - self._last_word, {Mode.SLEEPING, Mode.OFF, Mode.ERROR, Mode.LISTENING}
        self._hurry(self._awake or 0 <= silent < _HURRIES)
        if self.view.mode not in resting or silent <= _REST or (silent <= _KEPT_FOR and now < self._room_until):
            return
        if silent <= _KEPT_FOR and self._room():
            self._room_until = now + _LOOK_AT_IT
            return
        self._last_word = float("inf")
        await asyncio.to_thread(self._engine.release)

    def _hurry(self, fast: bool) -> None:
        if fast is not self._fast:
            self._fast = fast
            self._pace(fast)

    def expect(self) -> None:
        """Somebody is about to speak to NEXUS somewhere else, on a phone. What that needs is read meanwhile."""
        self.lent()
        self._warm_soon()

    def lent(self) -> None:
        """The large models serve a phone. They leave the memory a while after that, as after a conversation here."""
        self._last_word = self._clock()

    # -- the microphone -----------------------------------------------------------------------

    @property
    def _stays_open(self) -> bool:
        voice = self._settings.current.voice
        return voice.microphone and (voice.wake_word or voice.claps)

    @property
    def _awake(self) -> bool:
        return self.view.mode in _AWAKE

    @property
    def _hears(self) -> bool:
        """Whether there is a hearing that can read what is said."""
        return bool(self._engine.status()["ears"])

    @property
    def _aloud(self) -> bool:
        """Whether what it has to say is heard, and not only shown."""
        return self._settings.current.voice.speak and bool(self._engine.status()["voice"])

    @property
    def _greets_aloud(self) -> bool:
        return self._settings.current.voice.greeting and self._aloud

    async def _apply(self) -> None:
        """Make the microphone and the detectors fit the settings."""
        voice = self._settings.current.voice
        self._tune()
        if not voice.microphone:
            # Off means off, whatever was going on. Nothing that was heard is kept.
            self._quit_turn()
            self._stop_reading()
            self._drop()
            self._session, self._staying, self._watching = None, False, []
            self._shut()
            self._change(Mode.OFF, problem="", heard="", said="", asking=None, microphone=False)
            return
        if self.view.microphone and self._wanted != self._opened:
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
        wanted = (voice.wake_word, voice.phrases, voice.claps, self._engine.owner.known, self._hears and voice.hears)
        if wanted != self._tuned:
            self._tuned = wanted
            self._listener, self._claps = self._detectors(voice, voice.phrases if voice.wake_word else (), voice.claps)

    def _real_detectors(
        self, voice: Voice, phrases: Sequence[str], claps: bool
    ) -> tuple[Listener | None, Claps | None]:
        heads = self._engine.wake_heads() if phrases else []
        sure = levels(heads, phrases, voice.hears if self._hears else "")
        perhaps = dict.fromkeys(sure, _PERHAPS_MINE if self._engine.owner.known else _PERHAPS)
        listener = Listener(self._ears, heads, sure, perhaps) if heads else None
        return listener, Claps(CLAP_SENSITIVITY) if claps else None

    @property
    def _wanted(self) -> tuple[str, bool]:
        """Which microphone, and whether somebody may clap."""
        return self._settings.current.voice.device, self._claps is not None or self.trial is not None

    async def _open_microphone(self, mode: Mode) -> None:
        wanted = self._wanted
        if self.view.microphone and wanted == self._opened:
            self._change(mode, problem="")
            return
        self._shut()
        for detector in (self._listener, self._claps):
            if detector:
                detector.forget()
        device, claps = wanted
        plain = self._plain.append if claps else None
        try:
            self._has_plain = await asyncio.to_thread(self._microphone.open, device, self._arrived, self._lost, plain)
        except SoundError as error:
            self._fail(str(error))
            return
        self._opened, self._block_at, self._plain_waits = wanted, time.monotonic(), 0
        self._recorder.note("microphone", plain=self._has_plain)
        self._change(mode, problem="", microphone=True, knows_you=self._engine.owner.known)

    def _shut(self) -> None:
        """Close the microphone, and forget the sound that was on its way: the last second, and what waited."""
        self._microphone.close()
        while not self._blocks.empty():
            self._blocks.get_nowait()
        self._recent.clear()
        self._plain.clear()

    def _arrived(self, block: Pcm) -> None:
        """On the thread of the audio system."""
        far = self._loudspeaker.sent()
        with contextlib.suppress(RuntimeError):  # the loop has just ended
            self._loop.call_soon_threadsafe(self._keep, block, far)

    def _keep(self, block: Pcm, far: Wave) -> None:
        self._block_at = time.monotonic()
        if self._blocks.full():
            self._blocks.get_nowait()
        self._blocks.put_nowait((block, far))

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
        self._drop()
        self._session, self._staying, self._watching = None, False, []
        self._shut()
        self._retry_at = self._clock() + _AGAIN
        self._change(Mode.ERROR, problem=problem, microphone=False)

    def devices(self) -> list[str]:
        return self._microphone.devices()

    # -- hearing ------------------------------------------------------------------------------

    async def _hear(self, block: Pcm, far: Wave) -> None:
        if not self.view.microphone:
            return  # it was on its way when the microphone was closed
        self._recorder.sound(block)
        other = 0.0
        if len(far) or self._echo.at_work:
            left = await asyncio.to_thread(self._echo.clean, block, far)
            block, other = left.sound, left.other
        now, mode = self._clock(), self.view.mode
        if other > _SOMEBODY:
            self._somebody_at = now
        if self.view.lesson and not self.trial:
            await self._study(block)
            return
        # A call looks back at the last moments for what followed the name.
        self._recent.append(block)
        if self.trial:
            await self._try(block, now)
            return
        # Working is no reason not to listen: the user may go on, add something, or say stop.
        if mode is Mode.SLEEPING or mode in _HEARS:
            # Its name is a call whenever it is said, also in a conversation that is open already. Somebody who
            # hid the window, or was away, calls again and is answered again. Claps count while nobody speaks.
            called = await asyncio.to_thread(self._called, block, now, mode)
            # A second call right after the first is its echo, or the same claps once more.
            taken = bool(called) and now - self._called_at >= WAKE_COOLDOWN
            if called:
                score = self._score if called[0] == "phrase" else None
                self._recorder.note("call", by=called[0], phrase=called[1], score=score, taken=taken, during=mode.value)
            if called and taken and (self._sentence or mode is Mode.THINKING or self._stopped_at is not None):
                self._named(now)
                await self._listen(block, now)
            elif called and taken:
                await self._wake(*called)
            elif mode is Mode.SLEEPING:
                self._look_again(block, now)
                self._recorder.rest()
                await self._rest_models(now)
                if now >= self._look_at:
                    # The evening is greeted with other words than the morning, and a name can change.
                    self._look_at = now + 60
                    self._make_ready()
            elif self._session or not self._echo.at_work or other > _SOMEBODY:
                await self._listen(block, now)
            else:
                # The room still holds the voice of NEXUS, and nobody else has begun to speak.
                self._unheard.append(block)
        elif mode is Mode.SPEAKING:
            phrase = await asyncio.to_thread(self._interrupted, block, now)
            if phrase:
                taken = not self._settling
                self._recorder.note("call", by="phrase", phrase=phrase, taken=taken, during=mode.value)
            if phrase and not self._settling:
                await self._wake("phrase", phrase, greet=False)
            elif not phrase:
                await self._hear_over(block, now, other)

    def _named(self, now: float) -> None:
        """Its name, said to a NEXUS that hears already. It is a word of the sentence it stands in, “open Chrome,
        Jarvis”, and nothing of that sentence is lost. The user sees at once that it was heard."""
        self._called_at = now
        self._invited = True
        self._until = self._meant_until = max(self._meant_until, now + 2 + _OPEN)
        self._recorder.clip()
        self._show(called=True)

    def _called(self, block: Pcm, now: float, mode: Mode) -> tuple[By, str] | None:
        heard: Heard | None = self._listener.hear(block) if self._listener else None
        clapped = bool(self._claps and self._hears_claps(self._claps, block))
        if self._alone(now):
            return None
        heard = heard and self._weighed(heard, mode is Mode.SLEEPING)
        self._perhaps = None if heard is None or heard.sure else heard
        if heard and heard.sure:
            self._score = round(float(heard.score), 3)
            return "phrase", heard.phrase
        return ("claps", "") if clapped and mode in {Mode.SLEEPING, Mode.LISTENING} else None

    def _hears_claps(self, claps: Claps, block: Pcm) -> bool:
        """Whether two claps have just been heard, in the sound as it was before the computer cleaned it, if there is that."""
        if self._has_plain:
            came = [self._plain.popleft() for _ in range(len(self._plain))]
            self._plain_waits = 0 if came else self._plain_waits + 1
            # A driver that gives nothing on that line does not make NEXUS deaf to claps.
            self._has_plain = self._plain_waits * _BLOCK_SECONDS < _SILENT
            block = np.concatenate(came) if came else block[:0]
        heard = claps.hear(block)
        if claps.missed and not heard:
            pair, against = claps.missed
            facts = {name: round(getattr(pair, name), 1) for name in ("sure", "weaker", "apart", "room")}
            self._recorder.note("claps", against=against, plain=self._has_plain, **facts)
        return heard

    def _weighed(self, heard: Heard, at_rest: bool) -> Heard | None:
        """Something like a call, weighed by the voice it was said in, if NEXUS knows the one it belongs to, and at rest by
        whether it was said by itself."""
        past = list(self._recent)
        blocks = past[-round(THE_CALL / _BLOCK_SECONDS) :]
        like = self._engine.owner.alike(np.concatenate(blocks).astype(np.float32) / np.float32(32768))
        if like is not None:
            self._recorder.note("voice", like=round(like, 2), score=heard.score)
        return weighed(heard, like, not (at_rest and self._hears) or stands_alone(past, self._engine.voiced))

    def _look_again(self, block: Pcm, now: float) -> None:
        """The detector heard something like a call. The hearing reads the last moments, and NEXUS wakes if it was
        one. This is what an accent, a distance or a loud room needs, and what a detector alone cannot give."""
        if self._reading_call and not self._reading_call.done():
            self._meanwhile.append(block)
            return
        heard, self._perhaps = self._perhaps, None
        if heard and heard.early:
            self._later = heard, now
            return
        if self._later and now >= self._later[1] + _ITS_END:
            heard, self._later = replace(self._later[0], ago=now - self._later[1]), None
        if (
            heard is None
            or not worth_reading(heard, now, self._read_at)
            or now - self._called_at < WAKE_COOLDOWN
            or not self._hears
        ):
            return
        self._read_at.append(now)
        self._last_word = now  # the hearing leaves the memory again after a while
        self._meanwhile = []
        past = list(self._recent)
        self._reading_call = asyncio.create_task(self._read_call(heard, past), name="second look")

    async def _read_call(self, heard: Heard, past: list[Pcm]) -> None:
        try:
            sound = np.concatenate(past).astype(np.float32) / np.float32(32768)
            said = await self._engine.transcribe(sound, expected(heard))
        except Exception:
            log.exception("What may have been a call could not be read")
            return
        # What was said in the room and was no call is told to nobody, the recorder included.
        called = is_call(said.text, heard.score)
        self._recorder.note("second look", phrase=heard.phrase, score=heard.score, taken=called)
        async with self._gate:
            if called and (trial := self.trial):
                trial.phrases[heard.phrase] = trial.phrases.get(heard.phrase, 0) + 1
                self._bus.publish("voice.trial", trial)
            elif called and self.view.mode is Mode.SLEEPING:
                since = round(heard.ago / _BLOCK_SECONDS)
                before = [*past[-_KEPT - since :], *self._meanwhile]
                await self._wake("phrase", heard.phrase, before=before, since=since + len(self._meanwhile))
            self._meanwhile = []

    def _interrupted(self, block: Pcm, now: float) -> str:
        """The phrase of a call while NEXUS speaks, or nothing."""
        heard: Heard | None = self._listener.hear(block) if self._listener else None
        return heard.phrase if heard and heard.sure and not self._alone(now) else ""

    def _alone(self, now: float) -> bool:
        """The room holds the voice of NEXUS, and nobody else has spoken. What sounds like a call then is its own."""
        return self._echo.at_work and now - self._somebody_at > _CALLED_WITHIN

    # -- somebody speaks while NEXUS does -----------------------------------------------------

    async def _hear_over(self, block: Pcm, now: float, other: float) -> None:
        """Its name was not said, but somebody may speak. The first time, NEXUS stops for it. If that was for nobody, a
        television or two people who talk, it goes on, and from then on it only listens beside what it says. So it does
        on a computer whose loudspeaker is so poor that it takes its own voice for another."""
        listens = not self._settling and self._hears
        if listens and self._aloud and not self._echo.at_work:
            self._between = self._between or await asyncio.to_thread(self._engine.session, "talk", self._louder)
            change, _ = await asyncio.to_thread(self._between.feed, block.tobytes())
            other = 1.0 if change else 0.0
        else:
            self._between = None
        begins = listens and other > _SOMEBODY
        if self._beside or (begins and (self._went_on or self._fooled >= _FOOLED)):
            if self._beside is None:
                self._beside, self._beside_at = await self._new_session(), None
            ear = self._beside
            change, finished = await asyncio.to_thread(ear.feed, block.tobytes())
            if self._beside is not ear:
                if finished and self._session is ear:
                    self._add(
                        finished, now - ear.quiet
                    )  # NEXUS has come to its end meanwhile, and listens with this ear
                return
            if change is not None:
                self._beside_at = now if change else None
            if finished:
                self._beside = None
                if self._reading_beside is None or self._reading_beside.done():
                    began = now - sum(map(len, finished)) / RATE
                    aside = Sentence(
                        began, list(finished), ended=now, shown=(self.view.heard, self.view.said), over=True
                    )
                    self._reading_beside = asyncio.create_task(self._read_beside(aside), name="said beside it")
        elif begins:
            self._recorder.note("stopped", sure=round(other, 2))
            self._stopped_at = self._cut = now
            self._goes_on.clear()
            self._loudspeaker.stop()
            self._bus.publish("voice.said", {"seconds": 0, "levels": []})
            self._drop()
            self._session, self._spoke_at = None, now
            self._change(Mode.HEARING)
            await self._listen(block, now)
        else:
            self._unheard.append(block)

    @property
    def _louder(self) -> float:
        """What the detector of speech is helped with where the microphone hears its user softly."""
        return float(10 ** (min(_HELP, max(0.0, _CLEAR - self._as_heard)) / 20))

    async def _new_session(self) -> Session:
        """An open ear, for what was said just now too."""
        session = await asyncio.to_thread(self._engine.session, "talk", self._louder)
        for past in self._unheard:
            await asyncio.to_thread(session.feed, past.tobytes())
        self._unheard.clear()
        return session

    async def _read_beside(self, sentence: Sentence) -> None:
        """What was said while NEXUS went on speaking. Its name reaches it there, a word that ends something, and an order. A
        question does too, unless it has just heard others talk to each other: they and a television ask all the time. For a
        yes it has to be silent, or called by its name."""
        try:
            sentence.heard = await self._engine.transcribe(np.concatenate(sentence.parts))
        except VoiceError:
            return
        async with self._gate:
            speaks = self.view.mode is Mode.SPEAKING
            if self._reading_beside is not asyncio.current_task() or not (speaks or self._waits):
                return  # it was called by its name meanwhile, or somebody has gone on
            verdict = self._judge(sentence)
            certain = not speaks or (verdict.word != "yes" and not (verdict.by_form and self._others))
            if verdict.to_nexus and (certain or verdict.why.startswith("its name")):
                self._decide(sentence, self._clock())
            else:
                self._recorder.note("decision", to_nexus=False, why=verdict.why or "beside its voice", did="nothing")

    def _decide_over(self, sentence: Sentence, verdict: Verdict) -> bool:
        """NEXUS stopped for this, or heard it beside its own voice. Returns whether that was all."""
        stopped, words = self._stopped_at is not None, len(sentence.heard.text.split()) if sentence.heard else 0
        if (verdict.to_nexus and not verdict.call) or not (stopped or self.view.mode is Mode.SPEAKING):
            return False
        # What takes no longer than a word or two is one, also where the hearing made four of it. If it made nothing of it,
        # it counts when somebody was heard after NEXUS had fallen silent: that was not its own voice.
        spoke_on = stopped and self._somebody_at - (self._stopped_at or 0.0) >= _RINGS
        a_word = 0 < words <= _A_FEW or (sentence.brief and (words > 0 or spoke_on))
        if verdict.call:
            # Its name and nothing else: it is silent, and hears what is wanted instead.
            self._show(called=True)
            self._quit_turn()
            self._invited = True
            self._again()
        elif stopped and not verdict.void and a_word:
            # A word or two over a voice that speaks: it may have been a “stop” that the hearing does not know.
            self._quit_turn()
            self._again(_ANSWER_WITHIN if self.view.asking else None)
        elif stopped:
            self._fooled += verdict.why == _ITS_OWN
            self._others = self._others or not verdict.void
            self._recorder.note("goes on")
            self._stopped_at, self._session = None, None
            self._went_on += 1
            self._change(Mode.SPEAKING, heard=sentence.shown[0])
            self._goes_on.set()
        return True

    # -- listening ----------------------------------------------------------------------------

    async def _listen(self, block: Pcm, now: float) -> None:
        if self._session is None:
            self._session = await self._new_session()
        self._show_level(block)
        session = self._session
        change, finished = await asyncio.to_thread(session.feed, block.tobytes())
        if self._session is not session or self.view.mode not in _HEARS:
            return  # the conversation moved on while this block was looked at
        if change:
            self._speaks(now)
        answer = False
        if self._greet_at and now >= self._greet_at:
            # The patience is over. A quiet room after the name, or after the name and one short word, is answered.
            brief = session.after <= _A_WORD
            if self._sentence and self._sentence.heard:
                self._greet_at = 0.0  # it has been read already, and is finished in a moment
            elif brief and (session.rings or not session.talking):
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
            before = self._sentence.parts if self._sentence else []
            self._drop()
            more = session.after > _NAME_ONLY
            heard = [*before, *finished, *await asyncio.to_thread(session.flush)] if more else []
            self._change(Mode.THINKING)
            self._begin(self._greet(np.concatenate(heard) if heard else None))
            return
        if finished:
            self._add(finished, now - session.quiet)
        elif (since := self._stopped_at) is not None and not (self._sentence and self._sentence.parts):
            if change is False or (not session.talking and now - since > _NOBODY):
                # Too short for a sentence, and yet it may be a word: “stop”.
                self._add([session.lately(now - since + _KEPT * _BLOCK_SECONDS)], now - session.quiet)
        elif change is False:
            self._was_nothing(now)
        elif self._sentence:
            self._take_turn(now)
        elif self.view.mode is Mode.LISTENING and not self._greet_at and not self._greeting_due:
            if self._watching and now - self._spoke_at > _SAME and not self.view.asking:
                # It was called away from its work and then nothing was asked of it. It goes back to it.
                self._change(Mode.THINKING)
                self._begin(self._go_on())
            elif now >= self._until:
                await self._sleep()
            else:
                await self._rest_models(now)

    @property
    def _waits(self) -> bool:
        """Whether nothing is being said to it, or by it."""
        return self.view.mode in {Mode.LISTENING, Mode.THINKING} and self._sentence is None

    @property
    def _idle(self) -> Mode:
        """What NEXUS does while nobody speaks: it works on what it was asked, or listens."""
        return Mode.THINKING if self._turn and not self._turn.done() else Mode.LISTENING

    def _speaks(self, now: float) -> None:
        """Somebody begins to speak, or goes on after a pause."""
        self._stop_weighing()
        self._spoke_at = now
        if self._sentence is None:
            self._sentence = (self._other_half(now) if self._stopped_at is None else None) or self._new(now)
        self._change(Mode.HEARING)
        # After a rest, the large models are read while the user is still speaking.
        self._warm_soon()

    def _new(self, began: float) -> Sentence:
        return Sentence(began=began, shown=(self.view.heard, self.view.said), over=self._stopped_at is not None)

    def _other_half(self, now: float) -> Sentence | None:
        """The sentence that was taken a moment ago, if it is only now being finished.

        What it had begun must have changed nothing yet: “what is the weather”, and then “in Rabat” is one question.
        After “open Chrome”, which is done at once, what follows is the next order.
        """
        before = self._taken
        if before is None or now - before.took > _SAME or self._idle is not Mode.THINKING:
            return None
        if (plan := _plan_of(before.reply)) and not self._operator.untouched(plan):
            return None
        parts, read = list(before.parts), before.heard.text if before.heard else ""
        return Sentence(
            before.began,
            parts,
            old=len(parts),
            instead_of=before.reply,
            shown=before.shown,
            before=(len(parts), read),
        )

    def _was_nothing(self, now: float) -> None:
        """A sound too short to be a word. What was said before it still waits for its end."""
        sentence = self._sentence
        if sentence and len(sentence.parts) > sentence.old:
            if sentence.heard is None:
                self._weigh_soon(sentence)
            return
        self._sentence = None
        self._until = max(self._until, now + 3)
        self._change(self._idle)

    def _add(self, sounds: list[Wave], ended: float) -> None:
        """Something was said, and there is a pause. It is read now, and nothing is decided by it yet."""
        sentence = self._sentence = self._sentence or self._new(self._spoke_at)
        if sentence.heard:
            sentence.before = len(sentence.parts), sentence.heard.text
        sentence.parts += sounds
        sentence.ended, sentence.heard, sentence.wait = ended, None, float("inf")
        self._change(Mode.HEARING)
        self._weigh_soon(sentence)

    def _weigh_soon(self, sentence: Sentence) -> None:
        self._stop_weighing()
        self._weighing = asyncio.create_task(self._weigh(sentence), name="reading a sentence")

    def _stop_weighing(self) -> None:
        weighing, self._weighing = self._weighing, None
        if weighing and weighing is not asyncio.current_task():
            weighing.cancel()

    def _drop(self) -> None:
        """Forget what was being said: NEXUS was called, sent to rest, or closed its microphone."""
        self._stop_weighing()
        self._sentence = self._taken = None

    async def _weigh(self, sentence: Sentence) -> None:
        """Read what was said so far, and find out how long to wait for more of it."""
        reading = self._clock()
        try:
            if sentence.over and len(sentence.parts) > 1:
                await self._leave_out_its_own(sentence)
            samples = np.concatenate(sentence.parts)
            chance = await self._engine.ending(samples)
            heard = await self._engine.transcribe(samples, self._name if self._greeting_due else "")
            if len(sentence.parts) > 1:
                heard = await self._to_its_end(sentence, heard)
        except VoiceError as error:
            async with self._gate:
                if self._weighing is asyncio.current_task():
                    self._drop()
                    self._change(Mode.LISTENING, problem=str(error))
                    self._again()
            return
        async with self._gate:
            if self._weighing is not asyncio.current_task() or self._sentence is not sentence:
                return  # the user went on, or NEXUS was called
            self._weighing = None
            if sentence.old and (word := _ends_with(heard.text, sentence.parts[sentence.old :])):
                # “…, stop” is no other half of the order it follows.
                sentence.parts, sentence.old, sentence.instead_of = sentence.parts[sentence.old :], 0, None
                sentence.before = 0, ""
                heard = replace(heard, text=word)
            sentence.heard, sentence.chance = heard, chance
            sentence.read_ms = round(1000 * (self._clock() - reading))
            verdict = self._judge(sentence)
            # Where NEXUS stopped for nothing it goes on at once.
            useless = self._stopped_at is not None and not verdict.to_nexus
            sentence.wait = AT_ONCE if useless else self._wait_for(verdict, heard.text, chance)
            if verdict.to_nexus and verdict.order:
                # The words are on the screen while they are being said, so that a missing one is seen.
                self._change(self.view.mode, heard=verdict.order, said="")
            self._take_turn(self._clock())

    async def _leave_out_its_own(self, sentence: Sentence) -> None:
        """NEXUS fell silent for its own voice, and somebody spoke right after. The first part is none of theirs: with it in
        front, what they said was taken for more of its own words, and passed over."""
        first = sentence.parts[0]
        text = (await self._engine.transcribe(first)).text
        if text and self._its_own(text, sentence.began, over=True):
            sentence.parts, sentence.before = sentence.parts[1:], (0, "")
            sentence.began += len(first) / RATE

    async def _to_its_end(self, sentence: Sentence, heard: Understood) -> Understood:
        """After a pause the hearing sometimes writes nothing any more, in one of twenty sentences here. Then the part after
        it is read by itself."""
        count, before = sentence.before
        if count and len(heard.text.split()) > len(before.split()):
            return heard
        rest = await self._engine.transcribe(np.concatenate(sentence.parts[count or -1 :]))
        if not rest.text or fuzz.partial_ratio(rest.text.casefold(), heard.text.casefold()) >= _THE_SAME:
            return heard
        return replace(heard, text=f"{heard.text} {rest.text}") if heard.text else rest

    def _judge(self, sentence: Sentence) -> Verdict:
        """Whether this was said to NEXUS: it called it by its name, or it was the first thing after a call, or it is
        an order, a question or a request while NEXUS listens on, from the voice that talks with it."""
        assert sentence.heard is not None
        text, called, last = addressed(sentence.heard.text)
        named = called == "yes"
        order = without_done(text if named else sentence.heard.text)[0]
        # The detector heard its name just now: a call from rest, or the name in this sentence.
        due = self._greeting_due or self._called_at >= sentence.began - 1
        word = command_of(order)
        if (last or (due and not named)) and word is None and len(order.split()) <= 2 and not self._engine.reads(order):
            # With the name, a word or two that mean nothing are the end of it, “…vis”, or “hey” written another way.
            order = ""
        if not order or word == "wake":
            # A cough, a door: nothing was asked. Its name and nothing more, or “wake up”: that is a call, and a
            # call is answered, also in a conversation that was open already.
            if due or named or word == "wake":
                return Verdict(True, "its name, and nothing else", call=True)
            return Verdict(False, "no words")
        over = sentence.over
        # A word that ends something counts over its voice also when NEXUS has just said it: nobody shall say “stop” in
        # vain. Unless it is what one of its own sentences begins with: “Nothing was running.” came back as “Nothing.”,
        # which is a word for going to rest, and NEXUS went to rest in the middle of its answer.
        ends = over and word in _ENDS and not self._opens_its_own(order)
        # “Playing it now”, cut off and come back, was written down as “Playing”, and became “Play it”.
        ways = (order, sentence.heard.written)
        if any(self._its_own(way, sentence.began, over) for way in ways) and not ends:
            return Verdict(False, _ITS_OWN, void=True)
        if word == "yes" and over and self._to_nothing(sentence):
            return Verdict(False, "a yes, and nothing was asked yet", void=True)
        if (over and word in _ENDS) or sends_away(order):
            # Said softly, from across the room, or long after the last order: whoever sends it to sleep is obeyed. A
            # television that says good night costs a call, and nothing more.
            return Verdict(True, "a word that ends something", order, word)
        soon = over or sentence.began <= self._meant_until
        invited = self._invited and (due or soon)
        known = "a word it knows" if word is not None else self._operator.meant(order, self.view.conversation)
        faint = self._level is not None and loudness(sentence.parts[-1]) < self._level - _FAINT
        if named or invited or (sentence.old and not faint):
            why = "its name" if named else "the first thing after a call" if invited else "the other half of a sentence"
            return Verdict(True, why, order, word)
        if self._asks and not known and self.view.asking is None and soon and not faint and self._by_form < _BY_FORM:
            return Verdict(True, "an answer to its question", order, by_form=True)
        # Not its name, not the first thing after a call. The emergency stop is obeyed whenever it is heard, however
        # long ago the last word for NEXUS was. Anything else that is neither an order it knows nor a question or a
        # request said while it listens on was said in the room, not to NEXUS.
        by_form = known == "a question"
        if by_form and over and sentence.brief:
            # “7bess” over a voice that speaks is read as “Have this?”. Nobody asks a question in half a second.
            return Verdict(False, "too short for a question")
        if not (known and (soon or word == "halt")) or (by_form and self._by_form >= _BY_FORM):
            return Verdict(False, "no name, and not said to it")
        if word != "halt" and faint:
            return Verdict(False, "from further away than the one who talks with it")
        why = "an answer to its question" if self.view.asking else f"{known}, while it listens on"
        return Verdict(True, why, order, word, by_form=by_form)

    def _wait_for(self, verdict: Verdict, text: str, chance: float | None) -> float:
        """The silence after which this is finished. A word for NEXUS itself needs none, and neither does its name."""
        if not verdict.order or verdict.word is not None or without_done(text)[1]:
            return AT_ONCE
        order = verdict.order
        return patience(chance, order, self._engine.reads(order), self._engine.begun(order))

    def _take_turn(self, now: float) -> None:
        """The silence has been long enough: what was said is finished, and NEXUS takes its turn."""
        sentence, session = self._sentence, self._session
        if sentence is None or sentence.heard is None or session is None or session.talking:
            return
        if session.quiet < sentence.wait:
            return
        self._sentence = None
        self._decide(sentence, now)

    # -- waking and resting -------------------------------------------------------------------

    async def wake(self, by: By, phrase: str = "", greet: bool = True) -> None:
        """Called by hand: from the window, the shortcut or the icon near the clock."""
        async with self._gate:
            await self._wake(by, phrase, greet)

    async def _wake(
        self, by: By, phrase: str = "", greet: bool = True, before: Sequence[Pcm] | None = None, since: int = 0
    ) -> None:
        """Called: show the interface, be ready to hear, and greet if nothing follows.

        A call that had to be read is known to be one about a second later. `before` is the sound of it and of what came with
        it, and so many of its last blocks came `since`: a short order may be in them, from its first word to its last."""
        voice = self._settings.current.voice
        if not voice.microphone:
            raise VoiceError("The microphone is off. Turn it on in Settings.")
        now = self._clock()
        # The last sounds of the room are the name and what follows it. While NEXUS spoke or thought, none were kept.
        # The name is said into a silence or into a conversation, and what was kept is no older than either.
        if before is None:
            before = list(self._recent)[-_KEPT:] if by == "phrase" else []
        if by == "phrase" and before:
            self._as_heard = loudness(np.concatenate(before).astype(np.float32) / np.float32(32768))
        self._recent.clear()
        self._unheard.clear()
        self._quit_turn()
        self._stop_reading()
        self._drop()
        if by in {"phrase", "claps"}:
            # Every call is answered where the user can see it, and not only the first one of a conversation.
            self._show(called=True)
            self._recorder.clip()
        # What is said goes on where the talk was, spoken or typed, also after NEXUS was started again. Somebody who
        # comes back after half a day begins a new one.
        self.view.conversation = self._operator.thread(_SAME_TALK)
        self._session = None
        await self._open_microphone(Mode.LISTENING)
        if self.view.mode is not Mode.LISTENING:
            return
        self._last_word = self._spoke_at = now
        if by in {"phrase", "claps"}:
            self._called_at = now
        self._change(Mode.LISTENING, by=by, phrase=phrase, heard="", said="", asking=self.view.asking, problem="")
        ears = self._hears
        if not (greet and ears and self._greets_aloud):
            # Nothing else is about to say that the call was heard. Where a voice answers it, the room is left
            # quiet instead: a chime in the microphone would be taken for the next word of the user.
            self._chime(chimes.WAKE)
        self._until = self._meant_until = now + 2 + _OPEN
        self._invited = True
        if not ears:
            self._begin(self._explain_ears())
            return
        self._greet_at = now + _PATIENCE if greet and voice.greeting else 0.0
        self._greeting_due = bool(self._greet_at)
        self._warm_soon()
        for block in before[: len(before) - since]:
            await self._listen(block, now)
        if self._session and self.view.mode in {Mode.LISTENING, Mode.HEARING}:
            self._session.mark()
        for block in before[len(before) - since :]:
            await self._listen(block, now)
        if self._greet_at:
            # The patience began with the call.
            self._greet_at -= since * _BLOCK_SECONDS

    def _warm_soon(self) -> None:
        self._hurry(True)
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
        who, name = self._engine.who(language.value), self._settings.current.interface.name
        wanted = (language, name, who, voice.speed, self._part_of_day())
        if wanted == self._made or (self._making and not self._making.done()):
            return
        self._made = wanted
        self._making = asyncio.create_task(self._make(language, wanted[-1]), name="voice ready")

    async def _make(self, language: Language, part: str) -> None:
        # The memory the voice takes for this is given back like after any conversation.
        if not self._awake and self._clock() - self._last_word > _REST:
            self._last_word = self._clock()
        try:
            openings = [self._greeting(language, opening) for opening in _OPENINGS]
            # What is said first after an order, so that nothing has to be made before it is heard.
            for text in (*openings, self._greeting(language, part), say("done_plain", language)):
                if self._awake:
                    self._made = ()  # a conversation began: its own words come first, and the rest is made later
                    return
                for piece, _ in pieces(text):
                    await self._engine.prepare(piece, language.value)
        except Exception:
            self._made = ()
            log.exception("The answers to a call could not be made ahead")

    def _show(self, called: bool = False) -> None:
        """A window over whatever the user is doing: NEXUS was called, has taken an order, or speaks.

        Who chose the whole window gets it with the call. It takes the place of what is there, so an order or an answer
        alone does not bring it back over the program that was just opened: the small one comes `aside`.
        """
        if self._clock() - self._shown_at >= 1:
            # Asked for once: the greeting that follows a call would otherwise ask for it a second time.
            self._shown_at = self._clock()
            view = "overlay" if not self._whole else "full" if called else "aside"
            self._shell.summon(view)
            self._recorder.note("summon", view=view)

    @property
    def _whole(self) -> bool:
        return self._settings.current.voice.shows == "full"

    async def sleep(self, away: bool = False) -> None:
        """The conversation is over, by a word or by hand. NEXUS waits for its name again. Told to turn off or to go
        `away`, it closes its windows as well."""
        async with self._gate:
            await self._sleep(away, asked=True)

    async def _sleep(self, away: bool = False, asked: bool = False) -> None:
        was = self._awake
        self._quit_turn()
        self._stop_reading()
        self._drop()
        self._session, self._greet_at, self._greeting_due = None, 0.0, False
        self._staying, self._watching, self._invited, self._asks, self._level = False, [], False, False, None
        self.view.asking = None
        for detector in (self._listener, self._claps):
            if detector:
                detector.forget()
        if was:
            self._chime(chimes.SLEEP)
            self._last_word = self._clock()
            self._shell.dismiss(away, asked)
        if self._stays_open:
            await self._open_microphone(Mode.SLEEPING)
        else:
            self._shut()
            self._change(Mode.OFF, microphone=False)

    def hush(self) -> None:
        """Interrupted by hand: be silent, and hear what the user wants instead."""
        if self.view.mode is Mode.SPEAKING or self._stopped_at is not None:
            self._quit_turn()
            self._drop()
            self._again()

    def _again(self, seconds: float | None = None) -> None:
        """Listen for what follows, without the wake phrase."""
        now = self._clock()
        # A question of NEXUS stays open at least as long as it takes to think about it. Told to keep listening, it
        # does that for minutes.
        self._until = self._meant_until = now + max(seconds or 0.0, _STAY if self._staying else _OPEN)
        self._last_word, self._stopped_at = now, None
        self._goes_on.set()
        if self._sentence is not None:
            return  # the user is already saying the next thing, and is heard to the end of it
        self._session = None
        self._change(Mode.LISTENING)
        self._hear_on()

    def _hear_on(self) -> None:
        """NEXUS falls silent while somebody speaks beside it. They began before it had come to its end, as people do, and
        nothing of what they say is lost."""
        beside, since, self._beside = self._beside, self._beside_at, None
        if beside and self._sentence is None and (since is not None or beside.talking):
            now = self._spoke_at = self._clock()
            self._session = beside
            self._sentence = Sentence(since or now, shown=(self.view.heard, self.view.said), over=True)
            self._change(Mode.HEARING)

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
        beside, self._reading_beside = self._reading_beside, None
        for task in (turn, beside):
            if task and task is not asyncio.current_task() and not task.done():
                task.cancel()
        self._stopped_at, self._beside, self._between, self._went_on, self._others = None, None, None, 0, False
        self._goes_on.set()
        self._quit_lesson()

    async def _remind(self, note: dict[str, Any]) -> None:
        """NEXUS comes up by itself, because the user asked to be told at this moment.

        Nobody may be in the room, so it does not listen afterwards. The small window stays until it can be read.
        """
        text, language = note["title"], language_of(note["title"])
        if note["kind"] == "reminder" and not is_complete(text):
            text = say("remind.due", language, text=text)
        if not self._aloud:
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
        async with self._gate:
            await self._sleep()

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
        await self._go_on()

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

    def _decide(self, sentence: Sentence, now: float) -> None:
        """What was said is finished. An order for NEXUS begins a turn. Anything else changes nothing: it is not
        answered, not shown and not kept, and it does not make the conversation longer."""
        heard = sentence.heard
        assert heard is not None
        self._stop_reading()
        verdict = self._judge(sentence)
        self._recorder.note(
            "heard",
            seconds=round(sum(len(part) for part in sentence.parts) / RATE, 2),
            read_ms=sentence.read_ms,
            waited_ms=round(1000 * (now - sentence.ended)),
            pieces=len(sentence.parts),
            cpu=self._recorder.busy(),
            chance=None if sentence.chance is None else round(sentence.chance, 2),
            language=heard.language,
            **self._recorder.said(heard.text),
        )
        due, self._greeting_due = self._greeting_due, False
        did = f"word: {verdict.word}" if verdict.word else "order"
        if verdict.call:
            did = "listening" if sentence.over else "greeting"
        self._recorder.note(
            "decision", to_nexus=verdict.to_nexus, why=verdict.why, did=did if verdict.to_nexus else "nothing"
        )
        if sentence.over and self._decide_over(sentence, verdict):
            return
        if not verdict.to_nexus:
            heard_before, said_before = sentence.shown
            self._change(self._idle, heard=heard_before, said=said_before)
            return
        if verdict.call:
            if not due:
                self._show(called=True)
            if self._idle is Mode.THINKING:
                # It is at work and hears. The work goes on, and it says that it does.
                self._nudged = True
                self._change(Mode.THINKING)
            else:
                self._begin(self._greet())
            return
        self._invited, self._asks, self._by_form = False, False, self._by_form + 1 if verdict.by_form else 0
        loud = loudness(sentence.parts[-1])
        self._level = loud if self._level is None or not verdict.by_form else max(loud, self._level - 3)
        self._as_heard = loud
        # What was asked may still be going on. “Louder” was all of it.
        self._taken, sentence.took = None if verdict.word else sentence, now
        self._begin(self._act(verdict.order, heard.language, verdict.word, sentence))

    def _its_own(self, order: str, began: float, over: bool = False) -> bool:
        """Whether NEXUS said this itself a moment ago, and it came back through the room. What began when the room was
        quiet again cannot be that. Said `over` its voice, one word is enough: no yes may come from its own mouth."""
        now, heard = self._clock(), in_figures(order)
        if not over and (began > self._quiet_at + _OVER or len(order) < 12):
            return False
        said_lately = [said for at, said in self._voiced if now - at <= _OWN_WORDS]
        lately = [*said_lately, *(_WAS_DONE.sub("", said) for said in said_lately)]
        if len(heard) < 12:
            words = heard.strip(" .!?,")
            if not words:
                return False
            # It fell silent in the middle of a word: “Here is an” was “Here is NEW YEAR MIX”, and “Download” “Downloads”.
            begins = len(words.split()) > 2 and any(fuzz.ratio(words, said[: len(words) + 1]) >= 80 for said in lately)
            ends = "" if len(words) >= _HALF_A_WORD else r"\b"
            # “It it is”: a piece of its voice that came back in two halves, “It is in the cart”.
            each = set(words.split())
            pieces = len(each) > 1 and any(each <= set(re.findall(r"\w+", said)) for said in lately)
            return begins or pieces or any(re.search(rf"\b{re.escape(words)}{ends}", said) for said in lately)
        return any(fuzz.partial_ratio(heard, said) >= 85 for said in lately)

    def _opens_its_own(self, order: str) -> bool:
        """Whether one of the sentences NEXUS has just said begins with these words."""
        now, heard = self._clock(), in_figures(order).strip(" .!?,").casefold()
        lately = [said.lstrip().casefold() for at, said in self._voiced if now - at <= _OWN_WORDS]
        return bool(heard) and any(said.startswith(heard) for said in lately)

    def _to_nothing(self, yes: Sentence) -> bool:
        """Whether a yes came over an answer that asks nothing, or before NEXUS had said what it asks for. Nobody can have
        allowed that. “Yeah” is what people say while they listen, and on a busy computer the first sound of “The page…”,
        come back, was read so, and became a request."""
        if not (self.view.asking or self._asks):
            return True
        if self._said is None:
            return False
        rest = (len(self._said[0]) - len(yes.shown[1])) * _A_LETTER
        return self._over_at - yes.began + rest > _SHALL_I

    async def _act(self, order: str, language: str, word: Word | None, sentence: Sentence | None = None) -> None:
        """An order, or a word for NEXUS itself, that was heard and was meant for it."""
        if sentence:
            self._told(_plan_of(sentence.instead_of))  # the whole sentence is answered, and not this half of it
        self._last_wake = self._last_word = self._clock()
        self._held_until, self._nudged, self._rests = 0.0, False, ""
        self._change(Mode.THINKING, heard=order, language=language, said="")
        if word not in {"sleep", "away"}:
            self._show()
        asking, self.view.asking = self.view.asking, None
        if asking and word in {"yes", "no", "stop"} and (plan := self._runner.find(asking)):
            if word != "yes":
                await self._runner.cancel(plan.id)
            await self._see_through(plan.id, allowed=word == "yes")
        elif word in {"sleep", "away"}:
            # The whole window came with the call, so it goes with the word.
            await self.sleep(away=word == "away" or self._whole)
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
        elif word == "stop" and self._operator.takes_back(order, self.view.conversation):
            await self._order(order, sentence)
        elif word is not None and word not in {"yes", "no"}:
            await self._obey(word)
        else:
            await self._order(order, sentence)
        await self._go_on()

    async def _go_on(self) -> None:
        """Something was said while NEXUS worked, and the work went on. Its end is still to be told. Then it listens."""
        while self._watching and not self.view.asking:
            await self._see_through(self._watching[0], announced=True)
        rests, self._rests = self._rests, ""
        if rests and not self.view.asking:
            await self.sleep(away=rests == "away")
            return
        self._again(_ANSWER_WITHIN if self.view.asking else None)

    async def _obey(self, word: Word) -> None:
        """What is said to NEXUS itself and needs no plan: be quiet, stay, say it again, speak another way."""
        language, voice = self._language, self._settings.current.voice
        if word == "quiet":
            # It already is. What it has to say waits for the next sentence, or for a few seconds.
            self._held_until = self._clock() + _YIELDS
            return
        if word == "stop":
            stopped = [await self._runner.cancel(plan.id) for plan in self._runner.active]
            self._watching = []
            if not any(stopped):
                return
            text = say("cancelled", language, done="").strip()
        elif word == "halt":
            plans, programs = await self._operator.halt()
            self._watching = []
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

    async def _order(self, text: str, sentence: Sentence | None = None) -> None:
        instead_of = sentence.instead_of if sentence else None
        reply = await self._operator.submit(text, self.view.conversation, "voice", instead_of=instead_of)
        self.view.conversation = reply.conversation
        if sentence:
            sentence.reply = reply
        language = Language(reply.message["language"])
        self._recorder.note("reply", plan=reply.plan is not None, letters=len(reply.message["text"]))
        if reply.plan is None:
            await self._speak(reply.message["text"], language, keep=True)
        else:
            await self._see_through(str(reply.plan["id"]))

    async def _see_through(self, id: str, allowed: bool = False, announced: bool = False) -> None:
        """Follow a plan to its end, or to the question only the user can answer.

        It is not said that the work begins: the core shows it. Only work that takes long without a word is said to
        be still going on, once."""
        if id not in self._watching:
            self._watching.append(id)
        started, announced, told, language = self._clock(), allowed or announced, 0, self._language
        while plan := self._runner.find(id):
            language = plan.language
            waiting = [step for step in plan.steps if step.state is StepState.WAITING]
            if waiting and allowed:
                if not self._allow(plan):
                    self._told(id)  # the screen has it now
                    await self._speak(say("wake.on_screen", plan.language, step=waiting[0].title), plan.language)
                    return
            elif waiting:
                steps = [step for step in plan.steps if step.decision == "ask" and step.state in _TO_COME]
                self._told(id)
                self.view.asking = plan.id
                aloud = self._settings.current.trust != "ask"
                await self._speak(question(steps, plan.language, aloud), plan.language, keep=True)
                return
            elif any(self._operator.telling(id)[told:]):
                announced = True
                told, over = await self._tell(id, plan.language, told)
                if over:
                    return
                if id not in self._watching:
                    self._watching.append(id)
                self._thinks()
            elif self._nudged or (not announced and self._clock() - started > _WITHOUT_A_WORD):
                announced, self._nudged = True, False
                await self._speak(say(next(self._still), plan.language), plan.language)
                self._thinks()
            await asyncio.sleep(0.08)
        if id in self._watching and any(self._operator.telling(id)[told:]):
            # It was whole before anybody looked.
            _, over = await self._tell(id, language, told)
            if over:
                return
        for _ in range(40):  # the last words are written just after the last step
            if done := self._operator.finished(id):
                await self._speak(done.reply, done.language, keep=True, about=id)
                break
            await asyncio.sleep(0.05)
        self._told(id)

    def _told(self, id: str) -> None:
        """The end of this plan is being told, or the screen has it. Whoever interrupts it now has heard enough."""
        if id in self._watching:
            self._watching.remove(id)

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

        await self._say(words(), language, keep=True, about=id)
        return told, over

    def _allow(self, plan: Plan) -> bool:
        """What a spoken yes may allow. A change needs a click, unless the user chose to be asked less."""
        for step in plan.steps:
            if step.decision == "ask" and step.state in _TO_COME and not step.allowed:
                # What was asked aloud is what the yes is for: one step, or the changes of a whole task in one place.
                choice: Choice = "task" if step.within else "once"
                try:
                    self._runner.answer(
                        plan.id, step.id, Approval(choice=choice, fingerprint=step.fingerprint, channel="voice")
                    )
                except Mismatch:
                    if step.state is StepState.WAITING:
                        return False
        return True

    # -- speaking -----------------------------------------------------------------------------

    async def _speak(self, text: str, language: Language, keep: bool = False, about: str = "") -> None:
        async def words() -> AsyncIterator[str]:
            yield text

        await self._say(words(), language, keep, about)

    def _thinks(self, **changes: Any) -> None:
        """At work, and nothing to say yet. Whoever is speaking meanwhile is seen to be heard."""
        self._change(self.view.mode if self.view.mode is Mode.HEARING else Mode.THINKING, **changes)
        self._hear_on()

    def _in_pieces(self, text: str, language: str, first: bool) -> list[tuple[str, int]]:
        """What is made at a time. Nobody hears anything before the first piece is there, so where the voice is slow that is a
        short one. When a sentence such as “Done.” is there as sound already, it is heard while the rest is made."""
        room = self._engine.room(language)
        if not first:
            return pieces(text, min(2 * room, _MOST))
        begins = _STOP.split(text.strip(), maxsplit=1)[0]
        if begins == text.strip() or not self._engine.ready(begins, language):
            return pieces(text, room)
        at = text.index(begins) + len(begins)
        return [(begins, at), *((piece, at + end) for piece, end in pieces(text[at:], room))]

    async def _say(self, words: AsyncIterator[str], language: Language, keep: bool = False, about: str = "") -> None:
        """Say it as it comes, and show each piece when it is heard: the words do not run ahead of the voice. `about` is
        the plan whose end this tells: it counts as told from the first sound."""
        self._show()
        if not self._aloud:
            # The answer is on the screen. Give the user a moment to read it.
            text = " ".join([part async for part in words])
            self._told(about)
            self._remember(text, language, keep)
            self._change(Mode.SPEAKING, said=text, language=language.value)
            await asyncio.sleep(min(3.0, 0.6 + len(text) / 60))
            return
        # Until its first sound NEXUS is still thinking, and a second call does not start it over.
        self._thinks(said="")
        self._settling = True
        ready: asyncio.Queue[tuple[str, Coming] | Exception | None] = asyncio.Queue(maxsize=2)
        text = ""

        async def prepare() -> None:
            nonlocal text
            failed: Exception | None = None
            try:
                async for part in words:
                    before, text = text, f"{text} {part}".strip()
                    self._remember(text, language, keep)
                    # Of an answer that is still being written, only the first sentence is waited for.
                    for piece, end in self._in_pieces(part, language.value, first=not before):
                        sound = Coming()
                        await ready.put((f"{before} {part[:end]}".strip(), sound))
                        try:
                            async with contextlib.aclosing(self._engine.say(piece, language.value)) as parts:
                                async for samples, rate in parts:
                                    sound.add(samples, rate)
                        finally:
                            sound.end()
            except (VoiceError, SoundError) as error:
                failed = error
            await ready.put(failed)

        preparing = asyncio.create_task(prepare(), name="speech")
        whole = False
        try:
            while (made := await ready.get()) is not None:
                if isinstance(made, Exception):
                    raise made
                shown, sound = made
                if not await sound.begun():
                    continue  # why there is none comes next
                await self._my_turn()
                self._told(about)
                await self._play(sound, shown, language)
            whole = True
        except SoundError as error:
            log.warning("%s", error)
        finally:
            self._settling = False
            preparing.cancel()
            task = asyncio.current_task()
            if not whole and not (task and task.cancelling()):
                # The voice failed. The answer is not lost with it: all of it is on the screen.
                self._change(Mode.SPEAKING, said=text, language=language.value)

    async def _my_turn(self) -> None:
        """Nobody is spoken over. While the user speaks, is still finishing a sentence, or has just said “wait”, the
        answer waits. Not for ever: a room with a television in it is never silent."""
        await self._goes_on.wait()  # somebody spoke between two sentences, and what that was is being read
        until = time.monotonic() + _YIELDS
        while (self._sentence is not None or self._clock() < self._held_until) and time.monotonic() < until:
            self._settling = False  # a call counts while it waits
            await asyncio.sleep(0.03)
        self._drop()
        self._session = None  # from here on it hears over its own voice

    def _remember(self, text: str, language: Language, keep: bool) -> None:
        """What it says, for its own echo, and an answer for “repeat that”."""
        if keep:
            self._said = (text, language)
        self._asks = asks_back(text)
        self._voiced.append((self._clock(), in_figures(text)))

    async def _play(self, sound: Coming, said: str, language: Language) -> None:
        """One piece, and the words up to its end, shown at the moment its sound begins. What is still being made is heard
        right behind what is there. When somebody speaks over it, it stops, and goes on once it is known that nobody spoke to
        NEXUS."""
        volume, at, playing = self._settings.current.voice.volume, 0, 0

        def over() -> None:
            nonlocal playing
            playing -= 1
            sound.changed.set()

        def done() -> None:
            with contextlib.suppress(RuntimeError):
                self._loop.call_soon_threadsafe(over)

        while at < len(sound.samples) or not sound.whole:
            await self._goes_on.wait()
            self._cut, self._settling = None, False
            handed, rate = at, sound.rate
            try:
                while self._cut is None:
                    sound.changed.clear()
                    if len(part := sound.samples[handed:]):
                        now = self._clock()
                        if handed == at:
                            self._over_at = now
                            self._change(Mode.SPEAKING, said=said, language=language.value)
                            self._recorder.note(
                                "audio",
                                kind_of="speech",
                                seconds=round(len(part) / rate, 2),
                                made_ms=round(1000 * sound.took),
                            )
                        elif not playing:
                            # The computer was slower than it had been a moment ago.
                            self._recorder.note("gap", seconds=round(now - self._over_at, 2))
                        after = max(0.0, self._over_at - now)
                        self._bus.publish(
                            "voice.said",
                            {
                                "seconds": round(len(part) / rate, 2),
                                "levels": envelope(part, rate),
                                "after": round(after, 3),
                            },
                        )
                        self._over_at = now + after + len(part) / rate
                        playing += 1
                        play = self._loudspeaker.play if handed == at else self._loudspeaker.follow
                        play(part, rate, volume, done)
                        handed += len(part)
                    elif sound.whole and not playing:
                        break
                    await sound.changed.wait()
            except asyncio.CancelledError:
                self._loudspeaker.stop()
                self._bus.publish("voice.said", {"seconds": 0, "levels": [], "after": 0})
                raise
            finally:
                self._quiet_at = self._clock()
                if (late := getattr(self._loudspeaker, "waits", 0)) != self._late:
                    self._recorder.note("sound", waited=late - self._late)
                    self._late = late
            if self._cut is None:
                return
            while playing:  # it lets go of each part that it had
                sound.changed.clear()
                await sound.changed.wait()
            heard = handed / rate - max(0.0, self._over_at - self._cut)
            at += back_to(sound.samples[at:], rate, heard - at / rate)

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
        if mode in {Mode.OFF, Mode.SLEEPING}:
            self._unheard.clear()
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

    # -- the voice of its owner ---------------------------------------------------------------

    async def learn(self) -> None:
        """Begin a lesson: three sentences read aloud, and NEXUS knows whose voice it is."""
        if not self._settings.current.voice.microphone:
            raise VoiceError("The microphone is off. Turn it on in Settings.")
        if not self._hears:
            raise VoiceError("Hearing is not installed. Get it in Settings, under Voice.")
        async with self._gate:
            if self.view.lesson or self.trial:
                return
            self._quit_turn()
            self._stop_reading()
            self._drop()
            self._session = None
            await self._open_microphone(Mode.SLEEPING)
            if not self.view.microphone:
                raise VoiceError(self.view.problem)
            self._change(Mode.SLEEPING, lesson=Lesson())
            self._lesson = asyncio.create_task(self._teach(), name="learning a voice")

    async def unlearn(self) -> None:
        """End a lesson that goes on. Without one, forget the voice: nothing of it stays."""
        async with self._gate:
            if self.view.lesson:
                self._quit_lesson()
                await self._apply()
                return
            self._engine.owner.forget()
            self._change(self.view.mode, knows_you=False)
            await self._apply()

    def _quit_lesson(self) -> None:
        lesson, self._lesson = self._lesson, None
        if lesson and lesson is not asyncio.current_task():
            lesson.cancel()
        if self.view.lesson:
            self._session = None
            self._change(self.view.mode, lesson=None)

    async def _teach(self) -> None:
        owner, problem = self._engine.owner, await self._engine.owner.get()
        prints: list[Numbers] = []
        sentences = owner.sentences(self._calls_in)
        while not problem and len(prints) < len(sentences):
            lesson = Lesson(state="listening", sentence=sentences[len(prints)], step=len(prints) + 1)
            wrong = ""
            for _ in range(_TRIES):
                self._change(self.view.mode, lesson=lesson.model_copy(update={"problem": wrong}))
                self._session = await asyncio.to_thread(self._engine.session, "push")
                try:
                    said = await asyncio.wait_for(self._read_aloud.get(), _SAY_WITHIN)
                except TimeoutError:
                    problem = "Nothing was said for a while, so NEXUS stopped listening for your voice."
                    break
                self._change(self.view.mode, lesson=lesson.model_copy(update={"state": "reading"}))
                heard = await self._engine.transcribe(said)
                found, wrong = await asyncio.to_thread(owner.study, said, addressed(heard.text).name == "yes", prints)
                if found is not None:
                    prints.append(found)
                    break
            else:
                problem = "That did not work. Try again in a quieter moment."
        if not problem:
            owner.keep(prints)
        async with self._gate:
            if self._lesson is not asyncio.current_task():
                return
            self._quit_lesson()
            await self._apply()
            self._change(self.view.mode, knows_you=owner.known, problem=problem)
            self._chime(chimes.SLEEP if problem else chimes.WAKE)

    async def _study(self, block: Pcm) -> None:
        self._show_level(block)
        session = self._session
        if session is None:
            return  # what was said is being compared, or the network for it is on its way
        _, finished = await asyncio.to_thread(session.feed, block.tobytes())
        if finished:
            self._session = None
            self._read_aloud.put_nowait(np.concatenate(finished))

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

    async def _try(self, block: Pcm, now: float) -> None:
        trial = self.trial
        assert trial is not None
        (listener, claps), missed = self._try_tools, trial.missed
        heard = await asyncio.to_thread(listener.hear, block) if listener else None
        heard = heard and await asyncio.to_thread(self._weighed, heard, True)
        sure = heard is not None and heard.sure
        # What may have been a call is read here too, and counted when it was one.
        self._perhaps = None if sure else heard
        self._look_again(block, now)
        clapped = await asyncio.to_thread(self._hears_claps, claps, block) if claps else False
        level = float(20 * np.log10(np.sqrt((block.astype(np.float64) ** 2).mean()) / 32768 + 1e-6))
        trial.seconds = round(trial.seconds + _BLOCK_SECONDS, 2)
        trial.loudest, trial.quietest = round(max(trial.loudest, level), 1), round(min(trial.quietest, level), 1)
        if heard and sure:
            trial.phrases[heard.phrase] = trial.phrases.get(heard.phrase, 0) + 1
        if clapped:
            trial.claps, trial.missed = trial.claps + 1, ""
        elif claps and claps.missed:
            trial.missed = claps.missed[1]
        self._show_level(block)
        if sure or clapped or trial.missed != missed or round(trial.seconds / _BLOCK_SECONDS) % 6 == 0:
            self._bus.publish("voice.trial", trial)


def _ends_with(text: str, late: list[Wave]) -> str:
    """The word that ends something, when it was all that came `late`, after a sentence that had been taken."""
    words = text.split()
    if sum(map(len, late)) < _ONE_WORD * RATE:
        for count in (3, 2, 1):
            if command_of(word := " ".join(words[-count:])) in _ENDS:
                return word
    return ""


def back_to(sound: Wave, rate: int, seconds: float) -> int:
    """Where to go on with a sentence that was stopped after so many seconds, as a number of samples: at the last short
    silence before that, or a little back."""
    stop, size = min(len(sound), max(0, int(seconds * rate))), rate // 50
    begin, end = max(0, stop - int(_PAUSE_WITHIN * rate)), max(0, stop - int(_BACK * rate) // 3)
    rows = sound[begin:end][: (end - begin) // size * size].reshape(-1, size).astype(np.float64)
    quiet = np.flatnonzero(np.sqrt((rows**2).mean(axis=1)) < 0.03 * float(np.abs(sound).max(initial=0.0)))
    return begin + int(quiet[-1]) * size if len(quiet) else max(0, stop - int(_BACK * rate))


def _plan_of(reply: Reply | None) -> str:
    return str(reply.plan["id"]) if reply and reply.plan else ""


_TO_COME = (StepState.PENDING, StepState.WAITING)

# How sure the detector has to be to wake NEXUS by itself. The hearing reads what is below. That for English and French knows
# the name well, and most calls may wait for it. “Wake up Jarvis” need not: it is long, and little else sounds like it. The
# one for Darija knows the name less well, and where none is installed nothing can be read. Chosen in `scripts/wake`.
_SURE = {"hey_jarvis": 0.95, "wake_up_jarvis": 0.85, "fi9_jarvis": 0.9, "hey_nexus": 0.95}
_SURE_WITH = {"darija": 0.85, "": 0.8}
# From here on it may have been a call, and the hearing reads what was said. The second is for the voice it belongs to.
_PERHAPS, _PERHAPS_MINE = 0.2, 0.1


def levels(heads: list[Head], phrases: Sequence[str], hears: str = "european") -> dict[str, float]:
    """From which score on each phrase that is listened for is a call at once. `hears` is the hearing that reads the rest."""
    names = [name for head in heads for name in head.names if name in phrases]
    return {name: _SURE_WITH.get(hears, _SURE[name]) for name in names}


# How much a voice has to be like the owner's to be taken for it, and below what it is somebody else's. In the owner's voice
# a call needs less to be one at once.
_MINE, _ANOTHER, _SURE_OF_MINE = 0.35, 0.25, 0.8


def weighed(heard: Heard, like: float | None, alone: bool = True) -> Heard | None:
    """What else there is to say about something like a call. `like` is how much its voice is that of the owner, None if
    nobody knows. `alone` is whether it was said by itself.

    In the owner's voice less of a likeness to the name is enough, to wake NEXUS and to be read, however often there was
    something to read. In another voice, a guest's or a television's, and in the middle of a sentence, nothing wakes it
    before the hearing has read the name."""
    mine, another = like is not None and like >= _MINE, like is not None and like < _ANOTHER
    if heard.sure or (mine and heard.score >= _SURE_OF_MINE):
        at_once = alone and not another
        return replace(heard, sure=at_once, known=mine or not at_once, early=heard.sure and not at_once)
    return replace(heard, known=mine) if mine or heard.score >= _PERHAPS else None


def stands_alone(past: Sequence[Pcm], voiced: Callable[[Wave, float], float]) -> bool:
    """Whether a call that has just been heard was said by itself. `past` are the last blocks, the call included. `voiced`
    says in how much of the end of a sound somebody speaks, and is asked where it was not quiet before the call."""
    loud = [float(np.sqrt(np.mean(np.square(block, dtype=np.float64)))) for block in past]
    over, time_before, name = (round(seconds / _BLOCK_SECONDS) for seconds in (_IS_OVER, _TIME_BEFORE, _NAME_TAKES))
    before = loud[:-over][-time_before:]
    if not before or max(before) <= max(loud[-name:]) * 10 ** (-_QUIETER / 20):
        return True
    return voiced(np.concatenate(past[:-over]).astype(np.float32) / np.float32(32768), _TIME_BEFORE) < 0.5


def worth_reading(heard: Heard, now: float, read_at: Sequence[float]) -> bool:
    """Whether the hearing reads something like a call. What is hardly like one is read a few times in ten minutes at most:
    a television would ask all day."""
    often = len(read_at) == _LOOKS and now - read_at[0] < _LOOKS_IN
    return heard.known or heard.score >= HALF_SURE or not often


def expected(heard: Heard) -> str:
    """The name that the hearing is told, when the detector was sure of it and only somebody who had been speaking spoke
    against it. The hearing for Darija writes it more often then."""
    return "" if not heard.early else "Nexus" if "nexus" in heard.phrase else "Jarvis"


def question(steps: list[Any], language: Language, aloud: bool = False) -> str:
    """“I need your permission to…”, with the steps by their names. `aloud` says that a spoken yes will do."""
    final = [step for step in steps if step.risk is Risk.DESTRUCTIVE]
    if final and final[0] is steps[0] and not aloud:
        return say("wake.on_screen", language, step=final[0].title)
    if len(steps) == 1 and steps[0].within:
        return say(f"wake.ask_{steps[0].spreads}", language, place=Path(steps[0].within).name)
    if len(steps) == 1 and steps[0].tool == "mail.send":
        letter = steps[0].params
        return say("wake.ask_mail", language, to=letter["to"], text=brief(" ".join(letter["text"].split()), 400))
    titles = [step.title for step in steps[:2]]
    more = len(steps) - len(titles)
    listed = ", ".join(titles) if not more else f"{', '.join(titles)}, +{more}"
    return say("wake.ask", language, steps=listed)


_STOP = re.compile(r"(?<=[.!?…؟])\s+|\n+")
# Where a clause ends: at a comma, and where somebody who says a long sentence takes a breath without one.
_CLAUSE = re.compile(r"(?<=[,;:])\s+|\s+(?=(?:and|but|so|because|while|et|mais|donc|car|parce)\s)")
# In letters, as they are heard. Nobody waits for more than the first piece. While one is heard the next is made, in two
# thirds of the time it lasts where that is slow. So each may be half as long again as the one before it.
_FIRST, _MOST, _ENOUGH = 40, 160, 16


def _aloud(text: str) -> int:
    """How many letters it takes to say this, about: every digit is a word."""
    return len(text) + 4 * sum(map(str.isdigit, text))


def pieces(text: str, room: int = _FIRST) -> list[tuple[str, int]]:
    """What is said at a time, and where it ends in the text: sentences, or the clauses of a long one. `room` is how long
    the first of them should be at most."""
    stops = [*(found.end() for found in _STOP.finditer(text)), len(text)]
    clauses = [found.end() for found in _CLAUSE.finditer(text)]
    cut: list[tuple[str, int]] = []
    begin = 0
    while re.search(r"\w", text[begin:]):
        ahead = [at for at in stops if re.search(r"\w", text[begin:at])]
        fits = [at for at in ahead if _aloud(text[begin:at]) <= room]
        inside = [at for at in clauses if begin + _ENOUGH <= at <= ahead[0] - _ENOUGH]
        short = [at for at in inside if _aloud(text[begin:at]) <= room]
        end = fits[-1] if fits else short[-1] if short else inside[0] if inside else ahead[0]
        said = " ".join(text[begin:end].split())
        # A clause that ends before an “and” would sound like the end of the sentence.
        cut.append((said if end in stops or said[-1] in ",;:" else f"{said},", begin + len(text[begin:end].rstrip())))
        begin, room = end, min(room * 3 // 2, _MOST)
    return [*cut[:-1], (cut[-1][0], len(text))] if cut else []


def unsaid(said: str, answer: str) -> str:
    """What is left to say of an answer. When NEXUS ends it in words of its own, only those sentences are new."""
    if answer.startswith(said):
        return answer[len(said) :].strip()
    return " ".join(sentence for sentence in sentences_of(answer) if sentence not in said)


def loudness(sound: Wave) -> float:
    """How loud somebody speaks, in decibels below the loudest sound there is. The pauses do not count."""
    size = RATE // 50
    frames = sound[: len(sound) - len(sound) % size].reshape(-1, size).astype(np.float64)
    if not len(frames):
        return -90.0
    power = np.sort((frames**2).mean(axis=1))[len(frames) // 2 :]
    return float(10 * np.log10(power.mean() + 1e-9))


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
