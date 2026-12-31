# Architecture

NEXUS is two programs. The **service** (Python) understands, plans, asks, acts and checks. The **window** (Tauri, React, Three.js) shows what the service says and sends what the user decides. All decisions are in the service, so a window that crashes or lies cannot skip a permission.

```mermaid
flowchart LR
  subgraph shell["Desktop shell (Rust)"]
    window["Window and small window"]
    tray["Tray, shortcut, life of the service"]
  end
  subgraph service["Service on 127.0.0.1 (Python)"]
    guard["Key, origin and host check"]
    operator["Operator"]
    language["Language rules"]
    agent["Agent"]
    planner["Planner"]
    policy["Policy"]
    runner["Runner"]
    tools["Typed tools"]
    audit[("Sealed log")]
    db[("SQLite")]
  end
  model["Language model, optional"]
  computer["Projects, programs, services, files, applications"]

  window -- "HTTP and WebSocket" --> guard --> operator
  tray -- "starts, stops" --> service
  operator -- "a plain order" --> language --> planner --> policy --> runner --> tools --> computer
  operator -- "everything else" --> agent
  agent -- "one step at a time" --> planner
  agent <-. "the conversation and what tools found in, words or a request for a tool out" .-> model
  runner --> audit
  operator --> db
```

## From a sentence to a verified result

```mermaid
sequenceDiagram
  actor User
  participant Window
  participant Operator
  participant Planner
  participant Policy
  participant Runner
  participant Tool

  User->>Window: "prepare Sentinel AI"
  Window->>Operator: POST /orders
  Operator->>Operator: read the sentence with fixed rules
  Operator->>Planner: goals
  Planner->>Policy: risk and scope of each step
  Planner-->>Window: the whole plan, before anything runs
  loop each step, side by side when nothing links them
    Runner->>Tool: already so?
    Runner->>Window: may I? (when the policy says ask)
    User->>Window: Allow once
    Window->>Runner: choice and fingerprint
    Runner->>Runner: is this still the step that was shown?
    Runner->>Runner: write the intention in the log
    Runner->>Tool: run
    Runner->>Tool: verify, by looking at the computer again
    Runner->>Runner: write the result in the log
  end
  Runner-->>Window: only what was verified is claimed
```

That is the road of a plain order, which the grammar reads whole. Everything else goes to the agent, when a
language model is set up, and takes the same road one step at a time:

```mermaid
sequenceDiagram
  actor User
  participant Operator
  participant Agent
  participant Model
  participant Planner
  participant Runner

  User->>Operator: "create a React project called shop and install tailwind"
  Operator->>Operator: the grammar does not read this whole
  Operator->>Agent: the conversation
  loop until the model answers in words, or its share of rounds is used up
    Agent->>Model: instructions, tools, conversation, what the tools found so far
    Model-->>Agent: a request for a tool, with arguments
    Agent->>Planner: one step: validate, scope, risk, decision
    Agent->>Runner: perform it (asks if the policy says so, acts, verifies, logs)
    Runner-->>Agent: what was found, or why it failed or was refused
  end
  Agent->>Agent: did a change that was asked for not happen?
  Agent-->>User: the model's words, or NEXUS's own when something was not done
```

The model never touches the computer. It names a tool; the step is made, decided, run and checked by the same
code as any other, and the plan on the screen grows a step at a time. Three things are decided around the
model and not by it (`application/agent.py`): what was read from outside never gives orders, the end is told
as it is, and a task stops after its share of rounds and time.

The assistant has one state, and the core on the screen draws exactly that state.

```mermaid
stateDiagram-v2
  [*] --> idle
  idle --> listening
  idle --> understanding
  listening --> understanding
  understanding --> planning
  understanding --> completed: a question
  planning --> awaiting_approval
  planning --> executing
  awaiting_approval --> executing
  executing --> verifying
  verifying --> executing: next step
  verifying --> planning: the model thinks about the next step
  executing --> awaiting_approval: next step asks
  executing --> completed
  executing --> failed
  verifying --> completed
  verifying --> failed
  completed --> understanding
  failed --> understanding
```

## Layers of the service

