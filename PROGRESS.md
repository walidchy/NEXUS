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
| Interrupting NEXUS while it speaks | Partly: by its name. Speech alone does not stop it, because nothing takes its own voice out of the microphone | `test_room.py` |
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
| Tried by a person, with a real microphone | **Once.** The microphone did not open after an update from 0.1. Fixed in 0.2.0, and not tried again since | `docs/REPORT-0.2.md` |

After 0.2 comes the phone: [Phone Link](docs/PHONE_LINK.md). Its first step, a paired phone that can watch, is in `main`: off until it is turned on, not released, and not tried with a real phone.

## Known limits

- **Spoken Darija is not understood.** Typed Darija is, in Latin and in Arabic letters, and NEXUS answers in it aloud. The hearing model knows 25 European languages.
- **While NEXUS speaks, only its name stops it.** For a third of a second after its last word it hears nothing, because the room still holds its voice.
- **NEXUS goes on listening after it was called, so an order heard in the room is an order.** A television that says “turn the volume up” is obeyed. What changes or closes something is asked first when it was not said to NEXUS by its name, whatever was chosen under Permissions.
- **With “Never ask”, whoever speaks to NEXUS by its name is obeyed at once.** It does not know one voice from another.
- **The wake phrases were measured with synthetic voices.** French and Arabic accents and noisy rooms are heard less well. The numbers are in [`scripts/wake/README.md`](scripts/wake/README.md).
- **Using other applications works on Windows only.** Everything else also runs on Linux. macOS is untested.
- **The built-in models are small.** They explain an error or a paragraph well. They are not a replacement for a large model.
- **The installer is not signed**, so Windows shows a warning the first time.
