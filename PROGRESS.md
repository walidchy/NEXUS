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
| 10. Windows: other applications, tray, installer | Done | `test_windows_desktop.py`, `check-install.ps1` |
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
| Processor, memory and start measured on Windows | Done on the machine of GitHub, over the last five builds: ready in 2.3 to 5.0 s, 360 to 369 MB for the window and the service, 0.16 to 0.37% of the processor at rest. Waiting for its name: 2.1 to 2.6% of one core | `check-install.json`, `nexus selftest` |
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

### Decisions that are Walid's

None in this pass. The five of the plan that follows are [below](#decisions).

### Ideas that were not built

- **Take the voice of NEXUS out of what its microphone hears.** NEXUS knows every sample it plays. Subtracting
  that from the microphone would let its name, and plain speech, stop it reliably with a laptop loudspeaker.
  Medium: a few hundred lines of signal processing, and it has to be measured in a real room.

## The road to a real assistant, from 27 December 2026

The trial of 0.3 with a real microphone changed the aim. NEXUS is to be silent until it is called, fast, able to
carry out a task of several steps by itself, and almost without settings. The plan has six phases. Each one ends
with a measurement on Walid's own laptop, because a pretend room is evidence and not proof.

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

On the code as it was published, in the pretend room of the tests, not on Walid's hardware.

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

Walid handed all five over on 27 December. Each took the default of the plan.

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
| 0. See the truth | A flight recorder of the voice, `nexus report` and its card in Diagnostics, a description of the hardware, the eleven tests of what 0.3 gets wrong. No behaviour is changed | **Done in 0.3.1.** Its trial on the laptop was not run: Walid asked for the work to go on, and the trial moved to 0.4 | `test_recorder.py`, `test_assistant.py`, `test_diagnostics.py`, `e2e/journeys.spec.ts`; the eleven tests are marked as known failures |
| 1. Stop the misbehaviour | See below | **Done in 0.4.0, in the pretend room. Not yet measured on the laptop** | The eleven tests pass. `test_assistant.py`, `test_instance.py`, the Rust tests of the shell |
| 2. The brain | A model that calls tools in a loop, general tools for files, a command line and the web, one access level, and forty tasks with a check each | Planned | 90% of the tasks, and never “done” for what was not done |
| 3. The voice | Its own voice taken out of the microphone, a wake word measured on Walid's recordings, hearing for Darija, answers that start while they are still being made | Planned | An eight-hour day on his laptop |
| 4. Simple | A first run of three steps and one screen of settings; memory only when asked | Planned | From installing to the first spoken task in three minutes |
| 5. Finish | Documents that tell the truth about the new design, old tests removed or rewritten, a release | Planned | CI on Windows and Linux |

Parked until phases 1 to 4 pass: Phone Link beyond its first step, new screens, new rules of the grammar, new work
on the look.

### Phase 1, as built

| What | How it is now | Shown by |
| :-- | :-- | :-- |
| Attention | After a call, and for eight seconds after each answer, NEXUS listens on. A sentence is for NEXUS when it carries its name, is the first thing after a call, or is a word or an order it knows said in those seconds. Anything else is not answered, not shown, not kept, and does not make the conversation longer. Then it rests, and while it rests nothing is read | `test_not_addressed.py` (eleven, all failed on 0.3), `test_assistant.py` |
| “Keep listening” | Still a spoken word, and strict: past the eight seconds only a sentence with the name counts, and two minutes of silence end it. The setting that kept every conversation open is gone, and an installation that had it saved loses it | `test_told_to_keep_listening_it_needs_its_name…`, `test_database.py` |
| An order nobody gave it | No longer exists as a kind of order. The rule that such an order may open something but not change anything is removed with it | `test_an_order_that_nobody_gave_nexus…` |
| Its own voice | Nothing takes it out of the microphone yet. Until then NEXUS is deaf for half a second plus the delay of the loudspeaker after it spoke, and a sentence that sounds like what it said in the last fifteen seconds is let go | `test_its_own_sentence_come_back_through_the_room…` |
| What it says aloud | A few words when it did not understand (“I did not get that.”), and the first two sentences of an answer of a language model. The long refusal that was read out to Walid's room is one of the tests | `test_mind.py` |
| The window | Asked for once per call. It was asked for twice | `test_a_call_and_an_order_leave_their_lines…` |
| One phrase | “Hey Jarvis” alone by default. The three phrases that 0.3 saved with every setting count as never chosen | `test_database.py` |
| One NEXUS | The data folder is held by one service. A second one says so and ends, and the window shows the sentence | `test_instance.py`, `service.rs` |
| Closed means quiet | Closing the large window stops the voice and ends the conversation | `lib.rs`. **Not run on Windows by a person** |
| Quit | The service ends when the pipe of its window closes, however the window ended. That was already so, and is still to be looked at in the Task Manager | [the trial](docs/TRIAL.md), step 8 |
| The monitor | The computer is measured every second only while a window, a phone or a terminal watches. Otherwise every ten seconds | `test_nobody_watching_means_one_reading_every_ten_seconds` |

Not done in this phase, and why: the two-stage wake word and the echo cancellation belong to phase 3 and need
recordings of the real room. The service and its children are not in a Windows job object: the pipe already ends
them, and step 8 of the trial says whether that holds.

### What Walid has to do now

Install 0.4.0 and follow [the trial](docs/TRIAL.md): half an hour of ordinary use and five minutes of a script,
then send the two files that **Diagnostics, Save a report** writes. They say whether NEXUS stays silent in a real
room, how fast it answers, and what it costs at rest.

## Known limits

- **Its name stops NEXUS in the middle of a sentence only when its own voice is quiet in the microphone.** With
  headphones the name was heard on 48 calls of 48. With the loudspeaker coming back a tenth as loud, on 46 of 48.
  Half as loud, as from a laptop with its volume up: on 17 of 48 at the loudness of that voice, 29 of 48 twice as
  loud, 40 of 48 four times as loud. The stop key, Escape and the button stop it always.
- **Spoken Darija is not understood.** Typed Darija is, in Latin and in Arabic letters, and NEXUS answers in it aloud. The hearing model knows 25 European languages.
- **For a third of a second after its last word NEXUS hears nothing,** because the room still holds its voice.
- **NEXUS goes on listening after it was called, so an order heard in the room is an order.** A television that says “turn the volume up” is obeyed. What changes or closes something is asked first when it was not said to NEXUS by its name, whatever was chosen under Permissions.
- **With “Never ask”, whoever speaks to NEXUS by its name is obeyed at once.** It does not know one voice from another.
- **The wake phrases were measured with synthetic voices.** French and Arabic accents and noisy rooms are heard less well. The numbers are in [`scripts/wake/README.md`](scripts/wake/README.md).
- **Using other applications works on Windows only.** Everything else also runs on Linux. macOS is untested.
- **The built-in models are small.** They explain an error or a paragraph well. They are not a replacement for a large model.
- **The installer is not signed**, so Windows shows a warning the first time.
