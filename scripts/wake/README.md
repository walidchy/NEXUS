# The detectors of the wake phrases, of two claps and of speech, and who speaks over NEXUS

`backend/nexus/voice/models/wake.npz` (1.9 MB) knows “Hey Jarvis”, “Wake up Jarvis” and “Hey NEXUS”, and `fi9.npz`
beside it (1.9 MB) knows “Fi9 Jarvis”, which is Darija for “wake up, Jarvis”. Each is four small networks on top of the
embedding that is already part of NEXUS. They learned the same thing from another beginning each, and their mean counts:
what only one of them takes for a call is rarely one.

They do not decide alone. What they are sure of wakes NEXUS at once, if nobody was speaking right before it. What may
have been a call is read by the hearing, which is told to expect its name. It is a call when the name ends it, or begins
an order: “Hey Jarvis, what is the”.

Everything they were made from is fetched and made by the scripts in this folder, so they can be made again from
nothing. The data is not part of the repository: only the detectors are.

## Making it again

About nine hours on four processor cores. Every step can be cut into parts that run side by side.

```
python gather.py DATA voices speech talk sounds music television rooms
python speak.py DATA/voices DATA/said 0/8                  # the phrases and the near misses, by all the voices
python speak.py DATA/voices DATA/said-fi9 0/8 fi9          #   and so on, up to 7/8
python hear.py calls DATA/said/voices-0 DATA DATA/feat/calls-0.npz          # what the detectors see of a call, in many
python hear.py calls DATA/said-fi9/voices-0 DATA DATA/feat/fi9-0.npz        #   rooms: the same for each part
python hear.py people DATA/talk DATA/feat/talk.npy         # what is no call: the same for people, music, television, noise
python hear.py people DATA/talk DATA/feat/talk-hard.npy 12 DATA             # and again as it sounds in a room, far and near
python hear.py people DATA/people-test DATA/feat/people-test.npy 2
python hear.py people DATA/noise-test DATA/feat/noise-test.npy
python join.py DATA/feat/calls-*.npz DATA/wake-calls.npz
python join.py DATA/feat/calls-*.npz DATA/feat/fi9-*.npz DATA/fi9-calls.npz
python train.py DATA/wake-calls.npz <what is no call, with commas between> DATA/feat/people-test.npy \
       DATA/feat/noise-test.npy DATA/out/wake-0 wake 160 0                  # and with 1, 2 and 3 at the end
python train.py DATA/fi9-calls.npz <the same> DATA/feat/people-test.npy DATA/feat/noise-test.npy DATA/out/fi9-0 fi9 160 0
python join.py DATA/out/wake-*/head.npz DATA/out/wake.npz                   # four that learned apart, as one
python join.py DATA/out/fi9-*/head.npz DATA/out/fi9.npz
```

Then copy both to `backend/nexus/voice/models`, measure them as NEXUS uses them, and let the whole conversation run on
them:

```
python called.py calls DATA <models>       # calls by voices that nothing was taught with
python called.py hours DATA <models>       # and hours in which nobody calls
NEXUS_TEST_MODELS=<models> pytest backend/tests/test_room.py
```

`<models>` is the models folder of an installed NEXUS. `speak.py` needs the voices of Piper, Coqui and Kokoro, which
sherpa-onnx 2 no longer speaks. NEXUS ships sherpa-onnx 2, so the voices are made in an environment of their own:
`pip install "sherpa-onnx<2" numpy scipy`. `train.py` needs `jax` and `optax`. NEXUS needs neither: it multiplies three
small matrices, four times.

**What it learns from.** 1,035 voices say the phrases: English ones, English ones that say them the way a French or an
Arabic speaker would, and French, Arabic, Moroccan and other ones, some of them mixed from the voices NEXUS speaks with.
Each call is heard in several rooms, half of them measured ones, near and far, down to a microphone that hears next to
nothing, and next to noise, music or a television. What is no call are 66 hours of people who read in English, French
and Arabic, music, sounds of a home and televisions, as they are and as they sound in such rooms.

