"""The small network that tells the voice of NEXUS from everybody else's: `Apart` in `backend/nexus/voice/echo.py`.

    python apart.py own <the models folder of an installed NEXUS> DATA/own
    python apart.py scenes DATA DATA/scenes [part/parts] [how many]
    python apart.py teach DATA/scenes DATA/out/apart.npz [steps] [width]
    python apart.py judge DATA DATA/out/apart.npz [devices-dev or devices-test]

`own` lets NEXUS say what it says, in six of its voices and three languages. `scenes` makes fourteen seconds at a time in
which something is played and a microphone hears it: six in ten are recordings of real devices, the rest are NEXUS in a
pretend room (`backend/tests/air.py`). In seven of ten somebody else speaks as well, a word or a few sentences, softer or
louder. What the canceller makes of it, and who spoke when, is kept. `teach` learns from that. `judge` plays devices and
says words that nothing was taught with: how often it takes the voice of NEXUS for somebody, and how soon it notices a word.

`own` and `judge` need what NEXUS needs. `teach` needs `jax` and `optax`, and about ten minutes for 5000 steps on two cores.
"""

import asyncio
import functools
import json
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from multiprocessing import Pool
from pathlib import Path
from typing import Any

import numpy as np
from hear import recording

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from nexus.infrastructure.sound import BLOCK, RATE, Wave, at_16k
from nexus.voice.echo import BANDS, HOP, SHAPE, Apart, Echo
from tests.air import SmallLoudspeaker, loudness, other_clock, through

LONG = 14 * RATE
# The network that is in use learned from six, when NEXUS had ten to choose from.
SPEAKERS = ("atlas", "castor", "vega", "nova")
# Rooms a computer may stand in, for whoever speaks there. The loudspeaker is a hand's breadth from its microphone.
PEOPLE_IN = (
    "air_phone",
    "binaural_office",
    "binaural_meeting",
    "binaural_lecture",
    "binaural_booth",
    "rir_small",
    "rir_medium",
)
LAPTOP_IN = ("office", "meeting", "kitchen", "lecture", "bathroom", "corridor")


# -- what a scene is made of ------------------------------------------------------------------


async def own(models: Path, target: Path) -> None:
    from phrases import ANSWERS

    from nexus.bootstrap import build
    from nexus.voice.assistant import pieces

    nexus = build(Path(tempfile.mkdtemp()))
    nexus.downloads.folder = models
    rows, sounds = [], []
    for speaker in SPEAKERS:
        nexus.settings.update({"voice": {"speaker": speaker}})
        for language, answers in ANSWERS.items():
            for piece in (piece for answer in answers for piece, _ in pieces(answer)):
                sound, rate = await nexus.voice.sound(piece, language)
                sounds.append((np.clip(at_16k(np.asarray(sound, np.float32), rate), -1, 1) * 32767).astype(np.int16))
                rows.append({"speaker": speaker, "language": language, "text": piece})
        print(speaker, len(rows), "pieces", flush=True)
    np.savez(target.with_suffix(".npz"), sound=np.concatenate(sounds), ends=np.cumsum([len(one) for one in sounds]))
    target.with_suffix(".json").write_text(json.dumps(rows, ensure_ascii=False))
    nexus.database.close()


class Said:
    """The sounds of one `.npz` with their rows, as `speak.py` and `own` write them."""

    def __init__(self, *files: Path) -> None:
        self.rows: list[dict[str, Any]] = []
        self._sounds: list[np.ndarray] = []
        for file in files:
            with np.load(file) as store:
                self._sounds += np.split(store["sound"], store["ends"][:-1])
            self.rows += json.loads(file.with_suffix(".json").read_text())

    def some(self, wanted: Callable[[dict[str, Any]], bool]) -> list[int]:
        return [index for index, row in enumerate(self.rows) if wanted(row)]

    def raw(self, index: int) -> np.ndarray:
        return self._sounds[index]

    def __getitem__(self, index: int) -> Wave:
        """Without the silence around it."""
        sound = self._sounds[index].astype(np.float32) / 32768
        loud = np.flatnonzero(np.abs(sound) > 0.02 * float(np.abs(sound).max()))
        return sound[loud[0] : loud[-1] + 1]


