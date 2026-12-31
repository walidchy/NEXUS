"""The local service: closed to everyone but its own window."""

import asyncio
import json
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from fastapi.routing import APIRoute
from sqlalchemy import text
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from nexus.api.app import create_app, told
from nexus.api.guard import Guard
from nexus.api.routes import router
from nexus.bootstrap import Nexus
from nexus.infrastructure import permissions
from nexus.infrastructure.hosts import HostError
from tests.fakes import FakeHost

TOKEN = "t" * 43
AUTH = {"authorization": f"Bearer {TOKEN}"}


@pytest.fixture
async def client(nexus: Nexus) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(nexus, TOKEN)
    transport = httpx.ASGITransport(app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:5000", headers=AUTH) as found:
        yield found


ROUTES = [(method, route.path) for route in router.routes if isinstance(route, APIRoute) for method in route.methods]


# -- the door ---------------------------------------------------------------------------------


@pytest.mark.parametrize(("method", "path"), ROUTES, ids=lambda value: str(value))
async def test_every_route_needs_the_token(client: httpx.AsyncClient, method: str, path: str) -> None:
    for headers in (
        {"authorization": ""},
        {"authorization": "Bearer " + "x" * 43},
        {"authorization": f"Basic {TOKEN}"},
    ):
        answer = await client.request(method, "/api" + path.replace("{", "").replace("}", ""), headers=headers, json={})
        assert answer.status_code == 401, path


async def test_health_says_nothing_else(client: httpx.AsyncClient) -> None:
    answer = await client.get("/health", headers={"authorization": ""})
    assert answer.json() == {"status": "ok"}


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
async def test_no_documentation_is_served(client: httpx.AsyncClient, path: str) -> None:
    assert (await client.get(path)).status_code == 404


@pytest.mark.parametrize("name", ["evil.example", "evil.example:5000", "127.0.0.1.evil.example", "0.0.0.0"])
async def test_another_host_name_is_refused(client: httpx.AsyncClient, name: str) -> None:
    """DNS rebinding: a page on the web points its own name at this computer."""
    assert (await client.get("/api/state", headers={"host": name})).status_code == 403


@pytest.mark.parametrize("origin", ["https://evil.example", "null", "http://localhost:3000", "http://127.0.0.1:5001"])
async def test_another_page_is_refused_even_with_the_token(client: httpx.AsyncClient, origin: str) -> None:
    assert (await client.get("/api/state", headers={"origin": origin})).status_code == 403


@pytest.mark.parametrize("origin", ["http://tauri.localhost", "tauri://localhost", "http://127.0.0.1:5000"])
async def test_the_window_is_allowed(client: httpx.AsyncClient, origin: str) -> None:
    assert (await client.get("/api/state", headers={"origin": origin})).status_code == 200


async def test_a_huge_body_is_refused(client: httpx.AsyncClient) -> None:
    assert (await client.post("/api/orders", content=b"x" * 2_000_001)).status_code == 413


async def test_a_loop_of_orders_is_slowed_down(client: httpx.AsyncClient) -> None:
    answers = [(await client.post("/api/orders", json={"text": "help"})).status_code for _ in range(14)]
    assert answers[:10] == [200] * 10
    assert 429 in answers


def test_a_short_token_is_refused() -> None:
    with pytest.raises(ValueError, match="too short"):
        Guard("abc")


@pytest.mark.parametrize("protocols", [[], ["nexus"], ["nexus", "wrong"], ["other", TOKEN]])
@pytest.mark.parametrize("path", ["/api/events", "/api/voice"])
def test_sockets_need_the_token(tmp_path: Path, protocols: list[str], path: str) -> None:
    from nexus.bootstrap import build

    app = create_app(build(tmp_path / "data"), TOKEN)
    with (
        pytest.raises(WebSocketDisconnect),
        TestClient(app, base_url="http://127.0.0.1").websocket_connect(path, subprotocols=protocols),
    ):
        pass


def test_a_page_cannot_open_a_socket(tmp_path: Path) -> None:
    from nexus.bootstrap import build

    app = create_app(build(tmp_path / "data"), TOKEN)
    client = TestClient(app, base_url="http://127.0.0.1")
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(
            "/api/events", subprotocols=["nexus", TOKEN], headers={"origin": "https://evil.example"}
        ),
    ):
        pass


