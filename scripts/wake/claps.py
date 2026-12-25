"""Teaches the clap detector what a clap is, and what only sounds as sudden.

    python claps.py <folder with .wav of rooms and speech> <the VCSL library> <out folder>

Half of the claps are ten recordings of real hands, in the public domain (https://github.com/sgossner/VCSL),
played by other hands: faster, slower, brighter, in other rooms. The other half is made of noise: a clap starts
in a thousandth of a second, rings around a pitch that depends on how the palms meet, and is gone in a few
hundredths. The recordings it is tested with are none of these.
"""

import sys
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np
import optax

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from hear import recording
from scipy.io import wavfile
from scipy.signal import resample_poly
from nexus.voice.claps import Sounds
from nexus.voice.wake import RATE, Head

random = np.random.default_rng(8)


def ringing(length: int, hertz: float, width: float) -> np.ndarray:
    """Noise that rings around a pitch."""
    spectrum, places = np.fft.rfft(random.normal(size=length)), np.fft.rfftfreq(length, 1 / RATE)
    return np.fft.irfft(spectrum / np.sqrt(1 + ((places - hertz) / width) ** 2) ** random.uniform(1.2, 3), length)


def burst(hertz: float, width: float, rise: float, fade: float, length: float = 0.25) -> np.ndarray:
    time = np.arange(int(length * RATE)) / RATE
    shape = np.minimum(1, time / rise) * np.exp(-np.maximum(0, time - rise) / fade)
    return ringing(len(time), hertz, width) * shape


def clap() -> np.ndarray:
    hertz = float(np.exp(random.uniform(np.log(550), np.log(3200))))
    sound = burst(hertz, hertz * random.uniform(0.2, 0.9), random.uniform(0.0003, 0.003), np.exp(random.uniform(np.log(0.0012), np.log(0.012))))
    sound += random.uniform(0, 0.45) * burst(random.uniform(2000, 6500), random.uniform(1500, 4000), 0.0005, random.uniform(0.001, 0.008))
    if random.random() < 0.4:  # fingers land a moment after the palm
        late = int(random.uniform(0.002, 0.009) * RATE)
        sound[late:] += random.uniform(0.2, 0.8) * burst(hertz * random.uniform(1, 2), hertz, 0.0005, 0.005)[:-late]
    return sound


