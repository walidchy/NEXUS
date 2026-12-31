# Security

NEXUS acts on a computer in someone's name. These are the rules it follows, and where they are in the code.

## What it may do

NEXUS acts through tools (`backend/nexus/tools`). Each one is a typed command with a stated scope, an action
and a way to check that the action took. A sentence reaches a tool by one of two roads:

- **The grammar.** Plain orders (open this, louder, start the backend, remind me) are read by rules and planned
  at once. With a language model at hand, the grammar keeps a sentence only when it reads it whole
  (`domain/language/instant.py`): every goal is of a plain kind, everything it names is there, no word is left
  that the rules have no use for, and no "and" hides a second order. Otherwise it does not guess.
- **The agent** (`application/agent.py`). A language model asks for one tool after another until the task is
  done. Asking is all it does. Each request becomes a step and takes the road every step takes: the arguments
  are validated, the policy allows it, asks or refuses, the runner acts and looks again, and the sealed log
  keeps it.

Two tools run text that a model wrote: `shell.run` (one command line) and `code.run` (a short Python script).
The line is read before it runs (`security/commands.py`), and what it may cost decides what happens:

| The line | Example | What happens |
| :-- | :-- | :-- |
| Only looks | `git status`, `dir`, `pip list` | runs, in every access level |
| An ordinary change | `npm install`, `mkdir shop`, `python build.py` | runs with full access, is asked otherwise |
| Deletes, sends, reconfigures, ends a program, switches off | `rm -rf build`, `robocopy … /MIR`, `git push`, `reg add`, `taskkill`, `shutdown` | asked first, in every access level |
| Goes for keys, saved passwords or the defences of the system; runs hidden or downloaded code; rewrites a disk | `cat ~/.ssh/id_rsa`, `curl … \| sh`, `powershell -enc …`, `Set-MpPreference`, `format D:` | never runs |

This reading is what a careful person would make of the line. A script whose text hides what it does
(`__import__`, `getattr(os, …)`, a call into the system) is asked first, and one that unpacks or fetches code and
runs it never runs. It is not a sandbox all the same: a line can be written so that its text does not show its
effect. What stands behind it is the rest of this page: the program runs as the user and not as an administrator, text from outside cannot start it (below),
everything is in the log, and Ctrl+Alt+Backspace (Option+Shift+Backspace on a Mac) ends it with every program it started.

A script runs with the Python that comes with NEXUS (`nexus-python.exe`, the standard library and nothing else),
or with the user's own when it needs a library that is installed there. Neither is a cage: it is read first like a
command line, and it runs as the user.

On Windows a line runs in the PowerShell that every Windows brings along, 5.1. It knows neither `&&` nor `||`, so
after the line was judged these signs, and nothing else of it, are put in its own words (`tools/powershell.py`). Where
no script is allowed to run, `npm` is `npm.cmd` and not `npm.ps1`. That one hands on what it is given through the old
command line, which would take the `&` in `"a&b"` for a second command that nobody judged, so a line with such a sign
in quotes, a variable or an expression is left as it is. The user's own rule about scripts is not touched. On a Mac it
runs in the `bash` of macOS, as it was judged.

**The switches of the computer are a closed list.** Dark mode, wallpaper, brightness, Wi-Fi, Bluetooth, lock,
sleep, shut down, restart, the recycle bin and a screenshot are words a model chooses from (`tools/computer.py`),
each with one way to do it, and none of its own text reaches the system. Dark mode and brightness are everyday actions, like
the volume. Sleep, shut down, restart and emptying the recycle bin wait for a yes in every access level. A screenshot is a file in the user's Pictures and goes nowhere
by itself.

**An e-mail is shown whole before it goes.** With a mailbox connected under **Settings, Your day**, NEXUS can send one. That
is asked in every access level and allowed at the computer only, never from a phone: the question shows the address, the
subject and every word of the text, and by voice the text is read aloud before the question. It goes to one address, never
to a list, and carries no file. The address is one that the user has said, that somebody in the mailbox has, or that was
found in this task: one that a model made up is not even shown. Without a mailbox an e-mail is opened in the user's own mail
program, written and not sent.

**Mail and calendar are looked at when somebody asks, and never by themselves.** Nothing is fetched at the start, in the
background or for an automation that the user did not make. The mailbox is opened for reading only (`EXAMINE`, `BODY.PEEK`),
so what NEXUS looks at stays unread, and NEXUS can neither move nor delete a message. A calendar is read through its secret
address, which allows nothing else. A new event is a filled-in page of the calendar in the browser, and saving it is the
user's.