| Folder | Holds | May import |
| :-- | :-- | :-- |
| `domain` | Language rules, plans, lifecycle, memory scoring, automation graphs. No input or output. | nothing of NEXUS |
| `application` | The operator, the agent, planner, runner, monitor, memory, the look into files, the day of the user (`day.py`: mail, calendar and weather behind one door), automations and every sentence NEXUS says. | everything below |
| `security` | Policy, protected places, sealed log, redaction, secrets, limits. | `domain`, database |
| `tools` | The list of actions, each with a schema, a risk and a check. Some are offered to a model, the rest stay with the grammar. | `security`, `infrastructure` |
| `providers` | Language models behind one interface: Claude (`claude.py`), every service that speaks the format of OpenAI (`openai.py`), Ollama, and the model on this computer (`local.py`). `mind.py` holds the one that was chosen and the one that stands in for it. | `domain`, `security`, `infrastructure` |
| `voice` | The detectors of the wake phrases and of claps, what hears whether a sentence has ended (`ending.py`), two hearings (`hearing.py`), speech (`engine.py`, and `george.py` with `pronounce.py` for English), the voice it belongs to (`owner.py`), and the conversation itself (`assistant.py`). | everything but `api` |
| `phone` | The second door: the network it opens on, the certificate, pairing, signed messages, what a phone sees, the orders it gives, the files that go either way (`parcels.py`) and what is said into it (`speech.py`). | everything but `api` |
| `infrastructure` | Database, operating systems, processes, UI Automation, downloads, documents, mailboxes (`mailbox.py`), calendars (`calendars.py`), the weather (`weather.py`), and the engine of llama.cpp (`llama.py`), which the model and the hearing for Darija both run on, each in a process of its own. | `domain` |
| `api` | Routes, sockets and the check at the door. | `bootstrap` |

`bootstrap.py` builds every part once and hands it what it needs. Tests hand in other parts at the same place: a pretend desktop, a pretend model, a real PostgreSQL.

## Patterns, and why they are here

- **Strategy** for models (`providers/base.py`): none, the one on this computer, Claude, OpenAI, Gemini, Ollama or any service in the format of OpenAI, chosen in the settings. The same for hearing (`voice/hearing.py`): European languages or Darija.
- **Command** for tools (`tools/base.py`): an action is an object with parameters, a scope, a risk, `run`, `verify` and sometimes `undo`. That is what makes it possible to show, compare, store and take back.
- **State machine** for the lifecycle (`domain/lifecycle.py`): a phase that is skipped raises an error in tests.
- **Observer** for events (`application/bus.py`): a slow window loses old events, never blocks the work.
- **Repository** for the database, **Adapter** for Windows, Linux and macOS (`infrastructure/hosts`).

## Decisions

**A request leans on what came before it.** A service reads beside each request what was done for the one before, step by step, and which window is in front (`application/thread.py`). “Another one”, “their songs” and “the second one” are never looked for word by word: the rules leave them to the model (`domain/language/instant.py`).

**Rules read plain orders, a model does the rest.** A grammar in English, French and Darija turns "open Chrome" or "start the backend" into goals in under a millisecond, gives the same answer every time and can be tested sentence by sentence. It is also greedy: it finds an order in a sentence that says more than the order. So with a model at hand it keeps only what it reads whole and what it knows is there: a program that is installed, a site, a folder, a project (`domain/language/instant.py`). Everything else goes to the agent. Without a model NEXUS says what it did not understand instead of guessing.

**A model asks, the service decides.** The model's part is to name the next tool and its arguments. Validation, scope, risk, permission, the action, the check and the log are the same code for a step from the grammar and for a step from the model. There is no second, shorter road for a model, and no tool that only a model can reach.

**A strong model is not helped like a small one.** What a model on a laptop needs (examples, the meaning of Darija words, a nudge towards a tool, a second try, the sum of what it has read: `application/sums.py`) would only make a service slower and worse. Each provider says whether its model `needs_help`, and gets it only then. Two checks stay for every model: a change that is missing is said, and nothing is called done that nobody did. A file that the user asked for by name is looked for on the disk before an answer may say that it was written.

**The chosen service thinks alone, and is not given up at the first silence.** On a weak connection a request is sent again three times within four seconds, and the line stays open from one question to the next (`providers/line.py`). No credit, a refused key, too many requests or no network: the user is told, and the service is asked again with the next request. Only for somebody who turned on “Let the model on this computer stand in” does the task go on with that one (`providers/mind.py`). What a service refuses by name in a request is left out from then on, and not looked up in a table of services (`providers/openai.py`).

**Two hearings, one at a time.** Parakeet reads 25 European languages in a moment and has never seen an Arabic letter. fihrIA-ASR reads Moroccan Darija with French and English words in it, and needs more memory. The user says once what they speak. No sound is read by both, and none is sent anywhere to find out which language it is.