def sample(path: Path) -> np.ndarray:
    rate, sound = wavfile.read(path)
    sound = sound.astype(np.float64) if sound.ndim == 1 else sound.astype(np.float64).mean(axis=1)
    shared = int(np.gcd(rate, RATE))
    sound = resample_poly(sound, RATE // shared, rate // shared)
    start = max(0, int(np.argmax(np.abs(sound) > np.abs(sound).max() * 0.2)) - 32)
    return sound[start : start + RATE // 3] / np.abs(sound).max()


def played(sound: np.ndarray, slowest: float, fastest: float) -> np.ndarray:
    """The same thing by someone else: another speed and pitch, another brightness, a shorter end."""
    places = np.arange(0, len(sound) - 1, np.exp(random.uniform(np.log(slowest), np.log(fastest))))
    sound = np.interp(places, np.arange(len(sound)), sound)
    spectrum, hertz = np.fft.rfft(sound), np.fft.rfftfreq(len(sound), 1 / RATE)
    slope = 10 ** (random.uniform(-7, 5) * np.log2(np.maximum(hertz, 80) / 1200) / 20)
    sound = np.fft.irfft(spectrum * slope, len(sound))
    return sound * np.exp(-np.arange(len(sound)) / RATE / np.exp(random.uniform(np.log(0.006), np.log(0.4))))


def other(objects: list[np.ndarray]) -> np.ndarray:
    """What is as sudden as a clap and is not one."""
    kind = random.integers(7)
    if kind > 4:
        return played(objects[random.integers(len(objects))], 0.6, 1.6)
    if kind == 0:  # a knock on wood
        low = random.uniform(90, 480)
        return burst(low, low * random.uniform(0.15, 0.6), 0.001, random.uniform(0.01, 0.05)) + 0.15 * burst(1800, 1500, 0.0005, 0.003)
    if kind == 1:  # a click, a key, a switch
        return burst(random.uniform(3000, 7500), random.uniform(500, 3500), 0.0002, random.uniform(0.0006, 0.004))
    if kind == 2:  # a step, a dropped book
        return burst(random.uniform(60, 400), random.uniform(80, 500), random.uniform(0.004, 0.02), random.uniform(0.03, 0.09))
    if kind == 3:  # metal, a glass, a note: one pitch that lasts
        time, hertz = np.arange(RATE // 4) / RATE, random.uniform(500, 5000)
        return sum(np.sin(2 * np.pi * hertz * n * time) * np.exp(-time / random.uniform(0.03, 0.4)) / n for n in (1, 2.1, 3.3))
    time = np.arange(RATE // 4) / RATE  # breath, "ts", a cough: noise that comes slowly or stays
    return ringing(len(time), random.uniform(800, 6000), random.uniform(500, 4000)) * np.minimum(1, time / random.uniform(0.008, 0.05)) * np.exp(-time / random.uniform(0.04, 0.3))


def placed(sound: np.ndarray, rooms: list[np.ndarray]) -> np.ndarray:
    """In a room: the sound itself, then its echo, then whatever else is going on there."""
    seconds = float(np.exp(random.uniform(np.log(0.15), np.log(1.3))))
    time = np.arange(int(seconds * RATE)) / RATE
    tail = random.normal(size=len(time)) * np.exp(-6.9 * time / seconds) * np.minimum(1, time / random.uniform(0.001, 0.012))
    size = 1 << 16
    echo = np.fft.irfft(np.fft.rfft(sound, size) * np.fft.rfft(tail, size), size)[: RATE * 3 // 5]
    sound = np.pad(sound, (0, len(echo) - len(sound)))
    here, there = (np.sqrt((part[:320] ** 2).mean()) for part in (sound, echo[80:]))
    heard = sound + echo * here / there * 10 ** (-random.uniform(4, 30) / 20)
    level = 10 ** (random.uniform(-34, -1) / 20)
    out, start = np.zeros(RATE, np.float64), int(RATE * 0.38)
    out[start : start + len(heard)] = heard / np.abs(heard).max() * level
    room = rooms[random.integers(len(rooms))]
    at = random.integers(max(1, len(room) - RATE))
    behind = np.resize(room[at : at + RATE].astype(np.float64), RATE)
    out += behind / (np.sqrt((behind**2).mean()) + 1) * level * 10 ** (-random.uniform(12, 52) / 20)
    return np.clip(out * 32767 + random.normal(0, 2, RATE), -32768, 32767).astype(np.int16)


def looks(sound: np.ndarray, only_loudest: bool = False) -> list[np.ndarray]:
    ears = Sounds()
    found = [began for at in range(0, len(sound), 1280) for _, began in ears.hear(sound[at : at + 1280]) if began]
    if only_loudest and found:
        return [max(found, key=lambda one: one.level).look]
    return [one.look for one in found]


def main(folder: Path, library: Path, target: Path) -> None:
    struck = library / "Idiophones" / "Struck Idiophones"
    hands = [sample(path) for path in sorted((struck / "Claps").glob("*.wav"))]
    objects = [sample(path) for path in sorted(struck.rglob("*.wav")) if path.parent.name not in ("Claps", "Slapstick")]
    print(len(hands), "claps of real hands,", len(objects), "wood blocks, claves and tambourines")
    paths = sorted(folder.rglob("*.wav"))
    random.shuffle(paths)
    rooms = [recording(path) for path in paths[:260]]
    yes = [look for _ in range(5000) for look in looks(placed(clap(), rooms), only_loudest=True)]
    for _ in range(7000):
        yes += looks(placed(played(hands[random.integers(len(hands))], 0.62, 1.5), rooms), only_loudest=True)
    no = [look for _ in range(7000) for look in looks(placed(other(objects), rooms), only_loudest=True)]
    print(len(yes), "claps,", len(no), "other sudden sounds")
    seen = 0
    for path in paths[:2600]:
        sound = recording(path)
        seen += len(sound)
        no += looks(sound)
    print(len(no), "with", round(seen / RATE / 3600, 1), "hours of rooms and speech")
    x, y = np.stack(yes + no), np.r_[np.ones(len(yes)), np.zeros(len(no))].astype(np.float32)
    mean, scale = x.mean(axis=0), x.std(axis=0) + 0.1
    sizes = [x[0].size, 48, 16, 1]
    keys = jax.random.split(jax.random.PRNGKey(2), 4)
    layers = [(jax.random.normal(k, (a, b)) * np.sqrt(2 / a), jnp.zeros(b)) for k, a, b in zip(keys, sizes[:-1], sizes[1:], strict=False)]
    plan = optax.adamw(optax.cosine_decay_schedule(2e-3, 4000), weight_decay=0.03)
    state = plan.init(layers)

    @jax.jit
    def step(layers, state, x, y):
        def loss(layers):
            value = x.reshape(len(x), -1)
            for weights, bias in layers[:-1]:
                value = jax.nn.relu(value @ weights + bias)
            value = (value @ layers[-1][0] + layers[-1][1])[:, 0]
            return optax.sigmoid_binary_cross_entropy(value, y * 0.97 + 0.01).mean()

        value, slope = jax.value_and_grad(loss)(layers)
        change, state = plan.update(slope, state, layers)
        return optax.apply_updates(layers, change), state, value

    for n in range(4000):
        some = np.concatenate([random.integers(len(yes), size=256), random.integers(len(yes), len(x), size=512)])
        seen = (x[some] - mean) / scale + random.normal(0, 0.1, (768, *x[0].shape))
        layers, state, lost = step(layers, state, seen.astype(np.float32), y[some])
        if n % 1000 == 999:
            print(n + 1, "loss", round(float(lost), 4))
    target.mkdir(parents=True, exist_ok=True)
    Head(("clap",), mean.astype(np.float32), scale.astype(np.float32), tuple((np.asarray(a), np.asarray(b)) for a, b in layers)).save(target / "claps.npz")


if __name__ == "__main__":
    main(*(Path(name) for name in sys.argv[1:4]))
