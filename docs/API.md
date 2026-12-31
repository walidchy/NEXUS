# API

<!-- Written by scripts/reference.py. Change the code, then run it again. -->

The service listens on `127.0.0.1` only, on a free port. Every request needs `Authorization: Bearer <token>`, and a new token is made at every start. Requests from another origin or with another `Host` are refused.

An error is `{"detail": "a sentence for the user"}` with status 401 (no key), 403 (not this origin), 404, 409 (not possible now), 422 (not a valid value) or 429 (too many orders).

## Assistant

| Request | What it does | Body or query |
| :-- | :-- | :-- |
| `GET /api/state` | Everything a window needs when it opens |  |
| `POST /api/orders` | Read an order, plan it and begin. The plan goes on after the answer | `text` string<br>`conversation`? string or null<br>`channel`? `typed`, `voice` |
| `POST /api/orders/preview` | The plan an order would lead to. Nothing runs | `text` string<br>`conversation`? string or null<br>`channel`? `typed`, `voice` |
| `POST /api/stop` | Cancels every plan, stops everything NEXUS started, and makes it stop talking |  |
| `GET /api/conversations` | The latest conversations |  |
| `DELETE /api/conversations` | Delete every conversation, with its messages and the plans that came from it. One whose plan is still at work stays |  |
| `GET /api/conversations/{id}` | The messages of one conversation |  |
| `DELETE /api/conversations/{id}` | Delete a conversation and its messages |  |
| `POST /api/mind/warm` | Somebody is about to ask something. A model on this computer loads, and reads its instructions, now |  |
| `GET /api/day/ahead` | What stands in the next twenty-four hours: reminders, orders at an hour, and appointments that were read already |  |

## Plans

| Request | What it does | Body or query |
| :-- | :-- | :-- |
| `GET /api/plans` | Plans, the newest first | `limit` integer<br>`before` string or null<br>`state` string or null |
| `GET /api/plans/{id}` | One plan with its steps and their evidence |  |
| `POST /api/plans/{id}/steps/{step}/answer` | Allow or refuse a step. The fingerprint must be the one that was shown | `choice` `once`, `task`, `hour`, `always`, `refuse`<br>`fingerprint` string<br>`channel`? `screen`, `voice`, `phone`<br>`phone`? string<br>`device`? string<br>`aloud`? boolean |
| `POST /api/plans/{id}/cancel` | Stop a plan. What is done stays done |  |
| `POST /api/plans/{id}/steps/{step}/undo` | Take back a finished step, when its tool can |  |

## Machine

| Request | What it does | Body or query |
| :-- | :-- | :-- |
| `GET /api/machine` | This computer and its last two minutes |  |
| `PUT /api/machine/windows` | How many windows of NEXUS are open and not on the screen. For them alone nothing is measured every second | `hidden` integer |
| `GET /api/machine/applications` | The programs NEXUS can open, and which well-known program each one is, if any |  |
| `GET /api/machine/permissions` | What macOS asks its user before a program may do it, and whether the answer was yes. Elsewhere there is nothing |  |
| `POST /api/machine/permissions/{id}` | Let macOS put its question. The answer is given to macOS, and never here |  |
| `GET /api/machine/processes` | Programs, grouped by name | `by` `cpu`, `memory`<br>`limit` integer |
| `GET /api/machine/nexus` | What NEXUS itself takes at this moment: its service, the models that run here, and its window |  |
| `GET /api/machine/ports` | Who listens on which port |  |
| `GET /api/machine/history` | Stored readings since a moment | `since` string |

## Projects

| Request | What it does | Body or query |
| :-- | :-- | :-- |
| `GET /api/projects` | Known projects with the state of their repository |  |
| `POST /api/projects/scan` | Looks for projects under a folder. Files are read, nothing is executed | `path` string |
| `PUT /api/projects/{id}/tasks/{role}` | Change how a part of a project is started | `argv` list of string<br>`folder` string<br>`port`? integer or null |
| `DELETE /api/projects/{id}` | Forgets the project. Its files are not touched |  |
| `GET /api/runs/{id}/output` | What a supervised program printed |  |