## What it was measured on

Nothing below was taught with: other voices, other people, other recordings, other pieces of music. “0.8” is NEXUS 0.8,
measured on the same calls and the same hours in the same way, with the hearing behind its detectors as it was then. The
hearing for English and French is the one that reads here.

```
python gather.py DATA more last                       # two more days of recordings, beside those of the test above
python speak.py DATA/voices DATA/said-near 0/1 near   # sentences made to be mistaken for a call
python speak.py DATA/voices DATA/said-read 0/1 read   # the three sentences of “Learn my voice”
python called.py calls DATA <models>                  # and so on: breath, hours, more, last, near, quiet, owner, darija
```

**How often it hears its name**, of a hundred calls in a quiet room / in a noisy one:

| | French | Arabic | English | English with an accent |
| :-- | :-- | :-- | :-- | :-- |
| “Hey Jarvis”, 0.8 | 91 / 51 | 84 / 60 | 99 / 85 | 94 / 78 |
| “Hey Jarvis”, now | **94 / 77** | **96 / 82** | 98 / 93 | 92 / 83 |
| “Wake up Jarvis”, 0.8 | 93 / 77 | 85 / 71 | 99 / 94 | 94 / 71 |
| “Wake up Jarvis”, now | **100 / 87** | **99 / 88** | 100 / 97 | 95 / 85 |
| “Fi9 Jarvis”, 0.8 | 99 / 69 | 76 / 55 | 98 / 84 | 88 / 69 |
| “Fi9 Jarvis”, now | **99 / 88** | **93 / 77** | 100 / 89 | 88 / 69 |

The calls that count for the accents are the French and the Arabic ones. Those in English with an accent are by the
voices of eight people with another first language, two of them Arabic, and are only 64 for each phrase. In the noisy
room a sound of a home is up to as loud as the caller, the room echoes, the microphone is a poor one, and in three calls
of ten somebody else was speaking until just before.

**With an order right after the call**, in one breath (`called.py breath`): “Hey Jarvis, what is the weather like
today?” These are the three sentences of “Learn my voice”, by the same voices, two in three of them with “Hey Jarvis”:

| | French | Arabic | English | English with an accent |
| :-- | :-- | :-- | :-- | :-- |
| 0.8 | 98 / 60 | 96 / 75 | 100 / 87 | 96 / 83 |
| Now | **96 / 75** | **98 / 82** | 100 / 94 | 92 / 83 |

When such a call is read the order has begun, so the name counts at the beginning of what is read as well as at its end.
NEXUS was sure at once of 83 / 46 of the French ones and 96 / 59 of the Arabic ones, and with 0.8 of 98 / 60 and 96 /
75. There are only 48 French sentences, 51 Arabic ones, and 24 in English with an accent.

**How often it wakes by mistake**, in three days of people who do not call, of music and of television:

| What was played | For how long | 0.8 | Now |
| :-- | :-- | :-- | :-- |
| People who read aloud in English (LibriSpeech) | 17.0 h | 18 | 1 |
| The same in French (FLEURS, Multilingual LibriSpeech) | 22.9 h | 87 | 1 |
| The same in Arabic (FLEURS) | 1.4 h | 2 | 0 |
| Moroccans who talk, with French and English words (two sets of recordings) | 22.1 h | 29 | 1 |
| Music (GTZAN, Free Music Archive) | 10.0 h | 7 | 1 |
| A television: people talking over music | 6.6 h | 20 | 0 |
| Sounds of a home and a street (ESC-50, fold 5) | 0.6 h | 0 | 0 |
| **All of it** | 80.7 h | 163 | **4** |

- The first day, 13.2 hours, is the one that was always measured: 9 times with 0.8, and once now, for a song in which
  the hearing read “It's Jarvis.”
