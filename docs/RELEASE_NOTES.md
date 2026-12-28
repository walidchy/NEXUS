**NEXUS** understands an order in English, French or Darija, shows its plan, does it, and checks that it worked. How much it asks first is yours to choose. It runs on your computer, without an account.

## New in 0.7

### Who thinks is yours to choose, with one form

- **Claude, OpenAI, Gemini or another service**, in **Settings, Who thinks**: paste the key, press **Save and try it**. NEXUS asks the service one tiny question and says in words what came back. The key goes to the password store of Windows, and to that service only.
- **When the service cannot answer, this computer does.** No credit, a wrong key, too many requests, no network: the task goes on with the model on your computer, and NEXUS says why, once.
- **A faster and better model for this computer.** Gemma 4 takes the place of Qwen 3.5. On the machine where both were measured, the small one reads 2.5 times and writes 1.7 times as fast as the “Balanced” one before it, and got 53 to 55 of 55 tasks right in its last five runs (the one before it: 34 of 47). On the Windows machine of GitHub it did 47 of 48, and then all of them. If you have an old model, the first page offers the new one: 2.6 GB, once, and the old file is removed when it is in place.

### It wakes, it hears Darija, and it goes away

- **“Hey Jarvis”, “Wake up Jarvis”, “Fi9 Jarvis” or two claps** wake it. A call it is not sure of gets a second look: NEXUS reads the last two and a half seconds, on your computer, and wakes only if its name is in them.
- **Spoken Darija.** In **Settings, Voice**, choose **I speak: Darija** and get its hearing (721 MB). It understands Moroccan Darija with French and English words in the same sentence, on your computer.
- **A conversation goes on in free words.** For eight seconds after an answer, “make it shorter” or “and in French?” is enough, without its name.
- **“Turn off”, “close”, “tfi” put it away.** It rests and its windows go.
- **A reminder is said aloud** when it is due, with the small window over whatever is open. Until now it was a dot on a bell.

### It does what you say, and only that

- **Closing a program is polite.** Its windows are asked to close, so it can ask about unsaved work itself. Ending it by force is a question every time.
- **The computer's own switches:** dark mode, wallpaper, brightness, Wi-Fi, Bluetooth, lock, screenshot, recycle bin, shut down and restart, also “at 23:00”. What costs something is asked first, and “cancel” takes a shut down back.
- **“Open Spotify and turn the volume to 30” does both.** Without a model the first half was lost.
- **What repeats is made by saying it.** “Every weekday at 9, give me my briefing”: NEXUS shows the steps, you say yes. The list is in Settings.
- **A file is found by what is written in it,** in your own folders, with nothing to add first. Nothing of it is kept.
- **Sums, days and words are counted and not guessed.** Ask what your bills come to, how many days it is until an exam, or how many words your essay has: NEXUS adds up and counts itself, and a number that does not follow from what it read is worked out again before you get it.
- **Command lines work on every Windows.** Models write `cd shop && npm install`. The PowerShell that Windows brings along knows no `&&`, and does not let `npm` run on a new computer. Now both work.
- **Word, Excel and PowerPoint are read,** and a letter for Word or a table for Excel can be made, without those programs. Many files are moved, renamed, copied or zipped in one step. Scripts run on a computer without Python: NEXUS brings its own.
- **Fewer empty words.** An answer that only explains how, or says that something was done when nothing was, is not passed on.

### A window with five places

Center, Conversation, Projects, History, Settings. The machine opens from its readings in the Center. Permissions and the sealed log are in History. Memory and automations are cards in Settings. Nothing was deleted: what you had is still there.

**Not tried by a person yet.** No real key of Claude or another service was used while this was made, only pretend servers that speak their format. The switches of Windows were tried with a pretend computer, so the first time you use one is their first time too. The hearing for Darija was tried with recordings of 109 sentences by Moroccans and on a real Windows, and nobody has spoken to NEXUS with it yet. The voice was tried in a simulated room with the real speech models. How fast it is on your computer is still to be seen: the times above come from a small Linux machine with two processor cores. [What works, what does not, and what to try](https://github.com/walidchy/NEXUS/blob/main/PROGRESS.md).

Its own voice is not taken out of the microphone yet, so with a loud loudspeaker its name does not always stop it: `Esc` and `Ctrl+Alt+Backspace` always do.

## Before that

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
