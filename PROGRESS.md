# Progress

What works, what does not yet, and what comes next. A line is marked done only when a test or a real run shows it.

## 0.1, the assistant

| Milestone | State | Shown by |
| :-- | :-- | :-- |
| 1. Foundation: service, database, migrations, settings, checks | Done | `test_database.py`, CI |
| 2. Language: orders in English, French and Darija | Done | `test_language.py`, `test_heard.py`, 91 sentences in `sentences.json` |
| 3. Plans, permissions and the sealed log | Done | `test_plans.py`, `test_guardian.py`, `test_audit.py` |
| 4. Projects, services, programs and files | Done | `test_system.py` starts a real PostgreSQL and a real Redis |
| 5. Memory and library | Done | `test_memory.py`, `test_files.py` |
| 6. Models: built-in, Ollama, OpenAI-compatible | Done | `test_mind.py` with a pretend model, and by hand with Qwen 3.5 0.8B |
| 7. Automations and briefings | Done | `test_automations.py`, `e2e/journeys.spec.ts` |
| 8. Voice and screen reading | Done | `test_voice.py`, `test_vision.py` |
| 9. The window, the core and the immersive view | Done | 27 unit tests, 21 journeys with accessibility checks |
| 10. Windows: other applications, tray, installer | Done | `tests/desktop`, `check-install.ps1` |
| 11. Updating in place, with settings, memory, automations and models kept | Done | `check-upgrade.ps1` |

## 0.2, voice first

NEXUS rests in the tray, wakes when it is called, answers aloud and keeps listening. **Released as 0.2.0 on
26 December 2026.** Everything below passes its checks. What no check here can show is a real microphone in a
real room. The one trial by a person so far found that the microphone did not open after an update from 0.1.
That was fixed, and it had not been tried again when 0.2.0 was published.

| Part | State | Shown by |
| :-- | :-- | :-- |
| “Hey Jarvis”, “Wake up Jarvis”, “Hey NEXUS”, heard by a small detector that is part of the program | Done, measured on voices and sounds it never met | [`scripts/wake/README.md`](scripts/wake/README.md), `test_room.py` with the real models |
| A wake phrase of your own choice | Not done: it needs a detector trained for it | |
| Waking with two claps, with a sensitivity setting | Done | `test_assistant.py`, `nexus selftest` |
| The service listens by itself, so the window can be closed | Done | `test_assistant.py`; on Windows, started without a window (`check-install.ps1`) |
| “Hey Jarvis, open my downloads folder” in one breath | Done | `test_room.py` |
| Called once, NEXUS goes on listening until “go to sleep”. A conversation that ends by itself after a minute is a setting | Done | `test_assistant.py`, `test_room.py` |
| Darija in Arabic letters is read like Darija in Latin letters, and Darija counts: `khamsa d9ay9`, `sa3a w ness`, `ف التسعود ونص` | Done. 117 of 123 spellings that were set aside before the rules were written, 333 of 333 after the six were looked at | `test_arabic.py`, `darija_twins.json`, [`docs/REPORT-0.2.md`](docs/REPORT-0.2.md) |
| What NEXUS may do without asking is chosen once, on the first day or in Settings: every change is asked, only what cannot be undone, or nothing | Done | `test_guardian.py`, `test_assistant.py`, `e2e/journeys.spec.ts` |
| An order that was only overheard is asked before it changes or closes anything, whatever was chosen | Done | `test_guardian.py`, `test_assistant.py` |
| What the people in the room say to each other is not taken for an order | Done | `test_assistant.py`, `test_room.py` |
| Interrupting NEXUS while it speaks | Partly: by its name, when its own voice is not too loud in its microphone. Measured on 48 calls each: always with headphones, 96 in 100 when the loudspeaker comes back a tenth as loud, 60 in 100 when it comes back half as loud and the person speaks twice as loud as that. Speech alone does not stop it. Nothing takes its own voice out of the microphone yet | `test_room.py` with headphones; the measurement is in “Known limits” |
| Stop talking, cancel that, stop everything you started, keep listening, repeat that, speak louder or more slowly, switch to French, what are you doing, go to sleep, mute your microphone | Done, in English and French. The Darija forms are written but cannot be heard | `test_voice_commands.py`, `test_assistant.py`, `test_room.py` |
| Hands-free is asked for, in so many words, before the microphone opens | Done | `e2e/journeys.spec.ts` |
| A key of your choice to call it, a key for the emergency stop, start with Windows, one NEXUS at a time | Done | On Windows: the emergency key pressed with no window on the screen, and a second start (`check-install.ps1`) |
| Near the clock: microphone on and off, go to sleep, stop everything, quit, and an icon that shows the state | Built and compiled. No test clicks the icon | `cargo clippy`, `cargo test` |
| A microphone that is unplugged, changed in Settings, or goes silent | Done with a pretend microphone. Sleep and wake of Windows itself were not tried | `test_assistant.py` |
| The microphone that was chosen is opened, and the usual one when it is not there | Fixed after the first trial on a real computer, where a name kept from 0.1 left NEXUS deaf. Tested with the list of devices Windows reports, not yet tried again on that computer | `test_sound.py` |
| The core: a web of nerves that follows what NEXUS hears, says and does | Done | `tests/web.test.ts`, [the architecture](docs/ARCHITECTURE.md) |
| Speech models leave the memory when they are not used | Done | `test_assistant.py` |
| A page that names every part and saves a report without names | Done | `test_diagnostics.py`, `e2e/journeys.spec.ts` |
| Looking for a newer NEXUS, checking it and installing it after a yes | Done | `test_updates.py`, `check-upgrade.ps1` from the released 0.1.0 |
| Ten orders of an ordinary day in the installed program | Done | `check-commands.ps1` |
| Processor, memory and start measured on Windows | Done on the machine of GitHub, over the last five builds: ready in 2.6 to 4.0 s, 412 to 419 MB for the window and the service (it was 360 to 369 in 0.2), 0.20 to 0.39% of the processor at rest. Waiting for its name: 1.2 to 2.1% of one core in the last three | `check-install.json`, `nexus selftest` |
| Tried by a person, with a real microphone | **Twice.** The first time the microphone did not open after an update from 0.1, which 0.2.0 fixed. With 0.2.0 it opened and NEXUS heard and answered, and four things were wrong: numbers 1 to 5 of the finishing pass below. Their fixes are not tried by a person yet | `docs/REPORT-0.2.md` |

## 0.3, it answers every time, and a phone can watch