- The second day, 32.3 hours, has other books, other Moroccans and other music: 83 times with 0.8, and twice now, for a
  word in an English book and for one that the hearing read as “Jarvis Dome.” It also changed something. The new
  detectors were sure of five words on it that were no call, four of them in the middle of a sentence, such as “arrêtez”
  and “trahison”. Since then, whatever comes out of the middle of speech is read before it counts (`stands_alone` in
  `assistant.py`).
- The third day, 35.1 hours, was kept for the end, and nothing was chosen on it: 71 times with 0.8. It was played three
  times. The new detectors woke NEXUS not once. Then they were given more time for the end of a phrase, so that more
  calls count at once, and it woke once: for “Et quinze jours après, Jarvis.”, as the hearing read it. With the rule for
  orders in the same breath it was that one again.

What the hearing writes depends a little on the processor. Eight computers of GitHub read one sentence in Darija: seven
wrote “Yes.”, and the only one without the instructions called VNNI wrote “Yes will in Jarvis.” and woke NEXUS. So a
mistake comes or goes with the computer. Of the calls above, measured on two computers that did not write the same, up
to two in a hundred more or fewer were heard.

**Sentences made to be mistaken for a call**, by the voices that are kept apart:

| | How many | 0.8 | Now |
| :-- | :-- | :-- | :-- |
| With its name in them: “Listen, Jarvis.”, “Speak to Jarvis.” | 167 | 37 | 73 |
| Without its name: “Quick, a jar!”, “Et j'arrive.” | 1,330 | 39 | 17 |

A name at the end of a few words is a call: “Thank you, Jarvis.” is answered. “Do you know Jarvis?” is not, as long as
the detector was not nearly sure. What begins with the name is one when the detector was half sure.

**What it costs.** Waiting for a call takes 2.4% of one core (Intel Xeon, 2.1 GHz), where it took 2.1%. A call that is
read first wakes NEXUS up to a second later than one it is sure of: 0.4 seconds in which it may still become a clear
one, and 0.6 to read it. The time in which an order may follow, before NEXUS greets, begins with the call all the same:
in the simulated room the greeting came 0.8 seconds after the last sound of a call that had to be read, and 0.64 after a
clear one. When the hearing has left the memory, as it does some time after the last word, reading takes 2.5 seconds
more. So many of a hundred calls wake it at once, in the quiet room / in the noisy one:

| | French | Arabic | English | English with an accent |
| :-- | :-- | :-- | :-- | :-- |
| “Hey Jarvis”, 0.8 | 85 / 47 | 84 / 60 | 99 / 84 | 94 / 78 |
| “Hey Jarvis”, now | 84 / 43 | 88 / 59 | 92 / 60 | 80 / 39 |
| “Wake up Jarvis”, 0.8 | 90 / 74 | 85 / 71 | 99 / 92 | 94 / 69 |
| “Wake up Jarvis”, now | 98 / 65 | 97 / 76 | 100 / 84 | 92 / 53 |
| “Fi9 Jarvis”, 0.8 | 97 / 65 | 76 / 55 | 98 / 84 | 86 / 69 |
| “Fi9 Jarvis”, now | 85 / 55 | 85 / 49 | 96 / 56 | 69 / 47 |

In a noisy room, and in English, 0.8 answered more of them at once. It was content with less, and its mistakes came from
that.

**Quiet and far voices**: the same calls made softer, in front of a microphone whose own noise stays what it is, as with
the weak one of a laptop. The mean of the three phrases, in the quiet room / in the noisy one:

| | French, 0.8 | French, now | Arabic, 0.8 | Arabic, now |
| :-- | :-- | :-- | :-- | :-- |
| As loud as ever | 94 / 66 | 98 / 84 | 82 / 62 | 96 / 82 |
| 10 dB softer | 94 / 64 | 97 / 82 | 82 / 60 | 97 / 83 |
| 20 dB softer | 96 / 64 | 98 / 80 | 81 / 62 | 96 / 77 |
| 30 dB softer | 92 / 56 | 96 / 64 | 78 / 48 | 96 / 63 |

