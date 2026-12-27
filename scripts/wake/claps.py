"""Teaches the clap detector what a clap is, and what only sounds as sudden, from recordings of real hands.

    python claps.py learn DATA DATA/out-claps           makes claps.npz: is this sound a clap?
    python claps.py measure DATA DATA/out-claps         two claps that must wake it, and an evening that must not

DATA is the folder gather.py fills. `hands/dev` holds claps by several hundred people and thirty kinds of knocks,
clicks, slams and drums; `hands/eval` the same from other recordings, which are only ever used to measure.

The first detector was taught with ten claps from a studio and with claps made of noise. A clap near a laptop is
neither: it is too loud for the microphone, which cuts it off flat, and the program that cleans the sound takes its
end away. So every recording is also played too loud, too soft, cut off, cleaned, in other rooms and by other hands.

A second network that weighed the pairs was tried and is not here. On the people it learned from it was better than
the few rules in `Pair.claps`, and on everybody else worse.
"""

import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from nexus.voice.claps import Claps, Pair, Sounds
from nexus.voice.wake import RATE, Head

random = np.random.default_rng(8)
# Two snaps of the fingers may wake it as well, and applause is told from two claps by the silence around them.
NEITHER = {"clap", "applause", "Finger_snapping"}
CLAPPING = "-22.wav"  # the class of ESC-50 that is claps


