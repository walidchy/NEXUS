"""How well somebody is heard who speaks over NEXUS, how soon it stops for them, and what that costs.

    python over.py ways DATA [folder of devices] [windows_echo.exe]
    python over.py nexus DATA <the models folder of an installed NEXUS> [part ...]

DATA is what `gather.py`, `speak.py … over` and `apart.py own` made. In place of it, `ways` also takes the word `tests`:
then the few sounds that come with the tests of NEXUS are used, in pretend rooms only, and nothing has to be fetched.

`ways` compares what takes the voice of NEXUS out of a microphone: nothing, the filter of `nexus.voice.echo` alone, all of
it, WebRTC (`pip install pywebrtc-audio`), and what Windows has (`windows_echo.cpp`). Each gets the same scenes, in
pretend rooms and on recordings of real devices, and behind each the detector of NEXUS listens for its name.

`nexus` is all of NEXUS as it runs, with its real models, in the rooms of `backend/tests/air.py`. Time passes there only
when a block of sound has been heard, so nothing has to be waited for and a slow computer changes nothing. Its parts:

    name     its name, 48 times by as many voices, by how loud NEXUS is in its microphone and how loud the person is
    words    “stop”, “7bess”, “safi”, “wait”: how soon it is silent, and whether it stays so
    itself   ten minutes of its own voice in each of four rooms, and what that costs
    after    its name said right after its last word, while the room still holds its voice
"""

import asyncio
import contextlib
import functools
import gc
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from multiprocessing import Pool
from pathlib import Path
from typing import Any

import numpy as np
from apart import Material, over, pairs, sound_of
from phrases import ANSWERS

from nexus.infrastructure.sound import BLOCK, RATE, Wave
from nexus.voice.echo import BANDS, Echo
from nexus.voice.wake import Ears, Listener, heads
from tests.air import ROOMS, Air, RoomLoudspeaker, RoomMicrophone, SmallLoudspeaker, loudness, other_clock, through
from tests.air import response as answer_of

CALLS = ("hey_jarvis", "wake_up_jarvis", "fi9_jarvis")
PERSON = 0.045  # how loud somebody at arm's length is


# -- one way or another -----------------------------------------------------------------------


class Everything:
    """In the place of `Apart`: keeps all that the filter left."""

    def forget(self) -> None: ...

    def hear(self, seen: Wave) -> tuple[Wave, Wave]:
        return np.ones((len(seen), BANDS.shape[1]), np.float32), np.zeros(len(seen), np.float32)


def by_nexus(far: Wave, mic: Wave, whole: bool = True) -> Wave:
    echo, given, left, chance = Echo(), 0, [], np.random.default_rng(0)
    if not whole:
        echo.__dict__["_tells"] = Everything()
    blocks = np.round(mic * 32767).astype(np.int16)
    for at in range(0, len(blocks) - BLOCK + 1, BLOCK):
        upto = max(given, min(len(far), at + BLOCK + int(chance.integers(0, 320))))
        left.append(echo.clean(blocks[at : at + BLOCK], far[given:upto]).sound)
        given = upto
    return np.concatenate(left).astype(np.float32) / 32768


def by_webrtc(far: Wave, mic: Wave) -> Wave:
    import pywebrtc_audio

    return np.asarray(pywebrtc_audio.EchoCanceller(RATE, 1, 0).process(mic, far), np.float32)


def by_windows(program: Path, far: Wave, mic: Wave) -> Wave:
    """The canceller that comes with Windows is given both sounds as files of plain 16 bit numbers."""
    with tempfile.TemporaryDirectory() as folder:
        names = [str(Path(folder) / name) for name in ("mic", "far", "left")]
        for name, sound in zip(names, (mic, far), strict=False):
            np.round(np.clip(sound, -1, 1) * 32767).astype("<i2").tofile(name)
        subprocess.run([program, *names], check=True, stdout=subprocess.DEVNULL)
        return np.fromfile(names[2], "<i2").astype(np.float32) / 32768


@functools.cache
def _ears() -> tuple[Any, ...]:
    return Ears(), heads()