Bringing the sound to one level first was tried with both, and is not done: 0.8 heard up to 8 calls fewer of a hundred
that way, and the new detectors up to 3 fewer and never more than 1 more. The hearing brings what it reads to one level
by itself, and the detectors have learned from soft voices.

**With the hearing for Darija** (`called.py darija`), of a hundred calls in all, in the quiet room / in the noisy one:

| | French | Arabic | English | English with an accent |
| :-- | :-- | :-- | :-- | :-- |
| “Hey Jarvis” | 95 / 62 | 94 / 78 | 97 / 79 | 89 / 58 |
| “Wake up Jarvis” | 98 / 80 | 97 / 81 | 100 / 94 | 94 / 65 |
| “Fi9 Jarvis” | 98 / 75 | 90 / 65 | 99 / 76 | 80 / 58 |
| An order in one breath with the call | 98 / 67 | 98 / 80 | 99 / 87 | 96 / 75 |

This hearing knows the name less well, so with it the detectors decide alone from 0.85 on, and 93 / 62 of the French and
the Arabic calls count at once. In the 80.7 hours it woke NEXUS six times by mistake: once, twice and three times. From
0.8 on it would have been five times more. What falls behind in the noisy room are the calls that come right after
somebody else's words: they have to be read, and this hearing often writes something else than “Jarvis”.

**“Hey NEXUS”** is not listened for until somebody turns it on:

| | French | Arabic | English | English with an accent |
| :-- | :-- | :-- | :-- | :-- |
| “Hey NEXUS”, 0.8 | 83 / 55 | 47 / 20 | 100 / 90 | 91 / 73 |
| “Hey NEXUS”, now | **98 / 70** | **73 / 41** | 100 / 92 | 89 / 75 |

Ordinary Darija comes closest to it. On the first day it woke NEXUS once, and 13 times with 0.8.

## The voice of its owner

“Learn my voice” in Settings lets somebody read three sentences aloud. The network that compares voices (CAM++ of
3D-Speaker, Apache-2.0, 28 MB) is fetched then and not before. 192 numbers are kept in `voice-print.json` in the data
folder, on this computer only, and no sound. They are weighed when something like a call was heard, and never otherwise,
for 21 ms:

- in the voice of its owner a call counts at once from 0.8 on, and is read from 0.1 on,
- in another voice, a guest's or a television's, nothing counts before the hearing has read the name,
- where it cannot tell, everything is as without it. It is never a permission.

The mean of the three phrases, by the French and the Arabic voices, in the quiet room / in the noisy one. The lesson was
read by the same voice, in the same room and into the same microphone as the call:

| | At once | In all |
| :-- | :-- | :-- |
| Nobody is known | 90 / 58 | 97 / 84 |
| Its owner calls | 97 / 66 | 99 / 85 |
| A guest calls | 23 / 29 | 88 / 79 |

On the first day a NEXUS that knows a voice woke by mistake once in one run, for a song, and not once in the next.

Five networks were compared, on two people of LibriSpeech at a time, one second of speech against three sentences. The
number is how often each is wrong when it is wrong about both kinds equally often:

| | In a quiet room | In a noisy one | One comparison takes |
| :-- | :-- | :-- | :-- |
| **CAM++, Chinese and English** | 1.2% | 11.0% | 21 ms |
| CAM++, VoxCeleb | 2.0% | 17.8% | 19 ms |
| ERes2Net, VoxCeleb | 1.7% | 15.8% | 41 ms |
| TitaNet small | 1.7% | 15.8% | 18 ms |
| WeSpeaker ResNet34, VoxCeleb | 1.2% | 17.3% | 41 ms |

## What these numbers do not say

- **Every voice that says the phrases is a synthetic one.** No recording of a real person who calls was used, so how it
  does in a real room, with a real microphone, is not known until it is tried: `docs/TRIAL.md`.
- The French and the Arabic calls are by 17 and 18 voices, seven or eight times each for a phrase. One call more or less
  is nearly a point.