**A short order is read twice when it means nothing.** With an accent, “close Chrome” is read as “close crow” and “open ChatGPT” as “open chat DP”. A sentence of at most three seconds that means nothing is read again by the same network, which this time expects the names of the programs, sites and projects of this computer. That reading counts only when it means something and is nearly as likely as the first (`voice/hearing.py`). What is still left is compared with those names by its sound (`domain/language/heard.py`). Everything else stays as it was heard, so that no sentence becomes an order that it was not.

**The end of a sentence is heard, not counted.** A fixed silence is either too short for somebody who thinks or too long for everybody else. A small network (Smart Turn, `voice/ending.py`) says after every pause how much the voice sounded as if it had finished, and NEXUS waits longer the less it did. What comes after the pause belongs to the same sentence, also when NEXUS has begun to think about the first half.

**The voice begins with the first sentence.** An answer is made aloud while it is still being written, one sentence at a time, and the first one is asked to be short. What stands before it is taken out of the way: the line to a service is opened while the user speaks, the models of the voice stay in memory where there is room, and while somebody waits, Windows is asked for the fast cores (`infrastructure/pace.py`), because it gives a program without a window the slow ones.

**George's words become sounds here.** The voice of Kokoro reads signs for sounds and not letters. The library that runs the other voices can turn words into them, and leaves out every word that is not in its list: "opened", "backend", "GitHub". So `voice/pronounce.py` does it: the list first, then its endings and compounds, the names of programs, figures and short forms, and the spelling for the rest. No word is ever left out.

**A sentence of George is heard while the rest of it is made.** The network makes a sentence whole or not at all, and on a small processor a long one took as long as saying it. `voice/cutting.py` divides the file of the network in two: the half that decides the length and the melody, which is quick, and the half that makes the sound, which is run on one piece of the sentence after the other. The second half levels its values over everything it is given, so a piece alone would sound unlike the whole. The 88 values of that levelling are told to it from outside, predicted from the sentence (`voice/george.py`, a table made by `scripts/voice/george.py`). A short sentence is made whole, with its own values. The loudspeaker follows one piece with the next without a gap (`voice/coming.py`, `infrastructure/sound.py`).

**On Windows the microphone is opened twice.** The effects of a laptop's driver take out what is not a voice. That helps the hearing, and makes claps disappear. The hearing gets the cleaned sound and the claps are looked for in a second line without those effects (`infrastructure/sound.py`), which is open only while claps may wake NEXUS.

**A Mac is another host, and not another program.** The service, the window and every rule about permissions are the same on both systems. What differs has four places: what the computer itself can do (`infrastructure/hosts/macos.py`, `macos_control.py`), the windows of other programs (`infrastructure/hands/macos.py`), what macOS asks its user (`infrastructure/permissions.py`), and the names of programs (`domain/language/known.py`), because “Explorer” is the Finder there and “Notepad” is TextEdit. A tool never asks on which system it runs. The same tests operate the same program of a few fields and buttons on both, once in Windows Forms and once in AppKit (`tests/desktop`).

**A question that hangs from a window is a window.** On Windows “Do you want to save?” is a window with a name and a number. On a Mac it is a sheet, a part of the window it came from. The hands show a sheet as a window with a number of its own, above the one it belongs to. So what was written for a dialog of Windows holds for it: what lies beneath cannot be pressed, and the next step is chosen for what is in front.

**A file is named in the panel, not looked for in it.** The panel in which a Mac saves and opens files has a list for the folder that shows only a few of them. It also has a line for a whole path (Command, Shift and G), where anybody may type one. NEXUS writes the path there, reads what the panel made of it, and stops when it is another one (`_name` in `hands/macos.py`).

**What macOS allows is asked for when it is needed.** The microphone, working in other programs, and seeing a window are three questions of macOS. Each comes with the first thing that needs it, never at the start and never all at once. An answer holds for the program as it was signed, and an image that nobody signed is another program after each update. So the old answer is taken back first, or macOS would show a switch that is on and does nothing.

**Whether NEXUS may work in other programs is tried, not looked up.** From macOS 26 on the function for that goes on saying no in a program that runs while its user says yes, and everything it does in other programs already succeeds. From 27.3 on it says yes as soon as one single program is allowed. So NEXUS asks the Dock what it is, or the program it is about to work in, and goes by whether it gets an answer (`works_in_others`). From 27.3 on macOS puts no question of its own: NEXUS opens the list, and its window says what is to be pressed there.

**On a Mac the microphone and the loudspeaker ask for pieces of one size.** A headset is a single device for both. When the loudspeaker wanted another size there, the sound library gave up the microphone, and it was gone with every first word of NEXUS (`_pieces` in `infrastructure/sound.py`).

