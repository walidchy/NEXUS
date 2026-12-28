# NEXUS 0.2: where it stands

26 December 2026 · branch `main` · **not released**

NEXUS can now be called by its name, answers aloud and keeps listening. All of it is in `main` and passes its
checks: on Linux, on Windows, in the installed program, and in a simulated room with the real speech models.
**One thing no check here can show: a real microphone in a real room.** 0.2 is published after a person has
tried that, and not before.

Every line below says how it is known. Four words are used, and they do not mean the same:

- **Shown** — a check that anyone can run again proves it.
- **Shown in a simulated room** — the real detector, hearing and voice, with sound carried by a program
  instead of air.
- **Built, not tried** — the code is there and compiles, and nothing has exercised it.
- **Not done.**

## Where it started

`main` at `7a9042e`. 0.1.0 was released. The state machine of the voice, the two detectors and the training
scripts existed, but there was no trained detector, so no wake phrase could work. The window did not follow
the voice of the service. CI was red. `PROGRESS.md` listed every part of 0.2 as planned.

## What the audit found

Each of these was found by running the real thing, not by reading what a file claimed.

| # | Found | Where | Fixed in |
| :-- | :-- | :-- | :-- |
| 1 | CI was red: four events of the voice were not in the reference | `scripts/reference.py` | `a7b00e5` |
| 2 | No detector of the wake phrases existed | `backend/nexus/voice/models/` | `eb496d4`, `550c271` |
| 3 | The installer did not carry the detectors at all | `backend/packaging/nexus.spec` | `a00b645` |
| 4 | Six kinds of order ended in an error instead of an answer | `backend/nexus/application/say.py` | `4c5a967` |
| 5 | Calculator, Settings and every Store application could not be opened | `backend/nexus/infrastructure/hosts/windows.py` | `f63727d` |
| 6 | The hearing could not be installed by anyone: its archive had been replaced where it is kept | `backend/nexus/infrastructure/downloads.py` | `71360b3` |
| 7 | Called and nothing more, NEXUS never greeted: the end of its name counted as speech | `backend/nexus/voice/assistant.py` | `ba41915` |
| 8 | Turned off while it was waking, the microphone closed, NEXUS still showed itself hearing, and it never opened again | `backend/nexus/voice/assistant.py` | `ba41915` |
| 9 | A microphone chosen in Settings was not used until it was turned off and on. A microphone that went silent was never noticed | `backend/nexus/voice/assistant.py` | `ba41915` |
| 10 | Settings said a key taken by another program would be reported. Nothing reported it | `desktop/src/lib/shell.ts`, `desktop/src-tauri/src/lib.rs` | `3ef778c` |
| 11 | The first detector woke 16 times in two hours of music and television | `scripts/wake/rooms.py` | `550c271`: once in two hours |
| 12 | The conversation ended eight seconds after an answer | `backend/nexus/settings.py` | `ba41915`: a minute |
| 13 | `PROGRESS.md` did not say what was built | `PROGRESS.md` | with this report |

Looked at and left as it is: **what ends the service.** It ends when the program that started it ends, because
the pipe between them closes (`desktop/src-tauri/src/service.rs`, `backend/nexus/cli.py`). Closing the window
does not end it: NEXUS stays near the clock (`desktop/src-tauri/src/lib.rs`). So a NEXUS that crashed never
leaves a service behind that listens. Shown on Windows both ways.

## What was built

| Commit | What |
| :-- | :-- |
| `4412321`, `a04496c` | The core, twice: first a sun in a cloud of sparks, then the web of nerves that was asked for |
| `d461b92` | The window follows the voice of the service |
| `38b75e3` | Diagnostics, and a report that is safe to send |
| `d63eee4` | Updates from inside NEXUS |
| `a00b645`, `eb496d4` | The detectors in the installer, proven by `nexus selftest` in the built program |
| `4c5a967`, `f63727d`, `71360b3` | What failed in the real program |
| `ba41915` | The conversation, the words said to NEXUS itself, and the microphone that is never half open |
| `3ef778c` | Consent, the tray, the emergency key |
| `027dbc7`, `eebabeb` | Checks of the installed program on Windows |
| `550c271` | The detector trained again with music and television, and the script that measures it |

## What is shown, and how

**By tests, on Linux and on Windows.** 1548 tests of the service, strict types, lint. 37 tests of the window, 25
journeys through the real interface, with an accessibility check on its main screens. The shell: `clippy` with
warnings as errors, 8 tests.

**In a simulated room, with the real detector, hearing and voice** (`backend/tests/test_room.py`, 4 tests, three
minutes). A person and NEXUS share the air: what NEXUS says comes back into its own microphone at half its
loudness.

