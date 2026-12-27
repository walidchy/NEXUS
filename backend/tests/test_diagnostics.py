"""One look at what works, and a report that is safe to send to somebody."""

import getpass
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from nexus.api.app import create_app
from nexus.application import diagnostics
from nexus.bootstrap import Nexus

TOKEN = "t" * 43


@pytest.fixture
async def client(nexus: Nexus) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(create_app(nexus, TOKEN))
    headers = {"authorization": f"Bearer {TOKEN}"}
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:5000", headers=headers) as found:
        yield found


async def test_every_part_is_named_with_its_state(nexus: Nexus) -> None:
    found = await diagnostics.report(nexus)
    parts = {part["id"]: part for part in found["parts"]}
    assert list(parts) == ["backend", "database", "microphone", "wake", "hearing", "speech", "model", "phone", "engine"]
    assert all(part["state"] in {"ok", "warn", "bad", "off"} and part["detail"] for part in parts.values())
    assert parts["backend"]["state"] == parts["database"]["state"] == parts["engine"]["state"] == "ok"
    # Nothing is on in a new installation, and that is said as it is, not as a fault.
    assert parts["microphone"]["state"] == parts["wake"]["state"] == parts["model"]["state"] == "off"
    assert found["last"] is None
    assert found["usage"]["nexus_memory"] > 0
    assert found["usage"]["memory_total"] > 0


async def test_the_last_order_is_shown_with_its_result(nexus: Nexus, drive) -> None:
    await drive("why is my computer slow?")
    last = (await diagnostics.report(nexus))["last"]
    assert last["request"] == "why is my computer slow?"
    assert last["state"] == "completed"
    assert last["reply"]
    assert last["steps"]
    assert all(step["state"] in {"done", "already"} for step in last["steps"])
    # Reading the machine is done, not verified: nothing was looked at a second time.
    assert [step["checked"] for step in last["steps"]] == [
        bool(step.evidence) for step in nexus.plans.recent(1)[0].steps
    ]
    assert not any(step["checked"] for step in last["steps"] if step["tool"] == "machine.report")


async def test_a_wake_phrase_without_its_detector_is_a_fault(nexus: Nexus, monkeypatch: pytest.MonkeyPatch) -> None:
    nexus.settings.update({"voice": {"microphone": True, "wake_word": True}})
    monkeypatch.setattr(nexus.voice, "wake_heads", lambda: [])
    wake = next(part for part in (await diagnostics.report(nexus))["parts"] if part["id"] == "wake")
    assert wake["state"] == "bad"
    assert "not part of this build" in wake["detail"]


async def test_recent_errors_are_kept_newest_first_and_without_secrets(nexus: Nexus) -> None:
    diagnostics.recent.records.clear()
    log = logging.getLogger("nexus.test")
    log.warning("first")
    log.error("the request had Authorization: Bearer abcdefghijklmnopqrstuvwxyz0123456789 in it")
    log.info("not kept")
    errors = (await diagnostics.report(nexus))["errors"]
    assert [error["level"] for error in errors] == ["error", "warning"]
    assert "abcdefghijklmnopqrstuvwxyz" not in errors[0]["message"]
    assert errors[1]["message"] == "first"


def test_a_report_tells_nobody_who_or_where_the_user_is(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Path, "home", lambda: Path("/home/walidchy"))
    monkeypatch.setattr(getpass, "getuser", lambda: "walidchy")
    monkeypatch.setattr(diagnostics.socket, "gethostname", lambda: "WALID-LAPTOP")
    text = (
        "Opening /home/walidchy/Projects/sentinel for walidchy on WALID-LAPTOP, "
        "mail chyboubwalid@example.com, server 192.168.1.20, service 127.0.0.1:47800, "
        "password=hunter2secret token sk-abcdefghijklmnopqrstuvwxyz012345"
    )
    clean = diagnostics.sanitize(text)
    for secret in ("walidchy", "WALID-LAPTOP", "example.com", "192.168.1.20", "hunter2secret", "sk-abcdefghij"):
        assert secret not in clean, secret
    assert "~/Projects/sentinel" in clean
    assert "127.0.0.1:47800" in clean  # this computer itself is no secret, and it is what a report is about


