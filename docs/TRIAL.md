# A trial of the voice, on your own computer

A pretend room with made-up voices shows whether the rules are right. It cannot show how NEXUS behaves with your
microphone, your loudspeaker, your television and your accent. This trial does. It takes half an hour of ordinary use
and five minutes of a script, and it ends with two files to send.

Nothing in it leaves your computer by itself. You send the two files yourself.

## What is written down

NEXUS keeps a flight recorder of its voice in `logs/voice.jsonl`, in its data folder. Every line is one thing it
heard, decided or did, with the time:

| Line | What it says |
| :-- | :-- |
| `microphone` | The microphone was opened, and whether it can also be heard without the cleaning of the computer (`plain`) |
| `call` | A wake phrase or two claps were detected: which, how sure the detector was, whether the call was taken |
| `claps` | Two sounds that were nearly two claps, and what spoke against them |
| `summon` | The small window was asked to come up |
| `audio` | A sound began: a chime, or a sentence of NEXUS |
| `heard` | A sentence was read: how long it was, how long reading took, how many words |
| `decision` | Whether NEXUS took the sentence for itself, why, and what it did with it |
| `reply` | An answer was ready |
| `mode` | NEXUS went from resting to listening, to speaking, and back |
| `rest` | Once a minute at rest: the processor time and memory of NEXUS and what it started |

No sound is written, and no words. For a trial that is not enough: to judge whether NEXUS was right to answer, the
words have to be there. **Settings, Diagnostics, “Write down the words too, for one day”** adds them, and keeps
three seconds of sound around every call in `logs/clips`. The switch turns itself off after a day, the sealed log
notes when it was turned on and off, and everything older than a week is removed.

## Before

1. Install this version over the one you have.
2. **Settings**, the card **Voice**: the microphone on, “Wake when I say…” on, and “Wake when I clap twice” on. If the
   orders will be in Darija, **I speak: Darija**, and **Get it**.
3. **Settings, Diagnostics**: turn on “Write down the words too, for one day”.

## Half an hour of an ordinary day

Use the computer as you always do: television or music on, people talking, typing. Call NEXUS when you need it.
Do not help it, and do not avoid what made it misbehave before.

## Five minutes, in this order

1. Quiet room, one metre from the laptop. Say “Hey Jarvis”, wait for the answer, then wait fifteen seconds.
   Five times. Then “Wake up Jarvis”, five times, “Fi9 Jarvis”, five times, and two claps, five times.
2. From the other side of the room, three metres away: the same.
3. “Hey Jarvis, what time is it”, in one breath. Three times.
4. “Hey Jarvis, why is my computer slow?” While it answers, say “Hey Jarvis” once. Then say nothing for twenty
   seconds.
5. Play a video with people speaking, French or Arabic, at the volume you usually have, for one minute. Do not
   call NEXUS.
6. Type for half a minute. Put a glass on the desk. Close a door.
7. Call it, ask anything, and while it speaks close the window with the X. Does it go on talking?
8. Call it, ask what an API is, and without its name say “make it shorter”, then “in French”, then “turn off”. Did it
   answer both, and did every window go?
9. “Remind me in one minute to look up.” Go on with something else, with the window closed. Did it say so aloud, and did
   the small window come?
10. Near the clock, choose **Quit**. Open the Task Manager, **Details**, and look after five seconds: is
   `NEXUS.exe`, `nexus-service.exe` or `llama-server.exe` still there?

## After

Start NEXUS again. **Settings, Diagnostics, Save a report.** Two files appear in your Downloads folder:
`NEXUS-diagnostics-….txt` and `NEXUS-voice-….jsonl`. Send both, with one line of what you saw: how often it woke
by itself, how often it did not hear you, and the answers to steps 7 to 10.

The clips stay where they are. If a call cannot be explained from the lines, one clip is asked for by its name.

In a terminal, `nexus report` prints the same numbers at any time.

## What is counted from it

- **Calls with no request after them, per hour of open microphone.** A false activation is one of these. A call
  you made and then did not use is one too, which is why the half hour should be ordinary.
- **Time**: from a call to the window and to the first sound, and from the end of your sentence to its words, to
  the answer, and to the first word aloud. The middle value and the slow end of each.
- **Rest**: what NEXUS costs while nobody speaks to it.
- **How many programs of NEXUS run.** More than one service means two ears and two voices.
