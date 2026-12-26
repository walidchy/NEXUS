# The detector of the wake phrases

`backend/nexus/voice/models/wake.npz` (567 kB) knows “Hey Jarvis”, “Wake up Jarvis” and “Hey NEXUS”. It is a
small network on top of the embedding that is already part of NEXUS. Everything it was made from is fetched and
made by the scripts in this folder, so it can be made again from nothing. The data is not part of the
repository: only the detector is.

## Making it again

About two hours on two processor cores, and 8 GB of disk.

```
python gather.py DATA                                   # voices, speech, sounds, music; makes the television mixes
python speak.py DATA/voices DATA/said 0/2               # the phrases and the near misses, by several hundred voices
python speak.py DATA/voices DATA/said 1/2               #   (the two halves can run side by side)
python hear.py calls DATA/said/voices-0 DATA/noise DATA/people DATA/feat/calls-0.npz
python hear.py calls DATA/said/voices-1 DATA/noise DATA/people DATA/feat/calls-1.npz
python join.py DATA/feat/calls-0.npz DATA/feat/calls-1.npz DATA/feat/calls.npz
python hear.py people DATA/people DATA/feat/people.npy 3
python hear.py people DATA/noise DATA/feat/noise.npy
python hear.py people DATA/music DATA/feat/music.npy 3
python hear.py people DATA/television DATA/feat/television.npy 2
python hear.py people DATA/people-test DATA/feat/people-test.npy 2
python hear.py people DATA/noise-test DATA/feat/noise-test.npy
python train.py DATA/feat/calls.npz DATA/feat/people.npy,DATA/feat/noise.npy,DATA/feat/music.npy,DATA/feat/television.npy \
       DATA/feat/people-test.npy DATA/feat/noise-test.npy DATA/out
python rooms.py DATA/out/head.npz music DATA/packed/gtzan/data/genres.tar.gz DATA/people-test
python rooms.py DATA/out/head.npz own <the models folder of an installed NEXUS>
```

`speak.py` needs the voices of Piper, Coqui and Kokoro, which sherpa-onnx 2 no longer speaks. NEXUS ships
sherpa-onnx 2, so the voices are made in an environment of their own: `pip install "sherpa-onnx<2" numpy scipy`.
`train.py` needs `jax` and `optax`. NEXUS needs neither: it multiplies three small matrices.

Then copy `DATA/out/head.npz` to `backend/nexus/voice/models/wake.npz`, and let the whole conversation run on it:
`NEXUS_TEST_MODELS=<models folder> pytest backend/tests/test_room.py`.

## What it was measured on

Nothing below was trained with: other people, other recordings, other pieces of music.

**How often it hears its name**, with the ear set to *balanced*, in a quiet room and in a noisy one:

| | English | English with an accent | French | Arabic |
| :-- | :-- | :-- | :-- | :-- |
| Hey Jarvis | 97% / 79% | 88% / 70% | 76% / 38% | 80% / 51% |
| Wake up Jarvis | 99% / 86% | 91% / 71% | 81% / 55% | 93% / 69% |
| Hey NEXUS | 98% / 72% | 92% / 67% | 90% / 53% | 72% / 42% |

**How often it wakes by mistake**, with the ear set to *balanced*:

| What was played | For how long | Hey Jarvis | Wake up Jarvis | Hey NEXUS |
| :-- | :-- | :-- | :-- | :-- |
| People reading aloud (LibriSpeech test-clean) | 1.8 h | 0 | 0 | 0 |
| Sounds of a home and a street (ESC-50, fold 5) | 0.5 h | 0 | 0 | 0 |
| Music, ten kinds (GTZAN, every eighth recording) | 65 min | 0 | 0 | 0 |
| A television: people talking as loud as music | 30 min | 0 | 0 | 0 |
| A television: people talking twice as loud as music | 30 min | 1 | 0 | 0 |
| NEXUS itself, saying every sentence it knows, in two voices | 38 min | 0 | 0 | 0 |
| Sentences made to be mistaken for the phrase | 64 min | 11 | 2 | 24 |

Set to *keen*, the same two hours of music and television wake it four times. Set to *careful*, once.

When NEXUS says its own name aloud, “Hey NEXUS” answers to it once or twice in half a minute of such
sentences. While it runs, NEXUS knows where in its own words that happens and does not take it for a call:
`backend/tests/test_room.py` lets it say “I'm NEXUS” into its own microphone.

**Why music and television are in the training.** The first detector was trained without them. It never woke
on people reading aloud, and on the same music and television it woke 16 times in two hours: 8 times in the hour
of music, and 8 times in the hour of television. That was found by measuring, not by its training score, and
it is why `rooms.py` exists.

## What these numbers do not say

- **Every voice that says the phrases is a synthetic one**, several hundred of them. No recording of a real
  person was used, so how it does in a real room, with a real microphone, is not known until it is tried.
- French and Arabic accents are heard less well than English ones, and a noisy room costs a fifth to a half.
- A phrase of your own choice is not possible without training a detector for it.