def called(sound: Wave) -> list[float]:
    """The seconds at which the detector of NEXUS hears its name."""
    ears, known = _ears()
    listener, found = Listener(ears, known, dict.fromkeys(CALLS, 0.8)), []
    blocks = np.round(np.clip(sound, -1, 1) * 32767).astype(np.int16)
    for at in range(0, len(blocks) - BLOCK + 1, BLOCK):
        if (heard := listener.hear(blocks[at : at + BLOCK])) and heard.sure:
            found.append((at + BLOCK) / RATE)
    return found


@functools.cache
def _material(data: Path) -> Material:
    return Material(data)


@functools.cache
def _few() -> dict[str, Wave]:
    """The sounds that come with the tests: NEXUS says a sentence, and another voice of its speech model a few words."""
    with np.load(Path(__file__).resolve().parents[2] / "backend" / "tests" / "sounds" / "voices.npz") as store:
        return {name: store[name].astype(np.float32) / 32768 for name in store.files}


def _in_a_room(chance: np.random.Generator, index: int, far: Wave) -> tuple[Wave, Wave]:
    far = far * 0.9
    bent = other_clock(SmallLoudspeaker(index)(far), float(chance.uniform(-120, 120)))
    late = np.zeros(int(chance.uniform(0.05, 0.28) * RATE), np.float32)
    heard = np.concatenate([late, through(bent, answer_of(ROOMS[index % 4], "laptop"))])[: len(far)]
    hum = chance.normal(0, 10 ** (chance.uniform(-72, -58) / 20), len(far))
    return far, np.asarray(heard / loudness(heard) * 0.063 + hum, np.float32)


def _one_way(job: tuple[Path, str, int, float, Path | None]) -> dict[str, tuple[bool, int, float, float]]:
    """For each way: whether the call was heard, false calls, how much softer its voice is, and what it cost."""
    data, folder, index, louder, program = job
    chance = np.random.default_rng(40_000 + index)
    if data.name == "tests":
        far, back = _in_a_room(
            chance, index, np.roll(np.resize(_few()["nexus"], 10 * RATE), int(chance.integers(RATE * 5)))
        )
        call = _few()["hey_jarvis"]
    else:
        words = _material(data).words
        call = words[int(chance.choice(words.some(lambda row: row["test"] and row["phrase"] == "hey_jarvis")))]
        if folder == "room":
            far, back = _in_a_room(chance, index, _material(data).talk(chance, 10.0, "atlas"))
        else:
            both = pairs(data / folder, "farend_singletalk")
            far, back = (sound_of(path) for path in both[(index * 7 + 3) % len(both)])
            far, back = far[: len(back)], back[: len(far)]
    said = through(call, answer_of(ROOMS[index % 4], "person"))
    mic, at = over(chance, far, back, said, louder)
    ways: dict[str, Callable[[Wave, Wave], Wave]] = {
        "nothing": lambda far, mic: mic,
        "the filter alone": functools.partial(by_nexus, whole=False),
        "the filter and Apart": by_nexus,
        "WebRTC": by_webrtc,
    }
    if program:
        ways["Windows"] = functools.partial(by_windows, program)
    found, first, last = {}, at / RATE, (at + len(said)) / RATE + 0.5
    for name, way in ways.items():
        began = time.process_time()
        with contextlib.suppress(ImportError):
            alone, left = way(far, back), way(far, mic)
            cost = (time.process_time() - began) / 2 / (len(far) / RATE)
            calls = called(left)
            softer = 10 * np.log10(np.mean(back[2 * RATE :] ** 2) / max(1e-12, float(np.mean(alone[2 * RATE :] ** 2))))
            heard = any(first <= one <= last for one in calls)
            found[name] = (heard, sum(not first <= one <= last for one in calls), float(softer), cost)
    return found


def ways(data: Path, folder: str, program: Path | None) -> None:
    with Pool(2) as pool:
        for where in ("room",) if data.name == "tests" else ("room", folder):
            for louder in (0.0, -6.0):
                rows = pool.map(_one_way, [(data, where, index, louder, program) for index in range(96)], 4)
                print(f"{where}, the person {louder:+.0f} dB from what comes back, 96 calls")
                for name in rows[0]:
                    heard, wrong, softer, cost = zip(*(row[name] for row in rows), strict=True)
                    print(
                        f"  {name:21} heard {sum(heard):3d}   false {sum(wrong):2d}   its voice {np.median(softer):5.1f} dB softer"
                        f"   {np.mean(cost) * 100:.2f}% of a core",
                        flush=True,
                    )