## Knowledge

| Request | What it does | Body or query |
| :-- | :-- | :-- |
| `GET /api/knowledge` | Indexed folders and their documents |  |
| `POST /api/knowledge/folders` | Allow a folder and begin to read it | `path` string |
| `DELETE /api/knowledge/folders` | Forget a folder and everything read from it | `path` string |
| `POST /api/knowledge/index` | Read the folders again. Unchanged files are skipped |  |
| `GET /api/knowledge/search` | Passages that match, each with its file and line | `q` string<br>`limit` integer |

## Memory

| Request | What it does | Body or query |
| :-- | :-- | :-- |
| `GET /api/memories` | Memories, the most useful first | `q` string<br>`type` string or null |
| `POST /api/memories` | Keep something. Passwords and keys are refused | `content` string |
| `PATCH /api/memories/{id}` | Correct or pin a memory | `content`? string or null<br>`importance`? number or null<br>`pinned`? boolean or null |
| `DELETE /api/memories/{id}` | Delete a memory |  |
| `GET /api/memories/export` | Every memory as a JSON file |  |

## Automations

| Request | What it does | Body or query |
| :-- | :-- | :-- |
| `GET /api/automations` | All automations with their next run |  |
| `POST /api/automations` | Save a new one. It is off | `name` string<br>`summary`? string<br>`nodes` list of Node |
| `POST /api/automations/begin` | Save one and turn it on at once, with exactly the steps that were shown with it | `workflow` Workflow<br>`approved` list of string |
| `PUT /api/automations/{id}` | Change one. It is turned off, because what was allowed has changed | `name` string<br>`summary`? string<br>`nodes` list of Node |
| `DELETE /api/automations/{id}` | Delete an automation and its history |  |
| `GET /api/automations/{id}/review` | Every step it would take, with a fingerprint for each |  |
| `POST /api/automations/{id}/enable` | Turn it on with exactly the steps that were reviewed | `approved` list of string |
| `POST /api/automations/{id}/disable` | Turn it off |  |
| `POST /api/automations/{id}/run` | Run it now |  |
| `POST /api/automations/{id}/cancel` | Stop the run in progress |  |
| `GET /api/automations/{id}/runs` | Its last runs |  |

## Guardian

| Request | What it does | Body or query |
| :-- | :-- | :-- |
| `GET /api/guardian` | Standing permissions and tools |  |
| `DELETE /api/guardian/permissions` | Remove every standing permission |  |
| `DELETE /api/guardian/permissions/{id}` | Remove one standing permission |  |
| `PUT /api/guardian/tools/{name}` | Turn a tool on or off | `enabled` boolean |
| `GET /api/audit` | Entries of the sealed log, the newest first | `limit` integer<br>`before` integer or null<br>`plan` string or null<br>`kind` string or null |
| `GET /api/audit/verify` | Check that every entry follows the one before it |  |
| `GET /api/audit/export` | The whole log as JSON lines |  |

## Notifications

| Request | What it does | Body or query |
| :-- | :-- | :-- |
| `GET /api/notifications` | What was shown, and what is still to come |  |
| `POST /api/notifications/read` | Mark one as read, or all of them | `id` string or null |
| `DELETE /api/notifications/{id}` | Delete a notification or a reminder |  |

## Settings