# -- the routes -------------------------------------------------------------------------------


async def test_an_order_from_start_to_end(client: httpx.AsyncClient, nexus: Nexus, host) -> None:
    # Opening something is an everyday action: NEXUS does it straight away, with no permission to grant.
    reply = (await client.post("/api/orders", json={"text": "open Spotify"})).json()
    plan = reply["plan"]
    step = plan["steps"][0]
    assert step["decision"] == "allow"
    await nexus.operator.wait()
    done = (await client.get(f"/api/plans/{plan['id']}")).json()
    assert (done["state"], done["reply"]) == ("completed", "Done. Spotify is open.")
    assert host.opened == ["spotify"]
    # The step is over, so a late answer for it is refused.
    where = f"/api/plans/{plan['id']}/steps/{step['id']}/answer"
    assert (await client.post(where, json={"choice": "once", "fingerprint": step["fingerprint"]})).status_code == 409


@pytest.mark.parametrize(
    "body",
    [{}, {"text": ""}, {"text": "x" * 20_001}, {"text": "hi", "sudo": True}, {"text": "hi", "channel": "automation"}],
)
async def test_orders_are_typed(client: httpx.AsyncClient, body: dict[str, object]) -> None:
    assert (await client.post("/api/orders", json=body)).status_code == 422


async def test_the_state_of_a_new_installation(client: httpx.AsyncClient) -> None:
    state = (await client.get("/api/state")).json()
    assert state["first_run"] is True
    assert state["phase"] == "idle"
    assert state["mind"]["label"] == "No language model"
    assert (
        state["settings"]["vision"]
        is state["settings"]["desktop_control"]
        is state["settings"]["voice"]["microphone"]
        is False
    )


async def test_projects(client: httpx.AsyncClient, tmp_path: Path) -> None:
    (tmp_path / "code" / "tea").mkdir(parents=True)
    (tmp_path / "code" / "tea" / "manage.py").write_text("")
    assert [
        row["id"] for row in (await client.post("/api/projects/scan", json={"path": str(tmp_path / "code")})).json()
    ] == ["tea"]
    assert (await client.get("/api/projects")).json()[0]["git"]["branch"] is None
    outside = {"argv": ["python", "x.py"], "folder": str(tmp_path), "port": 1}
    assert (await client.put("/api/projects/tea/tasks/backend", json=outside)).status_code == 422
    assert (await client.post("/api/projects/scan", json={"path": "/"})).status_code == 422
    assert (await client.delete("/api/projects/tea")).status_code == 204
    assert (tmp_path / "code" / "tea" / "manage.py").exists()


@pytest.mark.parametrize("path", ["/", "/no/such/folder", "~"])
async def test_a_whole_drive_is_not_indexed(client: httpx.AsyncClient, path: str) -> None:
    assert (await client.post("/api/knowledge/folders", json={"path": path})).status_code == 422


async def test_settings(client: httpx.AsyncClient, nexus: Nexus) -> None:
    changed = (await client.patch("/api/settings", json={"voice": {"speed": 1.2}, "vision": True})).json()
    assert (changed["voice"]["speed"], changed["voice"]["speak"], changed["vision"]) == (1.2, True, True)
    for wrong in ({"voice": {"speed": 9}}, {"shell": "bash"}, {"interface": {"preset": "ultra"}}):
        assert (await client.patch("/api/settings", json=wrong)).status_code == 422
    assert nexus.settings.current.voice.speed == 1.2
    assert nexus.audit.read(kind="settings.vision")