# -- all of NEXUS -----------------------------------------------------------------------------


class Timer:
    def __init__(self, at: float, call: Callable[[], None]) -> None:
        self.at, self.call = at, call

    def cancel(self) -> None:
        self.at = float("inf")


class Clock:
    """Its time passes only when it is told to."""

    def __init__(self) -> None:
        self.now, self._timers = 1000.0, []

    def __call__(self) -> float:
        return self.now

    def later(self, seconds: float, call: Callable[[], None]) -> Timer:
        self._timers.append(Timer(self.now + seconds, call))
        return self._timers[-1]

    def tick(self, seconds: float) -> None:
        self.now += seconds
        due = [timer for timer in self._timers if timer.at <= self.now]
        self._timers = [timer for timer in self._timers if self.now < timer.at < float("inf")]
        for timer in due:
            timer.call()


class House:
    """NEXUS in a room, awake or at rest, and somebody who says something at a given moment."""

    def __init__(self, models: Path, room: str, echo: float, seed: int = 5) -> None:
        from nexus.bootstrap import build
        from nexus.voice.assistant import Mode
        from tests.fakes import FakeHands, FakeHost

        self.clock, self.air, self.mode, host = Clock(), Air(room, seed, 1500), Mode, FakeHost()
        self.microphone = RoomMicrophone(self.air)
        self.loudspeaker = RoomLoudspeaker(self.air, echo, seed=seed, later=self.clock.later)
        self.nexus = build(
            Path(tempfile.mkdtemp()),
            host=host,
            hands=FakeHands(),
            applications=host.applications(),
            microphone=self.microphone,  # type: ignore[arg-type]
            loudspeaker=self.loudspeaker,
        )
        self.nexus.downloads.folder = models
        self.assistant = self.nexus.assistant
        self.assistant._clock, self.assistant._silent = self.clock, float("inf")
        self.notes: list[tuple[float, str, dict[str, Any]]] = []
        self.assistant._recorder.note = lambda kind, **more: self.notes.append((self.clock.now, kind, more))  # type: ignore[method-assign]
        self.assistant._recorder.said = lambda text: {"text": text}  # type: ignore[method-assign]
        self.cost = [0.0, 0.0]
        self._watch()

    def _watch(self) -> None:
        """Know when a block has been heard, and what taking its own voice away has cost."""
        heard, clean = self.assistant._hear, self.assistant._echo.clean
        self._heard = asyncio.Event()

        async def hear(block: Any, far: Any) -> None:
            try:
                await heard(block, far)
            finally:
                self._heard.set()

        def cleaned(block: Any, far: Any) -> Any:
            began = time.thread_time()
            left = clean(block, far)
            self.cost[0] += time.thread_time() - began
            self.cost[1] += len(block) / RATE
            return left

        self.assistant._hear, self.assistant._echo.clean = hear, cleaned  # type: ignore[method-assign]

    async def begin(self) -> None:
        self._running = asyncio.create_task(self.assistant.run())
        await asyncio.sleep(0.05)
        voice = {"microphone": True, "wake_word": True, "claps": False}
        self.nexus.bus.publish("settings.changed", self.nexus.settings.update({"voice": voice}))
        while not (self.view.microphone and self.view.mode is self.mode.SLEEPING):
            await asyncio.sleep(0.02)

    async def end(self) -> None:
        self._running.cancel()
        await asyncio.gather(self._running, return_exceptions=True)
        self.nexus.voice.release()
        self.nexus.database.close()
        # Everything in it knows everything else, and it holds its models until it is looked for.
        del self.nexus, self.assistant, self.microphone, self.loudspeaker
        gc.collect()

    @property
    def view(self) -> Any:
        return self.assistant.view

    async def passes(self, seconds: float) -> None:
        for _ in range(round(seconds * RATE / BLOCK)):
            self.clock.tick(BLOCK / RATE)
            self._heard.clear()
            if self.microphone.hear:
                self.microphone.hear(self.air.block())
                await self._heard.wait()
            # What NEXUS reads or prepares takes no time here: the next block waits for it.
            await asyncio.sleep(0)
            while any(task and not task.done() for task in (self.assistant._weighing, self.assistant._reading_beside)):
                await asyncio.sleep(0.001)
            while self.view.mode is self.mode.THINKING or self._makes_the_next():
                await asyncio.sleep(0.001)

    def _makes_the_next(self) -> bool:
        turn = self.assistant._turn
        waits = self.view.mode is self.mode.SPEAKING and not self.loudspeaker.playing
        return waits and turn is not None and not turn.done()

    async def speaks(self, text: str, language: str = "en") -> None:
        """NEXUS says something, as an answer, and listens on after it."""
        from nexus.domain.language.types import Language

        async def answer() -> None:
            await self.assistant._speak(text, Language(language), keep=True)
            self.assistant._again()

        async with self.assistant._gate:
            if self.view.mode is self.mode.SLEEPING:
                await self.assistant._wake("button", "", greet=False)
            # As after the order that this is the answer to.
            self.assistant._invited, self.assistant._held_until = False, 0.0
            self.assistant._begin(answer())
        while self.view.mode is not self.mode.SPEAKING:
            await asyncio.sleep(0.001)

    async def silent(self) -> None:
        """Until NEXUS has nothing more to say, and rests."""
        await self.assistant.sleep()
        await self.passes(1.6)

    def says(self, sound: Wave, louder: float = 1.0) -> float:
        """Somebody speaks from the next block on. Returns the moment at which it begins."""
        self.air.add(self.air.person, sound / loudness(sound) * PERSON * louder, self.air.at)
        return self.clock.now

    def called(self, moment: float) -> bool:
        """Whether NEXUS knows since then that it was called: the detector heard its name, or the hearing read it."""
        told = [more for _, _, more in self.since(moment, "decision", "call")]
        return any(
            ("phrase" in more and more.get("taken")) or str(more.get("why")).startswith("its name") for more in told
        )

    def since(self, moment: float, *kinds: str) -> list[tuple[float, str, dict[str, Any]]]:
        return [note for note in self.notes if note[0] > moment and note[1] in kinds]