| Request | What it does | Body or query |
| :-- | :-- | :-- |
| `GET /api/settings` | The settings |  |
| `PATCH /api/settings` | Merge a partial change. One wrong value refuses all of it | object |
| `GET /api/mind` | Which model is chosen and whether it is ready |  |
| `PUT /api/mind` | Save the service, its key and its model in one go, ask it one tiny question, and tell what came back | `provider` `claude`, `openai`, `gemini`, `service`, `ollama`<br>`key`? string<br>`url`? string<br>`name`? string |
| `POST /api/mind/again` | Ask the chosen service one tiny question now, instead of leaving it alone for longer |  |
| `GET /api/mind/models` | The models of the chosen service that NEXUS can work with |  |
| `DELETE /api/mind/key` | Delete the key of the chosen service |  |
| `GET /api/mind/ollama` | Models an Ollama server has | `url` string |
| `GET /api/day` | The mailbox, the calendars and the city that are connected, without anything secret |  |
| `PUT /api/day/mail` | Open the mailbox once. The password goes to the keyring of the system when it works, and nowhere when not | `address` string<br>`password` string<br>`server`? string |
| `DELETE /api/day/mail` | Forget the mailbox and delete its password |  |
| `POST /api/day/calendars` | Read the calendar behind a secret address, and keep that address in the keyring when there is one | `address` string |
| `DELETE /api/day/calendars/{id}` | Forget a calendar and delete its address |  |
| `POST /api/day/page/{which}` | Open the page where an app password is made, or where the secret address of a calendar stands |  |
| `PUT /api/day/place` | The city whose weather is meant when none is named. An empty name forgets it | `name` string |
| `GET /api/downloads` | Optional parts and where they stand |  |
| `POST /api/downloads/{pack}` | Get an optional part. Its digest is checked |  |
| `DELETE /api/downloads/{pack}` | Stop or remove an optional part |  |
| `GET /api/backups` | Copies of the database |  |
| `POST /api/backups` | Copy the database now |  |
| `POST /api/backups/{name}/restore` | Replace the database by a copy |  |

## Diagnostics

| Request | What it does | Body or query |
| :-- | :-- | :-- |
| `GET /api/diagnostics` | Every part and whether it works, the last order and its result, recent errors, processor and memory |  |
| `POST /api/diagnostics/export` | Write the report and the end of the log, without secrets or names, into the Downloads folder |  |

## Updates

| Request | What it does | Body or query |
| :-- | :-- | :-- |
| `GET /api/updates` | Where an update stands. Reading this never goes online |  |
| `POST /api/updates/check` | Ask GitHub for the latest release and its notes. Only when the user asks |  |
| `POST /api/updates/download` | Fetch the installer and compare it with its published SHA-256. Progress comes as `update.changed` |  |
| `POST /api/updates/install` | The user has confirmed this version: start its installer. NEXUS closes and comes back updated | `version` string |

## Phone

| Request | What it does | Body or query |
| :-- | :-- | :-- |
| `GET /api/phone` | Whether a phone can reach NEXUS, where, and which phones are paired |  |
| `POST /api/phone/on` | Open the door on the network this computer is on now. Only on that network, until it is turned off |  |
| `POST /api/phone/network` | Open the page of the Windows settings that says whether this network is private. The user changes it there |  |
| `POST /api/phone/off` | Close the door, and every connection through it, now. Paired phones stay paired |  |
| `POST /api/phone/welcome` | Offer the certificate to a phone that does not trust this computer yet, while a phone is being added |  |
| `DELETE /api/phone/welcome` | Stop offering the certificate |  |
| `POST /api/phone/pairing` | A new code for one phone. It counts once, for two minutes |  |
| `DELETE /api/phone/pairing` | Take the code back |  |
| `POST /api/phone/pairing/answer` | The answer of the desk to a phone that gave the code. Nothing else pairs a phone | `yes` boolean<br>`may`? list of `order`, `power`, `files` |
| `PATCH /api/phone/phones/{id}` | Say what a paired phone may do besides watching. It is asked at every message, so it counts at once | `may` list of `order`, `power`, `files` |
| `DELETE /api/phone/phones/{id}` | Remove a phone. Its key is worth nothing from this moment, and what it had open is closed |  |
| `POST /api/phone/certificate` | Make a new certificate. Every phone is removed, and has to trust this computer and be paired again | `confirmed` `True` |

## Voice

