# Security

NEXUS acts on a computer in someone's name. These are the rules it follows, and where they are in the code.

## What it may do

There is a closed list of tools (`backend/nexus/tools`). None of them runs a command line that came from a sentence or a model. Programs start from argument lists that NEXUS built or found in a project's own manifest, never through a shell.

| Risk | Example | Permission |
| :-- | :-- | :-- |
| Reads | which program uses port 3000 | never asks |
| Easy to undo | open a project, start or stop its backend | once, an hour or always |
| Changes something | move a file, press a button | once, an hour or always |
| Cannot be undone | close a program, press “Send” | every single time |
| Never allowed | change system folders, operate a terminal or a password manager | refused |

- A permission belongs to one tool and one scope: one project, one folder, one application.
- An automation runs with exactly the steps that were reviewed. If one changes, it stops and asks.
- What a model proposed never uses a standing permission.
- Any tool can be turned off in Guardian.

## What it may touch

- Files only in folders the user chose. Links are resolved first, so a link cannot lead outside.
- System folders, browser profiles, SSH and key folders and NEXUS's own data are always refused (`security/places.py`).
- “Delete” means the recycle bin.

## What it keeps

- Passwords, keys and tokens are removed from history, logs, memories and search results (`security/redaction.py`). A memory that holds one is refused.
- A key for an outside model goes to the password store of the system (Windows Credential Manager), never to the database.
- Sound and screen pictures stay in memory and are dropped after use. The microphone, the screen and control of other applications are off until the user turns them on, and a mark shows when the screen is read.

## The log

Every intention is written before the action, every result after it. Each entry holds the SHA-256 of the one before, and the database refuses to change or delete one. `nexus audit verify`, or “Check the seal” in Guardian, walks the whole chain.

The seal shows a change. It cannot stop someone with full access to the computer from replacing the whole file, so keep an export elsewhere if you need that.

## The door

- The service listens on `127.0.0.1`, on a free port.
- Every request carries a key of 256 random bits, made anew at every start. The window gets it from the shell, not from the network.
- The `Host` and `Origin` headers are checked, which stops other web pages and DNS rebinding.
- Orders are limited to a steady rate, and the page has a strict content policy.

## Stopping it

Press `Esc` twice, use “Stop everything” in the tray or in Guardian, or run `Stop-NEXUS.bat`. While NEXUS uses another application, moving the mouse or pressing `Esc` makes it let go at once.

## Reporting a problem

Please write to chyboubwalid@gmail.com rather than opening a public issue. The [threat model](THREAT_MODEL.md) says what is covered and what is not.