These four are not part of CI, because they need the speech models, and they do not pass every time. Of eight
whole runs on 26 December, four passed. Three failed on one sentence each, which the hearing model wrote
wrongly: “wrath” for “RAM”, “Spearly” for “Speak more slowly”, “Repeat there” for “Repeat that”. One failed
because the first answer took more than eight seconds, right after the models were read from the disk. The
sentences are said by a synthetic voice, so this says little about a person, and nothing good about how sure
a single spoken order is.

- An ordinary sentence does not wake it. “Hey Jarvis” does, said by a voice the detector never met.
- It greets by name. “What is consuming my RAM?” is heard and answered aloud.
- “Open my downloads folder” works without the wake phrase. So does “Hey Jarvis, open my downloads folder” in
  one breath, with no greeting in between.
- It says its own name into its own microphone and does not interrupt itself.
- Its name, said over its answer, stops the loudspeaker.
- “Repeat that”, “speak more slowly”, “keep listening”, “stop everything you started” and “switch to French”
  are understood as they are spoken.
- Told to keep listening, it is still listening fourteen seconds later, and a sentence said to somebody else in
  the room is neither answered nor shown.
- “Go to sleep” sends it to rest with the microphone open. Turning the microphone off closes it within two
  seconds, and a call after that is not heard.

**On Windows Server 2025, in the installed program** (run 51856254307, commit `eebabeb`).

- The installer builds, installs, and starts. The built service finds both detectors and the sound system.
- Ten orders of an ordinary day, and the diagnostics page: 11 of 11.
- Started without a window, as Windows starts it at sign-in: the service listens, and no window is on the screen.
- `Ctrl+Alt+Backspace`, pressed with no window of NEXUS on the screen, reaches the emergency stop. It is read
  from the sealed log.
- A second start brings the window of the first NEXUS, and nothing runs twice.
- Installed over itself and over the released 0.1.0: settings, memory, automations and models are the same.
  Uninstalling keeps the data.

## Measured

| What | Value | Where |
| :-- | :-- | :-- |
| Ready after the first click | 2.3 to 5.0 s over five builds (2.4 s when this was first written) | Windows runner |
| Window and service together, at rest | 360 to 369 MB over five builds | Windows runner |
| Processor at rest | 0.16 to 0.37% of four processors over five builds | Windows runner |
| Waiting for its name: both detectors | 2.1% of one processor core | Windows runner, built program |
| Installer, and installed | 118.8 MB, 342.9 MB | Windows runner |
| Awake after the last sound of “Hey Jarvis” | within a tenth of a second | simulated room, two cores |
| Hears “Hey Jarvis”, English, quiet room and noisy | 97% and 79% | voices it never met |
| Wakes by mistake in two hours of music and television | once | pieces it never met |
| Wakes by mistake on NEXUS itself, 38 minutes, two voices | never | every sentence it knows |

The last three, and everything behind them, are in [`scripts/wake/README.md`](../scripts/wake/README.md).
**Nothing was measured on the laptop NEXUS is made for.** The runner has no microphone and no loudspeaker.

## The list of things that must work

| What must work | How it was checked | State |
| :-- | :-- | :-- |
| Hands-free is turned on after a yes | The journey through the first minutes: the microphone stays closed for whoever says no | Shown |
| The window closed, NEXUS waits near the clock | Started without a window on Windows. The icon itself is clicked by no test | Shown in part |
| “Hey Jarvis”, and it answers aloud | `test_room.py` | Shown in a simulated room |
| “Open Calculator” opens it | Typed, in the installed program on Windows. Not spoken there: the runner has no microphone | Shown, typed |
| The next order without its name | `test_room.py` | Shown in a simulated room |
| A question about the computer, answered aloud from what was checked | `test_room.py`, with the memory of the computer | Shown in a simulated room |
| Interrupting it | By its name, `test_room.py`. By speech alone: not possible | Shown in part |
| “Go to sleep”, and waking again | `test_room.py` | Shown in a simulated room |
| Muted, it answers to nothing | `test_room.py` | Shown in a simulated room |
| Opened again from the icon or the key | From Settings, in tests. The icon is clicked by no test | Built, not tried |
| A microphone unplugged and plugged in again | `test_assistant.py`, with a pretend microphone | Shown without a real one |
| Started with Windows | Started as Windows starts it. The entry in Windows and a real restart were not tried | Shown in part |
| Windows sleeps and wakes | A microphone that goes silent is opened again, in a test. Real sleep cannot be tried here | Built, not tried |
| A television or music in the room | Measured on recordings, not in a room | Measured |
| The installed program on Windows | `check-install.ps1`, `check-commands.ps1` | Shown |
| An update from 0.1.0 loses nothing | `check-upgrade.ps1` from the released installer | Shown |