**A program is closed the way its own button does it.** NEXUS asks every window of the program to close. That is an
everyday action, like opening one, because the program itself asks about work that is not saved, and NEXUS then says
that it is still open. Ending a program by force loses that work, so it is asked every time. The programs the system
itself needs, and NEXUS, are never ended. A website is closed the same way: NEXUS looks for its name in the titles of the
windows and of the tabs of a browser, and sends the keys that go to a tab or close it. What stands in the page is not read for it.

**What was read gives no orders.** Text from a web page, a search, a file in Downloads, the clipboard, an e-mail or the
title of an event was written by strangers. It is handed to the model marked as material, and the agent does not rely on the
model to respect that:

- Once a task has read any such text, no change goes ahead without a yes, whatever the access level: not a
  command, not a script, not a file that is written, moved or put in the bin, and nothing that outlasts the
  task either: a memory is read by every task to come, and a reminder comes back in NEXUS's own voice. A page
  that says "run this" gets a question on the screen with the command in it.
- That yes can be for the step alone, or for the whole task: for every file, or for every command, in one project
  or folder, until the task ends. What cannot be undone, the recycle bin, another place and what outlasts the
  task are asked for themselves all the same.
- One thing needs no yes: a new document that the user's own words asked for, as in "look it up and write it in a
  Word file". It has to be a `.txt`, `.md`, `.csv`, `.docx` or `.xlsx` that was not there before, in the user's
  own folders. A page or a script can do something when it is opened, so those are asked for.
- An answer that quotes such text stays marked for the rest of the conversation. After it, a command, a
  script, a memory and a reminder wait for a yes in the next tasks too.
- The window that a task works in is the exception, with full access only. An ordinary press or a word written there goes
  ahead, although the window was read: see [In the windows of other programs](#in-the-windows-of-other-programs). A
  command, a file, a memory or anything else outside that window waits as before.
- A no is final. Nothing else that was asked for in the same breath runs, and the model gets no tool with
  which to try the same thing another way.
- The names of the files in Downloads are shown to the model as material too, but a list of names does not
  start those questions: "move the photos from my downloads to the desktop" would otherwise ask once per
  photo. Reading what is inside a downloaded file does start them.
- Once a task has read both the user's own data (a file, the output of a command, the screen) and text from
  outside, nothing leaves the computer without a yes either: no page is fetched, no search is made, no address
  is opened. So what was read cannot be sent away inside an address.
- The web reader (`infrastructure/web.py`) never requests an address of this computer or of its network. It
  checks where a name leads before it asks, checks a redirection before it follows it, and looks again at the
  address the connection really went to before it reads a word.
- The name of a project is written in its files by whoever made it. Only letters and digits of it, forty at
  most, reach the instructions of the model.

**The end is told as it is.** When a change that was asked for did not happen, the answer is written by NEXUS
from the steps themselves: what did not work, and why. The model's words are set aside, so "Done" is never
said over a step that failed, was refused or never ran.

## How much it asks

One switch, chosen on the first day and found on the first screen of Settings. It is the setting `trust`, and
`security/policy.py` reads it each time a step is planned.

| Choice | Runs without a question | Asked |
| :-- | :-- | :-- |
| Full access | everything, from the user and from the model | once, before what cannot be undone: deleting for good, ending a program by force, sending or paying something, and switching the computer off. After text by strangers was read, every change outside the window that is worked in. A spoken yes is enough. Until 0.9 any change outside the user's own folders was asked as well. Choosing it turns on the hands in other programs, chats and terminals among them, and the reading of the screen, and says so. "Commit and push" said at the computer is itself the yes to a plain `git push`, and to no other |
| Ask before changes | looking, reading, searching, and everyday actions: opening a page, a program or a project, playing music, the volume | every change, with a permission that can be given once, for an hour or for good. A model's change is asked every time, or once for all files or all commands of its task in one place |
| Look only | looking, reading, searching | nothing: every change is refused |

Until 0.4 there were two levels above asking, "Do what I ask" and "Never ask". They are one now, and it is the
more careful of the two: a saved "Never ask" is asked before what cannot be undone from 0.5 on.

A question is answered on the screen, by voice, or by typing yes or no while one step of the conversation waits.

No choice reaches further than this:

- What is never allowed stays refused. So do the places that are off limits and the tools that were turned off.
- **What was not said to NEXUS is not an order.** After a call, while it works, and for forty-five seconds after
  each answer (five minutes after "keep listening"), NEXUS listens for what follows. A sentence counts only if it
  carries its name, is the first thing after the call, or is an order it knows, a question or a request, said by a
  voice about as loud as the one that talks with it. Of those that are told by their form alone, no more than five
  count in a row: a television asks questions too. Anything else is not answered, not shown and not kept. Past that
  time nothing is read at all: a voice in a room is not proof of who spoke, or to whom.
- An automation is made by an order with a time in it, and turned on by a yes to what NEXUS then shows or says. It
  runs exactly those steps and nothing else: a step that has changed stops it. It has no model, and what cannot be
  undone cannot be put into one. “Open Spotify tomorrow at 8” is for one time: it is taken on without a question, NEXUS
  says when it will do what, “never mind” takes it back, and nothing is left of it afterwards. Only what an order may do
  at once can wait like that: opening and closing programs, music, the sound, locking the computer.
- Every step is written in the sealed log with the reason it was allowed. A change of this choice is written there too.

## What it may touch

- The user's own folder, the folders they added, and the folders that hold their projects. Links are resolved
  first, so a link cannot lead outside. Which projects there are, NEXUS reads from the list of folders that VS Code,
  Cursor, Windsurf or VSCodium opened lately. Nothing in those programs is changed, and a project that was removed
  from NEXUS does not come back.
- Outside those folders, looking is allowed and every change is shown first, whatever the access level.
- Never, in any level (`security/places.py`): the folders of the system for writing; folders of keys (`.ssh`,
  `.aws`, `.gnupg`, `.git` and the like) and files that hold secrets (`.env`, `*.pem`, `credentials`…) for
  reading or writing; the data of other programs at the top of the user's folder (`AppData`, `.config`,
  `Library`), where browsers keep their profiles; and NEXUS's own records.
