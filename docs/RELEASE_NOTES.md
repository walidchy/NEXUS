**NEXUS** understands an order in English, French or Darija, shows its plan, does it, and checks that it worked. How much it asks first is yours to choose. It runs on your computer, without an account.

## New in 0.8

### It listens the way a person does

- **It waits until you have finished.** A pause in the middle of a sentence ends nothing. A small network that comes with NEXUS hears whether a voice has come to its end, and the whole sentence is read, not the half before the breath.
- **Its name once.** After a call it listens for as long as you talk with it, also while it thinks and works: go on with the sentence, ask for the next thing, or say “stop”. It rests after 45 seconds of silence. What people say to each other in the room is still not for it.
- **Short words are noticed.** “Stop”, “yes” or “open Notepad”, said softly or from the other side of the room, often went by without anybody listening. Of such single words, said by real people far from the microphone, 26 in a hundred were lost before and 4 are now.
- **No “On it.” before everything.** It does the thing and says what came of it.
- **George, a British voice** for English. **Settings, Voice** offers his part (99 MB, once), and until it is there Atlas goes on speaking. French and Darija stay with the voices there were. He takes longer to begin than they do: on two slow processor cores the first words of an answer came after one and a half to three seconds, where Atlas took less than one. Under **Advanced** you can choose again.
- **Two claps, before the laptop cleans its sound.** The noise cleaner of a laptop lets voices through and takes claps for noise. NEXUS now listens for them in the sound as it was, where the laptop gives that. Under **Advanced, Try it** it says why a pair was not taken.
- **The small window or the whole one.** Under **Settings, Voice, When I call it** you choose which of them comes.

### It does the whole of what you say

- **“Open this project in VS Code and add a dark mode to it”** opens it and goes on. NEXUS knows the projects your editor had open last, so there is nothing to add first.
- **“Open YouTube in Chrome, not Edge, and play Blinding Lights”** opens the right video in the right browser. “Play”, “khdem”, “chghel” and “mets” do the same in the other languages.
- **One yes for a whole task.** Where NEXUS asks before changes, the first question says what else the yes is for: every file of this folder, or every command in it, until the task is done. What cannot be taken back is still asked on its own, except a push to GitHub that you asked for in so many words.
- **Long tasks are not cut off** after twenty minutes when a service thinks. When one does end early, “go on” continues it.

### Orders from the phone

- **Write to NEXUS from your phone** and the computer does it, with the steps and the answer on the phone while it works. Turn it on for each phone under **Settings, Phone**.
- **Say yes or no from the phone** to a step that can be taken back. What deletes, sends or switches off waits for you at the computer.

### Lighter, and easier to look at

- **It no longer draws in windows you cannot see,** and a computer without a working graphics driver gets a simple picture of the core instead of a slow one. While it writes, the model on your computer uses at most half of the threads of a larger processor. **Settings, Diagnostics** shows what all of NEXUS takes, and which program keeps your computer busy when it is not NEXUS.
- **A new icon,** on the desktop, near the clock and on the phone.
- **The sentences to choose from are gone** from the first page.
- **Settings, Advanced opens again** on every computer, Diagnostics no longer calls the ordinary noise of Windows an error, and on a network that Windows calls public the page of the phone says what to do and opens the right place.

**Not tried by a person yet.** All of it passes its tests, and on a Windows machine of GitHub the installed program was talked to through a sound card that plays into its own microphone. No real microphone, no real iPhone and no laptop with a noise cleaner was at hand. That the video on YouTube begins by itself was not seen either: YouTube asked that machine to sign in. [What works, what does not, and what to try](https://github.com/walidchy/NEXUS/blob/main/PROGRESS.md).

Its own voice is not taken out of the microphone yet, so with a loud loudspeaker its name does not always stop it: `Esc` and `Ctrl+Alt+Backspace` always do.

## Before that

- **0.7: who thinks is yours to choose.** Claude, OpenAI, Gemini or another service with one key, and the model on your computer when it cannot answer. Spoken Darija, “Fi9 Jarvis”, a call that is looked at twice, the switches of the computer, automations made by saying them, and a window with five places where there were ten.
- **0.6: three questions, one screen.** A first run of three questions, the settings on one screen, a memory that holds only what you ask for, and conversations that end after 30 days.
- **0.5: it carries out tasks by itself.** A language model that uses tools one after another: files, a command line, scripts, the web. Every step passes your permissions, is checked and is written down. After it has read text from outside, no change goes ahead without your yes. One switch for how much it asks: full access, ask before changes, or look only.
- **0.4: silent until it is called.** It acts only on what is said to it, listens for eight seconds after each answer, and then rests. Closing the window makes it quiet.
- **0.3: it answers every time.** Its name, two claps and “wake up” are answered whenever they are said, with a small window that comes and goes by itself. The first step of Phone Link: a phone on your home network can watch.
- **0.2: the voice.** “Hey Jarvis” with the window closed, the icon near the clock, Diagnostics and Updates, Darija in Arabic letters.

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
- On the Windows machine of GitHub it is ready three to four seconds after the first click (2.6 to 4.0 seconds in the last five builds). At rest, the window and the service together use about 415 MB of memory and less than 1% of the processor. Waiting for its name costs about 2% of one processor core.
- What works and what does not yet is in [PROGRESS.md](https://github.com/walidchy/NEXUS/blob/main/PROGRESS.md).