## Decisions

- **The detector is in the repository.** 567 kB, beside the clap detector and the embedding the installer
  already carries. What it was trained from, several gigabytes, is not, and neither are the speech models.
- **Called once, it listens on, with a rule for it.** For twelve seconds after its own words, whatever is said
  is for NEXUS. After that only its name, an order it knows, or a word for itself counts. The rest of the room
  is not answered, not shown, and not kept. The conversation ended by itself after a minute until 26 December.
  In use, one call and a NEXUS that stays is what is wanted, so that is how it comes now, and the minute is a
  setting.
- **One change of state at a time.** A block of sound, a setting and a request from the window no longer
  interleave. That is what closed finding 8.
- **The voice may change small settings** (how loud, how fast, which language it answers in) and nothing that
  matters.
- **How much is asked is chosen once.** The first specification said that what cannot be undone is confirmed
  every time. In use, a question for every order is too many, and permission given once is wanted too. Both are there now:
  “Ask me first” is the old rule, “Do what I ask” asks only for what cannot be undone and takes a spoken yes, and
  “Never ask” asks nothing. Two things no choice changes. What is never allowed stays refused. And an order
  that was only overheard, without the name of NEXUS and a while after its last answer, is asked before it
  changes or closes anything, because NEXUS now hears the room for as long as it runs
  ([`SECURITY.md`](SECURITY.md)).
- **Phone Link is HTTPS only**, with a certificate of its own that can only vouch for this computer. Plain HTTP
  with encryption written in the page was considered and refused. It is a plan: [`PHONE_LINK.md`](PHONE_LINK.md).

## What it does not do

- Speech alone does not interrupt NEXUS. Its name does. Nothing removes its own voice from the microphone.
- Spoken Darija is not understood. A first trial of another hearing is described below. It is not good enough.
- A wake phrase of your own choice is not possible.
- The wake phrases were only ever said by synthetic voices. French and Arabic accents and noisy rooms are
  heard less well.
- An order heard in the room is an order, when it only opens or starts something. What changes or closes
  something is asked first, unless it was said to NEXUS by its name.
- With “Never ask”, whoever says its name is obeyed at once. NEXUS does not know one voice from another.
- The icon near the clock, a real restart, and sleep and wake of Windows were tried by no one.

## The first trial on a real computer

On 26 December it ran on a real computer for the first time. The microphone did not open:
`The microphone did not open: No input device matching 'default'`.

Its settings came from 0.1, where the window recorded through the browser, and they still held the word a browser
uses for the usual microphone. The service handed that word to the sound library as the name of a device, and no
microphone of Windows is called that. No test had a list of devices as Windows reports it, so none could see it.

The service now looks the chosen microphone up itself, in the list it shows in the settings, and opens it by its
number. A name that fits nothing opens the usual microphone (`infrastructure/sound.py`, `test_sound.py`). The
tests use a list of devices as Windows gives it, with one microphone under three sound systems, and they fail on
the old code. **Not yet tried again on that computer.** That a named microphone could not be opened either is
read from how the library looks names up. It was not seen.

## Spoken Darija: what was tried

The hearing NEXUS ships does not know Darija. On 26 December a first look was taken at what would.

- **Recognisers for Darija exist**: Whisper models of every size trained on it, one that writes Darija in Latin
  letters, and a streaming one made for voice assistants. The one that could be run here without converting
  anything was a large Whisper (`kawtarBld/Morocco-Darija-STT-large-ct2`).
- **What it heard.** The thirteen Darija orders of `backend/tests/sentences.json`, said aloud by the voice of
  NEXUS itself. That voice is not a Moroccan one, so this says whether the pieces fit, not how well a person is
  heard. It wrote real Darija in Arabic letters: “chno derti lbar7?” and “kteb salam” came back word for word.
  Names were what it lost: postgres, PC, the number ten.
- **What NEXUS made of it: 2 of 13 orders.** Some of that is the recogniser. Some is NEXUS: three sentences
  that were written correctly were still read as something else. Darija in Arabic letters is read less well
  than Darija in Latin letters, and that concerns typing too.
- **How long it took: 8.7 seconds for an order of 2.7 seconds**, on two processor cores. Far too slow to talk
  to. A smaller model is needed, and they exist.
- **What could not be measured.** The benchmark that fits best is behind an agreement only its user can
  accept, and the small models need a conversion that was not set up.