async def test_a_key_goes_in_and_never_comes_out(client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    async def nowhere(_: httpx.AsyncHTTPTransport, request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no line")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", nowhere)
    brain = {"provider": "claude", "key": "sk-ant-very-secret-value"}
    saved = await client.put("/api/mind", json=brain)
    assert saved.json() == {
        "works": False,
        "why": "offline",
        "problem": "Claude cannot be reached.",
        "label": "Claude Haiku 5.5",
    }
    state = (await client.get("/api/mind")).json()
    assert (state["provider"], state["key_saved"], state["keys"]) == ("claude", True, ["claude"])
    for path in ("/api/state", "/api/settings", "/api/mind", "/api/audit", "/api/guardian", "/api/diagnostics"):
        assert "very-secret" not in (await client.get(path)).text
    assert (await client.post("/api/mind/again")).json()["why"] == "offline"
    assert (await client.get("/api/mind/models")).status_code == 503
    assert (await client.delete("/api/mind/key")).status_code == 204
    assert (await client.get("/api/mind")).json()["keys"] == []


@pytest.mark.parametrize(
    ("body", "says"),
    [
        ({"provider": "claude"}, "The key is missing."),
        ({"provider": "openai", "key": "sk-ant-of-another"}, "This is a key for Claude"),
        ({"provider": "service", "key": "k", "name": "m"}, "The address of the service is missing."),
        ({"provider": "service", "key": "k", "url": "http://api.example.com/v1", "name": "m"}, "Use https."),
        ({"provider": "service", "key": "k", "url": "https://api.example.com/v1"}, "The name of the model is missing."),
    ],
)
async def test_what_is_missing_on_the_card_is_said_in_words(
    client: httpx.AsyncClient, body: dict[str, str], says: str
) -> None:
    before = (await client.get("/api/settings")).json()["model"]
    answer = await client.put("/api/mind", json=body)
    assert answer.status_code == 422 and says in answer.json()["detail"]
    assert (await client.get("/api/settings")).json()["model"] == before


async def test_guardian(client: httpx.AsyncClient, nexus: Nexus, drive) -> None:
    nexus.settings.update({"desktop_control": True})
    await drive("click Save draft", choice="always")
    found = (await client.get("/api/guardian")).json()
    permission = found["permissions"][0]
    assert permission["label"]
    assert (await client.delete(f"/api/guardian/permissions/{permission['id']}")).status_code == 204
    assert (await client.put("/api/guardian/tools/desktop.click", json={"enabled": False})).json() == {
        "name": "desktop.click",
        "enabled": False,
    }
    assert nexus.operator.preview("click Save draft").steps[0].decision == "deny"
    assert (await client.get("/api/audit/verify")).json()["intact"] is True
    lines = (await client.get("/api/audit/export")).text.strip().splitlines()
    assert json.loads(lines[-1])["kind"] == "tool.disabled"


async def test_the_emergency_stop(client: httpx.AsyncClient, nexus: Nexus) -> None:
    nexus.settings.update({"desktop_control": True})
    await client.post("/api/orders", json={"text": "click Save draft"})
    assert (await client.post("/api/stop")).json() == {"plans": 1, "programs": 0}
    await nexus.operator.wait()
    assert nexus.runner.active == []


async def test_the_page_of_windows_about_the_network_is_opened_when_somebody_asks(
    client: httpx.AsyncClient, nexus: Nexus, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert isinstance(nexus.box.host, FakeHost)
    assert (await client.post("/api/phone/network")).status_code == 204
    assert nexus.box.host.opened == ["network"]

    async def fails(_: object) -> None:
        raise HostError("This only works on Windows.")

    monkeypatch.setattr(nexus.box.host, "launch", fails)
    refused = await client.post("/api/phone/network")
    assert (refused.status_code, refused.json()["detail"]) == (409, "This only works on Windows.")


async def test_the_end_of_a_connection_is_no_error_and_everything_else_is(caplog: pytest.LogCaptureFixture) -> None:
    loop = asyncio.get_running_loop()
    # As Windows tells it when a window or a browser was closed.
    noise = "Exception in callback _ProactorBasePipeTransport._call_connection_lost()"
    told(loop, {"message": noise, "exception": ConnectionResetError(10054, "closed by the remote host")})
    assert caplog.records == []
    told(loop, {"message": noise, "exception": ValueError("a real one")})
    told(loop, {"message": "Task exception was never retrieved", "exception": ConnectionResetError(10054, "x")})
    assert [record.levelname for record in caplog.records] == ["ERROR", "ERROR"]


async def test_backup_and_restore(client: httpx.AsyncClient, nexus: Nexus) -> None:
    name = (await client.post("/api/backups")).json()["name"]
    await client.patch("/api/settings", json={"interface": {"name": "Walid"}})
    assert (await client.post(f"/api/backups/{name}/restore")).status_code == 200
    assert nexus.settings.current.interface.name == ""
    assert (await client.post("/api/backups/..%2Fnexus.sqlite3/restore")).status_code in {404, 422}


async def test_an_automation_over_http(client: httpx.AsyncClient) -> None:
    nodes = [
        {"key": "start", "kind": "trigger", "config": {"starts": {"kind": "schedule", "days": [0], "at": ["09:00"]}}},
        {"key": "a", "kind": "command", "config": {"command": "open Spotify"}, "after": ["start"]},
    ]
    saved = (await client.post("/api/automations", json={"name": "Music", "nodes": nodes})).json()
    assert (saved["enabled"], saved["when"], saved["next_run"]) == (False, ["Every Monday at 09:00"], None)
    review = (await client.get(f"/api/automations/{saved['id']}/review")).json()
    enabled = await client.post(
        f"/api/automations/{saved['id']}/enable", json={"approved": [step["fingerprint"] for step in review["steps"]]}
    )
    assert enabled.json()["next_run"] is not None
    nodes[1]["after"] = ["a"]
    assert (await client.post("/api/automations", json={"name": "Loop", "nodes": nodes})).status_code == 422


async def test_what_does_not_exist(client: httpx.AsyncClient) -> None:
    for path in ("/api/plans/x", "/api/runs/x/output", "/api/automations/x/review"):
        assert (await client.get(path)).status_code == 404
    for path in ("/api/memories/x", "/api/conversations/x", "/api/notifications/x", "/api/projects/x"):
        assert (await client.delete(path)).status_code == 404


async def test_unexpected_errors_do_not_show_their_insides(
    client: httpx.AsyncClient, nexus: Nexus, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(nexus.conversations, "recent", lambda: 1 / 0)
    transport = httpx.ASGITransport(client._transport.app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", headers=AUTH) as quiet:
        answer = await quiet.get("/api/conversations")
    assert answer.status_code == 500
    assert "ZeroDivision" not in answer.text


def test_events_reach_the_window(tmp_path: Path) -> None:
    from nexus.bootstrap import build

    app = create_app(build(tmp_path / "data", host=FakeHost()), TOKEN)
    with (
        TestClient(app, base_url="http://127.0.0.1", headers=AUTH) as client,
        client.websocket_connect("/api/events", subprotocols=["nexus", TOKEN]) as socket,
    ):
        client.post("/api/orders", json={"text": "help"})
        seen = []
        while "message.added" not in seen or seen.count("message.added") < 2:
            seen.append(json.loads(socket.receive_text())["type"])
    assert seen.index("phase.changed") < len(seen)


async def test_every_conversation_can_be_deleted_at_once_and_the_sealed_log_says_so(
    client: httpx.AsyncClient, nexus: Nexus
) -> None:
    for order in ("how much RAM is free?", "why is my computer slow?"):
        await client.post("/api/orders", json={"text": order})
    await nexus.operator.wait()
    assert len((await client.get("/api/conversations")).json()) == 2
    assert (await client.delete("/api/conversations")).json() == {"removed": 2}
    assert (await client.get("/api/conversations")).json() == []
    assert (await client.get("/api/plans")).json() == [], "the plans that came from them are gone from History"
    assert nexus.audit.read(limit=1)[0].kind == "conversations.cleared"


async def test_conversations_are_kept_for_as_long_as_the_user_chose(client: httpx.AsyncClient, nexus: Nexus) -> None:
    assert (await client.patch("/api/settings", json={"retention": {"conversations_days": 0}})).status_code == 200
    await client.post("/api/orders", json={"text": "how much RAM is free?"})
    await nexus.operator.wait()
    with nexus.database.session() as session:
        session.execute(text("UPDATE conversations SET updated_at = '2026-01-01T08:00:00.000+00:00'"))
    nexus.tidy()
    assert len((await client.get("/api/conversations")).json()) == 1, "0 keeps them until the user deletes them"
    answer = await client.patch("/api/settings", json={"retention": {"conversations_days": 30}})
    assert answer.status_code == 200
    assert (await client.get("/api/conversations")).json() == [], "the choice is applied at once"
    assert nexus.audit.read(limit=1)[0].kind == "conversations.expired"


@pytest.mark.skipif(sys.platform == "darwin", reason="there it would ask the real one")
async def test_what_a_mac_asks_its_user_is_asked_nowhere_else(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/machine/permissions")).json() == []
    assert (await client.post("/api/machine/permissions/screen")).json() == []
    assert (await client.post("/api/machine/permissions/camera")).status_code == 422
    assert permissions.may_hear() == "" and permissions.works_in_others() and permissions.sees()
