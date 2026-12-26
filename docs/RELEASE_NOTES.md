**NEXUS** understands an order in English, French or Darija, shows its plan, does it, and checks that it worked. How much it asks first is yours to choose. It runs on your computer, without an account.

## New in 0.2: call it by its name

- **Hands-free.** NEXUS waits near the clock for “Hey Jarvis”, “Wake up Jarvis”, “Hey NEXUS” or two claps, also when its window is closed. It greets you, answers aloud, and from then on keeps listening until you say “go to sleep”. It asks before it ever opens the microphone.
- **Permission, given once.** On the first day, or under Settings, Permissions, you choose how much NEXUS does without asking: every change is asked, only what cannot be undone, or nothing. What it only overheard is asked before it changes or closes anything, whatever you chose.
- **Darija in Arabic letters.** `حل ليا كروم` is read like `7ell liya chrome`, and Darija counts: `فكرني من بعد نص ساعة`, `khamsa d9ay9`, `f tes3oud w ness`.
- **Said to NEXUS itself:** stop talking, cancel that, stop everything you started, keep listening, repeat that, speak louder, speak more slowly, switch to French, what are you doing, go to sleep, mute your microphone.
- **A new core:** a web of nerves around a small sun. Signals run along it while NEXUS thinks, your voice lifts it, and it turns amber while it waits for your answer.
- **Near the clock:** microphone on and off, go to sleep, stop everything. `Ctrl+Alt+Backspace` stops everything from any application.
- **Diagnostics** names every part of NEXUS, and saves a report without your name in it. **Updates** looks for a newer NEXUS and installs it after you said yes.
- Calculator, Settings and every application of the Store open by any of their names. The hearing can be installed again: its archive had been replaced where it is kept.

Spoken English and French are understood. Darija is understood when it is typed, not yet when it is spoken. While NEXUS speaks, say its name to stop it. The wake phrases were measured with synthetic voices, and with music and a television in the room: [the numbers](https://github.com/walidchy/NEXUS/blob/main/scripts/wake/README.md).

**What was tried, and what was not.** Every part is tested, and the installed program is tried on a Windows machine of GitHub with each change. That machine has no microphone. The voice was tried in a simulated room with the real speech models, and once by a person on a real computer: there the microphone did not open after an update from 0.1. That is fixed in this version, and was not tried again before it was published. If the microphone does not open, **Settings, Diagnostics** says why.

## Install

1. Download `NEXUS-Setup.exe` below and open it.
2. The installer is not signed yet, so Windows may say “Windows protected your PC”. Choose **More info**, then **Run anyway**. You can compare the file with `NEXUS-Setup.exe.sha256` first.
3. Tell NEXUS your name and where your projects are.

Windows 10 (1809) or newer, 64-bit. No administrator rights are needed.

Voice and the built-in language model are optional downloads inside NEXUS, under **Settings**.

## Update

Open the new `NEXUS-Setup.exe` over the version you have. It asks once and updates in place. Settings, memory, automations and downloaded models stay where they are, in a folder of their own. From 0.2 on, **Settings, Updates** finds the next version and installs it after you said yes.

## Good to know

- `Ctrl+Alt+Space` opens NEXUS over any application. `Esc` twice, or `Ctrl+Alt+Backspace` from anywhere, stops everything.
- Closing the window keeps NEXUS in the tray. Quit from the tray icon.
- On the Windows machine of GitHub it is ready two to five seconds after the first click (2.3 to 5.0 seconds in the last five builds). At rest, the window and the service together use about 370 MB of memory and less than 1% of the processor. Waiting for its name costs about 2% of one processor core.
- What works and what does not yet is in [PROGRESS.md](https://github.com/walidchy/NEXUS/blob/main/PROGRESS.md).
