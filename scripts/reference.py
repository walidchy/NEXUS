"""Writes docs/API.md and docs/DATABASE.md from the code, so they cannot drift.

    python scripts/reference.py          write them
    python scripts/reference.py --check  fail if they are out of date
"""

import re
import sys
import tempfile
from pathlib import Path

from sqlalchemy import CheckConstraint, UniqueConstraint

from nexus.api.app import create_app
from nexus.bootstrap import build
from nexus.infrastructure.database.tables import Base

ROOT = Path(__file__).resolve().parents[1]
GROUPS = ["assistant", "plans", "machine", "projects", "knowledge", "memory", "automations", "guardian", "notifications", "settings", "diagnostics", "updates", "phone", "voice"]
EVENTS = {
    "phase.changed": "The lifecycle moved: `phase`, and the plan that caused it.",
    "plan.changed": "A step changed. The whole plan is sent, so a window never has to patch one.",
    "plan.finished": "The plan ended, whatever its end.",
    "message.added": "Something was said, by the user or by NEXUS.",
    "answer.piece": "A piece of an answer a model is still writing. `again` takes back what came so far: it was a thought on the way to a tool.",
    "run.started": "A supervised program started.",
    "run.output": "Lines a supervised program printed. Secrets are removed.",
    "run.exited": "A supervised program ended, with its exit code.",
    "machine.vitals": "One reading a second: processor, memory, disk, network, battery.",
    "machine.alert": "A reading stayed past its limit.",
    "machine.recovered": "The reading is back to normal.",
    "notification": "A reminder, an alert or a briefing for the user.",
    "reminders.changed": "The list of reminders changed.",
    "knowledge.progress": "How far the indexing of folders is.",
    "downloads.progress": "How far a download is.",
    "downloads.changed": "An optional part was installed or removed.",
    "automations.changed": "The list of automations changed.",
    "automation.started": "A run began, and why.",
    "automation.progress": "The state of each node of a run.",
    "automation.finished": "A run ended.",
    "settings.changed": "The new settings.",
    "mind.changed": "The chosen model could not answer and rests, or answers again. `GET /mind` says which.",
    "data.restored": "A backup was restored. Read everything again.",
    "vision.capture": "The screen is being read, or no longer is.",
    "desktop.target": "The rectangle of the control NEXUS is about to use.",
    "update.changed": "Where an update stands: found, downloading with its progress, checked and ready, or failed.",
    "voice.changed": "What the voice of the service is doing: resting, listening, hearing, thinking or speaking, and what was heard and said.",
    "voice.heard": "How loud the microphone is, as sixteen bands every 40 ms. Never the sound itself.",
    "voice.said": "How loud the voice of NEXUS will be while it speaks a sentence, in the same bands.",
    "nexus.rest": "A model ended the conversation, because the user did. The voice rests once the answer is said, and with `away` the windows close.",
    "voice.trial": "What a trial of the wake phrases and the claps has counted so far.",
    "phone.changed": "Phone Link changed: turned on or off, a phone asked to be paired, was paired or removed, or began or stopped watching.",
    "phone.offered": "A file was laid ready for a phone, or that phone has it now. Only the phone has use for this.",
}


def kind(schema: dict) -> str:
    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[1]
    if "anyOf" in schema:
        return " or ".join(kind(item) for item in schema["anyOf"])
    if "enum" in schema:
        return ", ".join(f"`{value}`" for value in schema["enum"])
    if "const" in schema:
        return f"`{schema['const']}`"
    if schema.get("type") == "array":
        return f"list of {kind(schema.get('items', {}))}"
    return schema.get("type", "object")


