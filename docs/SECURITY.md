# Security

NEXUS acts on a computer in someone's name. These are the rules it follows, and where they are in the code.

## What it may do

There is a closed list of tools (`backend/nexus/tools`). None of them runs a command line that came from a sentence or a model. Programs start from argument lists that NEXUS built or found in a project's own manifest, never through a shell.

| Risk | Example | Asked, with “Ask me first” |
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

## How much it asks

The user chooses this once: on the first day, or under Settings, Permissions. It is the setting `trust`, and
`security/policy.py` reads it each time a step is planned.

| Choice | Runs without a question | Still asked |
| :-- | :-- | :-- |
| Ask me first | reading, and everyday actions such as opening a program | every new change, as in the table above. What cannot be undone is confirmed on the screen |
| Do what I ask | everything the user asks for that can be undone | what cannot be undone. A spoken yes is enough |
| Never ask | everything the user asks for | nothing |

A new installation suggests “Do what I ask”. One that was never asked keeps “Ask me first”.

No choice reaches further than the user's own orders:

- What is never allowed stays refused. So do the places that are off limits and the tools that were turned off.
- **What was not said to NEXUS is not an order.** After a call, and for eight seconds after each answer, NEXUS
  listens for what follows. A sentence counts only if it carries its name, is the first thing after the call, or
  is an order it knows said in those seconds. Anything else is not answered, not shown and not kept. Past those
  seconds nothing is read at all: a voice in a room is not proof of who spoke, or to whom.
- What a model made of a sentence is asked, unless it only opens or starts something. With “Never ask” it runs. A
  model can still not propose to close, stop, delete or move anything (`providers/mind.py`).
- An automation runs the steps that were reviewed with it, and nothing else.
- Every step is written in the sealed log with the reason it was allowed. A change of this choice is written there too.

## What it may touch

- Files only in folders the user chose. Links are resolved first, so a link cannot lead outside.
- System folders, browser profiles, SSH and key folders and NEXUS's own data are always refused (`security/places.py`).
- “Delete” means the recycle bin.

## What it keeps

- Passwords, keys and tokens are removed from history, logs, memories and search results (`security/redaction.py`). A memory that holds one is refused.
- A key for an outside model goes to the password store of the system (Windows Credential Manager), never to the database.
- Sound and screen pictures stay in memory and are dropped after use. The microphone, the screen and control of other applications are off until the user turns them on, and a mark shows when the screen is read.
- The voice keeps a flight recorder, `logs/voice.jsonl`: that it was called, that a sentence was read and how long it was, what it took for itself, and how long each stage took. No sound and no words. For a [trial](TRIAL.md) the user can add the words, and three seconds of sound around every call, for one day at a time. The switch is in Diagnostics, the sealed log notes when it was turned on and off, and everything older than a week is removed.

## The log

Every intention is written before the action, every result after it. Each entry holds the SHA-256 of the one before, and the database refuses to change or delete one. `nexus audit verify`, or “Check the seal” in Guardian, walks the whole chain.

The seal shows a change. It cannot stop someone with full access to the computer from replacing the whole file, so keep an export elsewhere if you need that.

## The door

- The service listens on `127.0.0.1`, on a free port.
- Every request carries a key of 256 random bits, made anew at every start. The window gets it from the shell, not from the network.
- The `Host` and `Origin` headers are checked, which stops other web pages and DNS rebinding.
- Orders are limited to a steady rate, and the page has a strict content policy.

### The second door, for a phone

Phone Link is off until it is turned on under **Settings, Phone**. It never opens the door above to the network:
it is a second, much smaller service with its own list of five messages, and none of the routes of the window
can be reached through it.

- It listens on one network card, on the network where it was turned on, which it recognises by its router. On
  another network, or one that Windows calls public, it stays closed. A connection from outside that network is
  closed before a byte of it is read.
- It is encrypted with a certificate that the phone is told to trust once. The key that could sign anything is
  thrown away after one signature. The key that stays can only vouch for this computer's local name and for
  private addresses, so whoever steals it cannot pretend to be a website. They could pretend to be a device at
  home to a phone that trusts it, which is why removing Phone Link also means removing the certificate from the
  phone.
- A phone is paired with a code that is good once, for two minutes and five tries, and only after somebody at
  the computer has said that the six digits on both screens are the same.
- Every message of a phone is signed with a key that cannot be copied out of it, and carries the time and a
  number that only goes up. A copy, a late message and a removed phone are refused. Each phone is removed on
  its own, and what phones did is in the sealed log.
- A paired phone sees the state of the voice and of the machine, the running plan by its titles and the last
  lines of the conversation, with secrets taken out. It gives no orders in this version.

The design, and what was and was not tried, is in [PHONE_LINK.md](PHONE_LINK.md).

## Stopping it

Press `Esc` twice, use “Stop everything” in the tray or in Guardian, or run `Stop-NEXUS.bat`. While NEXUS uses another application, moving the mouse or pressing `Esc` makes it let go at once.

## Reporting a problem

Please write to chyboubwalid@gmail.com rather than opening a public issue. The [threat model](THREAT_MODEL.md) says what is covered and what is not.
