<div align="center">

<img src="desktop/public/nexus.svg" width="72" alt="">

# NEXUS

**Say what you want. See the plan. Allow it. It does it, then checks that it worked.**

An assistant that lives on your Windows computer. It opens, starts and checks things at a word, and with a language model it carries out whole tasks by itself: files, a command line, the web. It understands English, French and Moroccan Darija, and needs no account.

[**Download for Windows**](https://github.com/walidchy/NEXUS/releases/latest) · [What works today](PROGRESS.md) · [How it is built](docs/ARCHITECTURE.md)

[![CI](https://github.com/walidchy/NEXUS/actions/workflows/ci.yml/badge.svg)](https://github.com/walidchy/NEXUS/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/walidchy/NEXUS?color=3fe0f0&label=release)](https://github.com/walidchy/NEXUS/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-8496a1)](LICENSE)

<img src="docs/images/center.webp" alt="One sentence carried out by a model on the computer: a folder made and two photos moved into it, in four steps, each one checked">

</div>

The picture is a real run. The order was “start Sentinel AI and check PostgreSQL”. NEXUS found the project, saw that PostgreSQL was already answering, started the backend and the frontend, waited until both answered, and opened the page. Each numbered light is one step of the plan, and it pulls on the core while it works.

## What you can say

| English | Français | Darija |
| :-- | :-- | :-- |
| prepare Sentinel AI | prépare Sentinel AI | 3afak wejjed Sentinel AI |
| is PostgreSQL running? | est-ce que PostgreSQL tourne ? | wach postgres khddam? |
| why is my computer slow? | pourquoi mon PC est lent ? | 3lach l-pc t9il |
| organise my downloads | range mes téléchargements | retteb liya downloads |
| remind me in 20 minutes to check the build | rappelle-moi dans une heure de pousser le code | fekkerni mn b3d 10 d9ay9 bach nakol |
| what did you do yesterday | fais le point | chno derti lbar7? |
| stop everything you started | arrête tout | 7bes kolchi |

With a language model, on your computer or a service you choose, it also takes what no rule was written for,
and works through it step by step:

| | |
| :-- | :-- |
| create a new React project called shop and install tailwind | search the web for the latest Tauri release and summarize what changed |
| write a python script that backs up my documents folder | read my notes file and tell me when rent is due |
| quel temps fait-il à Marrakech ? | make a folder Invoices in my documents and move the March invoice into it |

### Without touching anything

NEXUS waits near the clock for **“Hey Jarvis”** or two claps, greets you by name and answers aloud. For eight
seconds after each answer it listens for what you say next, with no name needed. Then it rests and waits for
its name again: what people say in the room is not for it, and it does not answer them. A small window comes
over whatever you are doing, shows what it heard and what it says, and makes room again by itself. Closing the
window makes it quiet. Said to NEXUS itself: stop talking, cancel that, keep listening, go to sleep, repeat
that, speak louder, speak more slowly, switch to French, what are you doing.

The microphone opens only after you said yes to it. While NEXUS rests, a small detector on your computer waits
for the phrase and drops everything else at once: nothing is read. No sound is kept and nothing is sent anywhere.

It also opens applications, finds things inside your files, explains the error on your screen, moves and renames files, runs the tests of a project, remembers what you tell it, clicks and types in other programs, and repeats a job every morning.

### From your phone

A phone on your home network can watch what NEXUS is doing: the voice, the machine, the plan that runs. You
open that door yourself under **Settings, Phone**, pair the phone with a code on the screen, and take its key
back whenever you like. Giving orders from the phone waits until the voice is right. [How it is built](docs/PHONE_LINK.md).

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
- **What it reads gives it no orders.** After it has read a web page or a downloaded file, no change goes ahead without your yes, whatever you allowed before. A page that says “run this” gets a question on your screen.
- **It says what it did not do.** When a change failed or was refused, the answer is written from the steps and not by the model, so “done” is never said over something that is not there.
- **What can be checked is checked.** A server is up when it answers. A file is moved when it is found in its new place. Such a step is marked *Verified*. A step that cannot be looked at again, like a key press, is marked *Done* and nothing more. When a check fails, NEXUS says that it did not finish, and why.
- **Everything can be read afterwards.** Each step is written to a log that shows if someone changes it.

<table>
<tr>
<td width="50%"><img src="docs/images/permission.webp" alt="A plan of two steps that waits for permission, with the choices for each step"><br><b>It asks as much as you want.</b> Full access, a question before every change, or looking only: you choose once. What cannot be undone is asked in every case, and what was not said to it is never an order.</td>
<td width="50%"><img src="docs/images/project.webp" alt="A project read from its files, with what it runs"><br><b>It knows your projects.</b> It reads their files to learn how they start. It runs nothing to find out.</td>
</tr>
<tr>
<td><img src="docs/images/history.webp" alt="The history of plans, and one of them open with what was seen after each step"><br><b>It remembers what it did.</b> Say “undo that” and a file goes back where it was.</td>
<td><img src="docs/images/machine.webp" alt="Processor, memory, network and disk, each with its last minutes"><br><b>It watches the computer,</b> and tells you which program is in the way.</td>
</tr>
</table>

<sub>The pictures are real runs of this version on a small project made for them, on a Linux machine without a graphics card, with the motion of the core turned off.</sub>

## Install

1. Download [`NEXUS-Setup.exe`](https://github.com/walidchy/NEXUS/releases/latest) and open it.
2. The installer is not signed yet. If Windows shows “Windows protected your PC”, choose **More info**, then **Run anyway**.
3. Tell NEXUS your name and where your projects are.

Windows 10 or newer, 64-bit. No administrator rights.

`Ctrl+Alt+Space` opens it over any application, and `Esc` twice stops everything.

**To update,** open the new installer over the version you have. Your settings, memory, automations and models stay.

**Voice** and the **language model** are separate downloads, inside **Settings**. Hearing uses NVIDIA Parakeet and speech uses Supertonic, both on your computer. Spoken English and French are understood. Darija is understood when you type it, in Latin or in Arabic letters, and NEXUS can answer in it aloud.

## Your computer stays yours

- The service listens on this computer only, and refuses every request without the key of the window that started it.
- A phone reaches a second, much smaller door, which is closed until you open it and stays closed away from your home network.
- The microphone, the screen, automations and control of other programs are off until you turn them on.
- Sound and screenshots are read in memory and not saved. One exception is yours to start: a trial of the voice, under Diagnostics, keeps the words NEXUS hears and three seconds of sound around every call, for one day, on this computer. Keys go to Windows Credential Manager.
- There is no telemetry. NEXUS goes online only to download a model you choose, to reach an online model you set up, and to search or read the web when a task asks for it.
- It never reads keys or saved passwords, never writes into the folders of Windows, and never runs a command that switches off a protection of the computer, whoever asks.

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
| Windows shell: tray, shortcut, installer | Tauri, Rust |
| Hearing and speech | sherpa-onnx, Parakeet, Supertonic, Silero |
| Language model | llama.cpp with Qwen 3.5 on the computer, Ollama, or any OpenAI-compatible server |
| How good it is with a model | 47 tasks with a check each, in [`backend/evals`](backend/evals/README.md) |

Every push runs the tests on Windows and Linux, uses the window as a person would, operates a real Windows program, then builds the installer, installs it and starts it.

[Architecture](docs/ARCHITECTURE.md) · [Development](docs/DEVELOPMENT.md) · [Packaging](docs/PACKAGING.md) · [API](docs/API.md) · [Database](docs/DATABASE.md)

## Where it stands

Tried in a real room with a real microphone, 0.3 went on listening after a call and answered people who had not spoken to it. 0.3.1 gave the voice a flight recorder, and 0.4 ends that behaviour: NEXUS acts only on what is said to it. Eleven tests that failed on 0.3 say so, in a pretend room. The proof on a real laptop, the model that carries out tasks by itself, and fewer settings are the next phases. [Progress](PROGRESS.md) · [How a trial is run](docs/TRIAL.md)

## License

[MIT](LICENSE), by [Walid Chyboub](https://walidchyboub.com). The models have their own licenses, shown before each download.
