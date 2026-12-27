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
| `application` | The operator, the agent, planner, runner, monitor, memory, knowledge, automations and every sentence NEXUS says. | everything below |
| `security` | Policy, protected places, sealed log, redaction, secrets, limits. | `domain`, database |
| `tools` | The list of actions, each with a schema, a risk and a check. Some are offered to a model, the rest stay with the grammar. | `security`, `infrastructure` |
| `providers` | Language models behind one interface. | `infrastructure` |
| `voice` | Hearing and speech. | `infrastructure` |
| `infrastructure` | Database, operating systems, processes, UI Automation, downloads. | `domain` |
| `api` | Routes, sockets and the check at the door. | `bootstrap` |

`bootstrap.py` builds every part once and hands it what it needs. Tests hand in other parts at the same place: a pretend desktop, a pretend model, a real PostgreSQL.

## Patterns, and why they are here

- **Strategy** for models (`providers/base.py`): none, built-in, Ollama or an OpenAI-compatible service, chosen in the settings.
- **Command** for tools (`tools/base.py`): an action is an object with parameters, a scope, a risk, `run`, `verify` and sometimes `undo`. That is what makes it possible to show, compare, store and take back.
- **State machine** for the lifecycle (`domain/lifecycle.py`): a phase that is skipped raises an error in tests.
- **Observer** for events (`application/bus.py`): a slow window loses old events, never blocks the work.
- **Repository** for the database, **Adapter** for Windows, Linux and macOS (`infrastructure/hosts`).

## Decisions

**Rules read plain orders, a model does the rest.** A grammar in English, French and Darija turns "open Chrome" or "start the backend" into goals in under a millisecond, gives the same answer every time and can be tested sentence by sentence. It is also greedy: it finds an order in a sentence that says more than the order. So with a model at hand it keeps only what it reads whole (`domain/language/instant.py`), and everything else goes to the agent. Without a model NEXUS says what it did not understand instead of guessing.

**A model asks, the service decides.** The model's part is to name the next tool and its arguments. Validation, scope, risk, permission, the action, the check and the log are the same code for a step from the grammar and for a step from the model. There is no second, shorter road for a model, and no tool that only a model can reach.

**What was read is material.** A page, a search result, a downloaded file and the clipboard can say anything. They are marked when they are handed to the model, and after that the service itself, not the model, makes sure no command runs and nothing is sent without a yes (see [Security](SECURITY.md)).

**The instructions do not change with the request.** Who NEXUS is, how it works and its tools are the same text from one request to the next, and what does change (the language, whether the answer is spoken) travels with the request. A model on a laptop reads two thousand words of instructions once and keeps them, so the second question starts in a second.

**Permission is given to a fingerprint.** It covers the tool, its exact parameters and what it touches. If a manifest or a link changes between the question and the action, the fingerprint no longer fits and the step stops.

**Buttons are read, not seen.** Windows describes buttons and fields to screen readers. NEXUS uses the same description, so it finds “Save” by its name without video, and works without a graphics card.

**The window can die.** Closing its pipe ends the service, and the service ends the local model with it. Programs the user asked for are stopped by name when NEXUS quits.

**The core is information.** It is one mind seen from outside: a heart of two fine shells that turn against each other, a few strong nerves from it to the great knots, and around them a net of up to 2,800 nodes. None of it moves without a cause. A word goes on from thread to thread by its real distance in the net: inwards while NEXUS listens, outwards while it speaks, and the line around the heart shows the sound itself. Thinking draws the net together and winds it up, checking sends a sheet of light through it, and called from rest it comes closer. Each step of a plan stands at a fixed place around the core, tied by a nerve to the heart, or to the step it waits for, and lights the part of the net it stands in with the colour of its state; the ring around the heart closes only as steps finish. Waiting for an answer turns everything amber, a failure turns it red. Gold is for one thing: each gold light is a memory the user chose to keep, and a new one leaves the heart as a spark and finds its place. The net is the same on every start (`desktop/src/core/net.ts`), has a small form for the overlay, and has a plain 2D drawing for computers without a graphics card. Its light is drawn on a clear ground (`desktop/src/core/lens.ts`), so it can stand on any surface.