- "Delete" means the recycle bin. A file is never replaced unseen: a rewrite keeps what was there, so it can
  be taken back. A Word or Excel file that somebody else made is never written over.
- Desktop, Documents, Downloads and the other folders every user has are never moved, only what is in them.
- A zip that NEXUS packs leaves out the files that hold keys, because a zip is made to be sent.

## In the windows of other programs

With "Desktop control" on, a model may work in the window of an ordinary program: read it, write into a field, press a
button, save what is open. It is off until the user turns it on, in Settings or in the first run, which offers it together
with full access. While it is off, no model hears of these tools.

- What a window says is text from outside, like a page of the web, and the model gets it marked as that. With “Ask before
  changes” every change is shown first, with the program, the title of its window and the name of the field or button. A
  yes can be for this step, or for what is done in this one program until the task ends.
- With full access an ordinary press, or a text in a field, goes ahead. Until 1.0 each of them was asked because the
  window had been read, and full access asked as often as no access. A window can therefore bring a model to press
  something harmless that nobody wanted. What it cannot do without a yes is in the next two points.
- Asked for by itself every time, with full access as well (`steps.py` and `limits.py` in `tools/window`): what deletes,
  sends, installs, pays, signs in or changes a protection, by the name on it; a yes to a question like “replace the
  file?”; Enter in a chat; every line and every press in a terminal or in a window of security; a file that is a
  program, in the Explorer, the Finder or among the downloads of a browser; and a key that ends something, like Alt+F4.
- Once a task holds the user's own files, mail or clipboard, or what another program showed, every word that it puts into
  a window is asked for first, typed or pasted. A window may be a page, and what is written there may be sent on. What the
  window itself showed may go into that window again. A press carries nothing, and is asked only for the reasons above.
- One change at a time. NEXUS looks at the window right before it and after it, and says only what it saw then. A field
  that does not show the text, or a file that is not on the disk, is a failure. When a program refuses, asks something
  first, or shows no change at all, the model is told so, and that it has to say so.
- What a model has only read in the window does not go into a note: the names of tabs, the line of state, the list with
  the numbers. Words that the user gave in quotes have to be in what is written.
- With “Ask before changes” (`tools/window/limits.py`): nothing is written or pressed on a page that asks for a
  password or for a card, and nothing is pressed that pays, signs in or changes a protection. Windows for mail and
  chat, security programs, terminals, editors of code, remote desktops, the Explorer and the Finder are not even read, nor is a
  browser while its title shows mail, a chat or an account.
- With full access the user has said that NEXUS may do what they do themselves, and these windows are worked in like
  any other. What other people wrote is then sent to the service that thinks, if one was chosen.
- With every choice: programs that keep passwords are not read, nor a browser that shows its saved passwords, and
  nothing is typed into a field for a password or for the number of a card. Those are for the user's own hands, so
  that no secret passes through a model.
