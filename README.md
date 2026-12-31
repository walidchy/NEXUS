<div align="center">

<img src="desktop/src-tauri/icons/icon.svg" width="96" alt="">

# NEXUS

**Say what you want. See the plan. Allow it. It does it, then checks that it worked.**

An assistant that lives on your computer, a Windows PC or a Mac. It opens, starts and checks things at a word, and with a language model it carries out whole tasks by itself: files, a command line, the web. It understands English, French and Moroccan Darija, typed and spoken, and needs no account.

[**Download for Windows or Mac**](https://github.com/walidchy/NEXUS/releases/latest) · [What works today](PROGRESS.md) · [How it is built](docs/ARCHITECTURE.md)

[![CI](https://github.com/walidchy/NEXUS/actions/workflows/ci.yml/badge.svg)](https://github.com/walidchy/NEXUS/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/walidchy/NEXUS?color=3fe0f0&label=release)](https://github.com/walidchy/NEXUS/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-8496a1)](LICENSE)

<img src="docs/images/center.webp" alt="One sentence carried out by a model on the computer: a look into Downloads, a folder made, and two photos moved into it, each change checked">

</div>

The picture is a real run with the model that NEXUS brings along, on a computer with two processor cores and no graphics card. The order was “create a folder Photos on my desktop and move the two jpg files from my downloads into it”. The model looked into Downloads, made the folder and moved the photos, and NEXUS checked each change on the disk before it said that it was done. Each numbered light is one step of the plan. The circle around the core is the day, with noon on top: the white hand is now, and the brass marks are what is due in the next day. The two arcs below are the processor and the memory.

## What you can say

| English | Français | Darija |
| :-- | :-- | :-- |
| prepare Sentinel AI | prépare Sentinel AI | 3afak wejjed Sentinel AI |
| is PostgreSQL running? | est-ce que PostgreSQL tourne ? | wach postgres khddam? |
| why is my computer slow? | pourquoi mon PC est lent ? | 3lach l-pc t9il |
| organise my downloads | range mes téléchargements | retteb liya downloads |
| remind me in 20 minutes to check the build | rappelle-moi demain à 8h30 d'appeler Youssef | fekkerni 9bel l imti7an b sa3a |
| open Spotify at 8pm | éteins l'ordinateur à 23h | tfi l-musique mn hna ness sa3a |
| open Spotify and turn the volume to 30 | ouvre Spotify et mets le volume à 30 | 7ell Spotify w dir sout f 30 |
| open YouTube and play some music | tape lofi dans la recherche YouTube | sedd youtube |
| turn on dark mode | coupe le Wi-Fi | ch3el dark mode |
| which of my files talks about rent? | quel fichier parle du loyer ? | 9elleb f les fichiers dyali 3la lkra |
| any new mail? | j'ai quoi demain ? | wach ghadi tsob chta ghedda? |
| what are my reminders? | annule le rappel de 18h | 7yed ga3 les rappels |
| every weekday at 9, give me my briefing | tous les jours à 9h, donne-moi mon briefing | kol nhar f 9 3tini briefing |
| what did you do yesterday | fais le point | chno derti lbar7? |
| stop everything you started | arrête tout | 7bes kolchi |

With a language model, on your computer or a service you choose, it also takes what no rule was written for,
and works through it step by step:

| | |
| :-- | :-- |
| create a new React project called shop and install tailwind | search the web for the latest Tauri release and summarize what changed |
| open this project in VS Code and add a dark mode to it | open YouTube in Chrome, not Edge, and play Blinding Lights |
| answer Ahmed's e-mail: Thursday at 10 is fine | open Notepad, write a shopping list, and save it on my desktop |
| make a Word document with a letter to my landlord about the heating | read my notes file and tell me when rent is due |
| quel temps fait-il à Marrakech ? | nta9el ga3 tsawer mn downloads l pictures |
| zip my documents folder and put it on my desktop | rename all the photos in my downloads so they start with holiday- |
| make a folder for my taxes on the desktop and put the invoice in it | tell me what Sara wants from me in her last e-mail, and answer it |

### Without touching anything

NEXUS waits near the clock for **“Hey Jarvis”**, **“Wake up Jarvis”**, **“Fi9 Jarvis”** or two claps, greets you by name and
answers aloud, in English with George, a British voice. It waits until you have finished: a pause in the middle of a
sentence ends nothing. From then on it listens for as long as you talk with it, without its name, also while it works.
After 45 seconds of silence it rests and waits for its name again. What people say to each other in the room is not for
it, and it does not answer them. Speak over it, and it is silent at once: it takes its own voice out of its microphone.

A small window comes over whatever you are doing, shows what it heard and what it says, and makes room again by itself. If
you would rather see the whole window when you call, choose that in Settings. Say “turn off”, and it rests and takes its
windows away. Said to NEXUS itself: stop talking, cancel that, keep listening, go to sleep, repeat that, speak louder,
speak more slowly, switch to French, what are you doing.

The microphone opens only after you said yes to it. While NEXUS rests, a small detector on your computer waits
for the phrase and drops everything else at once. Where it is not sure that it was called, the last two and a half
seconds are read, here on the computer, for its name alone, and dropped as well. No sound is kept and nothing is sent
anywhere.

It also opens and closes applications, finds a file by its name or by what is written in it, reads PDF, Word, Excel and PowerPoint, explains the error on your screen, moves and renames files, runs the tests of a project, remembers what you tell it, reminds you aloud, and repeats a job every morning.

### In any window

With full access NEXUS works in your programs and pages the way you would: it reads the window, writes, presses, and looks
at what came of it. A window that says what is in it, as most do, is read, and that works with every model. With Claude as
the brain it also sees: a game, a drawing or a page that paints itself is shown to it as a picture, and it clicks, drags,
scrolls and types there. A pointer of its own shows you where it is about to press.

It asks before what cannot be taken back: sending, paying, signing in, deleting, a line in a terminal. What stands on the
button decides that, and not what the model says of it. Passwords and card numbers stay yours to type. Move the mouse or
press `Esc`, and it lets go.

### Your day, when you ask for it

Connect a mailbox, your calendars and your city under **Settings, Your day**, and ask: “any new mail?”, “read the first one”,
“what do I have on Friday?”, “will it rain?”, “give me my briefing”. An e-mail goes only after you have seen every word of it
and said yes. Nothing is looked up by itself, and there are no notices. Gmail, iCloud, Yahoo and most other mailboxes work
with a password for apps; calendars work through their secret address.

### From your phone

<img src="docs/images/phone.webp" width="420" align="right" alt="A phone asks what uses the memory and gets the answer, then has a server started after a yes on the phone">

Write to NEXUS from a phone on your home network, or touch the microphone and speak, and the computer does it: the steps and
the answer come to the phone while it works, and it is said aloud there. Switch the computer off, restart it or lock it from
the sofa, and send files both ways. You can say yes or no on the phone to a step that can be taken back. What deletes or
sends waits for you at the computer. You open that door yourself under **Settings, Phone**, pair the phone with a code on the
screen, choose what it may do, and take its key back whenever you like. [How it is built](docs/PHONE_LINK.md).

<br clear="right">

## How it works

```mermaid
flowchart LR
  you([You]) -->|type or speak| read[Understand]
  read --> plan[Plan]
  plan --> guard{Allowed?}
  guard -->|ask you| you
  guard -->|yes| act[Act]
  act --> check[Check]
  check -->|what was seen| you
```

- **Plain orders are read by rules.** “Open Chrome”, “louder”, “start the backend”: a grammar reads them in a millisecond, the same way every time, and needs no model.
- **Everything else goes to a model that works by itself.** It asks for one tool after another until the task is done: read a file, run a command, search the web, write the result. It only asks. Each step is validated, passes your permissions, is checked and is written down, exactly like a step you ordered yourself.
- **What it reads gives it no orders.** After it has read a web page or a downloaded file, no change goes ahead without your yes, whatever you allowed before. A page that says “run this” gets a question on your screen. Only an ordinary click in the window it is working in goes ahead, and only with full access.
- **It says what it did not do.** When a change failed or was refused, the answer is written from the steps and not by the model, so “done” is never said over something that is not there.
- **What can be checked is checked.** A server is up when it answers. A file is moved when it is found in its new place. Such a step is marked *Verified*. A step that cannot be looked at again, like a key press, is marked *Done* and nothing more. When a check fails, NEXUS says that it did not finish, and why.
- **Everything can be read afterwards.** Each step is written to a log that shows if someone changes it.

<table>
<tr>
<td width="50%"><img src="docs/images/permission.webp" alt="A plan of two steps that waits for permission, with the choices for each step"><br><b>It asks as much as you want.</b> Full access, a question before changes, or looking only: you choose once. One yes can hold for a whole task, and the question says for what. What cannot be undone is asked on its own; a push to GitHub that you asked for in so many words is the one exception.</td>
<td width="50%"><img src="docs/images/project.webp" alt="A project read from its files, with what it runs"><br><b>It knows your projects.</b> It reads their files to learn how they start. It runs nothing to find out.</td>
</tr>
<tr>
<td><img src="docs/images/history.webp" alt="The history of plans, and one of them open with what was seen after each step"><br><b>It remembers what it did.</b> Say “undo that” and a file goes back where it was.</td>
<td><img src="docs/images/machine.webp" alt="Processor, memory, network and disk, each with its last minutes"><br><b>It watches the computer,</b> and tells you which program is in the way.</td>
</tr>
</table>

<sub>The pictures are real runs of this version on a small project made for them, on a Linux machine without a graphics card. The core was given the time there to be drawn as a graphics card would draw it. The phone is a browser of the size of an iPhone.</sub>

## Install

### On Windows

1. Download [`NEXUS-Setup.exe`](https://github.com/walidchy/NEXUS/releases/latest) and open it.
2. The installer is not signed yet. If Windows shows “Windows protected your PC”, choose **More info**, then **Run anyway**.
3. Tell NEXUS your name and how much it may do without asking.

Windows 10 or newer, 64-bit. No administrator rights. `Ctrl+Alt+Space` opens it over any application, and `Esc` twice stops everything.

**To update,** open the new installer over the version you have, or press the button under **Settings, Updates**. Your settings, memory, automations and models stay.

### On a Mac

1. Download [`NEXUS.dmg`](https://github.com/walidchy/NEXUS/releases/latest), open it, and drag NEXUS into **Applications**.
2. Open it from there. No account at Apple stands behind it, so macOS stops it the first time:
   - Choose **Done**, and not “Move to Trash”.
   - Open **System Settings, Privacy & Security**, go down to its end, and press **Open Anyway** beside NEXUS.
   - Press **Open Anyway** once more in the question that follows, and enter the password of your Mac.
3. Tell NEXUS your name and how much it may do without asking. Then macOS asks you, one after the other, whether it may use the microphone, work in other programs and see a window. Each one is for one thing, and without it NEXUS does not do that thing. The last one macOS asks again now and then.

From macOS 27.3 on nobody asks you about working in other programs. NEXUS opens the list for it, **System & App Protection Override**, and says what to press there: **+**, then NEXUS, then **Override System Protections** for all programs or **Choose Apps** for a few. On macOS 27.0 to 27.2 the same thing is called **Device Control and Data Access**, and before that **Accessibility**.

macOS 14 or newer, with a chip by Apple. `Option+Shift+Space` opens it over any application, and `Esc` twice stops everything. With its window closed NEXUS goes on in the bar at the top of the screen.

**To update,** press the button under **Settings, Updates**. macOS takes the new version for another program. So what you allowed has to be allowed again, which NEXUS shows under **Settings, Advanced**, and macOS asks once for the password of your Mac, before it hands out a key that you have saved in NEXUS.

### Then

**Who thinks** is chosen in **Settings** with one form: a model on your computer (Gemma 4, 2.6 GB, once), or Claude, OpenAI, Gemini or another service with your own key. When a service cannot answer, NEXUS says so and asks it again with your next request. The model on your computer goes on in its place only if you turn that on.

**Voice** is a separate download, also inside **Settings**, and it runs on your computer. George, the British voice, is a part of his own there (99 MB). Spoken English and French are understood by NVIDIA Parakeet. Whoever speaks Darija chooses **I speak: Darija** and gets fihrIA-ASR, which takes French and English words in the same sentence. Typed Darija is understood in Latin and in Arabic letters, and NEXUS can answer in it aloud.

## Your computer stays yours

- The service listens on this computer only, and refuses every request without the key of the window that started it.
- A phone reaches a second, much smaller door, which is closed until you open it and stays closed away from your home network.
- The microphone, the screen, automations and control of other programs are off until you turn them on.
- Sound and screenshots are read in memory and not saved. One exception is yours to start: a trial of the voice, under Diagnostics, keeps the words NEXUS hears and three seconds of sound around every call, for one day, on this computer. Keys go to the Credential Manager of Windows or the keychain of a Mac.
- There is no telemetry. NEXUS goes online only to download a model you choose, to look for a newer NEXUS when you ask, to reach an online model you set up, to search or read the web when a task asks for it, and to look into the mailbox, the calendars and the weather when you ask about them.
- With an online model, the conversation and what a task has read go to that service, and the window says so all the time. With full access, Claude is also shown pictures of the window it works in. With the model on your computer, nothing leaves it.
- It never reads keys or saved passwords, never writes into the folders of the system, and never runs a command that switches off a protection of the computer, whoever asks.

The details, and what NEXUS does not protect against, are in [Security](docs/SECURITY.md) and the [threat model](docs/THREAT_MODEL.md).

## Run it from the source

With [Python](https://www.python.org/downloads/) 3.12+ and [Node.js](https://nodejs.org/) 22+, double-click **`Start-NEXUS.bat`**. The first start prepares everything. `Stop-NEXUS.bat` ends it.

In a terminal, without a window:

```console
$ nexus do "why is my computer slow?"
$ nexus do --dry-run "prepare Sentinel AI and check PostgreSQL"
$ nexus report
```

`nexus report` says what the voice did in the last days: calls that no request followed, the time each stage took, what NEXUS costs at rest, and what this computer is made of.

## Inside

| Part | Made with |
| :-- | :-- |
| Service: understands, plans, asks, acts, checks | Python, FastAPI, SQLAlchemy, SQLite |
| Window and core | React, TypeScript, Three.js, Tailwind CSS |
| Shell: tray or menu bar, shortcut, installer | Tauri, Rust |
| Hearing and speech | sherpa-onnx, Parakeet, fihrIA-ASR, Supertonic, Kokoro, Smart Turn, Silero |
| Language model | llama.cpp with Gemma 4 on the computer, or Claude, OpenAI, Gemini, Ollama and any server in the format of OpenAI |
| How good it is with a model | 77 tasks with a check each, in [`backend/evals`](backend/evals/README.md) |

Every push runs the tests on Windows, macOS and Linux, uses the window as a person would, operates real programs of Windows and of a Mac, then builds the installer and the image, installs them and starts them.

[Architecture](docs/ARCHITECTURE.md) · [Development](docs/DEVELOPMENT.md) · [Packaging](docs/PACKAGING.md) · [API](docs/API.md) · [Database](docs/DATABASE.md)

## Where it stands

NEXUS is used on a real laptop with Windows, and what goes wrong there decides what is mended next. NEXUS for a Mac was installed, used and talked to on machines of GitHub, and by no person yet.

In 35 hours of recordings that were kept for the end it woke once by mistake. Not shown yet: a day in a real room, a real iPhone and a real mailbox. [Progress](PROGRESS.md) · [How a trial is run](docs/TRIAL.md)

## License

[MIT](LICENSE), by [Walid Chyboub](https://walidchyboub.com). The models have their own licenses, shown before each download.
Three come with the program:
[Smart Turn](https://github.com/pipecat-ai/smart-turn) by Daily (BSD-2-Clause) hears whether somebody has finished their
sentence, [Silero VAD](https://github.com/snakers4/silero-vad) by the Silero Team (MIT) whether somebody speaks at all, and
the [speech embedding](https://tfhub.dev/google/speech_embedding/1) by Google (Apache-2.0) is what the detectors of the wake
phrases stand on. The network that tells voices apart, CAM++ of [3D-Speaker](https://github.com/modelscope/3D-Speaker)
(Apache-2.0), is fetched when somebody lets NEXUS learn their voice. The weather comes from [Open-Meteo](https://open-meteo.com) (CC BY 4.0).