async def _spoken_over(
    house: House, said: Wave, louder: float, chance: np.random.Generator
) -> tuple[float | None, str]:
    """After how many seconds NEXUS is silent, and what it made of what was said."""
    language = str(chance.choice(list(ANSWERS)))
    await house.speaks(" ".join(chance.permutation(ANSWERS[language])[:4]), language)
    await house.passes(float(chance.uniform(2.5, 5.0)))
    begins = house.says(said, louder)
    await house.passes(len(said) / RATE + 2.5)
    stopped = house.since(begins, "stopped", "call")
    speaks = house.view.mode is house.mode.SPEAKING
    after = "called" if house.called(begins) else "goes on" if speaks else "silent"
    await house.silent()
    return stopped[0][0] - begins if stopped else None, after


def _words(data: Path, name: str, count: int = 48) -> list[Wave]:
    """The phrase by as many voices as there are, all of them kept from teaching, in three languages by turns."""
    words, chance = _material(data).words, np.random.default_rng(17)
    by: dict[str, list[int]] = {}
    for language in ("en", "fr", "ar"):
        some = words.some(
            lambda row, wanted=language: row["test"] and row["phrase"] == name and row["language"] == wanted
        )
        by[language] = [int(one) for one in chance.permutation(some)]
    turns = [by[language][turn % len(by[language])] for turn in range(count) for language in by if by[language]]
    return [words[index] for index in turns[:count]]


async def name(data: Path, models: Path) -> None:
    print("Its name over its voice: how often NEXUS falls silent, and how often it knows that it was called")
    for echo, louder in ((0.0, 1.0), (0.1, 1.0), (0.5, 1.0), (0.5, 2.0), (0.5, 4.0)):
        for phrase in CALLS:
            chance, rows = np.random.default_rng(3), []
            for index, room in enumerate(ROOMS):
                house = House(models, room, echo, seed=index + 1)
                await house.begin()
                rows += [
                    await _spoken_over(house, said, louder, chance)
                    for said in _words(data, phrase)[index :: len(ROOMS)]
                ]
                await house.end()
            stopped = sum(soon is not None for soon, _ in rows)
            knows = sum(after == "called" for _, after in rows)
            print(
                f"  echo {echo:.1f}, person x{louder:.0f}  {phrase:15} silent {stopped}, called {knows} of {len(rows)}",
                flush=True,
            )