def recording(path: Path) -> np.ndarray:
    """Any recording as one channel at 16 kHz, from -1 to 1."""
    import soundfile
    from scipy.signal import resample_poly

    sound, rate = soundfile.read(path, dtype="float32", always_2d=True)
    sound = sound.mean(axis=1)
    if rate != RATE:
        shared = int(np.gcd(rate, RATE))
        sound = resample_poly(sound, RATE // shared, rate // shared)
    return np.asarray(sound, np.float32)


def begun(sound: np.ndarray) -> list[tuple[int, float]]:
    """Where something sudden begins in a recording, in samples, and how loud."""
    ears, whole = Sounds(), np.concatenate([np.zeros(RATE, np.float32), sound, np.zeros(RATE // 2, np.float32)])
    pcm = (np.clip(whole, -1, 1) * 32767).astype(np.int16)
    return [(one.at * 80 - RATE, one.level) for at in range(0, len(pcm), 1280) for _, one in ears.hear(pcm[at : at + 1280]) if one]


def struck(paths: list[Path], most: int, alone: bool) -> list[list[np.ndarray]]:
    """Single sudden sounds, cut out of recordings: a tenth of a second before, four tenths after. Every recording
    apart, because two claps are two of the same pair of hands."""
    found = []
    for path in paths:
        try:
            sound = recording(path)[: RATE * 20]
        except Exception as error:  # one broken recording is no reason to stop
            print("skipped", path.name, error, flush=True)
            continue
        peak = float(np.abs(sound).max(initial=0))
        if peak < 0.003:
            continue
        mine, sound = [], sound / peak * 0.9
        events = begun(sound)
        top = max((level for _, level in events), default=0.0)
        kept = [at for at, level in events if level > top - 14]
        ends = {at: min((other for other, _ in events if other > at), default=len(sound)) for at in kept}
        if alone:  # one clap at a time: nothing as loud right before it or on top of it
            kept = [at for n, at in enumerate(kept) if (n == 0 or at - kept[n - 1] > 0.1 * RATE) and ends[at] - at > 0.13 * RATE]
        for at in kept[:most]:
            begin = max(0, at - RATE // 10)
            # Up to the next sound, and not into it.
            end = min(at + int(0.4 * RATE), ends[at] - RATE // 50) if alone else at + int(0.4 * RATE)
            piece = sound[begin:end].copy()
            if len(piece) > RATE // 8:
                piece[:160] *= np.linspace(0, 1, 160)
                piece[-160:] *= np.linspace(1, 0, 160)
                mine.append(np.pad(piece, (RATE // 10 - (at - begin), 0)))
        if mine:
            found.append(mine)
    return found


def by_others(sound: np.ndarray) -> np.ndarray:
    """The same thing by somebody else, in another place, into another microphone."""
    places = np.arange(0, len(sound) - 1, np.exp(random.uniform(np.log(0.8), np.log(1.28))))
    sound = np.interp(places, np.arange(len(sound)), sound)
    spectrum, hertz = np.fft.rfft(sound), np.fft.rfftfreq(len(sound), 1 / RATE)
    shape = 10 ** (random.uniform(-5, 5) * np.log2(np.maximum(hertz, 80) / 1200) / 20)
    for _ in range(random.integers(0, 4)):  # cupped or flat, every pair of hands rings at pitches of its own
        middle, wide = np.exp(random.uniform(np.log(300), np.log(6000))), random.uniform(0.25, 1.0)
        shape = shape * 10 ** (random.uniform(-10, 10) * np.exp(-((np.log2(np.maximum(hertz, 20) / middle) / wide) ** 2)) / 20)
    if random.random() < 0.35:  # a headset, a cheap microphone, a call
        shape = shape / (1 + (hertz / random.uniform(3300, 7000)) ** 10)
    sound = np.fft.irfft(spectrum * shape, len(sound))
    if random.random() < 0.6:
        seconds = float(np.exp(random.uniform(np.log(0.12), np.log(0.9))))
        time = np.arange(int(seconds * RATE)) / RATE
        tail = random.normal(size=len(time)) * np.exp(-6.9 * time / seconds)
        size = 1 << int(np.ceil(np.log2(len(sound) + len(tail))))
        echo = np.fft.irfft(np.fft.rfft(sound, size) * np.fft.rfft(tail, size), size)[: len(sound) + RATE // 5]
        strength = np.abs(sound).max() / (np.abs(echo).max() + 1e-6) * 10 ** (-random.uniform(8, 30) / 20)
        sound = np.pad(sound, (0, len(echo) - len(sound))) + echo * strength
    if random.random() < 0.3:  # the noise cleaner of a laptop lets the start through and shuts the rest
        peak = int(np.argmax(np.abs(sound)))
        after = np.arange(len(sound)) - peak - random.uniform(0.004, 0.05) * RATE
        sound = sound * np.where(after > 0, np.exp(-after / RATE / random.uniform(0.004, 0.03)), 1)
    return np.asarray(sound, np.float32)


def placed(sound: np.ndarray, rooms: list[np.ndarray]) -> np.ndarray:
    """In a room, as loud as chance has it. One time in four too loud for the microphone, which cuts it off."""
    out, start = np.zeros(RATE + RATE // 4, np.float32), int(RATE * 0.36)
    level = 10 ** (random.uniform(0, 14) / 20) if random.random() < 0.25 else 10 ** (random.uniform(-34, 0) / 20)
    sound = sound[: len(out) - start]
    out[start : start + len(sound)] = sound / (np.abs(sound).max() + 1e-6) * level
    room = rooms[random.integers(len(rooms))]
    behind = np.resize(room[random.integers(max(1, len(room) - len(out))) :], len(out))
    out += behind / (np.sqrt((behind**2).mean()) + 1e-5) * min(level, 1.0) * 10 ** (-random.uniform(16, 55) / 20)
    return as_heard(out)


def as_heard(sound: np.ndarray) -> np.ndarray:
    return np.asarray(np.clip(sound * 32767 + random.normal(0, 2, len(sound)), -32768, 32767), np.int16)


def looks(sound: np.ndarray, only_loudest: bool = False) -> list[np.ndarray]:
    ears = Sounds()
    found = [one for at in range(0, len(sound), 1280) for _, one in ears.hear(sound[at : at + 1280]) if one]
    if only_loudest and found:
        return [max(found, key=lambda one: one.level).look]
    return [one.look for one in found]


def played(sounds: list[list[np.ndarray]], rooms: list[np.ndarray], count: int) -> tuple[np.ndarray, np.ndarray]:
    """Looks at `count` sounds, each by others and somewhere else, and which recording each came from."""
    many = np.array([len(some) for some in sounds]) / sum(map(len, sounds))
    found, whose = [], []
    for n in range(count):
        # Half by recording and half by sound: one that holds many claps is not everything.
        which = int(random.integers(len(sounds)) if n % 2 else random.choice(len(sounds), p=many))
        piece = sounds[which][random.integers(len(sounds[which]))]
        for look in looks(placed(by_others(piece), rooms), only_loudest=True):
            found.append(look)
            whose.append(which)
    return np.stack(found), np.array(whose)


def kinds(folder: Path) -> list[Path]:
    return [path for path in sorted(folder.iterdir()) if path.is_dir() and path.name not in NEITHER]


def ordinary(data: Path, test: bool) -> Iterator[Path]:
    """An evening at home: speech, music, a television, and the sounds of a house, without anybody who claps."""
    for name in ("noise", "people", "music", "television"):
        yield from (path for path in sorted((data / (f"{name}-test" if test else name)).glob("*.wav")) if not path.name.endswith(CLAPPING))


def trained(ones: np.ndarray, rest: list[tuple[np.ndarray, float]], sizes: list[int], seed: int, steps: int = 9000) -> Head:
    """A small network that says how much a look is like one of `ones`. `rest` is what is not, and how often it is shown."""
    import jax
    import jax.numpy as jnp
    import optax

    chance = np.random.default_rng(seed)
    sample = np.concatenate([some[chance.integers(len(some), size=8000)] for some in (ones, *(some for some, _ in rest))])
    mean, scale = sample.mean(axis=0), sample.std(axis=0) + 0.1
    sizes = [sample[0].size, *sizes, 1]
    keys = jax.random.split(jax.random.PRNGKey(seed), len(sizes))
    layers = [(jax.random.normal(k, (a, b)) * np.sqrt(2 / a), jnp.zeros(b)) for k, a, b in zip(keys, sizes[:-1], sizes[1:], strict=False)]
    plan = optax.adamw(optax.warmup_cosine_decay_schedule(1e-5, 1.6e-3, 200, steps, 1e-5), weight_decay=0.04)
    state = plan.init(layers)

    @jax.jit
    def step(layers, state, x, y, key):
        def loss(layers):
            value, k = x.reshape(len(x), -1), key
            for weights, bias in layers[:-1]:
                k, here = jax.random.split(k)
                value = jax.nn.relu(value @ weights + bias)
                value = value * jax.random.bernoulli(here, 0.85, value.shape) / 0.85
            value = (value @ layers[-1][0] + layers[-1][1])[:, 0]
            return optax.sigmoid_binary_cross_entropy(value, y * 0.98 + 0.005).mean()

        value, slope = jax.value_and_grad(loss)(layers)
        change, state = plan.update(slope, state, layers)
        return optax.apply_updates(layers, change), state, value

    key = jax.random.PRNGKey(seed + 9)
    for n in range(steps):
        some = [ones[chance.integers(len(ones), size=320)], *(part[chance.integers(len(part), size=int(640 * share))] for part, share in rest)]
        now, y = np.concatenate(some), np.r_[np.ones(320), np.zeros(sum(map(len, some)) - 320)]
        now = (now - mean) / scale + chance.normal(0, 0.12, now.shape)
        key, here = jax.random.split(key)
        layers, state, lost = step(layers, state, now.astype(np.float32), y.astype(np.float32), here)
        if (n + 1) % (steps // 3) == 0:
            print(seed, n + 1, "loss", round(float(lost), 4), flush=True)
    return Head(("clap",), mean.astype(np.float32), scale.astype(np.float32), tuple((np.asarray(a), np.asarray(b)) for a, b in layers))


def together(heads: list[Head]) -> Head:
    """Several networks as one, which answers what they answer on average, in log odds."""
    mean, scale = heads[0].mean, heads[0].scale
    first = [head.layers[0] for head in heads]
    # Each was taught on numbers of its own scale. The first layer takes that difference in.
    weights = [w * (scale / head.scale).reshape(-1, 1) for (w, _), head in zip(first, heads, strict=True)]
    bias = [b + ((mean - head.mean) / head.scale).ravel() @ w for (w, b), head in zip(first, heads, strict=True)]
    layers = [(np.concatenate(weights, axis=1), np.concatenate(bias))]
    for depth in range(1, len(heads[0].layers) - 1):
        blocks = [head.layers[depth][0] for head in heads]
        whole, row, column = np.zeros((sum(len(b) for b in blocks), sum(b.shape[1] for b in blocks)), np.float32), 0, 0
        for block in blocks:
            whole[row : row + len(block), column : column + block.shape[1]] = block
            row, column = row + len(block), column + block.shape[1]
        layers.append((whole, np.concatenate([head.layers[depth][1] for head in heads])))
    layers.append((np.concatenate([head.layers[-1][0] for head in heads]) / len(heads), np.mean([head.layers[-1][1] for head in heads], axis=0)))
    return Head(heads[0].names, mean, scale, tuple((np.asarray(w, np.float32), np.asarray(b, np.float32)) for w, b in layers))


def learn(data: Path, target: Path) -> None:
    hands = struck(sorted((data / "hands" / "dev" / "clap").glob("*.wav")), 10, alone=True)
    hands += struck(sorted((data / "noise").glob(f"*{CLAPPING}")), 6, alone=True)
    objects = [some for folder in kinds(data / "hands" / "dev") for some in struck(sorted(folder.glob("*.wav")), 8, alone=False)]
    print(sum(map(len, hands)), "claps by", len(hands), "people,", sum(map(len, objects)), "other sudden sounds", flush=True)
    paths = list(ordinary(data, test=False))
    random.shuffle(paths)
    rooms = [recording(path) for path in paths[:240]]
    (yes, whose), (no, _) = played(hands, rooms, 80000), played(objects, rooms, 60000)
    evening, seen = [], 0
    for path in paths[:5200]:
        sound = recording(path)
        seen += len(sound)
        evening += looks(as_heard(sound / (np.abs(sound).max() + 1e-6) * 10 ** (random.uniform(-26, 0) / 20)))
    rest = [(no, 0.45), (np.stack(evening), 0.55)]
    print(len(yes), "looks at claps,", len(no), "at the others,", len(evening), "from", round(seen / RATE / 3600, 1), "hours of rooms, speech and music", flush=True)
    # A recording with this label in which it hears no clap is a bell, a drum or a crowd. It learns again without it.
    found = trained(yes, rest, [72, 24], 0).scores(yes)[:, 0]
    claps = np.array([np.median(found[whose == which]) > 0.5 for which in range(len(hands))])[whose]
    print(len(set(whose[~claps])), "recordings left out", flush=True)
    heads = [trained(yes[claps], rest, sizes, seed) for seed, sizes in enumerate(([72, 24], [72, 24], [96, 32]))]
    target.mkdir(parents=True, exist_ok=True)
    together(heads).save(target / "claps.npz")


# Recordings of the test that carry the label and are a bell, a drum machine, a bar, a punch, or a pat on the skin.
NO_HANDS = {"17122", "349893", "349896", "391290", "34395", "190696", "345042", "191628", "216659", "98936", "120569"}


def twice(pieces: list[np.ndarray], rooms: list[np.ndarray], chance: np.random.Generator, loud: str, quiet: tuple[float, float], more: int = 0) -> np.ndarray:
    """Two sounds by the same hands, a sixth to six tenths of a second apart, in a room that is `quiet` decibels softer."""
    one, two = (pieces[chance.integers(len(pieces))] for _ in range(2))
    gap = chance.uniform(0.16, 0.62)
    level = {"near": chance.uniform(-14, -1), "far": chance.uniform(-26, -12), "too loud": chance.uniform(1, 14)}[loud]
    out = np.zeros(int(RATE * 3.4), np.float32)
    for n in range(2 + more):
        begin = int((1.5 + n * gap * (1 if n < 2 else chance.uniform(0.9, 1.1))) * RATE)
        if begin >= len(out):
            break
        speed = chance.uniform(0.93, 1.08)
        piece = one if n % 2 == 0 else two
        piece = np.interp(np.arange(0, len(piece) - 1, speed), np.arange(len(piece)), piece)[: len(out) - begin]
        out[begin : begin + len(piece)] += piece / 0.9 * 10 ** ((level + (chance.uniform(-7, 0) if n else 0)) / 20)
    room = rooms[chance.integers(len(rooms))]
    behind = np.resize(room[chance.integers(max(1, len(room) - len(out))) :], len(out))
    out += behind / (np.sqrt((behind**2).mean()) + 1e-5) * min(1.0, 10 ** (level / 20)) * 10 ** (-chance.uniform(*quiet) / 20)
    return np.asarray(np.clip(out * 32767 + chance.normal(0, 2, len(out)), -32768, 32767), np.int16)


def heard(claps: Claps, sound: np.ndarray) -> list[Pair]:
    claps.forget()
    return [found for at in range(0, len(sound), 1280) for _, found in claps.weigh(sound[at : at + 1280])]


LOUD = ("near", "far", "too loud")
QUIET = (28, 62)  # a clap is a hundred decibels, a room with people talking in it sixty


# -- measuring ---------------------------------------------------------------------------------------------------


def pairs(data: Path, count: int) -> Iterator[tuple[str, np.ndarray]]:
    """Two claps by people and in rooms it never learned from."""
    people = struck([path for path in sorted((data / "hands" / "eval" / "clap").glob("*.wav")) if path.stem not in NO_HANDS], 12, alone=True)
    rooms, chance = [recording(path) for path in list(ordinary(data, test=True))[:400:3]], np.random.default_rng(21)
    for n in range(count):
        loud = LOUD[n % 3]
        yield loud, twice(people[chance.integers(len(people))], rooms, chance, loud, QUIET)


def measure(data: Path, folder: Path) -> None:
    claps, ears = Claps(0.5, folder), {"careful": 0.0, "balanced": 0.5, "keen": 1.0}
    needed = {name: Claps(sensitivity, folder)._needed for name, sensitivity in ears.items()}

    def wakes(sound: np.ndarray) -> dict[str, int]:
        found = heard(claps, sound)
        return {name: sum(pair.claps(least) for pair in found) for name, least in needed.items()}

    called: dict[str, list[dict[str, int]]] = {}
    for loud, sound in pairs(data, 900):
        called.setdefault(loud, []).append(wakes(sound))
    for loud, found in sorted(called.items()):
        print(f"two claps, {loud}:", {name: f"{np.mean([some[name] > 0 for some in found]) * 100:.0f}%" for name in needed}, flush=True)
    for name in ("noise", "people", "music", "television"):
        seconds, count, whose = 0.0, Counter(), Counter()
        for path in sorted((data / f"{name}-test").glob("*.wav")):
            if path.name.endswith(CLAPPING):
                continue
            sound = recording(path)
            seconds += len(sound) / RATE
            found = wakes(as_heard(sound / (np.abs(sound).max() + 1e-6) * 10 ** (random.uniform(-20, -2) / 20)))
            count.update(found)
            whose[path.stem.split("-")[-1]] += found["balanced"]
        print(f"{name}, {seconds / 3600:.1f} h:", {ear: count[ear] for ear in needed}, flush=True)
        if name == "noise":
            print("   by class of ESC-50, balanced:", [some for some in whose.most_common(6) if some[1]], flush=True)
    for kind in [*kinds(data / "hands" / "eval"), data / "hands" / "eval" / "applause"]:
        sounds, edge, count = [recording(path)[: RATE * 20] for path in sorted(kind.glob("*.wav"))], np.zeros(RATE, np.float32), Counter()
        for sound in sounds:
            count.update(wakes(as_heard(np.concatenate([edge, sound / (np.abs(sound).max() + 1e-6) * 0.5, edge]))))
        if count["keen"]:
            print(f"   {kind.name}, {len(sounds)} recordings:", dict(count), flush=True)


if __name__ == "__main__":
    {"learn": learn, "measure": measure}[sys.argv[1]](Path(sys.argv[2]), Path(sys.argv[3]))