- From which likeness on a call counts, and how quiet it has to be before it, was chosen on these calls and on the first
  two days. For the calls there is no second set that was kept for the end.
- A phrase of your own choice is not possible without teaching a detector for it.

## What the flight recorder says of a call

NEXUS writes a line into `logs/voice.jsonl`, in its data folder, for each thing that it hears, decides or does, with the
time and without the words:

| Line | What it says |
| :-- | :-- |
| `microphone` | The microphone was opened, and whether it can also be heard without the cleaning of the computer (`plain`) |
| `call` | A phrase or two claps: which, how sure the detector was, whether it was taken, and during what |
| `voice` | How much the voice of something like a call is that of its owner (`like`), if it has learned it |
| `second look` | Something that may have been a call was read, and whether it was one (`taken`) |
| `claps` | Two sounds that were nearly two claps, and what spoke against them |
| `stopped` | Somebody spoke over NEXUS, how sure it was of that, and it fell silent |
| `goes on` | That was for nobody, and it went on with its sentence |
| `summon` | The small window was asked to come up |
| `audio` | A sound began: a chime, or a sentence of NEXUS |
| `heard` | A sentence was read: how long it was, how long reading took, how many words |
| `decision` | Whether NEXUS took the sentence for itself, why, and what it did with it |
| `reply` | An answer was ready |
| `mode` | NEXUS went from resting to listening, to speaking, and back |
| `rest` | Once a minute at rest: the processor time and memory of NEXUS and what it started |

For a trial “Write down the words too, for one day” in Settings, Diagnostics, adds the words, and keeps three seconds of
sound around every call in `logs/clips`. It turns itself off after a day, and everything older than a week is removed.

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
python apart.py own <models> DATA/own                     # what NEXUS says, in its voices but George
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

It does not only fall silent: 48, 47 and 47 times, in the line in bold, it also knew that it was called. Otherwise it is
silent and listens. That line was measured on the code as it is now. The other lines are older: from before NEXUS had a
new detector of speech, the last rule for short words, and the detectors of its name described above.

**A short word, said over its voice**, which comes back half as loud. The person is as loud as that. The seconds count from
the first sound of the word to silence:

| Of 48 | Silent | Within 0.6 s | Half of them within | The slowest | Stays silent |
| :-- | :-- | :-- | :-- | :-- | :-- |
| “Stop” | 48 | 48 | 0.24 s | 0.48 s | 44 |
| “7bess” | 48 | 47 | 0.24 s | 0.72 s | 42 |
| “Safi” | 48 | 48 | 0.24 s | 0.32 s | 45 |
| “Wait” | 48 | 48 | 0.24 s | 0.32 s | 48 |

Before, none of these words stopped it. Where it does not stay silent, the hearing made something else of the word, or
nothing, and NEXUS goes on with its sentence.

**Ten minutes of its own voice** in each of the four rooms, as loud in the microphone as a person: it never stopped itself and
never woke itself. Taking its voice out of its microphone cost 2.0 to 2.5% of one core (Intel Xeon, 2.1 GHz) while the
room held it, and 0.02 to 0.03% in the minute after that. Twelve seconds after its last word the line to the loudspeaker
closes, and from then on nothing of this runs.

**Its name right after its last word**, when it was deaf for half a second before: understood 48 times of 48 at once,
48 times 0.2 seconds later, and 47 times 0.4 seconds later. The hearing had to read some of these calls.

### What these numbers do not say

- **No laptop was in it.** The rooms are measured ones and the devices recorded ones, but NEXUS has not been tried with a
  loudspeaker and a microphone of its own. `docs/TRIAL.md` is how that is done.
- On one real device in four NEXUS takes its own voice for somebody else's within half a minute. It then stops for a
  moment, reads what it heard, and goes on. When that has happened twice, it no longer stops for a voice alone, and listens
  for its name and for “stop” beside its own voice.
- Everybody who speaks over NEXUS here is synthetic, except in the recordings of two people at once.
