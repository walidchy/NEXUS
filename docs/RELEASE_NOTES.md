**NEXUS** understands an order in English, French or Darija, shows its plan, does it, and checks that it worked. How much it asks first is yours to choose. It runs on your computer, without an account.

## New in 0.4: silent until it is called

Tried in a real room, 0.3 went on listening after a call, answered people who had not spoken to it, and read long answers aloud. This version ends that.

- **It acts only on what is said to it.** After a call, and for eight seconds after each answer, NEXUS listens for what follows. A sentence counts when it carries its name, is the first thing after the call, or is an order it knows said in those seconds. Everything else is not answered, not shown and not kept. Then it rests, and while it rests nothing is read at all.
- **A word in the room is not an order.** “Yes”, “go”, “pardon” or “open downloads”, said by somebody to somebody else, used to bring up the window or be carried out. Eleven tests that failed on 0.3 now hold this.
- **Short answers aloud.** “I did not get that.” instead of what was heard said back, and the first two sentences of an answer of a language model instead of a paragraph.
- **“Keep listening” is strict.** It is still a word you can say. NEXUS then stays for as long as you talk to it by its name, and rests after two minutes of silence. The setting that kept every conversation open is gone.
- **One phrase.** “Hey Jarvis” by default: every phrase is one more thing a room can say by accident. The others are in Settings, Voice.
- **One NEXUS at a time.** A second one, started from the source or by another window, says so and ends instead of opening the microphone twice.
- **Closed means quiet.** Closing the window stops the voice and ends the conversation.
- **At rest it rests.** The computer is measured every second only while somebody watches.

**Not yet shown on a real laptop.** All of this holds in a pretend room with made-up sound. [A trial of half an hour](https://github.com/walidchy/NEXUS/blob/main/docs/TRIAL.md) says whether it holds in yours, and the flight recorder of 0.3.1 counts it. Its own voice is still not taken out of the microphone, and the wake word is still one detector without a second look: both are next.

## New in 0.3.1: NEXUS reports on itself

This version changes nothing in how the voice behaves. It makes that behaviour visible, so that the next version can fix it with numbers from a real room instead of a guess.

- **A flight recorder of the voice.** Every call, every sentence that was read, whether NEXUS took it for itself and why, every time the small window came up, and how long each stage took. No sound is kept, and no words.
- **`nexus report`, and a card under Settings, Diagnostics.** Calls that no request followed, per hour. The time from a call to the first sound, and from the end of a sentence to the first word aloud. What NEXUS costs at rest. How many of its programs run. What the computer is made of.
- **A trial, for one day at a time.** One switch in Diagnostics also writes down the words NEXUS hears, with three seconds of sound around every call. It stays on your computer, turns itself off after a day and is removed after a week. [How to run a trial](https://github.com/walidchy/NEXUS/blob/main/docs/TRIAL.md).
- **“Verified” means that it was looked at.** A step that ran and could not be checked, like a key press, is now marked “Done”. Until now every finished step was called verified.
- **One look for every screen.** Projects, History, Machine and Settings open like the command center, with headings that can be read. A long line is cut short instead of running under what stands beside it, and every kind of entry in the sealed log has a name.

**What is still wrong, and comes next.** After a call, NEXUS goes on listening and can answer people who did not speak to it. It reads a long answer of a language model aloud. Closing the window does not make it quiet. These are known, they are written down as tests that fail today, and the next version is about them.

## New in 0.3: it answers every time, and a phone can watch
## New in 0.3: it answers every time, and a phone can watch

- **Called twice, it answers twice.** NEXUS keeps listening after the first call. In 0.2 a second “Hey Jarvis” then met silence, and NEXUS looked deaf. Its name, two claps and “wake up” are now answered whenever they are said.
- **A small window that comes and goes by itself.** It comes for every call, every order and every answer, shows what NEXUS heard and what it says, and makes room a few seconds after the last word. It stays for as long as NEXUS waits for your yes.
- **The words come with the voice.** An answer used to stand on the screen a second or two before NEXUS began to say it. Each sentence is now shown when it is heard, the voice starts half a second sooner, and a call is answered about half a second after your last word instead of several seconds.
- **Permission, once, also after an update.** Whoever installed 0.1 was never asked how much NEXUS may do on its own, and was still asked for every step. The question now comes once, on the card where NEXUS asks.
- **Phone Link, the first step.** Under **Settings, Phone** you can open a door on your home network, pair a phone with a code on the screen, and watch on the phone what NEXUS is doing. The phone cannot give orders yet. The door is closed until you open it, stays closed on a network that is not the one where you opened it, and every phone has a key of its own that you can take back. How it is built: [PHONE_LINK.md](https://github.com/walidchy/NEXUS/blob/main/docs/PHONE_LINK.md).
- “Stop everything you started” and the other long phrases for NEXUS itself are understood with one letter misheard.

New in 0.2 was the voice itself: “Hey Jarvis”, “Wake up Jarvis”, “Hey NEXUS” or two claps, also when the window is closed; permission given once; Darija in Arabic letters; what can be said to NEXUS itself; the new core; the icon near the clock with `Ctrl+Alt+Backspace` to stop everything; Diagnostics and Updates.

Spoken English and French are understood. Darija is understood when it is typed, not yet when it is spoken. Its name stops NEXUS in the middle of a sentence when its own voice is not loud in the microphone: always with headphones, less often with a loudspeaker turned up. `Esc`, the button and `Ctrl+Alt+Backspace` always stop it. The wake phrases were measured with synthetic voices, and with music and a television in the room: [the numbers](https://github.com/walidchy/NEXUS/blob/main/scripts/wake/README.md).

**What was tried, and what was not.** Every part is tested, and the installed program is tried on a Windows machine of GitHub with each change. That machine has no microphone. The voice was tried in a simulated room with the real speech models, where NEXUS begins to speak 0.5 to 0.6 seconds after the end of “Hey Jarvis”. A person tried 0.2 with a real microphone, which is how the first four points above were found; their fixes have not been tried by a person yet. Phone Link was tried by programs that play the phone, on Linux and on the Windows machine, with the engines of Chrome and of Safari. No real phone has tried it. If the microphone does not open, **Settings, Diagnostics** says why.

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