So spoken Darija is three pieces of work: a model small enough for a laptop, Arabic letters read as well as
Latin ones, and recordings of real people to measure with. The second is done, and described next. Twenty
orders recorded by the person who will use NEXUS would be the best test there is. Until a model has been
measured on such recordings, NEXUS does not say that it understands spoken Darija.

### Darija in Arabic letters, read like Darija in Latin letters

That trial showed the weak point on the side of NEXUS, and it concerns typing as much as hearing. It was
worked on next, and measured in a way that can be repeated (`backend/tests/darija_twins.json`,
`backend/tests/test_arabic.py`).

- **The measure.** 164 Darija orders, each written twice: once in Latin letters, and in Arabic letters the way
  people type them and a recogniser writes them, 333 spellings in all. An Arabic spelling counts when NEXUS
  makes of it exactly what it makes of its Latin twin. A third of the orders, chosen by a fixed rule, was set
  aside before any rule was changed and only counted, not looked at.
- **Before: 157 of 333.** In the part that was set aside, 57 of 123.
- **After, with rules made on the other two thirds only: 117 of 123 in the part set aside**, and 209 of 210 in
  the part that was worked on. This is the fair number: 95 in a hundred for sentences the rules were not made
  for, though the same hand wrote both parts.
- **After looking at those six: 333 of 333.** Four causes were fixed. This last number says that the list is
  now a test, not how unseen sentences fare.
- **What was wrong.** The doubling mark of Arabic cut a word in two (`قلّب`). A verb of two words was only
  known in one spelling (`عاود ديماري`). The names of things (`الباكاند`) and of programs to close (`كروم`)
  were not found by their sound. `كتسمع` writes no vowel where Latin letters write `ka`. The words for NEXUS
  itself, the keyboard and the windows were only known in Latin letters. `الbackend`, an article in Arabic
  letters on a Latin word, vanished.
- **Darija counts.** `khamsa d9ay9`, `sa3a w ness`, `ness sa3a`, `sa3tayn`, `f tes3oud w ness`, and the same in
  Arabic letters, are understood where a number is expected: a reminder, a schedule, the sound, a limit. Before,
  only digits were.
- **Latin sentences that turned out wrong on the way, and were fixed**: “is Redis running?” in French and
  Darija, where Redis was taken for the French “say again”. `wach katsme3ni`. `7bes l-musique`, which muted the
  computer and now stops what plays. « dans une heure et demie ».
- **The thirteen sentences of the recogniser, read again: 4 right, where 2 were.** The three it wrote word for
  word are all read now. The rest are its own mistakes, on a voice that is not a person's.
- **Reading takes a thousandth of a second** for a sentence in either writing.

Not done: a name said letter by letter is found when it is long (`في اس كود`). A short one (`اي بي آي`) is not.
The hour said in words is understood after `f` and `m3a`, and `f tlata` is left alone, because it is also
Tuesday.

## Trying it

1. On GitHub: **Actions**, the newest green run on `main`, **Artifacts**, `NEXUS-installer`. Run
   `NEXUS-Setup.exe` over the NEXUS you have. Windows warns that it does not know the publisher.
2. **Settings, Voice**: download Hearing and Speech, and turn on hands-free. **Settings, Permissions**: choose
   how much NEXUS does without asking.
3. Close the window. Then, one after the other:

   | Say or do | It should |
   | :-- | :-- |
   | “Hey Jarvis” | Chime, show itself, greet you by name |
   | “Open Calculator” | Open it, and say so |
   | “What is consuming my RAM?”, without its name | Answer aloud |
   | “Hey Jarvis”, while it answers | Stop talking and listen |
   | “Repeat that”, “speak more slowly” | Do it |
   | Nothing, for a few minutes, then an order without its name | Still be there, and do it |
   | “Close Notepad”, a few minutes later and without its name | Ask before it closes it |
   | “Go to sleep” | Go back to rest. Only its name wakes it |
   | “Hey Jarvis, open my downloads folder”, in one breath | Open it without greeting first |
   | Music or a video for ten minutes, saying nothing | Stay at rest |
   | “Hey Jarvis”, then “mute your microphone” | Close the microphone. “Hey Jarvis” then does nothing |
   | The icon near the clock, Microphone | Open it again |
   | `Ctrl+Alt+Backspace` | Stop whatever it was doing |

   What to write down: how often it heard its name out of ten, in English and with your own accent. Whether it
   ever woke by itself. Whether it ever heard its own voice.

## Next

1. The trial above. Whatever it finds is fixed first.
2. The version goes to 0.2.0 in its four files, and CI publishes it.
3. Phone Link, step one: the door, the certificate, pairing, and a page that only shows.