**What hears Darija gets other numbers on a chip by Apple.** Its weights come as “bfloat16”, for which the engine has no fast way there. NEXUS writes them once as half floats, which take the same room and are the same numbers but for the last digit of very small ones, and a sentence takes a quarter of the time (`infrastructure/gguf.py`, `_for_this_chip` in `voice/hearing.py`).

**A browser is told that somebody reads it.** Chrome and its relatives describe a page only to who asks for that, and on a Mac they begin two seconds later. So the hands wait for the page at the first look, and tell the browser once more when it has stopped describing its pages (`_wake` in `hands/macos.py`).

**After an update the keychain of a Mac takes NEXUS for a stranger.** It opens an entry only for the program that wrote it, and tells programs apart by their signature. Whoever else reads it waits until the user has typed the password of the Mac, and until then nobody in that program can use the keychain at all. A service that read its key at the start would hang there. So all keys lie in one entry, which makes it one question. One thread waits for the answer, and meanwhile a key is not missing but locked, which every part that needs one can say. What comes back goes into an entry of the new version's own (`security/keychain.py`, `secrets.py`).

**What was read is material.** A page, a search result, a downloaded file and the clipboard can say anything. They are marked when they are handed to the model, and after that the service itself, not the model, makes sure no command runs and nothing is sent without a yes (see [Security](SECURITY.md)).

**The instructions do not change with the request.** Who NEXUS is, how it works and its tools are the same text from one request to the next, and what does change (the language, whether the answer is spoken) travels with the request. A model on a laptop reads two thousand words of instructions once and keeps them, so the second question starts in a second.

**Mail with a password for apps, not with “Sign in with Google”.** Reading mail through Google's own sign-in needs a project that Google has reviewed every year, for money, or a warning page and a new sign-in every week. A password that the user makes for NEXUS alone works with Gmail, iCloud, Yahoo and most others today, goes straight from this computer to the mail server, and is taken back there with one click. Microsoft takes none any more, so Outlook.com is not offered, and the window says why. A calendar is read through its secret address for the same reason: it needs no account, allows reading and nothing else, and every calendar has one.

**The day is asked for, never announced.** Mail, calendar, weather and the briefing are looked up when somebody asks and at no other time. There is no check in the background, no badge with a number and no greeting with news. Whoever wants the briefing every morning says so once, and has made an automation.

**Permission is given to a fingerprint.** It covers the tool, its exact parameters and what it touches. If a manifest or a link changes between the question and the action, the fingerprint no longer fits and the step stops.

**“Type it in the search bar” is a search.** Whoever says that wants to see what is found. So NEXUS opens the page of results of the site that was named, that was just opened, or that the browser in front shows by its title (`domain/language/searching.py`, `tools/pages.py`), and types nothing. Only the search field of another program is written into.

**Buttons are read, and seen only where nothing can be read.** Windows and macOS describe buttons and fields to screen readers. NEXUS uses the same description, so it finds “Save” by its name, which is surer and faster than any picture and works with every model. A game, a drawing or a page that paints itself describes nothing. There a model that can see is shown the window, and names a point in the picture (`tools/window/sight.py`). A picture is sent as large as every model takes it in without making it smaller, so a point in it is a point on the screen, and it goes only with a step that needs it.

**A point is looked up before it is pressed.** A model that points says “the menu”, and may be wrong. So the service asks the program what stands at that place, and where the program says nothing, reads the few words around it on this computer (`infrastructure/vision.py`), which takes a tenth of a second and not the three that a whole screen takes. The name that is found decides about the question, and goes into the fingerprint of the step: another name there is another step.

**One answer is one look.** A model may ask for several steps in one answer. All of them were thought out for the window as it was shown before that answer, so a number or a point means that window (`Work.pictured`, `ROUND`), and when one step fails, those after it are not carried out. Older pictures stay in the conversation until there are eighteen of them, because the service has bound its thoughts to them and reads them again for a tenth of the price. Then all but the last three go at once.

**The pointer is a picture.** It glides to what is about to be used, so that somebody who looks on can follow, and the mouse stays where the user has it (`desktop/src-tauri/src/pointer.rs`). The service tells the shell where, and not a page, because every window of NEXUS may be closed at that time. It acts 350 ms later, and does not wait for the drawing.

**A model reads a window as a short list.** A dialog of Windows has fifty controls, and the model on a laptop holds eight thousand tokens. So `tools/window` gives it what the window says and at most thirty lines with numbers, and after each step a sentence in NEXUS's own words about what can come next. That sentence is what brings a small model to the end of a task. It is a suggestion: each step it leads to is planned, decided, checked and logged like any other.

