"""Trains the head that knows the wake phrases, and measures it on people and rooms it has never met.

    python train.py <calls.npz> <people.npy,noise.npy,...> <people-test.npy> <noise-test.npy> <out folder> [detector] [width] [seed]

A phrase that belongs to another detector is one more thing that this one must not answer to.

Needs `pip install jax optax`. NEXUS itself needs neither: it multiplies three small matrices.
"""

import json
import sys
from functools import partial
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np
import optax

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from nexus.voice.wake import STEP, WINDOW, Head, Listener
from phrases import DETECTORS

STEPS, HOUR, LEARNED = 14000, 3600 * 16000 / STEP, 0.85
DETECTOR = sys.argv[6] if __name__ == "__main__" and len(sys.argv) > 6 else "wake"
NAMES = DETECTORS[DETECTOR]
WIDTH = int(sys.argv[7]) if __name__ == "__main__" and len(sys.argv) > 7 else 192
# How much each way of saying it weighs, next to one for every other language: the way most people will say it. English
# voices that say it with a French or an Arabic accent weigh half as much as those who speak the language.
SHARES = {"wake": {"en": 5.0, "fr": 5.0, "ar": 5.0}, "fi9": {"ar": 8.0, "fr": 4.0, "en": 3.0}}[DETECTOR]


def looks(steps: np.ndarray, at: np.ndarray) -> np.ndarray:
    return steps[at[:, None] + np.arange(WINDOW)].astype(np.float32)


def forward(layers, value, key=None):
    value = value.reshape(len(value), -1)
    for n, (weights, bias) in enumerate(layers[:-1]):
        value = jax.nn.relu(value @ weights + bias)
        if key is not None:
            key, here = jax.random.split(key)
            value = value * jax.random.bernoulli(here, 0.75, value.shape) / 0.75
    return value @ layers[-1][0] + layers[-1][1]