class Material:
    def __init__(self, data: Path) -> None:
        self._data = data
        self.words = Said(*sorted((data / "said-over").glob("voices-*.npz")))
        self.people, self.noise, self.music = (
            sorted((data / name).glob("*.wav")) for name in ("people", "noise", "music")
        )
        self.near = sorted((data / "devices").glob("*nearend_singletalk_mic.wav"))
        self.devices = pairs(data / "devices")
        self.rooms = [
            path for path in sorted((data / "rooms").glob("*.wav")) if any(part in path.name for part in PEOPLE_IN)
        ]
        self.desks = [data / "rooms" / f"air_type1_air_phone_{room}_hhp.wav" for room in LAPTOP_IN]

    @functools.cached_property
    def own(self) -> Said:
        return Said(self._data / "own.npz")

    def talk(self, chance: np.random.Generator, seconds: float, speaker: str) -> Wave:
        """NEXUS says whole pieces, one after the other."""
        some, said, long = self.own.some(lambda row: row["speaker"] == speaker), [], 0
        while long < seconds * RATE:
            said.append(self.own[int(chance.choice(some))])
            long += len(said[-1])
        return np.concatenate(said)[: int(seconds * RATE)]


def pairs(folder: Path, kind: str = "farend_singletalk*") -> list[tuple[Path, Path]]:
    """What was played on a real device, and what its microphone heard."""
    heard = sorted(folder.glob(f"*{kind}_mic.wav"))
    both = [(path.with_name(path.name.replace("_mic.wav", "_lpb.wav")), path) for path in heard]
    return [(played, path) for played, path in both if played.exists()]


def sound_of(path: Path) -> Wave:
    return recording(path).astype(np.float32) / 32768