def api() -> str:
    with tempfile.TemporaryDirectory() as folder:
        nexus = build(Path(folder))
        spec = create_app(nexus, "0" * 40).openapi()
        nexus.database.close()
    published = {name for path in (ROOT / "backend" / "nexus").rglob("*.py") for name in re.findall(r'publish\(\s*"([a-z.]+)"', path.read_text("utf-8"))}
    assert published == set(EVENTS), f"events differ from the code: {published ^ set(EVENTS)}"
    schemas = spec["components"]["schemas"]
    lines = [
        "# API",
        "",
        "<!-- Written by scripts/reference.py. Change the code, then run it again. -->",
        "",
        "The service listens on `127.0.0.1` only, on a free port. Every request needs `Authorization: Bearer <token>`, and a new token is made at every start. Requests from another origin or with another `Host` are refused.",
        "",
        "An error is `{\"detail\": \"a sentence for the user\"}` with status 401 (no key), 403 (not this origin), 404, 409 (not possible now), 422 (not a valid value) or 429 (too many orders).",
        "",
    ]
    for group in GROUPS:
        lines += [f"## {group.capitalize()}", "", "| Request | What it does | Body or query |", "| :-- | :-- | :-- |"]
        for path, methods in spec["paths"].items():
            for method, route in methods.items():
                if group not in route.get("tags", []):
                    continue
                told = (route.get("description") or route["summary"]).split("\n")[0].rstrip(".")
                fields = [
                    f"`{item['name']}` {kind(item['schema'])}" for item in route.get("parameters", []) if item["in"] == "query"
                ]
                body = route.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")
                if body and "$ref" in body:
                    model = schemas[kind(body)]
                    required = set(model.get("required", []))
                    fields += [
                        f"`{name}`{'' if name in required else '?'} {kind(field)}" for name, field in model.get("properties", {}).items()
                    ]
                elif body:
                    fields.append(kind(body))
                lines.append(f"| `{method.upper()} {path}` | {told} | {'<br>'.join(fields).replace('|', chr(92) + '|')} |")
        lines.append("")
    lines += [
        "## Live events",
        "",
        "`GET /api/events` is a WebSocket. A browser cannot set a header on it, so the token is the second subprotocol: `new WebSocket(url, ['nexus', token])`. Each message is `{\"type\", \"at\", \"data\"}`.",
        "",
        "| Event | Meaning |",
        "| :-- | :-- |",
        *(f"| `{name}` | {meaning} |" for name, meaning in EVENTS.items()),
        "",
        "## Microphone",
        "",
        "`GET /api/voice` is a WebSocket too. The window sends `{\"type\": \"start\", \"mode\": \"push\" or \"wake\"}`, then 16-bit mono sound at 16 kHz as binary messages, then `{\"type\": \"stop\"}`. The service answers with `ready`, `speech`, `awake`, `heard`, `nothing` or `error`. What was heard is not carried out by itself: the window sends it to `POST /api/orders` like any other order.",
        "",
    ]
    return "\n".join(lines)


def database() -> str:
    tables = sorted(Base.metadata.tables.values(), key=lambda table: table.name)
    lines = [
        "# Database",
        "",
        "<!-- Written by scripts/reference.py. Change the code, then run it again. -->",
        "",
        "One SQLite file in the data folder, in WAL mode, with foreign keys on. Alembic owns the schema. Before a migration the file is copied to `backups/`.",
        "",
        "Two full-text tables, `memories_search` and `chunks_search`, follow their tables through triggers. Two more triggers refuse any `UPDATE` or `DELETE` on `audit_logs`.",
        "",
        "```mermaid",
        "erDiagram",
    ]
    for table in tables:
        for key in sorted(table.foreign_keys, key=lambda key: key.parent.name):
            one = "|o" if key.parent.nullable else "||"
            lines.append(f"  {key.column.table.name} {one}--o{{ {table.name} : {key.parent.name}")
    lines += ["```", ""]
    for table in tables:
        lines += [f"## {table.name}", "", "| Column | Type | |", "| :-- | :-- | :-- |"]
        for column in table.columns:
            notes = [
                *(["primary key"] if column.primary_key else []),
                *(f"→ `{key.column.table.name}.{key.column.name}`, on delete {(key.ondelete or 'restrict').lower()}" for key in column.foreign_keys),
                *(["may be empty"] if column.nullable else []),
            ]
            lines.append(f"| `{column.name}` | {str(column.type).lower()} | {', '.join(notes)} |")
        rules = [
            *(f"index on {', '.join(f'`{column.name}`' for column in index.columns)}{' (unique)' if index.unique else ''}" for index in sorted(table.indexes, key=lambda index: str(index.name))),
            *(f"unique {', '.join(f'`{column.name}`' for column in rule.columns)}" for rule in table.constraints if isinstance(rule, UniqueConstraint)),
            *(sorted(f"check `{rule.sqltext}`" for rule in table.constraints if isinstance(rule, CheckConstraint))),
        ]
        if rules:
            lines += ["", *(f"- {rule}" for rule in rules)]
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    stale = 0
    for name, text in (("API.md", api()), ("DATABASE.md", database())):
        path = ROOT / "docs" / name
        if "--check" in sys.argv:
            if not path.is_file() or path.read_text("utf-8") != text:
                print(f"docs/{name} is out of date. Run python scripts/reference.py")
                stale = 1
        else:
            path.parent.mkdir(exist_ok=True)
            path.write_text(text, "utf-8", newline="\n")
            print(f"docs/{name}: {len(text.splitlines())} lines")
    return stale


if __name__ == "__main__":
    sys.exit(main())