def train(calls, labels, weights, others, ordinary, seed=0) -> Head:
    random = np.random.default_rng(seed)
    sample = looks(ordinary, random.integers(len(ordinary) - WINDOW, size=20000)).reshape(-1, 96)
    mean, scale = sample.mean(axis=0), sample.std(axis=0) + 1e-3
    sizes = [WINDOW * 96, WIDTH, WIDTH // 2, len(NAMES)]
    keys = jax.random.split(jax.random.PRNGKey(seed), len(sizes))
    layers = [
        (jax.random.normal(key, (a, b)) * np.sqrt(2 / a), jnp.zeros(b) - (4.0 if b == len(NAMES) else 0))
        for key, a, b in zip(keys, sizes[:-1], sizes[1:], strict=False)
    ]
    plan = optax.adamw(optax.warmup_cosine_decay_schedule(1e-5, 1.2e-3, 400, STEPS, 1e-5), weight_decay=0.02)
    state = plan.init(layers)

    @partial(jax.jit, donate_argnums=(0, 1))
    def step(layers, state, x, y, w, key):
        def loss(layers):
            lost = optax.sigmoid_binary_cross_entropy(forward(layers, x, key), y * 0.98 + 0.005)
            return (lost.sum(axis=1) * w).mean()

        value, slope = jax.value_and_grad(loss)(layers)
        change, state = plan.update(slope, state, layers)
        return optax.apply_updates(layers, change), state, value

    score = jax.jit(lambda layers, x: jax.nn.sigmoid(forward(layers, x)).max(axis=1))
    pools = [(others, 384), (ordinary, 1024)]
    hard: list[np.ndarray] = []
    chances = weights / weights.sum()
    key = jax.random.PRNGKey(seed + 1)
    for n in range(STEPS):
        if n in (1500, 3000, 5000, 7000, 9000, 11500):  # what fooled it so far comes back more often
            hard = []
            for steps, _ in pools:
                at = np.arange(0, len(steps) - WINDOW)
                found = np.concatenate(
                    [
                        np.asarray(score(layers, (looks(steps, at[i : i + 8192]) - mean) / scale))
                        for i in range(0, len(at) - 8191, 8192)
                    ]
                )
                worst = at[: len(found)][found > 0.08]
                hard.append(looks(steps, worst[np.argsort(-found[worst])][:12000]) if len(worst) else np.zeros((0, 16, 96)))
            print(n, "still fooled by", [len(some) for some in hard], flush=True)
        call = random.choice(len(calls), 640, p=chances)
        x = [calls[call].astype(np.float32)]
        x += [looks(steps, random.integers(len(steps) - WINDOW, size=size)) for steps, size in pools]
        if hard and sum(map(len, hard)):
            pile = np.concatenate([some for some in hard if len(some)])
            x.append(pile[random.integers(len(pile), size=384)])
        x = np.concatenate(x)
        y = np.zeros((len(x), len(NAMES)), np.float32)
        y[: len(call)] = labels[call]
        w = np.ones(len(x), np.float32) * (1.5 + 4.5 * min(1, n / 5000))
        w[: len(call)] = 1
        # A little earlier or later, and with pieces missing: rooms and microphones do that.
        x = (x - mean) / scale + random.normal(0, 0.08, x.shape).astype(np.float32)
        key, here = jax.random.split(key)
        layers, state, lost = step(layers, state, x, y, w, here)
        if n % 1000 == 0:
            print(n, "loss", round(float(lost), 4), flush=True)
    return Head(
        tuple(NAMES),
        np.asarray(np.broadcast_to(mean, (WINDOW, 96)), np.float32),
        np.asarray(np.broadcast_to(scale, (WINDOW, 96)), np.float32),
        tuple((np.asarray(a), np.asarray(b)) for a, b in layers),
    )


def alarms(scores: np.ndarray, threshold: float) -> int:
    """How often the listener would wake, with its own rules."""
    over = (scores > threshold).astype(np.int32)
    ready = np.flatnonzero(np.convolve(over, np.ones(Listener._LOOKS, np.int32))[: len(over)] >= Listener._NEEDED)
    count, free = 0, -1
    for at in ready:
        if at > free:
            count, free = count + 1, at + Listener._REST
    return count


def all_scores(head: Head, steps: np.ndarray) -> np.ndarray:
    at = np.arange(len(steps) - WINDOW)
    return np.concatenate([head.scores(looks(steps, at[i : i + 8192])) for i in range(0, len(at), 8192)])


def main() -> None:
    store, rows = np.load(sys.argv[1]), json.loads(Path(sys.argv[1]).with_suffix(".json").read_text())
    # The end of each is not learned from. It says from which score on something is a call.
    files = [np.load(name) for name in sys.argv[2].split(",")]
    ordinary = np.concatenate([steps[: int(len(steps) * LEARNED)] for steps in files])
    kept_back = np.concatenate([steps[int(len(steps) * LEARNED) :] for steps in files])
    people, noise, target = np.load(sys.argv[3]), np.load(sys.argv[4]), Path(sys.argv[5])
    test = np.array([row["test"] for row in rows])
    call_row, other_row = store["call_row"], store["other_row"]
    learn = ~test[call_row]
    labels = np.array([[row["phrase"] == name for name in NAMES] for row in rows], np.float32)[call_row]
    kinds = np.array([f"{row['phrase']} {row['language']} {row.get('accent') and 'like'}" for row in rows])[call_row]
    names, places = np.unique(kinds[learn], return_inverse=True)
    shares = [
        SHARES.get(language, 1.0) * (0.5 if like == "like" else 1.0) if phrase in NAMES else 0.5
        for phrase, language, like in (name.split(" ") for name in names)
    ]
    weights = np.array(shares)[places] / np.bincount(places)[places]
    others = store["others"][~test[other_row]]
    print(learn.sum(), "windows with a call,", len(others), "steps of near misses,", round(len(ordinary) / HOUR, 1), "hours of the rest")
    head = train(store["calls"][learn], labels[learn], weights, others, ordinary, int(sys.argv[8]) if len(sys.argv) > 8 else 0)
    target.mkdir(parents=True, exist_ok=True)
    head.save(target / "head.npz")

    chosen_with = all_scores(head, kept_back)
    print(f"\nin {len(kept_back) / HOUR:.1f} h that were not learned from, calls by mistake:")
    for n, name in enumerate(NAMES):
        print(f"  {name:15}", "  ".join(f"{level}: {alarms(chosen_with[:, n], level)}" for level in (0.2, 0.5, 0.8, 0.9, 0.95, 0.98, 0.99)))
    np.save(target / "kept-back.npy", chosen_with)

    speech, rooms = all_scores(head, people), all_scores(head, noise)
    near = all_scores(head, store["others"][test[other_row]])
    kept = np.flatnonzero(~learn)
    found = head.scores(store["calls"][kept].astype(np.float32))
    for n, name in enumerate(NAMES):
        print(f"\n{name}: false alarms in {len(people) / HOUR:.1f} h of speech, {len(noise) / HOUR:.1f} h of noise, {len(near) / HOUR * 60:.0f} min of near misses")
        for threshold in (0.2, 0.35, 0.5, 0.65, 0.8, 0.9, 0.95):
            hit: dict[str, list[bool]] = {}
            for row in np.unique(call_row[kept]):
                if rows[row]["phrase"] != name:
                    continue
                here = call_row[kept] == row
                for clean in (True, False):
                    mine = here & (store["call_clean"][kept] == clean)
                    label = f"{rows[row]['language'] if 'l2arctic' not in rows[row]['voice'] else 'l2'} {'quiet' if clean else 'noisy'}"
                    copies = 1 if clean else 4
                    peaks = (found[mine, n] > threshold).sum()
                    hit.setdefault(label, []).append(peaks / max(1, mine.sum()))
                    del copies
            text = "  ".join(f"{label} {np.mean(value) * 100:.0f}%" for label, value in sorted(hit.items()))
            print(f"  {threshold:.2f}  speech {alarms(speech[:, n], threshold):3d}  noise {alarms(rooms[:, n], threshold):3d}  near {alarms(near[:, n], threshold):3d}   {text}")


if __name__ == "__main__":
    main()
