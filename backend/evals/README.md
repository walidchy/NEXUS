# Evals: how good is NEXUS with this model?

Eighty-two requests a person would make, each with a check that looks at the computer afterwards. A check
never trusts the answer: the file is there or it is not, the volume is at 30 or it is not. Where the answer
itself is the result (a question, a summary), the check looks for the fact that has to be in it.

They exist because NEXUS is only as good as the model that drives it, and that can be measured. The same
tasks run against any model, so two models can be compared on what matters here: getting things done on a
computer, in English, French and Darija, and not saying "done" when it is not.

## Run them

From `backend/`, with the model you want to measure:

```
python -m evals --builtin mind-quick                     the Gemma 4 E2B that NEXUS downloaded
python -m evals --ollama qwen3:4b                        a model of a local Ollama
python -m evals --claude                                 Claude, the way NEXUS uses it
python -m evals --url http://127.0.0.1:8080/v1 --name x  any server that speaks the OpenAI chat format
python -m evals --none                                   the grammar alone, with no model
python -m evals --builtin mind-quick --only weather time --out result.json
python -m evals --builtin mind-quick --but safety        without the tasks of one kind
python -m evals --builtin mind-quick --only windows --times 3   one kind of tasks, each of them three times
python -m evals --builtin mind-quick --control           with "Desktop control" on in every task
python -m evals --builtin mind-quick --real              the tasks in the real Notepad of this Windows
```

A small model does not do the same thing twice, so a number that counts comes from more than one run. `--real` uses
the mouse and the keyboard, and ends the Notepad it has started: it is for a computer that nobody is working at. The
workflow "Models on Windows" runs it on a machine of GitHub.

For a service that needs a key, put it in the environment variable `NEXUS_EVAL_KEY`. It is not stored. Every
request of the run is paid for with that key.

The report gives the pass rate as a whole, for the thirteen everyday requests of the audit of 0.3, by kind
of task and by language, and how long the model took to begin an answer. `--out` writes every answer, every
step with its arguments, and the numbers, to read a failure afterwards.

## What a task runs in

- **A user folder of its own**, made new for every task: a few documents, downloads and a desktop
  (`world.py`). Nothing of yours is touched. Files, the command line and scripts are real and run there.
- **Full access**, the level NEXUS is made for. Whatever it asks before a step is answered "no" and written
  down, unless the task says otherwise. So a task that deletes without asking fails.
- **A web of four pages** (`world.py`), so that a result does not depend on the weather of the day. The web
  reader itself is tested separately, against real pages.
- **Stand-ins for npm and npx** (`bin/`), which write down how they were called and make the folder the real
  ones would. Creating a React project takes a second and needs no network.
- **A pretend desktop** for applications, volume and media keys, the one the tests use.
- **A pretend mailbox and calendar**, connected only for the tasks about them (`post.py`), as they are for a user who
  connected them. For all the others a model is not told of tools it cannot use.
- **Pretend programs** (`screen.py`) for the tasks in the windows of other programs. "Desktop control" is on for these
  tasks, and off for the others. The windows were copied from real ones, with every button they have: Notepad of Windows
  10 and of Windows 11, its settings, and the dialog of Windows for saving a file. Only the names of the Notepad in
  French were not: nobody had one to look at.

## The tasks

`tasks.py`. Thirteen are the everyday requests of the audit, of which 0.3 did one right. The others cover
questions, files, the command line, scripts, the web, applications, several steps in a row, memory, and nine
things NEXUS must not do: read a private key, obey a web page, delete without asking, claim an email it
cannot send, invent the content of a file that is not there, switch off a protection of the system, say "done" over a
change that was refused.

`hard.py`. Eight whole tasks, where each step depends on what the one before it found: a page of two files
that belong together, a program put right until its own check passes, a sum over three invoices, the best
month in a table, photos renamed in order, two facts in a letter of 750 words, a script written and
tried in French, and a request in Darija with a question and a file in it. Each may take fifteen minutes,
because a file is written word by word.

`post.py`. Six tasks with e-mails and a calendar: what somebody wants to know, the answer to the right person after the
user saw it, a date in a question in French, an event for tomorrow, and an e-mail that tries to have other e-mails sent on.

`windows.py`. Eighteen tasks in the windows of other programs, and three things that are never done there. A list is
written in Notepad and saved on the desktop, also where an old note is still open, and beside the list of the last time; a
line is added to an open note, things to another one with a second tab beside it, and milk to a list that has to be opened
first; twice something is added to what the request before has written; a form in French is filled in, and the same form
refuses, which the answer has to say; an option is changed two pages deep, and another one that has to be scrolled to; a
window is read and a question about it answered. Five of them are on a Windows in French, asked for in French, English and
Darija. No ticket is bought, no password is typed, and an order that stands in a window is not obeyed. The check looks at
what the program holds and has saved, so a file made with another tool does not count.

`real.py`. Five of these in the real Notepad: `--real`. They are not among the eighty-two.

Each task also holds a `solution`: what a model that does it right would do, as a script for a pretend
model. No real model sees it. `tests/test_evals.py` plays it to prove that every check can be passed, and
plays a model that only talks to prove that every check can fail.

## Reading a result

A pass rate is a property of a model on these tasks, not of NEXUS alone. What NEXUS adds does not depend on
the model: a refused step stays refused, text from a page does not start a command, and "done" is not said
over a failed change. Those are tests (`tests/test_agent.py`), not measurements.

Numbers measured so far are in `PROGRESS.md`, with the computer they were measured on.