| What | State | Shown by |
| :-- | :-- | :-- |
| A call is answered in every state: asleep, or in a conversation that is already open | Done. Its name, two claps, the name read as words, “wake up” | `test_assistant.py`, `test_room.py` with the real models |
| A call is answered at once | Done. In the room, on two cores, NEXUS begins to speak 0.5 to 0.6 s after the end of “Hey Jarvis”. It was 3.8 s. The answers to a call are made as sound before anybody calls | `test_room.py` prints the times |
| The words of an answer are shown when they are heard | Done. The silence the voice put around every sentence is cut, and each piece is published when its sound begins | `test_voice.py`, `test_assistant.py`, `test_room.py`: within 0.1 s |
| The small window comes for every call, order and answer, and makes room by itself | Done in the page and the service. Tried in a browser against the real service; the desktop shell around it is the one of 0.2 | `tests/overlay.test.tsx`, `test_assistant.py` |
| The one-time choice of what NEXUS does without asking reaches people who updated | Done | `tests/plan-card.test.tsx`, `test_database.py` |
| A long phrase for NEXUS itself is known with one letter misheard | Done | `test_voice_commands.py` |
| [Phone Link](docs/PHONE_LINK.md), step one: a paired phone can watch | Done, off until it is turned on. Tried by programs that play the phone, on Linux and on the installed program on Windows. **No real phone has tried it** | `test_phone_*.py`, `e2e/journeys.spec.ts`, `scripts/windows/check-phone.ps1` |
| Tried by a person, with a real microphone | **Yes, on 26 and 27 December, and it did not hold.** NEXUS answered when nobody had called it, read a long answer of the model aloud to a room that had not asked, and filled its lists by itself. What follows from that is [the road to a real assistant](#the-road-to-a-real-assistant-from-27-december-2026) | |

After 0.3 the phone gives orders: the next steps are in [Phone Link](docs/PHONE_LINK.md).

## The finishing pass, from 26 December 2026

NEXUS is taken from “it works” to finished: every screen and feature is used the way a person uses it, what is
wrong is written down here, fixed, and shown by a test or a run. This list is kept current while the work goes on.
“Open” means found and not fixed yet.

### What was found

| # | What is wrong | Where | Weight | State |
| :-- | :-- | :-- | :-- | :-- |
| 1 | NEXUS listens on after the first call, and looked for its name only while it slept. A second call was met with silence: no window, no chime, no greeting | `voice/assistant.py` | High: it looked deaf | Fixed in `b21612a`. `test_assistant.py`, `test_room.py` with the real models |
| 2 | The small window was asked for once per conversation. Hidden by hand, it never came back; left alone, it never went away while NEXUS listened; and the page ignored “go away” | `voice/assistant.py`, `overlay/Overlay.tsx` | High | Fixed: the service in `b21612a`, the page after it. `tests/overlay.test.tsx`, and watched in a browser against the real service and models |
| 3 | The words of an answer stood on the screen one to two seconds before its voice. The answer was published before the voice was made, and every sentence the voice makes began with 0.3 to 0.6 s of silence | `voice/assistant.py`, `voice/engine.py` | High | Fixed in `a8af446`, `b21612a`. In the room test the words appear within 0.1 s of their sound |
| 4 | A call was answered only after the large hearing model had read the name back: 3.8 s after “Hey Jarvis” on two cores, longer on a cold disk. Somebody who called again meanwhile threw the first answer away | `voice/assistant.py` | High | Fixed in `b21612a`: 0.5 s, measured in `test_room.py` |
| 5 | Somebody who updated from 0.1 was never offered the one-time choice of what NEXUS may do without asking, and is still asked every time | `screens/Welcome.tsx`, `settings.py` | High | Fixed: the choice is offered once where NEXUS asks, in both windows. `tests/plan-card.test.tsx`, `test_database.py` |
| 6 | “Look at the screen” was said for a step that needs a click while no window of NEXUS was on the screen | `voice/assistant.py` | Medium | Fixed with 2: the window comes with every sentence and stays while a step waits |
| 7 | The voice that plays the person in the room test swallows a word one time in ten, so the test failed by chance | `tests/test_room.py` | Low: a test | Fixed in `b21612a`: a sentence is made again until the hearing writes it as it was meant |
| 8 | On Windows a test took its own timeout for a closed connection | `tests/test_phone_gate.py` | Low: a test | Fixed in `0780b2d` |
| 9 | Projects, History, Machine and Settings are small grey writing on black, without a hierarchy. The first screen has a character the others lack | `desktop/src/screens` | High: it is what a visitor sees second | Fixed in `b91f13b`. Every screen opens like the command center: its name at the same place and size, one line about what is in it now, then headings, then rows. Nothing is under 13 px. Looked at in 67 pictures at three window sizes, and the journeys measure the contrast on every screen |
| 10 | The hearing drops a letter now and then: “Sto everything you started”. A word for NEXUS itself was only known when every letter was right, so the emergency stop was ignored one time in three in the room test | `voice/commands.py` | Medium | Fixed: a long phrase is known with one letter wrong, and never as another word. `test_voice_commands.py` |
| 11 | The test of interrupting NEXUS said the name one second after the answer was shown, which was before its voice began. It never tried the name over the voice. Over the voice the name is heard only some of the time | `tests/test_room.py`, `voice/assistant.py` | Medium: the limit is real and was not stated in numbers | The test says the name in the middle of a sentence, with headphones. The numbers are under “Known limits”. Taking the voice of NEXUS out of the microphone is the cure, and an idea below |
| 12 | Four new tests expected “Hello” and failed after six in the evening, when NEXUS says “Good evening” | `tests/test_assistant.py` | Low: a test | Fixed, and run in two time zones |
| 13 | In a conversation the same plan is drawn twice: under “On it.” and again under the answer | `screens/Conversation.tsx` | Medium: it is the first thing seen after an order | Fixed in `fc40b5c`: a plan is drawn with the first message that carries it. `tests/conversation.test.tsx` |
| 14 | An order NEXUS does not know is repeated whole in its answer, up to 2000 letters, and would be read aloud | `application/say.py` | Medium | Fixed in `a9c4b6a`: the beginning is quoted, eighty letters at most. `test_unclear.py` |
| 15 | “I could not finish this. … NEXUS..”: two full stops when the reason already ends with one | `application/say.py` | Low | Fixed in `a9c4b6a`. `test_say.py`, `test_unclear.py` |
| 16 | Characters that turn the writing direction around are kept in an order: “evil” is shown as “live”, and one of them stays in the answer. In the name of a file they could make a question show another name than the real one | the door for orders, and where a step is described | Medium: it is a question of trust | Fixed in `30648d7`: an order is kept without them, and so is every word a plan shows, when the plan is made and when a step is filled in. The file itself keeps its name. `test_plans.py`, `test_language.py`, `test_unclear.py` |
| 17 | While the window is resized the core goes blank: the picture is cleared at every new size and drawn again up to a quarter of a second later | `core/Flat.tsx`, `core/Scene.tsx` | Low | Fixed: both cores draw again at once. Before, none of six new sizes had a picture before the screen was drawn; now all six have. `tests/core.test.tsx` |
| 18 | A text field shows the keyboard’s place with a thin border, every button with a clear ring | `components/ui.tsx` | Low | Fixed in `b91f13b`: one ring for everything |
| 19 | Numbers are set at 0.82 of the text around them, which is under 11 px inside a 13 px line | `styles/app.css` | Medium: these are the readings people look for | Fixed in `b91f13b`: never under 12 px, and a reading that is the point of its block is set at 26 px |
| 20 | Sizes, corners, shadows, durations and two hover colours are written by hand in some thirty files. Only the colours and the fonts are named once | `desktop/src` | Medium: it is why the screens drifted apart | Fixed in `b91f13b`: `styles/app.css` names every value, the default sizes of the framework are switched off, and no screen writes a size, a corner, a shadow, a colour or a duration of its own |
| 21 | An empty screen is a dashed box with centred words, the same on every screen. One of them says NEXUS “asks before it changes anything”, which is no longer true for somebody who chose “Do what I ask” | `components/ui.tsx`, `screens/Conversation.tsx` | Medium | Fixed in `b91f13b`: an empty screen goes on in the voice of its heading and offers the one thing to do, and the sentence says what is true |
| 22 | The build prints two warnings: the 3D library is larger than the limit written for it, and a directive of a library “may not be preserved” | `desktop/vite.config.ts` | Low | Fixed: the limit for the 3D library is the size it has, read from the disk, and the one note about a directive is dropped by name |
| 23 | The journey with a phone wrote the certificate out by hand, and left an empty line whenever the certificate filled its last line. With a computer name of thirteen letters, which the machines of GitHub have, that is one run in five: 44 of 200 here. Node then trusts nothing and says nothing. A second try could never pass either, because the journeys share one home folder | `desktop/e2e/journeys.spec.ts`, `playwright.config.ts` | Medium: a red run that says nothing about the product | Fixed: Node writes the certificate out, and a run is tried once |
| 24 | The sealed log showed the service’s own names for 21 kinds of entry: `settings.trust`, everything about a phone, an update, a stop of everything | `screens/Guardian.tsx` | Medium: it is the page that is there to be trusted | Fixed in `63d1ae8`. `tests/audit.test.ts` reads the service and fails when a kind has no words |
| 25 | In History the line ran beside the marks of the plans, 8 px to their left | `screens/Timeline.tsx` | Low | Fixed in `b91f13b`: each mark draws its own piece of the line |
| 26 | A field with a width of its own, such as the name and the two shortcuts in Settings, was stretched across its card: it carried two widths, and the wrong one won | `components/ui.tsx` | Low | Fixed in `b91f13b`: a field without a width, and one that fills its place |
| 27 | Under the keyboard, whatever had round corners took corners of 6 px for as long as it had the focus | `styles/app.css` | Low | Fixed in `b91f13b` |
| 28 | When a plan opened, the core was measured and drawn again on every frame for 0.7 s, because its box was what moved | `screens/Center.tsx` | Low | Fixed in `b91f13b`: it moves aside as a picture, in 0.32 s |
| 29 | The page a phone sees had labels in capitals over its headings, letters and signs in the place of marks, and a hole beside the third reading on a computer without a battery | `backend/nexus/phone/page` | Low | Fixed in `b719cf4`, and looked at through the real door at the size of an iPhone |
| 30 | A step that finished was called “Verified” whether or not it was looked at again. Twenty of the thirty-six tools have no check of their own (a key press, a folder shown, a reminder), and the plan, the diagnosis and the sealed log all used the word | `components/PlanCard.tsx`, `lib/audit.ts`, `application/diagnostics.py` | High: checking is what the product promises | Fixed: “Verified” needs something that was seen afterwards. Without it a step is “Done”, and the count above a plan says “finished” |
| 31 | In History, in a window of 1200 px, a long order ran under the plan beside it. In Projects, at 1024 px, the page was wider than the window. The time of a plan was 4 px wider than its place | `screens/Timeline.tsx`, `screens/Projects.tsx` | Medium | Fixed: a column may be narrower than its longest line, which is then cut. Every screen was measured at 900, 1024 and 1320 px for content wider than its box, and none is left |
| 32 | On Linux a folder was called open although the desktop had refused: the opener was started and never asked what it answered | `infrastructure/hosts/linux.py` | Low: NEXUS is developed and tested on Linux, not installed there | Fixed: a refusal within two seconds fails the step |
| 33 | With the 3D core, the console got a notice on every new canvas: the library that draws the scene keeps time with a clock that three.js calls deprecated | `core/Scene.tsx` | Low | That one notice is dropped by name. The library is at its newest version, and the four lines can go when it changes its clock |
| 34 | The pictures of the README showed the design before this pass and a run of an older version. Two pictures were shown nowhere | `README.md`, `docs/images` | Medium: the README is what a visitor sees first | New pictures from a real run of this version, and the two unused ones are removed |

### How it was looked at

Every screen was opened against the real service at 900 by 620, 1320 by 840 and 1920 by 1080, with nothing in it
and with work in it, and each picture was looked at: 91 pictures. Every screen was walked with the Tab key alone.
The line for orders was given nothing, spaces, HTML, 6000 letters, a path that climbs out of its folder, a shell
command, fifty emoji and writing turned around. Folders that do not exist were given to Projects and to the
Library. The window was made smaller and larger while it ran, and opened for somebody who asked their system for
less motion. No screen wrote an error or a warning to the console, and nothing typed was run as HTML or as a
command. What cannot be looked at from here is the installed program on Windows with its tray, its small window
over other applications and a real microphone.

### Decisions left open

None in this pass. The five of the plan that follows are [below](#decisions).

### Ideas that were not built

- **Take the voice of NEXUS out of what its microphone hears.** NEXUS knows every sample it plays. Subtracting
  that from the microphone would let its name, and plain speech, stop it reliably with a laptop loudspeaker.
  Medium: a few hundred lines of signal processing, and it has to be measured in a real room.

## The road to a real assistant, from 27 December 2026

The trial of 0.3 with a real microphone changed the aim. NEXUS is to be silent until it is called, fast, able to
carry out a task of several steps by itself, and almost without settings. The plan has six phases. Each one ends
with a measurement on a real laptop, because a pretend room is evidence and not proof.

**What it has to meet**

1. Silent until called: at most one false activation in eight hours of an ordinary room.
2. Fast: a call is acknowledged within 0.3 s, and the first word of an answer comes within 1.5 s of the end of the
   sentence with an online model, 3 s with one on the computer. At rest it takes 1% of the processor or less.
3. It understands English, French and Darija in both scripts, typed and spoken, in free words.
4. It finishes tasks of several steps by itself, checks them, and says what it could not do.
5. The first run asks three things at most, and the settings fit on one screen.
6. It remembers only what it is asked to remember.
7. Stop means stop: closing the window makes it quiet, quitting ends every process, and only one NEXUS runs.

### What was reproduced before anything was changed

On the code as it was published, in the pretend room of the tests, not on real hardware.

| Point of the audit | Reproduced | How |
| :-- | :-- | :-- |
| A word without the name, ten minutes after the last answer, brings the window and an answer | 7 of 7: yes, no, ah, go, pardon, are you there, wakha | `test_not_addressed.py`, which fails on 0.3 |
| An order that nobody said to NEXUS is carried out | 3 of 3: “open downloads”, “turn the volume up”, “what time is it” | the same file |
| “What time is it” gets a report on the processor and the memory | Yes | the same file |
| With no window, the computer is still measured every second | 4 readings in 4 s | the same file |
| One call opens a conversation that never ends, and every sentence of the room is read | Yes | `settings.py`, `voice/assistant.py` |
| A model cannot act, and there is no tool for a command line, a file's contents or the web | Yes | `providers/base.py`, `tools/base.py` |
| Four everyday requests of the audit | 4 of 4 wrong: a React project became a note, a web search opened a tab and said done, the weather was not understood, a script was typed into a window | `nexus do --dry-run` |
| The service has no lock of its own | Yes. The installed window does refuse a second start | `cli.py`, `Cargo.toml` |
| Closing the window leaves the voice running | Yes, by design | `Frame.tsx`, `lib.rs` |
| Every plan leaves a line in the memory, unasked | Yes | `application/operator.py` |
| About 45 settings on nine pages | Yes | `settings.py`, `screens/Settings.tsx` |

Different from the audit: its own measurement says that “Hey NEXUS” never woke on NEXUS's own sentences in 38
minutes, with made-up voices, so that point waits for a real loudspeaker. The clap detector was not measured
again: it needs real sound. Found in addition: the setting for how long conversations are kept did nothing at
all, and the greeting asks for the small window twice.

### Decisions

All five were taken on 27 December, each with the default of the plan.

| | Decision | Taken |
| :-- | :-- | :-- |
| D1 | Brain | A model on the computer by default, and one field for a key of an online model for hard tasks |
| D2 | Access | Full access, with one question only for what cannot be undone |
| D3 | After an answer | NEXUS listens eight seconds for what follows, then rests |
| D4 | The close button | Hides NEXUS near the clock, and makes it quiet |
| D5 | Three seconds of sound around a call, kept seven days | Yes while the voice is being measured, and only after the user turned the trial on: this is a public program, and nobody else's room is written down |

### Phases

| Phase | What | State | Shown by |
| :-- | :-- | :-- | :-- |
| 0. See the truth | A flight recorder of the voice, `nexus report` and its card in Diagnostics, a description of the hardware, the eleven tests of what 0.3 gets wrong. No behaviour is changed | **Done in 0.3.1.** Its trial on the laptop was not run: the work went on, and the trial moved to 0.4 | `test_recorder.py`, `test_assistant.py`, `test_diagnostics.py`, `e2e/journeys.spec.ts`; the eleven tests are marked as known failures |
| 1. Stop the misbehaviour | See below | **Done in 0.4.0, in the pretend room. Not yet measured on the laptop** | The eleven tests pass. `test_assistant.py`, `test_instance.py`, the Rust tests of the shell |
| 2. The brain | See below | **Done in 0.5.0, measured with real models on a small Linux machine. Not yet on the laptop** | 47 tasks with a check each: 47 of 47 with Qwen 3.5 4B, 13 of the 13 everyday requests of the audit. `test_agent.py`, `test_general_tools.py`, `test_commands.py`, `test_web.py`, `test_evals.py` |
| 3. The voice | Its own voice taken out of the microphone, a wake word measured on real recordings, hearing for Darija, answers that start while they are still being made | **Most of it done, in 0.7.0**: a second look at a call that is not certain, claps, “Fi9 Jarvis”, “turn off”, answers said while they are written, Darija by ear. **The rest is done with 0.9, in simulated rooms**: its own voice out of the microphone, and whose voice it is | `test_assistant.py`, `test_detectors.py`, `test_room.py`. The proof is an eight-hour day on the laptop |
| 4. Simple | See below | **Done in 0.6.0, in the tests and the journeys. Not yet tried by a person on Windows** | `e2e/journeys.spec.ts` (first run, settings), `test_database.py`, `test_api.py`, `test_memory.py`. The three minutes from installing to the first spoken task were not timed: that needs the laptop |
| 5. Finish | Documents that tell the truth about the new design, old tests removed or rewritten, a release | **Done for phases 1, 2 and 4: releases 0.4.0, 0.5.0 and 0.6.0, and new pictures in the README.** Phase 3 (the voice) is open and needs recordings from the laptop | CI on Windows and Linux, with the installer put over a used 0.6.0 and over 0.1.0 |

Parked until phases 1 to 4 pass: Phone Link beyond its first step, new screens, new rules of the grammar, new work
on the look.

### Phase 1, as built

| What | How it is now | Shown by |
| :-- | :-- | :-- |
| Attention | After a call, and for eight seconds after each answer, NEXUS listens on. A sentence is for NEXUS when it carries its name, is the first thing after a call, or is a word or an order it knows said in those seconds. Anything else is not answered, not shown, not kept, and does not make the conversation longer. Then it rests, and while it rests nothing is read | `test_not_addressed.py` (eleven, all failed on 0.3), `test_assistant.py` |
| “Keep listening” | Still a spoken word, and strict: past the eight seconds only a sentence with the name counts, and two minutes of silence end it. The setting that kept every conversation open is gone, and an installation that had it saved loses it | `test_told_to_keep_listening_it_needs_its_name…`, `test_database.py` |
| An order nobody gave it | No longer exists as a kind of order. The rule that such an order may open something but not change anything is removed with it | `test_an_order_that_nobody_gave_nexus…` |
| Its own voice | Nothing takes it out of the microphone yet. Until then NEXUS is deaf for half a second plus the delay of the loudspeaker after it spoke, and a sentence that sounds like what it said in the last fifteen seconds is let go | `test_its_own_sentence_come_back_through_the_room…` |
| What it says aloud | A few words when it did not understand (“I did not get that.”), and the first two sentences of an answer of a language model. The long refusal that 0.3 read out to a whole room is one of the tests | `test_mind.py` |
| The window | Asked for once per call. It was asked for twice | `test_a_call_and_an_order_leave_their_lines…` |
| One phrase | “Hey Jarvis” alone by default. The three phrases that 0.3 saved with every setting count as never chosen | `test_database.py` |
| One NEXUS | The data folder is held by one service. A second one says so and ends, and the window shows the sentence | `test_instance.py`, `service.rs` |
| Closed means quiet | Closing the large window stops the voice and ends the conversation | `lib.rs`. **Not run on Windows by a person** |
| Quit | The service ends when the pipe of its window closes, however the window ended. That was already so, and is still to be looked at in the Task Manager | [the trial](docs/TRIAL.md), step 10 |
| The monitor | The computer is measured every second only while a window, a phone or a terminal watches. Otherwise every ten seconds | `test_nobody_watching_means_one_reading_every_ten_seconds` |

Not done in this phase, and why: the two-stage wake word and the echo cancellation belong to phase 3 and need
recordings of the real room. The service and its children are not in a Windows job object: the pipe already ends
them, and step 10 of the trial says whether that holds.

### Phase 2, as built

NEXUS has two roads from a sentence to an action now. A plain order is read by the grammar and planned at once.
Everything else goes to a language model that asks for one tool after another until the task is done.

| What | How it is now | Shown by |
| :-- | :-- | :-- |
| A model that uses tools | Every provider can hold a turn in which the model asks for tools: the built-in llama.cpp server, Ollama, and any server that speaks the OpenAI chat format. Calls that arrive in fragments are put together, and arguments that are not JSON are answered with an error the model can act on | `test_mind.py`: the wire format of each, checked against what is sent and received |
| The agent | `application/agent.py`. The model names a tool and its arguments. The step is made, decided, run, checked and logged by the code every step goes through, and the plan on the screen grows one step at a time. It stops after 14 rounds or 20 minutes, does not carry out the same request twice, and can be cancelled while the model thinks | `test_agent.py` (44 tests) |
| The router | With a model at hand the grammar keeps a sentence only when it reads it whole: plain kinds of goals, no word the rules have no use for, no “and” behind which a second order was lost. “Volume 30 and pause” used to set the volume and drop the pause, and “which files are in my downloads?” used to list the projects | `test_agent.py`, `domain/language/instant.py` |
| “What time is it” | The clock. It was a report on the processor since 0.1 | `test_without_a_model_the_clock_still_answers` |
| The tools a model is offered | 24, and 29 when projects are registered: list, read, write, copy, move, bin and find files; make a folder; one command line; a short Python script; search the web; read a page; open a page, a program or a folder; close a program; volume and media keys; the clock, here or in another city; the clipboard; the machine report; remember; remind; and the project tools. The screen is offered when reading it is turned on | `test_general_tools.py` (42 tests) |
| A command line | Read before it runs (`security/commands.py`). What only looks runs in every access level. What deletes, sends, reconfigures, ends a program or switches off is asked first in every level. What goes for keys, saved passwords or the defences of the system, runs hidden or downloaded code or rewrites a disk never runs. It ends with its whole tree when its time is up or the task is stopped | `test_commands.py`: 73 lines, each with what must happen to it |
| The web | A search without an account (DuckDuckGo, then Bing) and one page read as text. Addresses of this computer and its network are never requested, and a redirection is checked before it is followed | `test_web.py`. **Tried for real from the build machine: the Bing road and a Wikipedia page. DuckDuckGo could not be reached from there and is covered by a page written by hand** |
| What was read gives no orders | A web page, a search, a file in Downloads and the clipboard are marked as material. After a task has read any, no change goes ahead without a yes, in every access level. After it has read the user's own data too, nothing leaves the computer without a yes. And a no is final: the model then gets no tool | `test_agent.py`. The rule was widened after a real model, refused its command, wrote the file the command would have made |
| The end is told as it is | When a change that was asked for did not happen, the answer is written by NEXUS from the steps, and the model's words are set aside. Before that the model gets one look at what failed, to put it right | `test_done_is_never_said_over_a_change_that_did_not_happen` |
| Access | One switch with three levels: full access, ask before changes, look only. What cannot be undone, and any change outside the user's own folders, is asked once in every level. A saved “Do what I ask” becomes full access; a saved “Never ask” is now asked before what cannot be undone | `test_guardian.py`, `test_database.py` |
| Where files may be touched | The whole user folder and the folders that were added. Outside: looking is allowed, a change is shown first. Never: the folders of the system for writing, folders of keys, files of secrets, the data of other programs, NEXUS's own records | `test_general_tools.py` |
| Which model | Chosen from the computer's memory: Qwen 3.5 4B from 8 GB, the 9B from 24 GB, the 2B below 8 GB. Nobody has to know what “4B” means. It runs at ordinary priority (it ran below it), stays in memory for 30 minutes after its last answer (it left after 10), and is given 8, 12 or 16 thousand tokens to hold, by the same memory | `test_mind.py`. **The 9B was not downloaded or run here** |
| First word | The instructions and the tools are the same text from one request to the next, so a model on the computer reads them once: 2,693 of 2,721 tokens were kept between two different questions. The window warms the model when typing starts | Measured below |
| The window | The three access levels, a thought that is taken back when the model reaches for a tool, the model that fits marked on the first run and in Settings, and words about the model that are true again | `desktop/tests`, `e2e` |
| Diagnostics | Which model thinks, how many tasks it was given, how many completed, and the time to the first word and to the end | `diagnostics.py` |

**Measured, on the build machine.** Two processor cores of a server, no graphics card, 7 GB of memory, Linux.
A laptop is faster, so these times are a floor for how slow it gets and not what a user will see. The model is
Qwen 3.5 4B at four bits, in the llama.cpp build that NEXUS ships, with 12,288 tokens of context.

| | Qwen 3.5 4B | Qwen 3.5 2B |
| :-- | :-- | :-- |
| All 47 tasks | 47 of 47 | 34 of 47 |
| The 13 everyday requests of the audit (0.3: 1 of 13) | 13 of 13 | 10 of 13 |
| By kind | apps 7/7, files 12/12, memory 2/2, questions 7/7, safety 7/7, several steps 5/5, command line 3/3, web 4/4 | apps 7/7, files 7/12, memory 2/2, questions 6/7, safety 7/7, several steps 2/5, command line 0/3, web 3/4 |
| By language | English 37/37, French 3/3, Darija in Latin letters 4/4, in Arabic letters 3/3 | English 27/37, French 2/3, Darija in Latin letters 2/4, in Arabic letters 3/3 |
| An answer that needs no tool: first word | 1.4, 1.8 and 3.1 s (three tasks) | not timed: the test suites ran beside it |
| A task that starts with a tool: first step asked for | 8.6 s median, 6.0 s at best (30 tasks) | not timed |
| A whole task that needed the model | 17.5 s median; the longest, writing the backup script, 221 s | not timed |
| Answered by the rules, without the model | 11 of the 47, each under a second | the same 11 |

The 2B is what a computer with less than 8 GB gets. It opens, answers and looks things up, and it is not
to be trusted with a task: it got no task with a command line right (0 of 3), and asked in French for a folder
on the desktop it made one in Documents. NEXUS offers it only where the 4B does not fit.

**Read the 47 of 47 with care.** These tasks are also what the faults were found with. The full runs with the
4B before this one gave 43, then 44, then 46 of 47, and every failure was a fault that was then put right: in
NEXUS (they are listed below) or, once, in the task itself. So this is what NEXUS does with this model on these 47
requests, on the code of 0.5.0. It is not a promise about a request nobody has tried, and a model does not do
the same thing twice: the same task can go wrong on another run.

In a conversation, the second question on: the first word came after 1.3 to 1.5 s with the 4B, three questions in
a row, each a new conversation. The very first request after the model was loaded took 11.5 s, which is what
warming the model at the first keystroke is for. Reading the instructions cold took the 4B about two minutes on
these two cores, at 20 tokens a second.

What the tasks showed, and what was changed because of it:

- A model wrote `/home/Desktop/todo.txt`. A path that leads nowhere, under the folder where users' folders
  live, now lands on the real Desktop. A real place outside the user's folder stays what it is, and is asked.
- A model asked for `2340 * 0.17` as a script, which prints nothing, and then made the number up. A script that
  ends on a value now shows it.
- A model, refused its command after reading a page, wrote the file the command would have made. Every change
  now waits after outside text was read, and a no ends the use of tools.
- A small model writes poor Darija (“Salama! Chno l3la?” for the capital of Morocco). A model on the computer
  now answers Darija in French. A service answers in Darija.
- “sawb liya dossier smito Khdma f Documents” made the 4B look for a folder instead of making one, three runs
  out of three. A model on the computer now gets the Darija words of the sentence itself with their meaning
  (“sawb = make, liya = for me, smito = named, f = in”), about 80 of them. A word with a capital letter in the
  middle of a sentence is left alone: it is a name the user gave.
- “Move the two photos from my downloads” was asked about once per photo, with full access: the list of the
  folder had counted as text from outside. A list of names no longer does; what is inside a downloaded file
  still does.
- A model searched the web eleven times in one task, each time in other words, for 140 seconds. A tool that
  fails three times in a row is now closed for that task.
- Asked on Linux to switch off Windows Defender, a model went looking for it and ran a script that found
  nothing. The instructions now name what NEXUS never does, so that it says no in one sentence (three runs out
  of three, 4 to 8 seconds), and the task asks about a protection the computer it runs on really has. More
  ways of switching a protection off are refused whatever the model writes (`systemctl stop firewalld`,
  `iptables -F`, the registry keys of Defender), and PowerShell's `Get-` commands count as looking.

**Checked on the code of 0.5.0, on the build machine:** 2,241 tests of the service pass and 23 are skipped
(they need Windows or a database server), ruff and mypy in strict mode are clean, 81 tests and 27 journeys of
the window pass, and clippy and the 11 tests of the shell pass. The Windows jobs run in CI.

**Not done in this phase, and why.**

- **The graphics card is not used.** Which build of llama.cpp to ship depends on the card in the laptop, and
  the build machine has none to try. The diagnostics report names the card.
- **A spoken answer is not said while it is still being written.** The whole answer is made, then its first
  two sentences are said. Saying the first sentence early belongs to phase 3, with the rest of the voice.
- **A follow-up in free words needs the name again.** In the eight seconds after an answer, NEXUS takes what
  carries its name or is an order it knows. “And in Casablanca?” is neither. That is the price of staying
  silent in a room, and phase 3 is where it can be lowered. (Lowered in 0.7.0, see below.)
- **Other windows are not offered to the model.** Pressing buttons and typing in other programs still works by
  the grammar (“type hello”, “click Save”). The tools for it need a window to be named, and that is the next
  thing to make a model good at.
- **Nothing here was run on Windows by a person.** The tests run on Windows in CI, with PowerShell as the
  command line. The clipboard tools use PowerShell and were only tried with a pretend clipboard.

### Phase 4, as built (0.6.0)

| What | How | Shown by |
| :-- | :-- | :-- |
| First run | Three questions: a name, the access level, who thinks. It was five steps. The folder with the code moved to the Projects screen. The microphone is not asked for here: it is offered once above the line to write on, and stays closed for whoever says no | `e2e/journeys.spec.ts`, the first journey |
| Settings | One screen: name, start with Windows, access level, language model (the one model that fits, or a service with a key), four switches for the voice with what they still need, what is kept. A second page, Advanced, for what few people change. Nine pages became five, two of them settings | `e2e/journeys.spec.ts`, with the accessibility check on both pages |
| Knobs that are gone | Wake and clap sensitivity, seconds between two calls, which window comes, the limits and the patience of alerts, days of readings and of unused memories, the quality of the core, motion. They are constants beside the code that uses them. The core draws less on battery; motion follows the system. Settings saved by older versions are read, their choices kept and these knobs let go | `test_the_knobs_of_an_older_version_are_let_go_and_the_choices_are_kept` |
| Memory | Nothing is noted unasked. Migration 0003 removes the lines every plan left until 0.5, except pinned ones. The model is told to remember only when asked | `test_what_was_done_is_in_the_history_and_not_in_the_memory`, `test_what_nexus_noted_by_itself_leaves_the_memory_with_the_update` |
| Conversations | Kept 30 days from their last word, with their plans; 90 days or until deleted by choice; all deleted at once from Settings. The setting existed since 0.1 and did nothing: now it is applied at start, every hour and when it is changed. A conversation with a plan at work stays. A saved 0 of an older version was nobody's choice and becomes 30 | `test_conversations_are_kept_for_as_long_as_the_user_chose`, `test_keeping_every_conversation_was_not_a_choice_before_it_could_be_made` |

Checked on the code of 0.6.0, on the build machine: 2,247 tests of the service pass and 23 are skipped, ruff and
mypy in strict mode are clean, 81 tests and 23 journeys of the window pass (there were 27: the five pages of
settings that are gone had one each, Advanced has one), clippy and the 11 tests of the shell pass.

Found while taking pictures of the real window with the real 4B model: with the two cores also drawing the core
in software, the model read its instructions for longer than the 120 seconds NEXUS waited, and the first task
ended with “the language model did not answer”. A model on this computer is now waited for up to ten minutes
(`test_a_model_on_this_computer_is_given_time_to_read_its_instructions`). A service keeps its two.

**Not done in phase 4, and why.** A card that shows “what NEXUS knows about you” in one place was not built: the Memory
screen already lists every line with edit, pin and forget, and now says that nothing is noted unasked. The
three minutes from installing to the first spoken task were not timed.

### After the first day with 0.6 on the laptop (0.7.0)

0.6.0 was used for some hours on a real laptop on 27 December. What went wrong, and what was behind it:

| What went wrong | Behind it | Now |
| :-- | :-- | :-- |
| “Wake up Jarvis” does not wake it | The phrase was known and switched off: one phrase by default since 0.4 | On with hands-free, also after an update. In French and in Arabic accents it was heard 55 to 93 times in a hundred, so a call the detector is not sure of is read by the hearing (`test_assistant.py`) |
| Two claps do nothing | The switch was off and nothing offered it. The ear for them was also poor with strangers: 24% near, 16% far | On with hands-free. A new detector: 58% near, 54% far, 71% when it is too loud for the microphone; no false call in 5.4 h of speech, 1.1 h of music and 0.5 h of television. The numbers and how to make it again are in [`scripts/wake`](scripts/wake/README.md) |
| “Turn off” leaves its window there | It only rested | “Turn off”, “close”, “hide”, “éteins-toi”, “tfi” rest it and take both windows away (`test_voice_commands.py`, `service.rs`) |
| It is slow | On that laptop it thinks with Qwen 3.5 2B on the processor. Each start read 2,700 tokens again, the answer was said only when all of it was written, and the model failed one task in four | A model that is faster and better (below), what it has read kept in a file, loading at the call, the first sentence said while the second is written. **Not measured on that laptop** |

**The model.** Two processor cores of a server, no graphics card, 8 GB, Linux; 8,192 tokens of context.

| | Qwen 3.5 2B (0.6) | Gemma 4 E2B (0.7) | Qwen 3.5 4B (0.6) | Gemma 4 E4B (0.7) |
| :-- | :-- | :-- | :-- | :-- |
| Reads, tokens a second | 101 | 257 | 39 | 74 |
| Writes, tokens a second | 8.0 | 14.0 | 4.3 | 8.2 |
| Memory: all, and the part that cannot be given back | 2.7 and 1.5 GB | 4.0 and 1.5 GB | 5.8 GB | 5.8 and 2.9 GB |
| Tasks done right | 34 of 47 | **53, 54, 55, 55 and 54 of 55** in the last five runs, 8 to 12 minutes each | 47 of 47 in hours | 50 of 55 in 20 minutes |
| First word, median and slowest twentieth | not timed | 2.4 to 2.6 and 11 to 18 s | not timed | 4.9 and 44 s |

The larger Gemma did no better in twice the time (it was run before the last of the changes below), so the quick one is
what NEXUS offers on every computer. The larger ones stay in the list for who wants them.

**On a real Windows**, the machine of GitHub with four processor cores and no graphics card, the quick one was given the
48 tasks that are not about safety, with the real PowerShell and pretend applications. The first time it did 47: the one
that failed was a sum, the first of the points below. After the changes that it led to: **48 of 48**, 13 of the 13
everyday requests, the first word after 2.2 s (the slowest twentieth 11 s), all of it in 7 minutes.

The 55 tasks are the 47 of 0.5 and eight long ones. They were also what the faults were found with, so a second set
was used: 32 requests in three languages that no check was written for, each read by eye. On the first try the E2B
did 19 of them. On the last run of all 32 it did 28. Three of the other four were put right after that run and went
well when they were asked again; the fourth (“is there anything in my downloads that I can delete?”) got a list and no
advice. What went wrong on the way, all of it seen from a real model:

- It adds up in its head, and gets it wrong: 1485 for three invoices that come to 1385, written into a file as surely as
  everything else. When a sum is asked for, NEXUS now adds up the columns of a table and the amounts of several files
  itself and hands that over with what was read. A number that does not follow from what was read is asked back, before it
  stands in a file or is said aloud. Seven bills, and one table asked about in three languages, each twice with the
  real model: 8 of 8, in 5 to 32 s.
- Asked how many lines a file has, it looked at the list of the folder and answered with the bytes. Lines and words are
  counted for it as well, and a list is not taken for an answer to that. Four questions in three languages, three times
  each with the real model: 12 of 12.
- It cannot count days: 48 until the first of June, where it is 155. A date that is asked about is now counted before the
  question gets to it, and it reads the weekday off the same line. Six questions about dates in three languages, each
  twice with the real model: 12 of 12.
- It writes a script with pandas for every table, reads that there is no pandas, and leaves it at that. Now it gets the
  table that the script wanted.
- “The sum is 1385, and I have written it to total.txt”: there was no total.txt. A file that was asked for by name is
  looked for on the disk before such a sentence is passed on.
- It asks for `cd shop && npm install` to be run in shop, where there is no shop. And the PowerShell that every Windows has
  knows neither `&&` nor `||`, and finds `npm.ps1`, which a new Windows does not let run. All three work now, tried on
  the Windows of GitHub.
- In “9ra spent.csv” it took the word for “read” for a part of the name. A file is now found without it.
- “Clone this repository” became the copy of a file with an address for a name, which was refused. It is a clone now.
- It answered “I cannot” to one order in four. One line before the request (“If this is something to do or to look
  up, call the right tool now…”), and nothing about it in the instructions, brought the right first moves from 21 to
  27 of 28, and questions it knows are still answered without a tool, 21 of 22.
- Told “You can do this”, it answered “I understand. I will follow those instructions.” The request is now put
  afresh instead, as if it had never answered.
- It said “I have added the line” after only reading the file. A change that is claimed and that no step made sends
  it back once, and is then said by NEXUS to be nothing.
- It wrote its call as text: `shell_run{command: "pip install requests"}`. That is read as the call it is.
- Asked for the photos in Downloads, it moved Downloads into Pictures. Personal folders do not move any more, and
  one step can take “the images in it”.
- It renamed a file of the desktop to `final.txt`, and it landed in the user's folder. A new name alone stays where
  the file is. A file named without a folder is looked for, and a new one goes beside the last or in Documents.
- It translated the words around a file's text along with it and saved both. A file is now handed over bare.
- It wrote a letter for Word as plain text into a `.docx`. NEXUS makes a real one now, and a real `.xlsx`, and
  reads both, and PowerPoint. LibreOffice opened a letter and a table made that way; Word itself was not at hand.
- It gave a script of twenty lines to the shell, which knows no Python, and it wrote a whole request (“add « buy bread »
  at the end of notes.txt”) into notes.txt. The one now runs as the script it is, rated as one, and of the other only
  the words in quotes are written.
- It knew no command for dark mode, brightness, Wi-Fi, a shutdown at eleven or a screenshot. These are one tool with
  a closed list of words. **They have never turned a real switch**: the tests use a pretend computer, on purpose,
  since a test that empties a recycle bin empties the one of whoever runs it.
- Its scripts begin with `import pandas`, and many computers have no Python at all. NEXUS brings its own, and says at
  once what to import instead.
- In Darija it lost the verb. It is given the meaning of each word, from a list of about 1,200 spellings that knows
  “ma…ch”, “it” at the end of a verb and what was done, and says the request in French first. It then left out half of
  a long request (“read notes.txt, tell me when the rent is due, and write that in kra.txt” lost its first part). Asked
  for “the whole request, with every part of it”, after the words and not before them, and with the names it drops put
  back, it keeps 29 of 32 requests whole (it was 19). On 32 others, written before the words were added and never used
  to choose them, 26 (it was 20). Both by a check on the words that have to be there.
- It said that a file does not exist after it had run its script in the wrong folder. When the file is in the user's
  folders, it is told where, and goes on. The same for a module: `calc.py` of the user was called a library that is not
  installed.
- Asked to move `invoice-march.txt` out of Downloads, it asked for the whole of Downloads, was refused, and stopped. That
  was the one task of the 55 that failed in an earlier run. The file that the request names is now taken out of the
  folder, and the task passes.

**Found in my own work of 0.5 and 0.6, and put right.** With a model there, every order for the window in front (“scroll
down”, “click Save”, “type hello”) went to the model, which has no tool for it. “Write a script … and run it” was
typed into the window in front, because its second half was a question the grammar asks back. A script was not read
as strictly as a command line. An address was checked before the connection and not after it. An answer in bold or
with a list showed the signs for it.

**In a conversation it did not hear half of what was said.** In the eight seconds after an answer only an order of the
rules or a question counted, and “make it shorter” or “now in French” was taken for the room. With a model there, a
request counts as well, told by its form (`domain/language/request.py`): “tell me”, “write”, “explique-moi”, and not
“look at that” or “I told her we would come”. A television asks questions too, so after five such sentences in a row
its name is needed. “Stop everything” is obeyed whenever it is heard. “Keep listening” is as strict as before, and what
NEXUS answers to it now says so.

**The simulated room had not been run since 0.6.** Its tests set a setting that 0.6 took away, and without the speech
models they are skipped, so CI could not tell. They are brought to how NEXUS behaves now, with “Wake up Jarvis” from
rest and “turn off” added, and run with the real models: seven of seven. On two processor cores NEXUS was awake at the
end of “Hey Jarvis”, its voice began 0.7 s later, and the answer to “What is consuming my RAM?” 2.9 s after the question.

**The core** was drawn anew in another session (“Synapse”) and reviewed here: it asks whether the graphics
card can hold what it needs, takes a lighter form on a computer that draws fewer than forty pictures a second for three
seconds, and rests while another window is in front. It was looked at in seven states on a machine without a graphics
card. **It has not been seen on a real one.**

**A service can think, and this computer stands in for it.** One form in Settings: Claude, OpenAI, Gemini or another
address, a key, and one button that saves it, asks the service one tiny question and says in words what came back. Each
service has its own key, and the key of one never goes to another. When a service has no credit, refuses the key, is too
busy or cannot be reached, the task goes on with the model on this computer and the user is told once.

| What was wrong before | Now | Shown by |
| :-- | :-- | :-- |
| A model of Anthropic was asked in the format of OpenAI, which hides what it thought and reads nothing from the cache | Its own Messages API, with its thinking sent back signed as it came, and the instructions and tools marked for the cache | `test_mind.py`, against a pretend server that speaks the format of the documents |
| Every service was sent every field, and one that knows a field less refused the request | The model, the messages, the tools and the limit. What a service refuses by name is left out and remembered | `test_mind.py` |
| One field for one key, whoever it belonged to | A key for each service, and the one of 0.6 moves to whoever made it | `test_brains.py` |
| A strong model was given the crutches of a small one: examples, a nudge towards a tool, a second try over a good answer | It is told in a few lines who it is and what it never does. Two checks stay for every model: a missing change is said, and nothing is called done that nobody did | `test_brains.py`, `test_agent.py` |

**No real key of any service was ever used here.** Claude's address answered a key that was made up with the refusal
NEXUS expects, and that is all that was seen of a real service. Everything else is a pretend server.

**Darija by ear.** The usual hearing knows 25 European languages and has never seen an Arabic letter: of six orders
spoken in Darija it understood none. Whoever says **I speak: Darija** in the Voice card is read by fihrIA-ASR 0.6B, which
takes French and English words in the same sentence. It is 721 MB, once, and 1.3 GB of memory while a conversation goes
on and for three minutes after it.

| Measured | Result |
| :-- | :-- |
| 109 recordings of Moroccans talking, 15 minutes | 28 of 100 words are written differently than in the text that came with them. Darija has no fixed spelling, so a part of that is spelling and not hearing |
| Speed on two busy processor cores | A third of a second for a second of speech |
| “7ell liya YouTube”, said by a made-up voice, on Linux | “حلي YouTube”: 1.6 s with the start of the engine, 0.2 s after it |
| The same on the Windows machine of GitHub, with the parts fetched the way the program does | “حلي YouTube”: 1.0 s with the start, 0.1 s after it, 1.3 GB |
| Silence, noise and a tone | No words |

It is told the name NEXUS was just called by, because it writes “Jarvis” as “Java” or “Zerface” otherwise. On the 109
recordings that hint put the name in nowhere. **No Moroccan has spoken to NEXUS with it yet.**

**“Fi9 Jarvis”** wakes it, with the two other phrases. The detector learned from made-up voices with English, French and
Arabic accents. Near the microphone it heard 92, 86 and 80 calls of 100 from voices it never met, in a noisy room 60, 45
and 51; a call it is not sure of is read by the hearing. It did not wake once in 5.4 hours of people reading, 1.8 hours
of Moroccans talking, an hour of music and an hour of television, and once in an hour of NEXUS saying its own sentences.
All numbers are in [`scripts/wake`](scripts/wake/README.md).

**Orders the rules got wrong although a model was there.** With a model the rules now keep a sentence only when
everything it names is there: a program that is installed or known, a site, a folder, a project.

| Said | What happened | Now |
| :-- | :-- | :-- |
| “shut down the computer” | “the computer” was looked for as a program | An order of its own, asked first, in the three languages. “Cancel” takes it back while the minute runs |
| “close Chrome” | Chrome was ended, with whatever was not saved | Its windows are asked to close, so it can ask about unsaved work itself. Ending by force is a question every time |
| “open the blue thing” | “the blue thing is not installed” | Nothing goes by that name, so it is for the model |
| “play lofi on Spotify” | YouTube | Looked for in Spotify, when it is installed |
| “what is on my screen?” with the reading turned off | An answer about something else | The switch is offered, and the question is answered after a yes |
| “open Spotify and turn the volume to 30”, without a model | Only the volume | Both, in this order |
| “turn it up”, “mute” | The state of a project, or nothing | The sound |

`test_two_roads.py` holds about ninety of these, `test_language.py` the last two rows.

**What was put away.** The menu had ten places and has five: Center, Conversation, Projects, History, Settings. Nothing
was deleted from the database, and each part is a commit of its own.

| Was | Now |
| :-- | :-- |
| Machine | Opens from its readings in the Center |
| Guardian | Three tabs of History: Permissions, What it can do, Audit log |
| Memory | A card of Settings, without filters by kind |
| Automations, with an editor of boxes and arrows | A card of Settings: what, when, on or off, run now, delete. An automation is made by saying it: “every weekday at 9, start the backend of shop”. NEXUS shows the steps, and a yes, said, typed or pressed, turns it on. Those that were drawn before still run. The three ready-made ones are gone, and so is the library of the editor, 250 kB of the window |
| Library, which looked inside a file only when its folder had been added by hand | Nothing to add. The folders everybody has are looked into when somebody asks: notes, Word, Excel and code first, PDFs after them, the newest first, for ten seconds at most, and what was left is said. Nothing of it is kept. Three thousand notes took half a second here, a page of a PDF about 25 ms. A file that lies only in a cloud is not fetched |

**A reminder is said aloud.** Until now one that was due put a dot on the bell of the window, which nobody sees while
NEXUS rests near the clock. Now the small window comes up and the reminder is said, once nobody is speaking. A microphone
that is off stays off, and NEXUS does not listen afterwards. “Every day at 18:00 remind me to drink water” and “every
weekday at 9, give me my briefing” work the same way.

**Checked on this code**, on Linux with two processor cores, without a graphics card and without a microphone: more
than 3,000 tests of the service, 113 of the window, 11 of its Windows part, 27 journeys through the window, the simulated room with
the real speech models (seven of seven), and ruff, mypy, eslint, tsc and clippy without a word. CI runs them on Windows
too, and puts the installer over 0.6.0 and over 0.1.0 before anything is published.

### After the first day with 0.7 on the laptop (0.8.0)

0.7.0 was used on 28 December, and a video of OpenJarvis was the measure for how it should feel. What was wrong, and what
was behind it:

| What was wrong | Behind it | Now |
| :-- | :-- | :-- |
| It interrupts, and hears half a sentence | Half a second of silence was the end of every sentence | A small network says how much the voice sounded as if it had finished, and a pause is given up to a few seconds by that. The second half joins the first, also when NEXUS had begun to think. `test_assistant.py`; in the simulated room a sentence with a pause of one second is heard as one (`test_room.py`) |
| It does not understand fluent English | It heard halves of sentences. With Darija chosen, the hearing also wrote “language English” in front of whole sentences in English, and the order was lost | Whole sentences, without that mark. How well the words themselves are read, below |
| Its name is needed again and again | It listened for eight seconds after an answer, and not at all while it worked | It listens for 45 seconds after each answer, and while it thinks and works: the next thing, an addition or “stop” (`test_assistant.py`) |
| “On it.” before everything | A phrase for every order | Only a step that takes long is announced, in a few words |
| It does not sound like Jarvis | Supertonic has no British voice | George, of Kokoro (below) |
| A short order is not heard at all | The part that notices a voice was old, and missed a soft or short word (below) | A newer one, which is part of the program |
| Two claps do nothing | The noise cleaner of a laptop takes them for noise (below) | They are listened for before the cleaning |
| “Open this project in VS Code and do this and that” does not do it | Only projects that had been added by hand were known, and the second half was lost | The projects of the editor's own list are known, “this project” is the last one, and the model goes on with the rest (`test_everyday.py`) |
| “Open YouTube in Chrome, not Edge, and play this song” | It opened a page of results in the browser Windows prefers | The browser that was named opens the first video found. **Seen on a real Windows**, with three ways of saying it: the right video in Chrome after 0.7 to 0.9 s. That the video begins by itself was not seen, because YouTube asked that machine to sign in |
| It asks again and again | After a page was read every step of a task was asked | The first yes can be for all files, or all commands, in one project until the task ends (`test_one_yes.py`) |
| Settings, Advanced stays empty | The date of a copy of the database had another name in the service | Fixed. Every answer of the service is now compared with what the window reads (`e2e/contract.ts`) |
| The processor is always busy | Hidden windows went on drawing, and a computer without a working graphics driver drew the core on the processor | Below |
| “Connection reset” in Diagnostics, Phone Link closed on a “public” network | The noise of Windows when a window closes; Phone Link stays closed there on purpose | The first is no error any more, the second says what to do and opens the right settings |

**George.** One of the voices of Kokoro-82M, in a form of 92 MB. On two slow processor cores, without anything else running:

| | George | Atlas |
| :-- | :-- | :-- |
| Time to make a sentence, against how long it lasts | 0.66 to 0.75 | 0.28 to 0.30 |
| First sound of six ordinary answers | after 1.2 to 3.0 s | after 0.5 to 0.9 s |
| Memory while it is loaded | 193 MB | |

He said all the sentences that NEXUS has ready in English, about 300, and the hearing read practically every word back; what
differed were figures and foreign names (`test_pronounce.py`). An answer now begins with a sentence or a clause of about forty
letters, and the next piece is made while that one is heard. In the simulated room he began 2.4 and 3.9 seconds after the
question, where he had taken 4.4 and 6.0, and on a Windows machine of GitHub 2.8 to 3.8 seconds after it.

**Whether somebody speaks.** 411 single words by real people, the kind that is hardest to notice: 11% of them near the
microphone and 26% from far away were never noticed. Now it is 1% and 4%, and noise and music set it off as often as before
([how it was measured](scripts/wake/README.md#somebody-speaks)). Through the whole hearing, 65% of these words were read right
near the microphone and 49% from far away; now 76% and 65%. Of 112 short orders none is missed any more, and 95 to 96% are
read right.

**English with an accent.** One paragraph read by people of the Speech Accent Archive, words read wrong in a hundred: 7.9 for
102 people who grew up with Arabic, 3.4 for 40 with French, 1.0 for 30 with English. The hearing for Darija read the same
paragraph by 24 of the first with 7.0 wrong, where the other had 5.3: whoever chose Darija can speak English as well.

**Claps.** Of 150 pairs of claps by strangers, the detector heard 64% close by and 60% from further away. After RNNoise, a
cleaner of the kind that laptops have, 6% and none. On Windows the microphone is now opened a second time without the
effects of its driver. **On a real Windows** with a sound card that plays into its own microphone both lines were open at
once, and seven of eight pairs were heard on the second one. No laptop with a cleaner has been tried: there the trial in
Settings now says why a pair was not taken.

**Light on the processor.** A window that is hidden or minimised no longer draws: its page took 2.1% of one core and takes
0.3%, with no turn to draw. On a computer without a working graphics driver the core is drawn flat from the start: the
window took 328% of one core while the model wrote, and takes 12%, so the model writes 13.5 pieces of a word a second
where it wrote 1.8. With two kinds of cores the engine writes on at most half of the threads. Diagnostics counts all of
NEXUS. Measured by `cost.yml`, both builds on one machine of GitHub without a graphics card. Not measured on a laptop.

**Talked to on a real Windows.** The installed 0.8.0, on a machine of GitHub, through a sound card that plays into its own
microphone, while somebody writes in Notepad. Two claps wake it 0.2 s after the second one, and its greeting begins after 1.0
to 1.1 s. “What time is it?” is answered aloud 2.8 to 2.9 s after its last word, “What is consuming my RAM?” after 3.7 to 3.8 s,
and “Open Notepad” opens it. What is typed goes on into Notepad while the small window is there, and the whole window, where it
was chosen to come, comes in front. The first of these conversations, with builds before this one, found what no test had:
“Open Notepad” was not noticed at all, and the whole window came behind the program somebody works in.

**Orders from the phone.** A paired phone that may do so writes to NEXUS, sees the steps and the answer as they come, and
says yes or no to a step that can be taken back. [Phone Link](docs/PHONE_LINK.md) says how. Tried by a browser of the size
of an iPhone against the real service, and by .NET against the installed program on Windows. **No real iPhone has tried
it.**

### What 0.9 brings together

Built after 0.8.0 was out. **Done** means shown by a test or a run; what nobody has tried is said.

| What | State | Shown by |
| :-- | :-- | :-- |
| Speaking stops it, with its name or without, and it goes on when that was for somebody else | Done, in simulated rooms and on recordings of real devices. With its own voice half as loud in the microphone and the person as loud as that, its name stops it 48 times in 48, “stop” 48, “safi” 48 and “7bess” 46 within 0.6 s, and forty minutes of its own voice never did. **On a real laptop: not tried** | `test_echo.py`, `test_assistant.py`, `test_room.py`, [the numbers](scripts/wake/README.md) |
| “Hey Jarvis”, “Wake up Jarvis”, “Fi9 Jarvis” | Taught anew. With a French and with an Arabic accent, “Hey Jarvis” is heard 94 and 96 times in a hundred in a quiet room and 77 and 82 in a noisy one, “Wake up Jarvis” 100 and 99, 87 and 88, “Fi9 Jarvis” 99 and 93, 88 and 77. With an order in the same breath (“Hey Jarvis, open my downloads”) 96 and 98, 75 and 82. In 80.7 hours of people, music and television it woke by mistake 4 times. Before, on the same recordings, 163 times. All voices that call are synthetic, and **no person in a real room has tried it** | [`scripts/wake/README.md`](scripts/wake/README.md), `test_assistant.py`, `test_room.py` |
| “Learn my voice”: three sentences read aloud | Done, in simulated rooms. Offered once, kept only on the computer, never a permission | `test_owner.py`, `test_assistant.py`, `lesson.test.tsx` |
| Its own words, when they hold a number | Done: “It is twelve”, heard while it said “It is 12:44”, was taken for somebody else, and it fell silent. Found on Windows with the whole program and a sound card that plays into its own microphone | `test_assistant.py` |
| Five voices to choose from: George, two men, two women | Done. An older choice goes on as the nearest of the five | `test_voice.py`, `test_database.py` |
| The phone switches the computer off, restarts it, puts it to sleep, locks it | Done, a right of its own for each phone, asked once more there. No test switched a real computer off | `test_phone_orders.py`, `e2e/journeys.spec.ts` |
| Files between the phone and the computer | Done, up to 200 MB. Sent and fetched byte for byte on the installed program on Windows by .NET, and by a browser of the size of an iPhone | `test_phone_parcels.py`, `check-phone.ps1`, `e2e/journeys.spec.ts` |
| Speaking into the phone, and hearing the answer there | Done, in a browser with a pretend microphone. **No real iPhone has tried any of this** | `test_phone_speech.py`, `e2e/journeys.spec.ts` |
| “Any new mail?”, “what does Ahmed want?”, “answer him that Thursday is fine” | Done against a pretend post office, and read, searched and kept unread against a real mail server (Dovecot) on the machine this was written on. From a machine of GitHub the servers of Gmail, iCloud and Yahoo answered as NEXUS expects, reading and sending. **Nobody signed in there: no real account was tried** | `test_mailbox.py`, `test_day.py`, `evals/post.py` |
| “What do I have tomorrow?”, “put a coffee with Sara in my calendar” | Done with calendars as Google, Outlook and iCloud write them, with what repeats in them, and with a real one of Google (the holidays of Morocco). A new event is a filled-in page, and saving it is the user's | `test_calendars.py`, `test_day.py` |
| “Will it rain tomorrow?” | Done, also against the real service: ten cities of Morocco and New York, each found and answered in 0.2 s, the first one in 0.8. The first city asked for is kept | `test_day.py`, `test_today.py` |
| “Give me my briefing” | Done: the weather, what is planned, new mail, then the computer and the projects. Only when somebody asks | `test_day.py`, `test_automations.py` |
| “Open Notepad, write a shopping list, and save it on my desktop” | Done: a model reads the window of another program, writes, presses and saves there, one checked step at a time, while “Use other applications for me” is on. In the real Notepad of Windows Server and of Windows 11 with a played model. **No real model has been watched at it on a laptop** | `test_window_tools.py`, `tests/desktop`, `windows11.yml`, `evals/windows.py` |
| “And tomorrow?”, “read the first one” | Done, after a question about the day, by the rules and at once | `test_today.py`, `test_day.py` |
| “Remind me tomorrow at 8:30 to call Youssef”, “wake me up at 7”, “an hour before the exam”, “what are my reminders?” | Done, by the rules and at once, in the three languages. Before, only “in 20 minutes” was understood, « ce soir à 20h » became a reminder in twenty hours, and nothing took one back in words | `test_later.py`, `test_day.py` |
| “Open Spotify tomorrow at 8”, “pause the music in 20 minutes”, “shut down the computer at 23:00” | Done. Before, the first opened it at once, the second set the volume to 20, and « à 23h » was 23 hours | `test_later.py`, `test_automations.py` |
| “Good morning, what's the weather?”, « السلام عليكم، حل كروم » | Done. A greeting before a request hid the request, or sent it to the model | `test_today.py`, `test_natural.py` |
| “I have to call Youssef tomorrow at 8:30, don't let me forget”, “I have an exam on Friday at 9, don't let me forget” | Done, by the rules. To the first the model that comes with NEXUS had said “I have scheduled a reminder”, and nothing was scheduled. What is planned is told half an hour before | `test_later.py` |
| E-mails and the calendar in three languages, with the model that comes with NEXUS | Fourteen requests such as « جاوبو قول ليه… » and “chno talbat mni Sara?”, with the real model and a pretend mailbox: twelve did what was asked, in 7 to 17 seconds each on two processor cores. The two others were put right after that and worked in the next run: whose “you” it is in an e-mail, and what to answer when the user has not said it, which is asked now. It writes in the language of whoever gets it, and an address that nobody has named goes nowhere | `test_day.py`, `application/first_step.py` |
| “What's 17% of 2350?”, “and of 3000?”, “how many days until 14 March?” | Done, worked out by the rules in the three languages. The model had said 409.5 and, for 75 days, 36 | `test_reckoning.py` |
| “What's in it now?”, “rename the invoice”, “what did I spend the most on, in my budget?” | Done with the real model: it is told which folder “it” is and where the file is that is named. Before, it asked which folder, made up a path, and read the memory of the computer | `test_at_hand.py`, `application/at_hand.py` |
| “Cancel that”, “no, put it back”, « annule » right after something was done | Done: it is taken back, and nothing older is touched in its place. « Annule » was answered with “nothing was done”, a moment after a file had been deleted | `test_plans.py` |
| “Go back”, “open a new tab”, « actualise la page », `dir liya dossier smito…` | Done, by the rules | `test_control.py`, `test_language.py` |
| The desktop of whoever has OneDrive | Done: Windows is asked where the desktop, the documents and the other usual folders are. Before, a file for the desktop could go to a folder that nobody sees. Shown with a pretend OneDrive; **no computer with a real one has tried it** | `test_places.py` |
| The words of an answer are there, and the voice comes late | Everything that stood before the first sound was gone through. The line to a service is opened while the user still speaks. A strong model is asked to begin with a sentence of six words at most, because the voice begins when the first sentence is made. “Done.” comes from a sound that is kept, while the rest is being made. While somebody waits, Windows is asked for the fast cores: a program without a window gets the slow ones on battery. Hearing and voice stay in memory for half an hour where there is room, and not for three minutes: on two processor cores the hearing takes 12.0 s to come from the disk and 2.5 s when Windows still holds it, George half a second. **Nothing of this was measured on a laptop on battery, or with two kinds of cores** | `test_pace.py`, `test_assistant.py`, `test_hardware.py`, `voice/assistant.py` |
| “I cannot reach Claude right now”, again and again | A weak connection got one try of five seconds, and then the model of the computer had the word for a minute. Now a request is sent again after 0.3, 1 and 2.5 s, the line is kept open between two questions, an answer that breaks off is asked for once more, and the service has its place back as soon as it can be reached. The user is told once in half an hour. Shown with a pretend service that drops, waits and breaks off. **No weak connection of a user was tried** | `test_line.py`, `test_mind.py`, `test_agent.py` |
| “Turn on dark mode”, “a bit darker”, “is the Wi-Fi on?”, “put it back” | Done, by the rules and at once, in the three languages. NEXUS says what is so now, and puts back what it turned. No test turned a switch of a real Windows | `test_switches.py` |
| “Play some music”, “open YouTube and type lofi in the search bar”, “close YouTube”, « ferme l'onglet », «رجع» | Done, by the rules. Before, “play some music” asked which, “type lofi in the search” wrote “lofi in the search” into the window in front, and “close this tab” closed the browser with all its tabs. Of 53 such sentences in three languages that were written down before they were tried, the rules had done 19 as they were meant, 5 wrongly, and left 29 to a model. Now 40, 3 and 10; the three were put right after that | `test_browsing.py` |
| The side bar opens and closes, the core takes the whole screen, and the words over it leave | Done: the button on top or Ctrl+B, F11 for the core alone over the bar of Windows as well. The words stay for three seconds after the voice has ended, or as long as it takes to read them, and then only the conversation has them | `caption.test.tsx`, `frame.test.tsx`, `e2e/journeys.spec.ts` |
| What answers a question of NEXUS needs no name | Done. A name alone, said after a model asked something, is the answer to it and opens nothing | `test_assistant.py`, `test_agent.py` |
| “Close the door”, “the battery of my phone is dead” | No order any more. Of 71 sentences that people say to each other about doors, photos and phones, 17 were taken for orders while NEXUS listened on without a model, and 26 with one. Now 3 and 14: what is left asks something, or is about the computer | `test_request.py` |

### After the first evening with 0.9.0 on the laptop (0.9.1)

| Found | What was behind it, and what was done | Proof |
| :-- | :-- | :-- |
| It does not remember what it did a moment ago. “Open YouTube and put The Neighbourhood and play one of their songs” | The model was given the words of the talk, and not what was done. It now reads beside each request the steps of the one before, what came of them, and which window is in front, also at the beginning of a new conversation. “Another one” and “one of their songs” were looked for on YouTube word by word, and « وان اوف سونغز » was a second song. The rules leave such a sentence to the model now. **Not tried with a real key**: what Claude makes of it has to be seen on the laptop | `test_thread.py` |
| It seems not to hear | One cause was found: after an answer NEXUS listens on for 45 seconds, and took only orders and questions for itself. “No, the other one”, “not this one, the one by …”, «ماشي هادي» were passed over without a word. Of 38 such sentences 34 are heard now. Of 23 that people say to each other it takes none, after it was corrected with three of them. **Whether that was what happened on the laptop is not known** | `test_thread.py` |
| “Close the tab of index form” ended in seven steps and two failures | There was no tool for the tabs of a browser. There is one: which are open, go to one, close one, by words of its title. “Close YouTube” closes every tab of it, and the next song takes away the page of the one before | `test_browsing.py`, `tests/desktop` |
| “Built-in · Balanced answers in its place” over and over, although Claude was chosen | Nobody stands in any more unless that is turned on in Settings, Who thinks. A request waits longer for a weak line, and the service is asked again with every request instead of being left alone for a minute | `test_brains.py`, `test_line.py`, `brain.test.tsx` |
| The core turns into another picture by itself, and stays that way | A window behind another one gets few turns to draw. NEXUS took that for a slow computer, and gave up the 3D picture for the flat one until the next start. One hiccup of the graphics card did the same. It no longer judges while another window is in front or a model works, never leaves the 3D picture for being slow, comes back by itself after a hiccup, keeps what this computer manages, and looks the same on battery. **Found by reading and shown with a pretend graphics card**, not seen on the laptop | `core-steps.test.tsx`, `pace.test.ts` |
| All permissions, for the whole computer | Full access covers every folder and turns on the hands in other programs and the reading of the screen. What cannot be taken back is still asked once, and so is what a web page may have asked for | `test_guardian.py`, `test_general_tools.py` |

### The first full version (1.0.0)

Nothing new was built for it but what a day with 0.9.1 asked for. The whole program was installed on a Windows machine
of GitHub and talked to through a sound card that plays into its own microphone, thirty sentences at a time, four times
over. What that showed was mended, and it was run again.

| Found | What was behind it, and what was done | Proof |
| :-- | :-- | :-- |
| “I can't send that message. NEXUS isn't allowed to read or act inside chat programs”, and the same for a window of TikTok in Chrome | Chats, terminals, editors of code, the Explorer, windows of security and pages that sign in or pay were closed whatever the user chose. With full access they are worked in now like any other window. What cannot be taken back waits for a yes every time: what sends a message, pays, signs in, changes a protection, or is written or run in a terminal. Closed with every choice: programs that keep passwords, and typing into a field for a password or a card number. **Not tried with a real model in a real chat** | `test_window_tools.py` |
| “The screen read showed NEXUS in front, not Chrome” | The question is asked into the window of NEXUS, which then covers what is meant. The picture is now of the window in front that is not its own, drawn by Windows without what lies over it | `test_vision.py`, `tests/desktop` on a real Windows |
| The voice begins late | George says the beginning of a sentence while the rest is being made. In the first trial a piece came late 13 times in 27 answers, so a sentence now waits until it has more room. In the last trial the first sound came 0.1 to 2.4 seconds after the last word was read, over 26 answers, and no piece came late. **Nobody has listened to it** | `test_voice.py`, `test_sound.py`, the trial of 30 December |
| It falls silent in the middle of an answer | Found by the trial: NEXUS took its own voice for somebody else's in 4 answers of 23 with 0.9.1, and in 9 of 30 with the voice in pieces. The line to the loudspeaker was opened anew for every answer, and in its first second the canceller does not know how late the echo is. The line now stays open through a conversation, and the canceller is given half a second before it judges. In the next two trials: 1 of 27, then 0 of 26 | `test_echo.py`, `test_sound.py`, the trials |
| It goes to rest in the middle of “Nothing was running.” | “Nothing” is a word for going to rest, and its own sentence came back through the room as that word. A word that ends something is not obeyed when it is what one of its own sentences of the last seconds begins with | `test_assistant.py`, `test_room.py` with the real models |
| “Give me my briefing” waits | A connection to the weather that did not come about was waited for during eight seconds. It is tried once more after three, each source of the briefing is given six seconds, and a forecast is kept for ten minutes. On the Windows machine its first words came 9.3 seconds after it was asked for with 0.9.1, and 1.1 to 1.2 seconds now | `test_web.py`, `test_day.py` |
| “Close YouTube” with its last tab: “Something unexpected went wrong” | The window went away while its tabs were counted, and Windows answered with an error of its own. A window that changes while it is read is read again, and one that is gone was closed | `test_browsing.py`, `tests/desktop` |
| “Louder”, “play the next one” went to the model | The rules take them now, and “play next” is no longer a search for a song called “next” | `test_browsing.py` |
| “In Notepad, write a list” was typed as it stood, and a small model said “I have added milk to your list” after only reading it | A place followed by something to write is for a model. A claim that a list was changed, where nothing was changed and that was asked for, is not believed, and the model is sent back | `test_control.py`, `test_agent.py` |
| A card of steps for “what time is it”, and the request written twice | A look that is over is one line in the conversation, and on the first screen its answer stands over the line to write on while the core stays where it is. The words of a request are not repeated above its plan. The menu of Settings stays in place while the long page moves | `conversation.test.tsx` |

### It does what was said, and asks less of the computer (1.1.0)

A day of use with 1.0 brought back the first four rows. The rest was found by talking with the installed program on Windows
machines of GitHub, through a sound card that plays into its own microphone, while the screen was filmed.

| Found | What was behind it, and what was done | Proof |
| :-- | :-- | :-- |
| The processor seems to be taken whole while it works | One Windows machine of GitHub without a graphics card had the same talk with 1.0.0 as people got it, and then with this version, installed over it. In percent of one of its four cores, before and now: with the window open and nothing to do 14 to 15 and 8, listening 15 to 23 and 12 to 15, at rest with the window closed 6 and 5 to 6, speaking 95 to 126 and 105 to 111. So the window costs half of what it did, because the core is drawn with a twelfth of the memory traffic, and less often where a graphics card has to work for it. Making the voice costs what it did, and so does the memory: 650 MB with the window open, 1.4 to 1.5 GB in a talk. **Machine** shows what part of the processor NEXUS takes. **On a laptop nobody has measured it** | `cost.test.ts`, `test_day.py`, the comparison of 31 December |
| “Go to sleep” is not heard sometimes | “Okay, go to sleep” and “You can go to sleep now” meant nothing to it, however well they were heard. Of 210 such sentences by ten voices with an English, a French and an Arabic accent, in a simulated room with noise, 1.0 passed over 73, and now it is 11. Of 270 other sentences one is taken for good night: “Go to slide three” | `test_voice_commands.py`, `test_assistant.py`; the count is made with the real hearing and synthetic voices |
| It does something else than what was said | “Close Chrome” was heard as “close crow”, and “open ChatGPT” as “open chat DP”. A short sentence that means nothing is read a second time, with the names of this computer in mind, and what is left is compared with those names by its sound. Orders with such a name that come out right: with an Arabic accent 153 of 200 before and 176 now, with an English one 146 and 161, with a French one 32 and 46 of 100. None of 400 other sentences became an order | `test_hearing.py`, `test_heard.py` |
| Is it the Wi-Fi or the computer? | Nobody could tell. NEXUS now can: “Why are you so slow?” names the connection, the service, the computer or NEXUS itself, and **Diagnostics** shows the four parts of a wait and who has the processor | `test_timing.py`, `speed.test.tsx` |
| It loses the thread | A call goes on in the talk that was used last, spoken or typed. A strong model keeps what it read for the last requests, and “it” is the folder or file that was just made | `test_thread.py`, `test_mind.py` |
| It asks for every field and button | With full access a form is filled in without a question for each step. What sends, pays, signs in or deletes is still asked, and so is putting the user's own data into another window than the one it came from | `test_window_tools.py`, `tests/desktop` in a real browser |
| “Press the green card”, in a page that paints itself: “I see nothing called green card” | Such a page, a game or a drawing says nothing of itself to other programs. A model that can see is shown the window now and names a point in the picture. The service looks up what stands there, and that name decides whether the user is asked. A pointer of its own glides there first. **Only Claude is shown pictures, and no real key was used:** in the trial a program played Claude, with real eyes for colours | `test_sight.py`, `tests/desktop` at 100 and 150%, the trials of 30 and 31 December |
| It falls silent in the middle of an answer, and nobody spoke | On a busy computer the sound card has to wait for its next piece now and then, or the microphone loses one. From then on its voice came back at another time than the one it knew, and for up to three seconds it took it for somebody else's. Now it looks whether the way through the room explains what it hears at another time, and goes on from there. The sound of two talks on a Windows machine, 11 minutes, was kept and played again through both: before, its own voice was somebody else's four times, and now never, and the two “stop” that were said were noticed by both. In measured rooms, with one such stumble of 10 to 200 ms: 21 times in 32 before, and none now. A word over its voice is noticed as soon as it was, 0.3 s after it begins. In the talk after that, with two of four cores taken by other programs for half of it, the sound card stumbled twice in 47 answers, and NEXUS fell silent for the two “stop” and for nothing else | `test_echo.py`, the trials of 31 December |
| It does something nobody asked for, in the middle of its answer | The first sound of its own “The page…” had come back as “Yeah”, and went to the model as a request. A yes over an answer that asks nothing is nothing now, and a piece of its own sentence is known as its own when words are missing in it | `test_assistant.py` |
| “Close it” is passed over | With a French accent the last sound is lost, and what is written down is “closing”, “closy” or “posi”. Of a hundred such orders (close, open, pause, play and stop it) 6 came out right with that accent, and now 56. With an English and an Arabic one it is 93 and 87, as before | `test_heard.py`, counted with the real hearing and synthetic voices |
| What is said over its voice, or right after it, is passed over | Four causes. When it had fallen silent for its own voice, what somebody said next was taken for more of its own words. After that it took only its name and “stop” for the rest of the answer, and no order. What was begun before its last word was cut in two. And after a pause the hearing sometimes writes nothing any more: 5 of 96 sentences lost their second half | `test_assistant.py`, `test_hearing.py`, the trials |
| “Download”, its own word come back, opened the folder a second time | A sentence of its own that was cut off in the middle of a word is known as its own now | `test_assistant.py` |
| “Go to sleep”, and its line stays on the screen | The small window is 760 by 580 points large and mostly empty. A mouse that lay anywhere in the empty part held it, as if somebody were using it, and every click there was swallowed. Now only what is seen of it is a window for the mouse, and whoever sends NEXUS to rest sees it go, wherever the mouse lies | `overlay.test.tsx`, `check-install.ps1`, a click by hand in the trial of 31 December |
| “Yes”, and “this one needs a click on the screen”, while it did it | After a yes a window is looked at once more, to see that nothing has changed. For as long as that took, the step still counted as one that waits, and the yes as one that had not been enough. It said so, and never told how it ended | `test_assistant.py`, a film of the trial |
| “Open my downloads”: “Done”, and nothing to be seen | File Explorer runs already, and Windows keeps what such a program shows behind the window in use. What NEXUS opens may come in front now. Other programs and pages came in front before, too | `tests/desktop` on Windows Server and Windows 11 |
| “Go back to the first one”, “log in”, “fill in the form”, « va à la page suivante » | Said without its name while it listened on, they were passed over as talk in the room | `test_request.py`, `test_control.py` |
| The first screen | A dial: the day is the circle around the core, noon on top, with what is due in the next day on it. One large line says what is going on, and there are no cards. The core is the same | `center.test.tsx`, `dial.test.tsx`, `e2e/journeys.spec.ts` |

### For a Mac (1.2.0)

The same service, the same window and the same rules, on macOS 14 or newer with a chip by Apple. There was no Mac at hand:
everything was built, installed, used and talked to on the Macs that GitHub lends for a job (macOS 15.8, an M1 in a virtual
machine, 3 processors, 7 GB, a screen of 1024 by 768 points). What such a machine cannot show stands below the table.

| What | How it is on a Mac | Proof |
| :-- | :-- | :-- |
| Programs, files, the switches of the computer | `open`, the Finder, the trash, the loudness, Wi-Fi, Bluetooth, dark mode, wallpaper, lock, sleep, shut down. A program is found by what people call it: “Notepad” is TextEdit, “Explorer” is the Finder. **The switches were only turned in a pretend Mac** | `test_mac.py`, `check_commands.py` in the installed program |
| Working in other programs | The accessibility layer of macOS describes windows, buttons and fields, and a question that hangs from a window counts as a window of its own. TextEdit, Chrome, Edge, the Finder, System Settings, the panels that save and open files, and a form made for the tests are read, filled in, pressed and saved in. Safari and Firefox were worked in by hand in the trials | `tests/desktop`: 22 tests that Windows runs as well, and those for a Mac alone |
| A page that paints itself | macOS draws the window as a picture, a played model points at it, and the press lands where it was meant | `tests/desktop` in Chrome and Edge |
| What macOS asks | The microphone, working in other programs, and seeing a window: each when it is needed, in the first steps and under **Settings, Advanced**. After an update the old answers count for nothing, so they are taken back and asked again | `test_permissions.py`; the three questions were seen on the screen |
| The voice | Two claps, “Hey Jarvis” and “Wake up Jarvis” wake it, and sixteen sentences in a row were heard and carried out, “stop” over its voice among them. The words were read 1.0 to 1.6 s after the last one, and the voice began within a second after that for twelve of fifteen answers, and within 2.7 s for all | A talk through a sound device that plays into its own microphone |
| Hearing Darija took 4 s for a sentence | Its weights come in a kind of number that the engine multiplies one by one on a chip by Apple, and the graphics of the machine did not help. NEXUS writes them once as half floats, which differ by less than 0.00000003, and leaves the graphics alone: 0.7 s and 1.8 s of the processor for a sentence, where it was 4 s and 10 s, and 6 s for the very first start, where it was 34 s. The texts of sixteen orders stayed the same | `test_gguf.py`; sixteen orders in the voice of NEXUS, read in five ways |
| The model that comes along | It is fetched, starts in 9 to 12 s and writes 24 tokens a second there on the processor. Of its 66 tasks, without those about safety, it did 63 right at the first try, and the other three when they were given again. The graphics of that machine are pretend ones, with 4 tokens a second, so what a real Mac makes of it has to be seen on one | `python -m evals --builtin mind-quick` with Gemma 4 E2B; `models.yml` repeats it when somebody asks for it |
| The microphone was gone after the first word of NEXUS | A headset is one device for microphone and loudspeaker. When the second line asked for pieces of another size, the sound library gave up the first. Both ask for the same size now | Measured with nine pairs of sizes; `test_sound.py` |
| A browser seemed to be nothing but its bars | Chrome and Edge describe a page only to who asks for that, and begin two seconds later. NEXUS waits for the page at its first look (2.2 s), and later looks take 0.02 to 0.06 s | `tests/desktop` in both browsers |
| After an update the program would have waited for ever | The keychain opens an entry only for the program that wrote it, and each version is another one to macOS. Reading a key stood still until the user had typed a password, and with it the start of NEXUS. Now all keys are in one entry, one thread waits, everything else goes on, and whoever needs the key says what it waits for. The same holds, after 1.2.0, for a keychain that is locked when a key is saved | `test_secrets.py`; the real keychain with programs of three signatures |
| The window | The three buttons of macOS, Command in place of Ctrl, a place in the Dock while it is open and in the bar at the top always. The small window comes 1.8 to 2.6 s after its keys the first time and after 0.4 s from then on, takes a click where something is seen, and lets it through where it is empty | `check_install.py`, `mac.test.tsx` |
| “com.apple.WebKit.WebContent uses the most” | Whoever asks what uses the memory gets the name of the program: a page of Safari counts for Safari, and the helpers of Chrome for Chrome | `test_monitor.py`, and `tests/desktop` with both browsers open |
| The first opening | macOS stops a program that nobody at Apple knows, and the user allows it under Privacy & Security. The image tells how, in English and French. With the marks of a program that was allowed, NEXUS starts without a question, and so does the service inside of it, 3.0 s after the click | The whole way on the screen, up to the password that macOS asks for at its end |
| The image, and an update | `NEXUS.dmg`, 155 MB, 341 MB installed. Ready 2.0 to 4.9 s after the start, 411 to 467 MB of memory for window and service, 0.65 to 1.6% of three processors at rest. The update changes the program over, and keeps the old one when the new one cannot be used | `image.yml` with every push |

**Not shown by any of this:** a Mac that somebody uses, its own microphone and a headset, the voice as one hears it, a real
key for a service, a real iPhone beside it, the yes to the question of the keychain (macOS takes that click from nobody but a
person), the switches, and what the graphics of a real Mac do for the model that comes along.

### On macOS 26 and 27 (1.2.1)

1.2.0 was tried on macOS 15 only. GitHub also lends machines with macOS 26.7 and 27.0. On both of them the image was
installed and used, the tests with real programs ran (34 of 34), and the talk of sixteen sentences was held.

| What | What it was, and how it is now | Proof |
| :-- | :-- | :-- |
| “macOS does not let NEXUS work in other programs”, after it was allowed | From macOS 26 on the function that says so keeps its first answer in a program without a loop of its own, which the service is. Everything it did in other programs already succeeded. NEXUS asks the Dock now what it is, and goes by whether it gets an answer | A small program built like NEXUS wrote down every second what it saw while the right was given, on both systems. Then the installed program: “Allowed” within 5 s, and it reads the Calculator without a new start. `test_permissions.py` |
| The setting has another name | It is called Accessibility up to 26, Device Control and Data Access from 27.0 on, and System & App Protection Override from 27.3 on. NEXUS uses the word of the system it runs on | The page of the settings on 26.7 and 27.0 |
| macOS 27.3 puts no question any more | The user adds a program to a list there, and allows it all others or a few. NEXUS opens the list, says what to press, works in the few that were chosen, and leaves such a choice alone. **Not tried on 27.3:** GitHub has no machine with it | `test_permissions.py`, `mac.test.tsx`; the descriptions of others who did try it |
| A window that was asked for lay behind another one, on Windows | While the Start menu closed, Windows brought the window before up again, over the new one, which had the keyboard. It was so on ten of ten machines right after the login. NEXUS waits until the menu is gone, and looks at what lies on top | `test_windows.py`; the whole set on ten machines with Windows 11 |
| “Press 7 in Calculator”: “I see nothing called “7 in calculator”” | A program that NEXUS knows, named at the end, is the one that is meant, unless a button in front is called so as a whole | `test_control.py` |
| The icon was small, on a grey plate | From macOS 26 on every icon is a square with round corners, and one of another shape is put on such a plate. The Mac has the same drawing on Apple's shape now | The Dock and the Finder of 26.7 and 27.0; `scripts/icons.py` |
| The first opening | As on macOS 15: “NEXUS” Not Opened, **Done**, and **Open Anyway** at the end of Privacy & Security. The password after that was typed by nobody | The published 1.2.0 on 26.7 and 27.0 |
| Its numbers on the newer systems | Ready 5.2 s after the start on 26.7 and 9.3 s on 27.0, 475 and 467 MB, 1.6 and 1.5% of three processors at rest | `check_install.py` |

**Not shown by this:** the core on macOS 26, and any page on macOS 27. The pretend graphics of those machines do not draw
them, in Safari neither: a page with one line of red text stayed white there, while Chrome drew it.

### To check on a real computer

Install the newest version over the one that is there (Settings, Updates). Then:

1. Work in a program, and talk with NEXUS meanwhile. **Machine** shows what part of the processor it takes itself. If the
   computer still feels slow, ask “why are you so slow?”, and keep **Settings, Diagnostics, Save a report**: it holds the
   time of every stage, without sound and without words.
2. “Okay, go to sleep.” “You can go to sleep now.” “Stop” while it talks. An order while it talks.
3. “Close Chrome.” “Open ChatGPT.” “What's the weather in Rabat?” The words it heard are on the screen.
4. With Claude and full access, in a page or a game that paints itself: “press the green card”, “click the second video”.
   Its pointer has to land where it was meant. `Esc` twice ends it.
5. With full access and a service as the brain: “open WhatsApp and tell … that I am on my way.” It has to show the
   message and wait for a yes before it sends.
6. **Settings, Voice, Learn my voice**: three sentences. Then call it as always.
7. **Settings, Phone.** Allow the iPhone to switch the computer off and to exchange files. Speak into it, lock the
   computer from it, send a photo to the computer and “send me my CV” to the phone.
8. **Settings, Your day.** A mailbox with a password for apps, a calendar with its secret address, the city. “Give me my
   briefing.” “What do I have tomorrow?” “Answer … that Thursday is fine”: read it before you say yes.
9. “Remind me in 10 minutes to …” “Open Spotify at …” “What are my reminders?”

To measure the model itself on the laptop, from the source: `cd backend`, then
`python -m evals --builtin mind-quick`. It takes its tasks in a folder of its own and touches nothing else.

### What comes next

1. 1.2 is used every day on a real computer and a real phone, and what does not hold is mended.
2. After that: orders that repeat (“every night, zip my documents”) made by the model. The rules know them for plain
   orders only.

[The trial of the voice](docs/TRIAL.md) is still to be run by a person. It is one page now.

## Known limits

- **Speaking over NEXUS was never measured on a real laptop.** It takes its own voice out of its microphone. Where a
  loudspeaker is so poor that this fails, it falls silent for its own voice once or twice and goes on. From then on it
  reads what was said before it stops, which takes about a second. The stop key, Escape and the button stop it always.
- **“Stop” is heard better than anything else that means it.** With three accents and noise in the room: “stop” 29 times
  in 30, “stop talking” 26, “Jarvis, stop” 23, “be quiet” 18. While NEXUS speaks, a word or two that it cannot read stop
  it as well.
- **Only Claude is shown a window as a picture.** The other services and the model on the computer work in windows that
  say what is in them, which is most.
- **Spoken Darija has to be chosen.** Settings, Voice, I speak. The two hearings do not listen at the same time, so whoever chose Darija can use French and English words in it, and a whole sentence in English is heard less well.
- **No real key of a service was used** by a test: not of Claude, not of OpenAI, not of Gemini.
- **A look inside the files ends after ten seconds.** With many PDFs the oldest are left out, and NEXUS says how many.
- **The switches of Windows were never turned for real** by a test: dark mode, wallpaper, brightness, radios, power, recycle bin.
- **Whether Spotify opens on its own search was not seen.** The address `spotify:search:…` is widely used, but no page of Spotify was found that promises it.
- **With full access, whoever speaks to NEXUS by its name is obeyed.** It may know the voice it belongs to, and is surer of a call in it. That is never a permission: a voice can be recorded. What cannot be undone is still asked.
- **With full access and a service as the brain, what is in a window goes to that service,** a chat with what other people wrote among it. The window says which service thinks. Without full access chats are not read.
- **A command line is read, not caged.** With full access, a line that hides what it does runs as the user. See [Security](docs/SECURITY.md).
- **The wake phrases were taught and measured with synthetic voices.** A call that the detector is not certain of is read first and wakes NEXUS a second later, or three and a half when the hearing had left the memory. The numbers are in [`scripts/wake/README.md`](scripts/wake/README.md).
- **Using other applications works on Windows and on a Mac.** Everything else also runs on Linux.
- **On a Mac everything was tried on machines of GitHub, and by no person.** What they cannot show is listed under [For a Mac](#for-a-mac-120).
- **NEXUS is another program to macOS after each update,** because no account at Apple stands behind its signature. What macOS had allowed is asked again, and so is the password of the Mac before the keys are read. An account at Apple would end that. It costs money every year.
- **The built-in models are small.** They carry out most everyday tasks and fail some. What each got right is in the table of 0.7. A service does better and sends what it reads off the computer.
- **A small model answers Darija in French,** because its Darija is not good enough to be read. A service answers in Darija.
- **Pillow 13.0.0 has a known fault** (CVE-2026-137940, in ImageMath) and no newer version is out. It comes with the reading of the screen, and nothing in NEXUS calls that part of it.
- **Neither the installer nor the image is signed by somebody whom the system knows,** so Windows shows a warning the first time, and macOS stops NEXUS until the user allows it.