- NEXUS writes over no file by itself.
- Twenty changes are the most for one task, and sixty with full access. The stop key ends it at once, also while it types.

### On a Mac

macOS asks its user before a program may hear, work in other programs, or see their windows, and NEXUS can do none of the
three without that yes. Each question comes with the first thing that needs it (`infrastructure/permissions.py`).

- The right to work in other programs is a wide one: whoever has it can use every window. macOS calls it Accessibility, from
  27.0 on Device Control and Data Access, and from 27.3 on System & App Protection Override. What NEXUS does with it is
  decided on this page, and by nothing else.
- From macOS 27.3 on this right can be given for a few programs only. NEXUS works in those, says of every other one that it
  may not, and never takes such a choice back.
- NEXUS never answers these questions itself, and never touches the file in which macOS keeps the answers. A command line
  that goes for it does not run, nor does one that switches off Gatekeeper, FileVault, the firewall or the protection of the
  system. A command line that presses keys or buttons in another program through AppleScript is asked for every time.
- The keys that NEXUS keeps lie in one entry of the keychain, which macOS opens for the version that wrote it and for nobody
  else. After an update it asks the user for the password of the Mac before the new version may read them
  (`security/keychain.py`). Nothing waits for that answer but the service that needs the key, and it says so. Which services
  and mailboxes have a key stands beside the entry, where other programs of the user can read it. The keys themselves do not.
- A sheet, the question that hangs from a window, has to be answered before anything else in that window is used.
- What a phone sends carries the mark of a download, so macOS looks at it before it is opened.

### By sight

Most windows say what is in them. A game, a drawing, a map or a page that paints itself does not. A model that can see is
shown a picture of such a window, and uses the mouse at a point of it (`tools/window/sight.py`). It is offered this only
with full access and with “Read the screen when I ask” on, both of which the user has chosen.

- The picture is of the one window that is worked in, never of the whole screen. It is kept in no file, no log and no
  database, and dropped with the task. What stands in a field for a password or a card is black in it. A program that
  keeps passwords is not looked at, whatever was chosen.
- A point says nothing of what a press on it does. So the place is looked up first: what the program says is there, or
  else what is written there, which is read on this computer. That name decides whether the user is asked, beside what the
  model calls the place, and the question shows it. In a chat, and on a page that asks for a password or a card, a place
  that has no name is asked for as well.
- Nothing is done when the window has moved since the picture, when that place looks different now, or when another program
  lies over it. The window of NEXUS lets the mouse through meanwhile, so that a press of NEXUS never lands on the question
  that NEXUS asks.
- A pointer of its own, drawn by NEXUS, goes to what it is about to use. It is a picture, and not the mouse.

## What leaves the computer

- With the built-in model or a local Ollama, nothing. The window says which model answers and whether it is
  on this computer.
- With a model that is a service, such as Claude, OpenAI, Gemini or one at an address the user typed, the
  conversation, what the tools did and found, and the name and title of the window in front are sent to it: that is how
  it works. Of a chat, a password manager, a terminal or a security window only the program is named, never the title. The window says so all the time.
- With full access, Claude is also shown pictures of the window it works in, or of the one in front when the user asks what
  is on the screen. Settings says so beside that choice. The other services are shown none.
  Passwords, keys and tokens are removed first (`security/redaction.py`), from sentences and from the files that are
  read, and a copied password is not read from the clipboard at all.
- Trying a new key asks that service one tiny question, which holds nothing of the user's.
- While somebody speaks, and a service is the one that thinks, NEXUS opens the line to it ahead, so that the answer does not
  have to wait for that. This request holds neither the key nor a word (`providers/line.py`).
- When a service has no credit, refuses its key, is too busy or out of reach, the task goes on with the model on this
  computer, if there is one. It never goes on with another service.
- `web.search` and `web.fetch` request public pages, as a browser would, when a task asks for them.
- A connected mailbox is spoken to directly, over TLS, with the password for apps that the user made for NEXUS: no server of
  NEXUS or of anybody else stands in between. The same holds for a calendar. Its secret address has to be `https`, and leads
  to a public server or is refused.