def test_the_folder_of_any_user_is_taken_out_also_in_its_short_form() -> None:
    text = (
        r"temp is C:\Users\WALIDC~1\AppData\Local\Temp, shared with C:\Users\Imane\Desktop and /home/yassine/projects"
    )
    clean = diagnostics.sanitize(text)
    for name in ("WALIDC", "Imane", "yassine"):
        assert name not in clean, clean
    assert r"~\AppData\Local\Temp" in clean
    assert "~/projects" in clean


async def test_the_export_is_sanitised_and_the_lines_of_the_voice_go_with_it(
    nexus: Nexus, client: httpx.AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    nexus.recorder.note("mode", to="sleeping", was="off")
    (home / "Downloads").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    nexus.paths.logs.mkdir(parents=True, exist_ok=True)
    (nexus.paths.logs / "nexus.log").write_text(
        f"2026-01-01 INFO nexus: opened {home}/Documents/cv.pdf\n2026-01-01 ERROR nexus: api_key=sk-abcdefghijklmnopqrstuvwxyz012345\n",
        encoding="utf-8",
    )
    answer = await client.post("/api/diagnostics/export")
    assert answer.status_code == 201
    target = Path(answer.json()["path"])
    assert target.parent == home / "Downloads"
    assert target.name.startswith("NEXUS-diagnostics-")
    text = target.read_text(encoding="utf-8")
    assert answer.json()["bytes"] == target.stat().st_size
    assert "PARTS" in text
    assert "LAST ORDER" in text
    assert "~/Documents/cv.pdf" in text
    assert str(home) not in text
    assert "sk-abcdefghij" not in text
    assert "VOICE, FROM ITS FLIGHT RECORDER" in text and "Graphics:" in text
    (lines,) = (home / "Downloads").glob("NEXUS-voice-*.jsonl")
    assert '"kind": "mode"' in lines.read_text(encoding="utf-8")


async def test_the_page_reads_it_through_the_api(client: httpx.AsyncClient) -> None:
    found = (await client.get("/api/diagnostics")).json()
    assert {"at", "version", "system", "uptime_seconds", "parts", "last", "errors", "usage"} <= set(found)
    assert {"hardware", "processes", "voice"} <= set(found)
    assert found["voice"]["kept_until"] == "" and found["voice"]["calls"]["all"] == 0


async def test_words_are_written_down_only_after_the_user_asked_and_the_sealed_log_says_since_when(
    client: httpx.AsyncClient, nexus: Nexus
) -> None:
    """A trial of the voice. It is asked for one day at a time, in Diagnostics, and it can be ended at once."""
    assert nexus.recorder.said("open Chrome") == {"words": 2}
    until = (datetime.now(UTC) + timedelta(hours=24)).isoformat(timespec="seconds")
    assert (await client.patch("/api/settings", json={"keep_heard_until": until})).status_code == 200
    assert nexus.recorder.said("open Chrome") == {"words": 2, "text": "open Chrome"}
    assert (await client.get("/api/diagnostics")).json()["voice"]["kept_until"] == until
    newest = nexus.audit.read(limit=1)[0]
    assert (newest.kind, newest.body) == ("settings.keep_heard", {"enabled": True})
    await client.patch("/api/settings", json={"keep_heard_until": ""})
    assert nexus.recorder.said("open Chrome") == {"words": 2}
    assert nexus.audit.read(limit=1)[0].body == {"enabled": False}
    # Asked for a week at once, it is not asked for at all.
    far = (datetime.now(UTC) + timedelta(days=7)).isoformat(timespec="seconds")
    await client.patch("/api/settings", json={"keep_heard_until": far})
    assert nexus.recorder.said("open Chrome") == {"words": 2}
