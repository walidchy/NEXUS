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
  operator --> language --> planner --> policy --> runner --> tools --> computer
  operator <-. "text in, proposed goals or text out" .-> model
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
| `application` | The operator, planner, runner, monitor, memory, knowledge, automations and every sentence NEXUS says. | everything below |
| `security` | Policy, protected places, sealed log, redaction, secrets, limits. | `domain`, database |
| `tools` | The closed list of actions, each with a schema, a risk and a check. | `security`, `infrastructure` |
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

**Rules read orders, a model does not have to.** A grammar in English, French and Darija turns a sentence into goals in under a millisecond, gives the same answer every time and can be tested sentence by sentence. A model reads what the grammar cannot. It may only propose goals from a fixed list, which go through the same planner, permissions and checks.

**Two conversations with the model.** The one that proposes goals never sees documents. The one that reads documents returns text for the screen and has no path to a tool. An instruction hidden in a file therefore has nothing to act on.

**Permission is given to a fingerprint.** It covers the tool, its exact parameters and what it touches. If a manifest or a link changes between the question and the action, the fingerprint no longer fits and the step stops.

**Buttons are read, not seen.** Windows describes buttons and fields to screen readers. NEXUS uses the same description, so it finds “Save” by its name without video, and works without a graphics card.

**The window can die.** Closing its pipe ends the service, and the service ends the local model with it. Programs the user asked for are stopped by name when NEXUS quits.

**The core is information.** A small sun stands inside a web of nerves: nodes on three shells, joined by threads, with a cloud of sparks between them. None of it moves without a cause. Signals run along the threads towards the sun while NEXUS listens and thinks, and away from it while it speaks and acts, and the more it has to do the more threads carry one. A voice lifts the web at the height of its pitch, and the rays of the sun show the sound that is heard or spoken. Called from rest, one wave passes over it. Each satellite is a step of the plan: the sparks are drawn towards the one that is running and take its colour, and the ring closes only as steps are verified. Waiting for an answer turns the whole web amber, a failure turns it red. The web is the same on every start (`desktop/src/core/web.ts`), is drawn in six calls by the graphics card, and has a plain 2D drawing for computers without one.