**An automation is a sentence with a time in it.** The rules read it, NEXUS shows or says the steps, and a yes turns it on (`application/automations.py`). “Open Spotify tomorrow at 8” is one for a single time, and needs no yes. What moment is meant is read in one place (`domain/language/moment.py`), for reminders, for the calendar, for switching the computer off and for these: a small model counts the minutes until tomorrow at eight wrongly, so it is not asked. There is no editor. The engine runs graphs with conditions, as it did when they were drawn by hand, so those that exist still work.

**What can be worked out is asked of nobody.** “What's 17% of 2350?” and “how many days until 14 March?” are read by the rules and worked out in fractions and dates (`domain/language/reckoning.py`). A model of two billion numbers said 409.5 and 36.

**A small model is told what it cannot know.** One line beside the request, the last thing it reads: whose address it is, which e-mail is meant (`application/first_step.py`), which folder “it” is, where the file is whose name is in the request (`application/at_hand.py`). Without that line it asked which folder was meant, a moment after it had made one. An answer that announces what will be done, or tells of something that nobody did, is sent back (`application/second_look.py`). A strong model gets none of this.

**The desktop is the one on the screen.** With OneDrive it is not in the user's folder, and on a French Windows it is called `Bureau` there. NEXUS asks Windows where the six usual folders are (`infrastructure/folders.py`), and `Desktop/list.txt` from a sentence or from a model leads there.

**The menu has five places.** Center, Conversation, Projects, History, Settings. The machine opens from its readings in the Center, what NEXUS may do is a part of History, and memory and automations are cards of Settings, because they hold only what somebody asked for.

**Whoever is slow is named.** “Is it my Wi-Fi or my computer?” cannot be seen from outside. The recorder has the times of every stage of a turn, the line knows how long a journey to the service takes and what was lost on it, and the monitor how busy the processor was and with whose work. `application/timing.py` puts them together into one sentence, for whoever asks aloud and for Diagnostics. Nothing is measured for it that was not measured before.

**The first screen is a dial.** Around the core stands a circle of twenty-four hours, with noon on top. It holds what is known without asking anybody: the hour, what is due in the next day (`application/ahead.py`), and two arcs for the processor and the memory, with the part of NEXUS itself in the colour of the core. Under it stands one large line, which says what is going on: what was heard, what is being done, what is said. There are no cards on it, because each of them would be a second thing to look at (`desktop/src/components/Dial.tsx`, `screens/Center.tsx`).

**The core costs what it is worth.** Its lines and lights are smooth by their shaders, so it needs neither several samples of a point nor a depth, and eleven bits for a colour show no steps. That is a twelfth of the memory traffic for the same picture, and it counts on a laptop, where the graphics card shares its memory with the processor (`desktop/src/core/lens.ts`). The card is asked now and then how long it works on one picture (`cost.ts`). Where that is more than a quarter of every second, the same picture is drawn with fewer points and half as often. In a window that nobody sees it is not drawn at all.

**On a Mac the small window has begun before it is needed.** WebKit does not start a page as long as its window was never on the screen, and then the first call would wait two seconds for it. So the window is on the screen once at the start, empty, clear, and with every click going through it, until its page says that it is ready (`desktop/src-tauri/src/surfaces.rs`).

**The window can die.** Closing its pipe ends the service, and the service ends the local model with it. Programs the user asked for are stopped by name when NEXUS quits.

**The core is information.** It is one mind seen from outside: a heart of two fine shells that turn against each other, a few strong nerves from it to the great knots, and around them a net of up to 2,800 nodes. None of it moves without a cause. A word goes on from thread to thread by its real distance in the net: inwards while NEXUS listens, outwards while it speaks, and the line around the heart shows the sound itself. Thinking draws the net together and winds it up, checking sends a sheet of light through it, and called from rest it comes closer. Each step of a plan stands at a fixed place around the core, tied by a nerve to the heart, or to the step it waits for, and lights the part of the net it stands in with the colour of its state; the ring around the heart closes only as steps finish. Waiting for an answer turns everything amber, a failure turns it red. Gold is for one thing: each gold light is a memory the user chose to keep, and a new one leaves the heart as a spark and finds its place. The net is the same on every start (`desktop/src/core/net.ts`), has a small form for the overlay, and has a plain 2D drawing for computers without a graphics card. Its light is drawn on a clear ground (`desktop/src/core/lens.ts`), so it can stand on any surface.
