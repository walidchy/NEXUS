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

NEXUS rests in the tray and wakes when it is called.

| Part | State |
| :-- | :-- |
| Wake phrases of your choice, with a small keyword model instead of the full recogniser | Planned |
| Waking with two claps, with a sensitivity setting | Planned |
| The service listens by itself, so the window can be closed | Planned |
| Follow-up orders without the wake phrase | Planned |
| Interrupting NEXUS while it speaks | Planned |
| “Go to sleep”, “stop”, “mute the microphone” | Planned |
| Shortcut of your choice, start with Windows | Planned |
| Speaking and sleeping states, waveform, energy in the core | Planned |
| Speech models unloaded when they are not used | Planned |
| Processor, memory, delay and wake accuracy measured on Windows | Planned |

## Known limits

- **Spoken Darija is not understood.** Typed Darija is, and NEXUS answers in it aloud. The hearing model knows 25 European languages.
- **Using other applications works on Windows only.** Everything else also runs on Linux. macOS is untested.
- **The built-in models are small.** They explain an error or a paragraph well. They are not a replacement for a large model.
- **The installer is not signed**, so Windows shows a warning the first time.
