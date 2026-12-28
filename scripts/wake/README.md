# The detectors of the wake phrases, of two claps and of speech, and who speaks over NEXUS

`backend/nexus/voice/models/wake.npz` (567 kB) knows “Hey Jarvis”, “Wake up Jarvis” and “Hey NEXUS”, and `fi9.npz`
beside it (567 kB) knows “Fi9 Jarvis”, which is Darija for “wake up, Jarvis”. Each is a small network on top of the
embedding that is already part of NEXUS. Everything they were made from is fetched and made by the scripts in this
folder, so they can be made again from nothing. The data is not part of the repository: only the detectors are.

## Making it again

About two hours on two processor cores, and 8 GB of disk.

```
python gather.py DATA voices speech sounds music television  # the last one is made from the two before it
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

The second detector hears the same rooms, noise, music and people, and voices of its own: every one that speaks Arabic
says the phrase five times as often, and one of them is Moroccan. What nearly sounds like it (“fi9t bekri”, “fin
Jarvis”, “rfi9i”) is said as well, and has to leave it asleep. It learned beside the first one's calls, which must not
wake it either. About 45 minutes:

```
python speak.py DATA/voices DATA/said-fi9 0/2 fi9
python speak.py DATA/voices DATA/said-fi9 1/2 fi9
python hear.py calls DATA/said-fi9/voices-0 DATA/noise DATA/people DATA/feat/fi9-0.npz
python hear.py calls DATA/said-fi9/voices-1 DATA/noise DATA/people DATA/feat/fi9-1.npz
python join.py DATA/feat/calls-0.npz DATA/feat/calls-1.npz DATA/feat/fi9-0.npz DATA/feat/fi9-1.npz DATA/feat/fi9.npz
python train.py DATA/feat/fi9.npz <the same four files as above> DATA/feat/people-test.npy DATA/feat/noise-test.npy DATA/out-fi9 fi9
```

More voices and more ways to say the phrases have been added to `gather.py`, `speak.py` and `phrases.py` since these two
detectors were made. Made again today, they would learn from more.

`speak.py` needs the voices of Piper, Coqui and Kokoro, which sherpa-onnx 2 no longer speaks. NEXUS ships
sherpa-onnx 2, so the voices are made in an environment of their own: `pip install "sherpa-onnx<2" numpy scipy`.
`train.py` needs `jax` and `optax`. NEXUS needs neither: it multiplies three small matrices.

Then copy `DATA/out/head.npz` to `backend/nexus/voice/models/wake.npz` and `DATA/out-fi9/head.npz` to `fi9.npz`, and let the whole conversation run on it:
`NEXUS_TEST_MODELS=<models folder> pytest backend/tests/test_room.py`.

## What it was measured on

Nothing below was trained with: other people, other recordings, other pieces of music.

**How often it hears its name**, with the ear set to *balanced*, in a quiet room and in a noisy one:

| | English | English with an accent | French | Arabic |
| :-- | :-- | :-- | :-- | :-- |
| Hey Jarvis | 97% / 79% | 88% / 70% | 76% / 38% | 80% / 51% |
| Wake up Jarvis | 99% / 86% | 91% / 71% | 81% / 55% | 93% / 69% |
| Hey NEXUS | 98% / 72% | 92% / 67% | 90% / 53% | 72% / 42% |
| Fi9 Jarvis | 92% / 60% | 74% / 56% | 86% / 45% | 80% / 51% |

**How often it wakes by mistake**, with the ear set to *balanced*:

| What was played | For how long | Hey Jarvis | Wake up Jarvis | Hey NEXUS | Fi9 Jarvis |
| :-- | :-- | :-- | :-- | :-- | :-- |
| People reading aloud (LibriSpeech test-clean) | 5.4 h | 0 | 0 | 0 | 0 |
| Moroccans talking, with French and English words (two sets of recordings) | 1.8 h | 1 | 0 | 7 | 0 |
| Sounds of a home and a street (ESC-50, fold 5) | 0.5 h | 0 | 0 | 0 | 0 |
| Music, ten kinds (GTZAN, every eighth recording) | 65 min | 0 | 0 | 0 | 0 |
| A television: people talking as loud as music | 30 min | 0 | 0 | 0 | 0 |
| A television: people talking twice as loud as music | 30 min | 1 | 0 | 0 | 0 |
| NEXUS itself, saying every sentence it knows, in two or three voices | 38 to 62 min | 0 | 0 | 0 | 1 |
| Sentences made to be mistaken for the phrase | 64 and 86 min | 11 | 2 | 24 | 25 |

Set to *keen*, the same two hours of music and television wake the first detector four times and the second one never.
Set to *careful*, once and never.

The Moroccan recordings are the two parts of `Morocco-MITNRA-Labs/DarijaCS-asr-eval` (CC BY 4.0). “Hey NEXUS” is
the phrase that ordinary Darija comes closest to, which is one more reason why it is not listened for unless somebody
turns it on.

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

## Two claps

`backend/nexus/voice/models/claps.npz` (405 kB) says how much a sudden sound is like a clap. Whether two of them are
two claps is decided by the few rules in `Pair.claps`.

```
python gather.py DATA hands                # claps and knocks from FSD50K, only what may be used freely
python claps.py learn DATA DATA/out-claps
python claps.py measure DATA DATA/out-claps
```

It learned from 827 claps by 345 people and from 2,697 knocks, clicks, slams, drums and coughs, each played many times
in other rooms, near and far, too loud for the microphone, and cut short the way the noise filter of a laptop does.
Everything below is from other recordings: 29 people, some of them in a tunnel, a swimming pool or a group of
children, clapping twice, 0.16 to 0.62 seconds apart, over the sound of a room.

| | 0.6 | now |
| :-- | :-- | :-- |
| Two claps, near | 24% | 58% |
| Two claps, far | 16% | 54% |
| Two claps, too loud for the microphone | 28% | 71% |

An ordinary clap in an ordinary room does better than these averages: twelve of the 29 people are heard more than three
times in four, and the claps of four of them, one in front of a laptop, are part of the tests
(`backend/tests/test_detectors.py`).

| What was played | For how long | Wakes |
| :-- | :-- | :-- |
| People reading aloud | 5.4 h | 0 |
| Music, ten kinds | 1.1 h | 0 |
| A television | 0.5 h | 0 |
| Sounds of a home and a street, one after the other (ESC-50, fold 5) | 0.5 h | 14: fireworks, a crackling fire, water drops |
| Applause | 15 recordings | 7: at its beginning or its end |

**What the noise cleaner of a laptop leaves of them.** 150 of these pairs, as they are and cleaned first:

| | Near | Far | Too loud |
| :-- | :-- | :-- | :-- |
| As they are | 64% | 60% | 70% |
| The cleaner of WebRTC, at its strongest | 70% | 54% | 74% |
| RNNoise, a small network that lets only voices through | 6% | 0% | 0% |

Laptops of the last years have a cleaner of the second kind. So on Windows NEXUS opens the microphone a second time,
without the effects of its driver, and listens for claps there (`infrastructure/sound.py`). That there is such a way, and
what comes through it, depends on the driver: it was not tried on a laptop. When two sounds were nearly two claps, the
trial in Settings and the flight recorder say what spoke against them.

**What was tried and left out.** A second network that weighed the pairs. On the people it learned from it was better
than the rules, and on everybody else worse.

## Somebody speaks

`backend/nexus/voice/models/speech.onnx` (1.25 MB) is Silero VAD 6.3 as its makers publish it, in the form for 16 kHz.
Nothing was taught here. What was measured is how sure it has to be, and for how long, before a sound is a sentence:

```
python speech.py measure DATA          # DATA/words: the test set of Speech Commands, one folder for each word
```

Until 0.8 NEXUS used version 4, which came with the hearing, and waited for 0.2 seconds of speech above 0.5. In a
conversation with the installed program on Windows it did not notice “Open Notepad” at all, twice. Now it is version 6.3,
part of the program, with 0.1 seconds above 0.35. 411 single words (yes, no, stop, go, up, off, on) by as many recordings
of real people:

| Not noticed at all | 0.7 | now |
| :-- | :-- | :-- |
| Near | 11% | 1% |
| Far from the microphone | 26% | 4% |
| Far, in a louder room | 74% | 4% |

| Taken for a voice | For how long | 0.7 | now |
| :-- | :-- | :-- | :-- |
| Sounds of a home and a street (ESC-50, fold 5) | 33 min | 55 | 53 |
| Music, ten kinds, many with singing (GTZAN, every eighth recording) | 65 min | 262 | 270 |

What is taken for a voice by mistake costs a look by the hearing, which then finds no words in it. A word that is not noticed
is lost. A microphone that hears its user softly is also made louder for this detector, by what the voice was like when it
said the name (`assistant.py`), and what led up to the word is found by its loudness (`_onset` in `engine.py`).

## Speaking over NEXUS

Whoever speaks while NEXUS does stops it, with its name or without. For that its own voice has to be taken out of its
microphone first. `backend/nexus/voice/echo.py` does it, with numpy and nothing else to install:

- how late the sound comes back is found by comparing what was played with what is heard,
- a filter learns the way from the loudspeaker through the room to the microphone, and follows the two clocks,
- `backend/nexus/voice/models/apart.npz` (261 kB) tells what a small loudspeaker bent out of shape from somebody who
  speaks, in 28 bands, every 16 ms.

### Making it again

About five hours on two processor cores, and 40 GB of disk.

```
python gather.py DATA voices speech sounds music rooms devices
python speak.py DATA/voices DATA/said-over 0/2 over       # its name and short words such as “stop”, in three languages
python speak.py DATA/voices DATA/said-over 1/2 over
python apart.py own <models> DATA/own                     # what NEXUS says, in six of its voices
python apart.py scenes DATA DATA/scenes 0/2               # 53 hours in which NEXUS speaks, and often somebody else
python apart.py scenes DATA DATA/scenes 1/2
python apart.py teach DATA/scenes DATA/out/apart.npz
python apart.py judge DATA DATA/out/apart.npz devices-dev # to choose with. `devices-test` is for the end
```

`<models>` is the models folder of an installed NEXUS. The devices are recordings of the AEC Challenge of Microsoft: what
hundreds of real computers and telephones played, and what their own microphones heard of it. Microsoft gives them away
to teach echo cancellers with, as they are. Its page names no licence for the recordings themselves. None of them is in the
repository.

### What was compared

The same 96 scenes for each, on Windows Server 2025, with `python over.py ways tests windows_echo.exe`: NEXUS speaks in
one of four rooms as they were measured, through a small loudspeaker that bends its voice, and somebody says “Hey
Jarvis”. Behind each way the same detector listens. The person is as loud as what comes back, or half as loud.

| | The person as loud | Half as loud | Its voice is softer by | It costs |
| :-- | :-- | :-- | :-- | :-- |
| Nothing | 12 of 96 | 5 of 96 | | |
| The canceller of Windows | 29 of 96 | 15 of 96 | 5 dB | not measured |
| WebRTC, with its suppressor | 58 of 96 | 44 of 96 | 39 dB | 0.9% of a core |
| The filter of NEXUS alone | 89 of 96 | 80 of 96 | 21 dB | 1.4% of a core |
| **The filter with the small network** | **96 of 96** | **93 of 96** | 38 dB | 1.7% of a core |

A call was heard where nobody had called once with WebRTC in each column, and never with the others.

- **Windows** has a canceller of its own, the Voice Capture DSP, measured with `windows_echo.cpp`. A program can also ask
  for one by opening the microphone as a call does. Then the driver of each computer decides what is done, and Windows
  makes every other sound softer while the call lasts. That way needs a sound card, so it was not measured.
- **WebRTC** is what browsers use (`pywebrtc-audio` 0.2.0, Apache-2.0, a wheel of 0.5 MB for Python 3.13 on Windows). It
  takes the voice of NEXUS away best, and with it much of whoever speaks at the same time.
- **The filter** alone leaves what is said over it as it was, and also what the loudspeaker added to the voice of NEXUS.
- **The filter with the small network** is what NEXUS uses.

### On real devices

`python over.py ways DATA devices-test` plays recordings of devices that nothing was taught or chosen with. What was
played on them is not NEXUS but people who read aloud, and most of them are telephones, some with a cleaning of their own.

| | The person as loud | Half as loud | What was played is softer by |
| :-- | :-- | :-- | :-- |
| Nothing | 32 of 96 | 28 of 96 | |
| WebRTC, with its suppressor | 43 of 96 | 36 of 96 | 19 dB |
| The filter of NEXUS alone | 59 of 96 | 49 of 96 | 5 dB |
| **The filter with the small network** | **74 of 96** | **57 of 96** | 22 dB |

`python apart.py judge DATA <network> devices-test`, on the same devices: in 65 minutes in which nobody spoke, what was
played was taken for somebody 53 times, on 43 of 169 devices. Two real people at once were noticed in 182 of 186
recordings. Of 48 times each, a word said over it was noticed within 0.6 seconds:

| | “Stop” | “7bess” | “Safi” | “Hey Jarvis” |
| :-- | :-- | :-- | :-- | :-- |
| As loud as what comes back, in a room / on a device | 48 / 46 | 46 / 47 | 48 / 46 | 48 / 47 |
| Half as loud | 48 / 43 | 44 / 45 | 48 / 44 | 48 / 47 |

An hour of its own voice in the four rooms was never taken for somebody.

### All of NEXUS

`python over.py nexus DATA <models>`: the whole program with its real models, in the same four rooms. Time passes there
only when a block of sound has been heard, so a slow computer changes nothing. 48 calls by as many synthetic voices, all of
them kept from teaching, a third each in English, French and Arabic.

**Its name, said over its voice.** So many times of 48 it falls silent for it. “Before” is the detector alone, with nothing
that takes the voice of NEXUS out of its microphone:

| Its voice comes back | How loud the person is | Before | “Hey Jarvis” | “Wake up Jarvis” | “Fi9 Jarvis” |
| :-- | :-- | :-- | :-- | :-- | :-- |
| Not at all: headphones | 1 | 48 | 48 | 48 | 48 |
| A tenth as loud as it was played | 1 | 46 | 47 | 47 | 48 |
| Half as loud as it was played | 1, which is as loud as what comes back | 17 | **48** | **48** | **48** |
| Half as loud as it was played | 2 | 29 | 47 | 47 | 48 |
| Half as loud as it was played | 4 | 40 | 48 | 48 | 48 |

It does not only fall silent: in 39 to 48 of 48 it also knew that it was called. In the others it is silent and listens. The
line in bold was measured on the code as it is now. The others, and the same line with 47, 48 and 48, are from before the
last rule for short words, which does not touch them.

**A short word, said over its voice**, which comes back half as loud. The person is as loud as that. The seconds count from
the first sound of the word to silence:

| Of 48 | Silent | Within 0.6 s | Half of them within | The slowest | Stays silent |
| :-- | :-- | :-- | :-- | :-- | :-- |
| “Stop” | 48 | 48 | 0.24 s | 0.48 s | 48 |
| “7bess” | 47 | 46 | 0.24 s | 0.72 s | 43 |
| “Safi” | 47 | 47 | 0.24 s | 0.32 s | 46 |
| “Wait” | 48 | 48 | 0.24 s | 0.32 s | 48 |

Before, none of these words stopped it. Where it does not stay silent, the hearing made something else of the word, and
NEXUS goes on with its sentence.

**Ten minutes of its own voice** in each of the four rooms, as loud in the microphone as a person: it never stopped itself and
never woke itself. Taking its voice out of its microphone cost 1.9 to 2.4% of one core (Intel Xeon, 2.1 GHz) while the
room held it, and 0.02 to 0.03% in the minute after that. Twelve seconds after its last word the line to the loudspeaker
closes, and from then on nothing of this runs.

**Its name right after its last word**, when it was deaf for half a second before: understood 44 times of 48 at once, 44
times 0.2 seconds later, and 48 times 0.4 seconds later. The hearing had to read some of these calls.

### What these numbers do not say

- **No laptop was in it.** The rooms are measured ones and the devices recorded ones, but NEXUS has not been tried with a
  loudspeaker and a microphone of its own. `docs/TRIAL.md` is how that is done.
- On one real device in four NEXUS takes its own voice for somebody else's within half a minute. It then stops for a
  moment, reads what it heard, and goes on. When that has happened twice, it no longer stops for a voice alone, and listens
  for its name and for “stop” beside its own voice.
- Everybody who speaks over NEXUS here is synthetic, except in the recordings of two people at once.