@functools.cache
def response(path: Path) -> Wave:
    """How a measured room answers a click, as loud as the click."""
    import soundfile

    sound = soundfile.read(path, dtype="float32", always_2d=True)[0][:, 0]
    begin = max(0, int(np.abs(sound).argmax()) - 8)
    sound = sound[begin : begin + RATE // 2].copy()
    fade = min(len(sound), RATE // 10)
    sound[-fade:] *= np.linspace(1, 0, fade)
    return np.asarray(sound / np.sqrt((sound**2).sum()), np.float32)


# -- a scene ----------------------------------------------------------------------------------


def one_of(chance: np.random.Generator, some: list[Any]) -> Any:
    return some[int(chance.integers(len(some)))]


def person(chance: np.random.Generator, from_: Material) -> Wave:
    """Somebody says something: a word, or up to a few seconds of a sentence."""
    kind = chance.random()
    if kind < 0.4:
        said = from_.words[int(chance.choice(from_.words.some(lambda row: not row["test"])))]
    else:
        said = sound_of(one_of(chance, from_.people if kind < 0.85 else from_.near))
        long = int(chance.uniform(0.4, 4.5) * RATE)
        begin = int(chance.integers(max(1, len(said) - long)))
        said = said[begin : begin + long].copy()
        soft = min(160, len(said))
        said[:soft] *= np.linspace(0, 1, soft)
        said[-soft:] *= np.linspace(1, 0, soft)
    return through(said, response(one_of(chance, from_.rooms))) if chance.random() < 0.75 else said


def spoken(sound: Wave) -> np.ndarray:
    """In which steps of 16 ms there is something."""
    level = 10 * np.log10((sound[: len(sound) // HOP * HOP].reshape(-1, HOP) ** 2).mean(axis=1) + 1e-12)
    return np.convolve(level > max(level.max() - 32, -75), np.ones(5), "same") > 0


def played_and_heard(chance: np.random.Generator, from_: Material) -> tuple[Wave, Wave]:
    if chance.random() < 0.62:
        far, mic = (sound_of(path) for path in one_of(chance, from_.devices))
        long = min(len(far), len(mic), LONG)
        begin = int(chance.integers(max(1, min(len(far), len(mic)) - long + 1)))
        far, mic = far[begin : begin + long], mic[begin : begin + long]
        louder = 10 ** (chance.uniform(-9, 6) / 20)
        if chance.random() < 0.8:  # and now and then too loud for the microphone
            louder = min(louder, 0.999 / max(1e-3, float(np.abs(mic).max())))
        return np.clip(far * 10 ** (chance.uniform(-9, 3) / 20), -1, 1), np.clip(mic * louder, -1, 1)
    speaker, said, long = str(chance.choice(("atlas", *SPEAKERS))), [], 0
    while long < LONG:
        still = chance.uniform(0.0, 0.3) if chance.random() < 0.7 else chance.uniform(0.3, 2.5)
        said += [
            from_.talk(chance, chance.uniform(1.5, 7), speaker) * chance.uniform(0.2, 1.0),
            np.zeros(int(still * RATE), np.float32),
        ]
        long += len(said[-2]) + len(said[-1])
    far = np.concatenate(said)[:LONG]
    if chance.random() < 0.12:
        return far, np.zeros(LONG, np.float32)  # headphones
    apart = 0.0 if chance.random() < 0.5 else float(chance.uniform(-250, 250))
    bent = other_clock(SmallLoudspeaker(int(chance.integers(1 << 30)), chance.uniform(0.2, 1.5))(far), apart)
    late = np.zeros(int(chance.uniform(0.01, 0.6) * RATE), np.float32)
    mic = np.concatenate([late, through(bent, response(one_of(chance, from_.desks)))])[:LONG]
    return far, np.clip(mic / max(1e-6, loudness(mic)) * 10 ** (chance.uniform(-44, -10) / 20), -1, 1)


def scene(chance: np.random.Generator, from_: Material) -> Iterator[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """For every stretch in which the canceller works: what `Apart` sees, how much of each band is somebody else, and
    when they speak."""
    far, back = played_and_heard(chance, from_)
    long = len(far) // BLOCK * BLOCK
    far, back = far[:long], back[:long]
    level = loudness(back) if float(np.abs(back).max()) > 1e-4 else 10 ** (chance.uniform(-45, -18) / 20)
    other, talks = np.zeros(long, np.float32), np.zeros(long // HOP, bool)
    if chance.random() < 0.72:
        at = int(chance.uniform(0.0, 6) * RATE) // HOP * HOP
        while at < long - RATE // 2:
            said = person(chance, from_)[: long - at]
            said = said[: len(said) // HOP * HOP]
            if len(said) < HOP * 4:
                break
            said = said * level * 10 ** (chance.uniform(-13, 15) / 20) / max(1e-6, loudness(said))
            other[at : at + len(said)] += said
            talks[at // HOP : (at + len(said)) // HOP] |= spoken(said)
            at = (at + len(said) + int(chance.uniform(0.5, 5) * RATE)) // HOP * HOP
    if chance.random() < 0.45:
        for _ in range(int(chance.integers(1, 4))):
            around = sound_of(one_of(chance, from_.noise if chance.random() < 0.8 else from_.music))[: RATE * 8]
            at = int(chance.integers(long - RATE))
            around = around[: long - at]
            if float(np.abs(around).max()) > 1e-3:
                other[at : at + len(around)] += around * level * 10 ** (chance.uniform(-25, 4) / 20) / loudness(around)
    other += chance.normal(0, 10 ** (chance.uniform(-78, -50) / 20), long).astype(np.float32)
    mic = np.round(np.clip(back + other, -1, 1) * 32767) / 32768
    echo, given, rows = Echo(), 0, []
    before = np.concatenate([np.zeros(HOP, np.float32), other])
    for at in range(0, long, BLOCK):
        upto = max(given, min(long, at + BLOCK + int(chance.integers(0, 320))))  # a sound card gives uneven pieces
        working = echo.keep_time(BLOCK, far[given:upto])
        given = upto
        if working:
            spectra, seen = echo.look(mic[at : at + BLOCK].astype(np.float32))
            steps = np.stack([before[step : step + 2 * HOP] for step in range(at, at + BLOCK, HOP)])
            theirs, all_ = (np.abs(one) ** 2 @ BANDS for one in (np.fft.rfft(steps * SHAPE), spectra))
            share = np.sqrt(np.clip(theirs / (all_ + 1e-7), 0, 1))
            rows.append((seen.astype(np.float16), share.astype(np.float16), talks[at // HOP : (at + BLOCK) // HOP]))
        if rows and (not working or at + BLOCK >= long):
            if len(rows) >= 12:
                seens, shares, talk = zip(*rows, strict=True)
                yield np.concatenate(seens), np.concatenate(shares), np.concatenate(talk)
            rows = []


def scenes(data: Path, target: Path, part: int, parts: int, count: int) -> None:
    from_, made, began = Material(data), [], time.time()
    target.mkdir(parents=True, exist_ok=True)
    mine = range(part, count, parts)
    for turn, index in enumerate(mine, 1):
        made += scene(np.random.default_rng(700_000 + index), from_)
        if turn % 500 == 0 or turn == len(mine):
            # A few at a time: all of them are more than fits into the memory of a small computer.
            file = f"{part}-{turn:06d}.npy"
            for name, some in zip(("seen", "share", "talks"), zip(*made, strict=True), strict=True):
                np.save(target / f"{name}-{file}", np.concatenate(some))
            np.save(target / f"long-{file}", np.array([len(one) for one, *_ in made]))
            made = []
            print(part, turn, "of", len(mine), f"{time.time() - began:.0f} s", flush=True)


# -- learning ---------------------------------------------------------------------------------


class Rows:
    """The files of several parts, read from the disk as one."""

    def __init__(self, folder: Path, name: str) -> None:
        self.parts = [np.load(path, mmap_mode="r") for path in sorted(folder.glob(f"{name}-*.npy"))]
        self._ends = np.cumsum([len(part) for part in self.parts])

    def read(self, at: int, count: int) -> np.ndarray:
        part = int(np.searchsorted(self._ends, at, side="right"))
        at -= int(self._ends[part - 1]) if part else 0
        return np.asarray(self.parts[part][at : at + count], np.float32)


def teach(folder: Path, out: Path, steps: int, width: int) -> None:
    import jax
    import jax.numpy as jnp
    import optax

    seen, share, talks = (Rows(folder, name) for name in ("seen", "share", "talks"))
    long = np.concatenate(Rows(folder, "long").parts)
    begin = np.concatenate([[0], np.cumsum(long)[:-1]])
    chance = np.random.default_rng(0)
    order = chance.permutation(len(long))
    kept, learned = order[: len(order) // 20], order[len(order) // 20 :]
    some = np.concatenate([seen.read(int(begin[one]), int(long[one]))[::7] for one in chance.choice(learned, 1500)])
    mean, scale = some.mean(axis=0), some.std(axis=0) + 1e-3
    print(len(long), "stretches,", round(int(long.sum()) * HOP / RATE / 3600, 1), "hours", flush=True)
    bands, looked, first, size = BANDS.shape[1], 375, 40, 48
    curves = np.stack([np.cos(np.pi * turn * (np.arange(bands) + 0.5) / bands) for turn in range(1, 5)])

    def another_device(rows: np.ndarray) -> np.ndarray:
        """The same scenes with another microphone and another loudspeaker, and another loudness of both."""
        count = len(rows)
        mic = chance.normal(0, 0.3, (count, 1)) + chance.normal(0, 0.12, (count, 4)) @ curves
        out = chance.uniform(-0.6, 0.4, (count, 1)) + chance.normal(0, 0.12, (count, 4)) @ curves
        louder = 10 ** np.concatenate([mic, mic, out], axis=1)[:, None]
        return np.log10(np.maximum(10**rows - 1e-6, 0) * louder + 1e-6)

    def batch(pool: np.ndarray, change: bool = True) -> tuple[np.ndarray, ...]:
        rows = []
        for one in chance.choice(pool, size):
            at = int(begin[one] + chance.random() * max(1, long[one] - looked))
            count = int(min(looked, begin[one] + long[one] - at))
            wide = [(0, looked - count)]
            rows.append(
                [
                    np.pad(part.read(at, count), wide + [(0, 0)] * (part is not talks), "edge")
                    for part in (seen, share, talks)
                ]
            )
        see, part_, talk = (np.stack(one).astype(np.float32) for one in zip(*rows, strict=True))
        if change:
            changed = chance.random(size) < 0.7
            see[changed] = another_device(see[changed])
        # The first third of a second of somebody's words counts twice: that is when NEXUS has to notice.
        begins = np.diff(np.pad(talk, ((0, 0), (1, 0))), axis=1) > 0
        weight = 1 + np.stack([np.convolve(row, np.ones(20))[:looked] > 0 for row in begins])
        return ((see - mean) / scale).astype(np.float32), part_, talk, weight.astype(np.float32)

    def normal(key: Any, rows: int, columns: int, wide: float = 1.0) -> Any:
        return jax.random.normal(key, (rows, columns)) * wide / np.sqrt(rows)

    keys = jax.random.split(jax.random.PRNGKey(1), 5)
    net = {
        **{"in_w": normal(keys[0], 3 * bands, width, 1.4), "in_b": jnp.zeros(width)},
        **{"keep_w": normal(keys[1], 2 * width, width), "keep_b": jnp.ones(width)},
        **{"use_w": normal(keys[2], 2 * width, width), "use_b": jnp.zeros(width)},
        **{"new_w": normal(keys[3], 2 * width, width), "new_b": jnp.zeros(width)},
        **{"out_w": normal(keys[4], 2 * width, 1 + bands), "out_b": jnp.zeros(1 + bands).at[0].set(-1.5)},
    }

    def run(net: Any, rows: Any) -> Any:
        """The same sums as `Apart.hear`, for many scenes at once."""
        value = jax.nn.relu(rows @ net["in_w"] + net["in_b"])

        def step(kept: Any, value: Any) -> Any:
            both = jnp.concatenate([value, kept], -1)
            keep, use = (jax.nn.sigmoid(both @ net[f"{name}_w"] + net[f"{name}_b"]) for name in ("keep", "use"))
            fresh = jnp.tanh(jnp.concatenate([value, use * kept], -1) @ net["new_w"] + net["new_b"])
            kept = keep * kept + (1 - keep) * fresh
            return kept, jnp.concatenate([value, kept], -1)

        _, told = jax.lax.scan(step, jnp.zeros((len(rows), width)), jnp.swapaxes(value, 0, 1))
        return jnp.swapaxes(told, 0, 1) @ net["out_w"] + net["out_b"]

    def wrong(net: Any, rows: Any, share: Any, talk: Any, weight: Any) -> Any:
        told = run(net, rows)[:, first:]
        share, talk, weight = share[:, first:], talk[:, first:], weight[:, first:]
        who = (optax.sigmoid_binary_cross_entropy(told[..., 0], talk * 0.98 + 0.01) * weight).mean()
        off = jax.nn.sigmoid(told[..., 1:]) - share
        # Taking something of a person away is worse than leaving something of NEXUS.
        return who + 2 * (off**2 * (1 + 2 * (off < 0) * talk[..., None])).mean(), who

    pace = optax.warmup_cosine_decay_schedule(1e-5, 2e-3, 300, steps, 2e-5)
    plan = optax.chain(optax.clip_by_global_norm(1.0), optax.adamw(pace, weight_decay=0.05))
    state = plan.init(net)

    @jax.jit
    def learn(net: Any, state: Any, *rows: Any) -> Any:
        (_, who), down = jax.value_and_grad(wrong, has_aux=True)(net, *rows)
        change, state = plan.update(down, state, net)
        return optax.apply_updates(net, change), state, who

    look, judged, began = jax.jit(wrong), [batch(kept, False) for _ in range(12)], time.time()
    out.parent.mkdir(parents=True, exist_ok=True)
    for step in range(steps):
        net, state, who = learn(net, state, *batch(learned))
        if step % 500 == 0 or step == steps - 1:
            other = np.mean([float(look(net, *rows)[1]) for rows in judged])
            print(
                f"{step:6d}  {time.time() - began:5.0f} s  learned {float(who):.4f}  kept apart {other:.4f}", flush=True
            )
            np.savez_compressed(
                out, mean=mean, scale=scale, **{name: np.asarray(part, np.float32) for name, part in net.items()}
            )


# -- judging ----------------------------------------------------------------------------------


def over(chance: np.random.Generator, far: Wave, heard: Wave, said: Wave, louder: float) -> tuple[Wave, int]:
    """Somebody says a word while something is played, so many decibels louder than it comes back. And when that begins."""
    size = len(said)
    busy = np.convolve(far**2, np.ones(size) / size, "valid")
    places = np.flatnonzero(busy > 0.3 * np.median(busy[busy > 1e-7])) if (busy > 1e-7).any() else np.arange(0)
    places = places[(places > 5 * RATE) & (places < len(far) - 2 * RATE)]
    at = int(chance.choice(places)) if len(places) else 5 * RATE
    both, level = heard.copy(), max(1e-4, loudness(heard[2 * RATE :])) * 10 ** (louder / 20)
    part = said[: len(both) - at] / loudness(said) * level
    both[at : at + len(part)] += part
    return np.clip(both, -1, 1), at


def noticed(echo: Echo, far: Wave, heard: Wave, chance: np.random.Generator) -> np.ndarray:
    """What the canceller says of every block: how likely it is that somebody else speaks."""
    blocks, given, told = np.round(heard * 32767).astype(np.int16), 0, []
    for at in range(0, len(blocks) - BLOCK + 1, BLOCK):
        upto = max(given, min(len(far), at + BLOCK + int(chance.integers(0, 320))))
        told.append(echo.clean(blocks[at : at + BLOCK], far[given:upto]).other)
        given = upto
    return np.array(told)


def _judged(job: tuple[Path, Path, str, int, str | None, float]) -> tuple[np.ndarray, int]:
    data, network, folder, index, word, louder = job
    from_, chance = _material(data), np.random.default_rng(index)
    echo = Echo()
    echo.__dict__["_tells"] = Apart(network)
    if folder == "room":
        said = [from_.talk(chance, 10.0, "atlas") * 0.9]
        far = said[0]
        bent = other_clock(SmallLoudspeaker(index)(far), float(chance.uniform(-120, 120)))
        late = np.zeros(int(chance.uniform(0.05, 0.28) * RATE), np.float32)
        heard = np.concatenate([late, through(bent, response(from_.desks[index % 4]))])[: len(far)]
        heard = heard / loudness(heard) * 0.063 + chance.normal(
            0, 10 ** (chance.uniform(-72, -58) / 20), len(far)
        ).astype(np.float32)
    else:
        both = pairs(data / folder, "farend_singletalk")
        far, heard = (sound_of(path) for path in both[index % len(both)])
        far, heard = far[: len(heard)], heard[: len(far)]
    at = 0
    if word:
        whose = from_.words.some(lambda row: row["test"] and row["phrase"] == word)
        mouth = data / "rooms" / f"air_type1_air_phone_{LAPTOP_IN[index % 4]}_hfrp.wav"
        heard, at = over(chance, far, heard, through(from_.words[int(chance.choice(whose))], response(mouth)), louder)
    return noticed(echo, far, heard, chance), at


@functools.cache
def _material(data: Path) -> Material:
    return Material(data)


def judge(data: Path, network: Path, folder: str) -> None:
    from nexus.voice.assistant import _SOMEBODY as level

    with Pool(2) as pool:
        for where in ("room", folder):
            # An hour in rooms, and every device there is.
            first, count = (1000, 360) if where == "room" else (0, len(pairs(data / folder, "farend_singletalk")))
            jobs = [(data, network, where, index, None, 0.0) for index in range(first, first + count)]
            alone = [told for told, _ in pool.map(_judged, jobs)]
            minutes = sum(map(len, alone)) * BLOCK / RATE / 60
            wrong = [_stops(told > level) for told in alone]
            print(
                f"{where}: {minutes:.0f} min of its own voice, taken for somebody {sum(wrong)} times, in {sum(map(bool, wrong))} of {count}"
            )
            for word in ("stop", "7bess", "safi", "hey_jarvis"):
                for louder in (0.0, -6.0):
                    jobs = [(data, network, where, 10_000 + index, word, louder) for index in range(48)]
                    soon = [_soon(told > level, at) for told, at in pool.map(_judged, jobs)]
                    heard = np.array([one for one in soon if one is not None])
                    in_time = int((heard <= 0.6).sum())
                    late = (
                        f"{np.median(heard):.2f} s, nine in ten within {np.quantile(heard, 0.9):.2f} s"
                        if len(heard)
                        else "-"
                    )
                    print(
                        f"  {word:11} {louder:+3.0f} dB: noticed {len(heard)} of 48, {in_time} within 0.6 s; {late}",
                        flush=True,
                    )
        both = pairs(data / folder, "doubletalk")
        if both:
            real = pool.map(_real, [(network, *pair) for pair in both], 4)
            print(
                f"{folder}: a real person speaks over a real device: noticed in {sum((told > level).any() for told in real)} of {len(real)}"
            )


def _real(job: tuple[Path, Path, Path]) -> np.ndarray:
    network, played, heard = job
    echo = Echo()
    echo.__dict__["_tells"] = Apart(network)
    far, near = sound_of(played), sound_of(heard)
    return noticed(echo, far[: len(near)], near[: len(far)], np.random.default_rng(0))


def _stops(over_: np.ndarray, still: int = 19) -> int:
    """How often it was over the level, where what comes within a second and a half counts as one."""
    count, last = 0, -still
    for at in np.flatnonzero(over_):
        count += at - last >= still
        last = at
    return count


def _soon(over_: np.ndarray, at: int) -> float | None:
    """Seconds from the beginning of a word until it was noticed, if that was within a second and a half."""
    first = at // BLOCK
    found = np.flatnonzero(over_[first : first + 19])
    return (first + int(found[0]) + 1) * BLOCK / RATE - at / RATE if len(found) else None


if __name__ == "__main__":
    what, first, second, *rest = sys.argv[1:]
    if what == "own":
        asyncio.run(own(Path(first), Path(second)))
    elif what == "scenes":
        part_of, parts_of = (int(number) for number in (rest[0] if rest else "0/1").split("/"))
        scenes(Path(first), Path(second), part_of, parts_of, int(rest[1]) if len(rest) > 1 else 15_000)
    elif what == "teach":
        teach(Path(first), Path(second), int(rest[0]) if rest else 12_000, int(rest[1]) if len(rest) > 1 else 96)
    else:
        judge(Path(first), Path(second), rest[0] if rest else "devices-test")