| Request | What it does | Body or query |
| :-- | :-- | :-- |
| `POST /api/voice/speak` | Say a text as a WAV file | `text` string<br>`language`? `en`, `fr`, `ary` |
| `GET /api/voice/devices` | The microphones of this computer |  |
| `POST /api/voice/listen` | Wake NEXUS by hand. It listens at once, without a greeting | `by` `button`, `shortcut` |
| `POST /api/voice/rest` | Stop listening and speaking, and wait for the next call |  |
| `POST /api/voice/quiet` | Stop speaking, and listen |  |
| `POST /api/voice/learn` | Learn the voice NEXUS belongs to, from three sentences read aloud. What is to be read is in the state of the voice |  |
| `DELETE /api/voice/learn` | End the lesson. Without one, remove what NEXUS knows of the voice: nothing of it stays on this computer |  |
| `POST /api/voice/trial` | Count wake phrases and claps instead of waking, to see how well this room works |  |
| `DELETE /api/voice/trial` | The counts of the trial that has just ended |  |

## Live events

`GET /api/events` is a WebSocket. A browser cannot set a header on it, so the token is the second subprotocol: `new WebSocket(url, ['nexus', token])`. Each message is `{"type", "at", "data"}`.

| Event | Meaning |
| :-- | :-- |
| `phase.changed` | The lifecycle moved: `phase`, and the plan that caused it. |
| `plan.changed` | A step changed. The whole plan is sent, so a window never has to patch one. |
| `plan.finished` | The plan ended, whatever its end. |
| `message.added` | Something was said, by the user or by NEXUS. |
| `answer.piece` | A piece of an answer a model is still writing. `again` takes back what came so far: it was a thought on the way to a tool. |
| `run.started` | A supervised program started. |
| `run.output` | Lines a supervised program printed. Secrets are removed. |
| `run.exited` | A supervised program ended, with its exit code. |
| `machine.vitals` | One reading a second: processor, memory, disk, network, battery. |
| `machine.alert` | A reading stayed past its limit. |
| `machine.recovered` | The reading is back to normal. |
| `notification` | A reminder, an alert or a briefing for the user. |
| `reminders.changed` | The list of reminders changed. |
| `knowledge.progress` | How far the indexing of folders is. |
| `downloads.progress` | How far a download is. |
| `downloads.changed` | An optional part was installed or removed. |
| `automations.changed` | The list of automations changed. |
| `automation.started` | A run began, and why. |
| `automation.progress` | The state of each node of a run. |
| `automation.finished` | A run ended. |
| `settings.changed` | The new settings. |
| `mind.changed` | The chosen model could not answer and rests, or answers again. `GET /mind` says which. |
| `data.restored` | A backup was restored. Read everything again. |
| `vision.capture` | The screen is being read, or no longer is. |
| `update.changed` | Where an update stands: found, downloading with its progress, checked and ready, or failed. |
| `voice.changed` | What the voice of the service is doing: resting, listening, hearing, thinking or speaking, and what was heard and said. |
| `voice.heard` | How loud the microphone is, as sixteen bands every 40 ms. Never the sound itself. |
| `voice.said` | How loud the voice of NEXUS will be while it speaks a sentence, in the same bands. |
| `nexus.rest` | A model ended the conversation, because the user did. The voice rests once the answer is said, and with `away` the windows close. |
| `voice.trial` | What a trial of the wake phrases and the claps has counted so far. |
| `phone.changed` | Phone Link changed: turned on or off, a phone asked to be paired, was paired or removed, or began or stopped watching. |
| `phone.offered` | A file was laid ready for a phone, or that phone has it now. Only the phone has use for this. |

## Microphone

`GET /api/voice` is a WebSocket too. The window sends `{"type": "start", "mode": "push" or "wake"}`, then 16-bit mono sound at 16 kHz as binary messages, then `{"type": "stop"}`. The service answers with `ready`, `speech`, `awake`, `heard`, `nothing` or `error`. What was heard is not carried out by itself: the window sends it to `POST /api/orders` like any other order.