- The weather comes from [Open-Meteo](https://open-meteo.com), which is told the place of the city that was chosen or named
  and nothing else. No position is looked up, neither from the network nor from the system.
- What an e-mail or a calendar says goes to a model like everything a task reads: with a model on this computer it stays
  here, with a service it is sent there, and the page where a service is chosen says so.

## What it keeps

- Passwords, keys and tokens are removed from history, logs, memories and search results (`security/redaction.py`). A memory that holds one is refused.
- A key for an outside model goes to the password store of the system (the Credential Manager of Windows, the keychain of a Mac), never to the database. Each service has its own key, and the key of one is never sent to another: that of an address somebody typed belongs to that address (`domain/services.py`). An address that begins with `http` is taken only on this computer or in the same house, so a key cannot be read on the way.
- The password of a mailbox and the secret address of a calendar go to the same password store, and are taken out of it with **Disconnect**. Messages and events are not kept: what NEXUS said about them is in the conversation, and ends with it.
- What is written in the user's files is read when somebody looks for something in them, and none of it is kept. A file that lies only in a cloud is not fetched for it. Folders that were added to the Library before 0.7 have an index in the database; Settings, Advanced lists them, and Forget removes a folder with all that was read from it.
- The memory holds what the user asked NEXUS to remember, and nothing it noted by itself. A conversation is deleted 30 days after its last word, with its plans, unless the user chose otherwise. The sealed log is kept.
- Both hearings, the one for European languages and the one for Darija, run on this computer. The second runs in a process of its own that listens on `127.0.0.1`, on a free port with a key of its own, and ends three minutes after the last word.
- Sound and screen pictures stay in memory and are dropped after use. The microphone, the screen and control of other applications are off until the user turns them on, and a mark shows when the screen is read.
- If somebody lets NEXUS learn their voice, 192 numbers that tell it from others are kept in `voice-print.json` in the data folder. No sound is kept, nothing leaves the computer, and **Forget my voice** in Settings removes it. It is never a permission.
- The voice keeps a flight recorder, `logs/voice.jsonl`: that it was called, that a sentence was read and how long it was, what it took for itself, and how long each stage took. No sound and no words. For a [trial](TRIAL.md) the user can add the words, and three seconds of sound around every call, for one day at a time. The switch is in Diagnostics, the sealed log notes when it was turned on and off, and everything older than a week is removed.

## The log

Every intention is written before the action, every result after it. Each entry holds the SHA-256 of the one before, and the database refuses to change or delete one. `nexus audit verify`, or “Check the seal” under **History, Audit log**, walks the whole chain.

The seal shows a change. It cannot stop someone with full access to the computer from replacing the whole file, so keep an export elsewhere if you need that.

## The door

- The service listens on `127.0.0.1`, on a free port.
- Every request carries a key of 256 random bits, made anew at every start. The window gets it from the shell, not from the network.
- The `Host` and `Origin` headers are checked, which stops other web pages and DNS rebinding.
- Orders are limited to a steady rate, and the page has a strict content policy.

### The second door, for a phone

Phone Link is off until it is turned on under **Settings, Phone**. It never opens the door above to the network:
it is a second, much smaller service with its own short list of messages, and none of the routes of the window
can be reached through it.

- It listens on one network card, on the network where it was turned on, which it recognises by its router. On
  another network, or one that Windows calls public, it stays closed. macOS does not say of a network whether it is public. A connection from outside that network is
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
  lines of the conversation, with secrets taken out.
- Whether a phone may give orders is chosen for each one at the computer, and counts at once. An order from a phone is read,
  planned, judged and written down like one that was typed at the computer, with the name of the phone on it. It gets
  no access that the computer has not given.
- A phone may say yes to a step that can be taken back and stays in the user's own folders, and to nothing else: what
  deletes, sends or ends, and what reaches outside those folders, waits for a yes at the computer. The yes
  carries the mark of exactly what the phone showed, so it does not fit a step that has changed since.
- Switching the computer off (lock, sleep, restart, shut down) is a right of its own, off until it is given to this phone at
  the computer. Each use but the lock asks once more on the phone.
- So is exchanging files. What a phone sends lands in `Downloads/NEXUS`, under the last part of its name, at most 200 MB,
  never in place of a file that is there, and marked as a download. What goes to a phone is the one file that an order named.
- What is said into a phone is understood on this computer and dropped, like what is said at the desk. Its page opens the
  microphone after a touch and closes it with the page.

The design, and what was and was not tried, is in [PHONE_LINK.md](PHONE_LINK.md).

## Stopping it

Press `Esc` twice in the window or `Ctrl+Alt+Backspace` anywhere (`Option+Shift+Backspace` on a Mac), say “stop everything”, use “Stop everything” in the tray, or run `Stop-NEXUS.bat`. While NEXUS uses another application, moving the mouse or pressing `Esc` makes it let go at once.

## Reporting a problem

Please write to chyboubwalid@gmail.com rather than opening a public issue. The [threat model](THREAT_MODEL.md) says what is covered and what is not.