async def words(data: Path, models: Path) -> None:
    print("A word over its voice, which is as loud as the person: seconds from the beginning of the word to silence")
    for phrase in ("stop", "7bess", "safi", "wait"):
        chance, rows = np.random.default_rng(4), []
        for index, room in enumerate(ROOMS):
            house = House(models, room, 0.5, seed=index + 1)
            await house.begin()
            rows += [await _spoken_over(house, said, 1.0, chance) for said in _words(data, phrase)[index :: len(ROOMS)]]
            await house.end()
        soon = np.array([one for one, _ in rows if one is not None])
        stays = sum(after != "goes on" for one, after in rows if one is not None)
        print(
            f"  {phrase:6} silent {len(soon)} of {len(rows)}, within 0.6 s {(soon <= 0.6).sum()}; median {np.median(soon):.2f} s,"
            f" slowest {soon.max():.2f} s; stays silent {stays}",
            flush=True,
        )


async def itself(models: Path) -> None:
    print("Its own voice, for ten minutes in each room, as loud in the microphone as a person")
    for index, room in enumerate(ROOMS):
        house = House(models, room, 0.5, seed=index + 1)
        await house.begin()
        house.cost[:] = [0.0, 0.0]
        chance, spoke, first = np.random.default_rng(index), 0.0, house.clock.now
        while spoke < 600:
            language = str(chance.choice(list(ANSWERS)))
            await house.speaks(str(chance.choice(ANSWERS[language])) + " NEXUS.", language)
            begins = house.clock.now
            while house.view.mode is house.mode.SPEAKING:
                await house.passes(0.4)
            spoke += house.clock.now - begins
            await house.passes(float(chance.uniform(0.4, 1.5)))
        wrong = house.since(first, "stopped", "call")
        working, heard = house.cost
        print(
            f"  {room:8} {spoke / 60:.0f} min: stopped or called by itself {len(wrong)} times;"
            f" {working / heard * 100:.1f}% of a core while the room holds its voice",
            flush=True,
        )
        await house.silent()
        before = house.cost[0]
        await house.passes(60)
        print(f"  {'':8} {(house.cost[0] - before) / 60 * 100:.3f}% of a core in the minute after that", flush=True)
        await house.end()


async def after(data: Path, models: Path) -> None:
    print("Its name right after its last word, while the room still holds its voice")
    for late in (0.0, 0.2, 0.4):
        heard = 0
        for index, room in enumerate(ROOMS):
            house, chance = House(models, room, 0.5, seed=index + 1), np.random.default_rng(6)
            await house.begin()
            for said in _words(data, "hey_jarvis")[index :: len(ROOMS)]:
                await house.speaks("It is done.")
                while house.view.mode is house.mode.SPEAKING:
                    await house.passes(BLOCK / RATE)
                await house.passes(late)
                begins = house.says(said)
                await house.passes(len(said) / RATE + 2.5)
                heard += house.called(begins)
                await house.passes(float(chance.uniform(0.0, 0.5)))
                await house.silent()
            await house.end()
        print(f"  {late:.1f} s after it: called {heard} of 48", flush=True)


if __name__ == "__main__":
    what, data, *rest = sys.argv[1:]
    if what == "ways":
        programs = [Path(one).resolve() for one in rest if one.endswith(".exe")]
        folders = [one for one in rest if not one.endswith(".exe")]
        ways(Path(data), folders[0] if folders else "devices-test", programs[0] if programs else None)
    else:
        models, *rest = rest
        parts = {
            "name": functools.partial(name, Path(data), Path(models)),
            "words": functools.partial(words, Path(data), Path(models)),
            "itself": functools.partial(itself, Path(models)),
            "after": functools.partial(after, Path(data), Path(models)),
        }
        for part in rest or parts:
            asyncio.run(parts[part]())
