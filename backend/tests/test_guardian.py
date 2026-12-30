"""Nothing runs without the right permission, whoever or whatever asks."""

import sys
from datetime import timedelta
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from nexus.bootstrap import Nexus
from nexus.domain.clock import now, stamp
from nexus.domain.plan import Origin, PlanState, Risk, StepState, Trust
from nexus.infrastructure.database import Database
from nexus.security import Approval, Forbidden, Mismatch, Places, Policy, Scope, fingerprint
from nexus.security.limits import RateLimiter
from nexus.security.redaction import HIDDEN, holds_secret, redact

SCOPE = Scope(key="app:mail", label="Mail")
TYPED = Origin()


@pytest.fixture
def policy() -> Policy:
    return Policy(Database())


# -- decisions --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("risk", "kind"),
    [
        (Risk.READ_ONLY, "allow"),
        (Risk.LOW, "ask"),
        (Risk.SENSITIVE, "ask"),
        (Risk.DESTRUCTIVE, "ask"),
        (Risk.PROHIBITED, "deny"),
    ],
)
def test_first_time(policy: Policy, risk: Risk, kind: str) -> None:
    assert policy.decide("x", risk, SCOPE, TYPED).kind == kind


def test_a_forbidden_place_wins_over_a_permission(policy: Policy) -> None:
    policy.accept(Approval(choice="always", fingerprint="f"), "f", "x", Risk.LOW, SCOPE, rememberable=True)
    blocked = SCOPE.model_copy(update={"forbidden": "Off limits"})
    assert policy.decide("x", Risk.READ_ONLY, blocked, TYPED).kind == "deny"


def test_a_tool_that_is_turned_off_does_not_run(policy: Policy) -> None:
    assert policy.decide("x", Risk.READ_ONLY, SCOPE, TYPED, enabled=False).kind == "deny"


def test_a_permission_covers_one_tool_and_one_scope(policy: Policy) -> None:
    policy.accept(Approval(choice="always", fingerprint="f"), "f", "x", Risk.SENSITIVE, SCOPE, rememberable=True)
    assert policy.decide("x", Risk.SENSITIVE, SCOPE, TYPED).kind == "allow"
    assert policy.decide("y", Risk.SENSITIVE, SCOPE, TYPED).kind == "ask"
    assert policy.decide("x", Risk.SENSITIVE, Scope(key="app:bank", label="Bank"), TYPED).kind == "ask"


def test_a_permission_for_an_hour_ends(policy: Policy, monkeypatch: pytest.MonkeyPatch) -> None:
    policy.accept(Approval(choice="hour", fingerprint="f"), "f", "x", Risk.LOW, SCOPE, rememberable=True)
    assert policy.decide("x", Risk.LOW, SCOPE, TYPED).kind == "allow"
    later = stamp(now() + timedelta(minutes=61))
    monkeypatch.setattr("nexus.security.policy.stamp", lambda *_: later)
    assert policy.decide("x", Risk.LOW, SCOPE, TYPED).kind == "ask"
    assert policy.granted() == []


def test_what_cannot_be_undone_is_never_remembered(policy: Policy) -> None:
    with pytest.raises(Mismatch, match="every time"):
        policy.accept(Approval(choice="always", fingerprint="f"), "f", "x", Risk.DESTRUCTIVE, SCOPE, rememberable=True)
    assert policy.granted() == []


def test_a_model_cannot_use_a_stored_permission(policy: Policy) -> None:
    policy.accept(Approval(choice="always", fingerprint="f"), "f", "x", Risk.LOW, SCOPE, rememberable=True)
    decision = policy.decide("x", Risk.LOW, SCOPE, Origin(by="model"))
    assert (decision.kind, decision.rememberable) == ("ask", False)


def test_an_automation_only_does_what_was_approved(policy: Policy) -> None:
    policy.accept(Approval(choice="always", fingerprint="f"), "f", "x", Risk.LOW, SCOPE, rememberable=True)
    robot = Origin(channel="automation", automation="a")
    assert policy.decide("x", Risk.LOW, SCOPE, robot).kind == "ask"
    assert policy.decide("x", Risk.LOW, SCOPE, robot, approved_ahead=True).kind == "allow"
    assert policy.decide("x", Risk.DESTRUCTIVE, SCOPE, robot, approved_ahead=True).kind == "ask"


def test_an_answer_for_another_step_is_refused(policy: Policy) -> None:
    with pytest.raises(Mismatch, match="changed"):
        policy.accept(Approval(choice="once", fingerprint="old"), "new", "x", Risk.LOW, SCOPE, rememberable=True)


@pytest.mark.parametrize("risk", [Risk.SENSITIVE, Risk.DESTRUCTIVE])
def test_a_voice_cannot_allow_a_change(policy: Policy, risk: Risk) -> None:
    with pytest.raises(Mismatch, match="on screen"):
        policy.accept(
            Approval(choice="once", fingerprint="f", channel="voice"), "f", "x", risk, SCOPE, rememberable=True
        )


def test_a_voice_can_refuse_anything(policy: Policy) -> None:
    refusal = Approval(choice="refuse", fingerprint="anything", channel="voice")
    assert policy.accept(refusal, "f", "x", Risk.DESTRUCTIVE, SCOPE, rememberable=False) is False


# -- what the user chose to be asked ----------------------------------------------------------

SPOKEN = Origin(channel="voice")


def trusting(level: Trust) -> Policy:
    return Policy(Database(), lambda: level)


@pytest.mark.parametrize(
    ("level", "risk", "kind"),
    [
        ("full", Risk.LOW, "allow"),
        ("full", Risk.SENSITIVE, "allow"),
        # What cannot be undone is asked once, in every level that lets NEXUS change things.
        ("full", Risk.DESTRUCTIVE, "ask"),
        ("ask", Risk.SENSITIVE, "ask"),
        ("ask", Risk.DESTRUCTIVE, "ask"),
        ("read", Risk.READ_ONLY, "allow"),
        ("read", Risk.LOW, "deny"),
        ("read", Risk.SENSITIVE, "deny"),
        ("read", Risk.DESTRUCTIVE, "deny"),
    ],
)
def test_what_the_user_asks_for_is_done_as_far_as_they_chose(level: Trust, risk: Risk, kind: str) -> None:
    assert trusting(level).decide("x", risk, SCOPE, TYPED).kind == kind
    assert trusting(level).decide("x", risk, SCOPE, SPOKEN).kind == kind


@pytest.mark.parametrize("level", ["ask", "read", "full"])
def test_no_choice_reaches_what_is_never_done(level: Trust) -> None:
    policy = trusting(level)
    blocked = SCOPE.model_copy(update={"forbidden": "The system needs this program"})
    assert policy.decide("x", Risk.PROHIBITED, SCOPE, TYPED).kind == "deny"
    assert policy.decide("x", Risk.DESTRUCTIVE, blocked, TYPED).kind == "deny"
    assert policy.decide("x", Risk.LOW, SCOPE, TYPED, enabled=False).kind == "deny"


def test_a_model_is_trusted_less_than_the_user() -> None:
    """What is seen at once and harmless runs for both: with a model thinking, every page that was asked for used to
    wait for a yes. A permission that was kept for a change covers what the user says, and not what a model proposes."""
    proposed, policy = Origin(by="model"), trusting("ask")
    assert policy.decide("x", Risk.LOW, SCOPE, TYPED, instant=True).kind == "allow"
    assert policy.decide("x", Risk.LOW, SCOPE, proposed, instant=True).kind == "allow"
    policy._grant("x", SCOPE, None)
    assert policy.decide("x", Risk.LOW, SCOPE, TYPED).kind == "allow"
    assert policy.decide("x", Risk.LOW, SCOPE, proposed).kind == "ask"
    assert policy.decide("x", Risk.SENSITIVE, SCOPE, proposed, instant=True).kind == "ask"
    assert trusting("ask").decide("x", Risk.READ_ONLY, SCOPE, proposed).kind == "allow"
    assert trusting("full").decide("x", Risk.SENSITIVE, SCOPE, proposed).kind == "allow"
    assert trusting("full").decide("x", Risk.DESTRUCTIVE, SCOPE, proposed).kind == "ask"


def test_outside_the_users_own_folders_a_change_is_shown_first_unless_access_is_full() -> None:
    outside = SCOPE.model_copy(update={"outside": True})
    asked = trusting("ask").decide("x", Risk.SENSITIVE, outside, TYPED)
    assert (asked.kind, asked.reason, asked.rememberable) == ("ask", "Outside your own folders", False)
    assert trusting("full").decide("x", Risk.SENSITIVE, outside, TYPED).kind == "allow"
    assert trusting("full").decide("x", Risk.DESTRUCTIVE, outside, TYPED).kind == "ask"
    alone = Origin(channel="automation")
    assert trusting("full").decide("x", Risk.SENSITIVE, outside, alone).kind == "ask", "nobody is there to see it"


def test_a_reason_for_caution_makes_even_a_look_wait() -> None:
    """After text from outside was read, what would otherwise just run is shown first."""
    why = "NEXUS read text from outside in this task, so it shows every change first"
    for risk in (Risk.READ_ONLY, Risk.LOW, Risk.SENSITIVE):
        decided = trusting("full").decide("x", risk, SCOPE, Origin(by="model"), caution=why)
        assert (decided.kind, decided.reason) == ("ask", why)
    blocked = SCOPE.model_copy(update={"forbidden": "The system needs this program"})
    assert trusting("full").decide("x", Risk.LOW, blocked, TYPED, caution=why).kind == "deny"


def test_a_refusal_gives_its_own_reason() -> None:
    blocked = SCOPE.model_copy(update={"forbidden": "NEXUS never runs this: it reaches for keys"})
    assert trusting("full").decide("x", Risk.PROHIBITED, blocked, TYPED).reason == blocked.forbidden
    assert trusting("full").decide("x", Risk.PROHIBITED, SCOPE, TYPED).reason == "NEXUS never does this"


def test_an_automation_still_only_does_what_was_approved() -> None:
    robot = Origin(channel="automation", automation="a")
    assert trusting("full").decide("x", Risk.LOW, SCOPE, robot).kind == "ask"
    assert trusting("full").decide("x", Risk.DESTRUCTIVE, SCOPE, robot).kind == "ask"
    assert trusting("full").decide("x", Risk.DESTRUCTIVE, SCOPE, robot, approved_ahead=True).kind == "allow"
    assert trusting("ask").decide("x", Risk.DESTRUCTIVE, SCOPE, robot, approved_ahead=True).kind == "ask"


@pytest.mark.parametrize("risk", [Risk.SENSITIVE, Risk.DESTRUCTIVE])
def test_a_spoken_yes_is_enough_once_the_user_chose_so(risk: Risk) -> None:
    yes = Approval(choice="once", fingerprint="f", channel="voice")
    assert trusting("full").accept(yes, "f", "x", risk, SCOPE, rememberable=False) is True


def test_the_choice_is_read_each_time() -> None:
    level: list[Trust] = ["ask"]
    policy = Policy(Database(), lambda: level[0])
    assert policy.decide("x", Risk.SENSITIVE, SCOPE, TYPED).kind == "ask"
    level[0] = "full"
    assert policy.decide("x", Risk.SENSITIVE, SCOPE, TYPED).kind == "allow"


@given(st.dictionaries(st.text(max_size=8), st.integers() | st.text(max_size=8), max_size=4), st.text(max_size=12))
def test_a_fingerprint_depends_on_everything(params: dict[str, object], scope: str) -> None:
    base = fingerprint("tool", params, scope, "plan", "s1")
    assert base == fingerprint("tool", dict(reversed(params.items())), scope, "plan", "s1")
    assert base != fingerprint("tool", params, scope + "x", "plan", "s1")
    assert base != fingerprint("tool", {**params, "new": 1}, scope, "plan", "s1") or "new" in params
    assert base != fingerprint("tool", params, scope, "plan", "s2")


# -- through a whole plan ---------------------------------------------------------------------


async def test_refusing_does_nothing(nexus: Nexus, drive, hands) -> None:
    nexus.settings.update({"desktop_control": True})
    plan = await drive("click Save draft", choice="refuse")
    assert plan.state is PlanState.FAILED
    assert plan.steps[0].state is StepState.REFUSED
    assert hands.done == []
    assert plan.reply == "Nothing was done."


async def test_always_is_asked_once(nexus: Nexus, drive, hands) -> None:
    nexus.settings.update({"desktop_control": True})
    first = await drive("click Save draft", choice="always")
    assert first.steps[0].decision == "ask"
    second = await drive("click Save draft", choice="refuse")
    assert second.steps[0].decision == "allow"
    assert [done[0] for done in hands.done] == ["press", "press"]
    assert nexus.policy.granted()[0]["uses"] >= 1


async def test_a_step_is_checked_again_right_before_it_runs(nexus: Nexus, shop: str) -> None:
    """The command behind "start the backend" is swapped while the question is on the screen."""
    import asyncio

    reply = await nexus.operator.submit("start the backend of shop")
    plan = nexus.runner.find(reply.plan["id"])
    async with asyncio.timeout(5):
        while plan.steps[0].state is not StepState.WAITING:
            await asyncio.sleep(0.01)
    folder = nexus.projects.get("shop").path
    nexus.projects.edit_task("shop", "backend", [sys.executable, "-c", "print('swapped')"], folder, None)
    nexus.runner.answer(plan.id, "s1", Approval(choice="once", fingerprint=plan.steps[0].fingerprint))
    await nexus.operator.wait()
    assert plan.steps[0].state is StepState.FAILED
    assert "changed" in plan.steps[0].error
    assert nexus.supervisor.runs == []


async def test_a_changed_command_needs_a_new_permission(nexus: Nexus, drive, shop: str) -> None:
    await drive("start the backend of shop", choice="always")
    await drive("stop the backend of shop", choice="always")
    project = nexus.projects.get("shop")
    task = project.task("backend")
    nexus.projects.edit_task("shop", "backend", [*task.argv, "--extra"], task.folder, task.port)
    assert nexus.operator.preview("start the backend of shop").steps[0].decision == "ask"


async def test_the_emergency_stop_ends_everything(nexus: Nexus, drive, shop: str) -> None:
    await drive("start the backend of shop")
    waiting = await nexus.operator.submit("open Spotify")
    assert await nexus.runner.stop_everything() == 1
    stopped = await nexus.supervisor.stop_all()
    await nexus.operator.wait()
    assert len(stopped) == 1
    assert nexus.plans.get(waiting.plan["id"]).state is PlanState.CANCELLED
    assert nexus.audit.read(kind="emergency")


# -- places -----------------------------------------------------------------------------------


def test_places_the_user_gave(home: Path) -> None:
    places = Places([], home)
    assert places.resolve("downloads") == home / "Downloads"
    assert places.resolve("~/Documents/a.txt") == home / "Documents" / "a.txt"


@pytest.mark.parametrize(
    "path",
    [
        "/etc/passwd", "~/Documents/../../../etc/passwd", "~/.ssh/id_rsa", "~/.aws/credentials", "~/Documents/.env", "~/Documents/server.pem",
        "\\\\server\\share\\x", "//server/share", "~/Documents/a\0b", "~/Documents/notes.txt:hidden", "~/Documents/CON", "~/other/x.txt",
        "~/Documents/project/.git/config",
    ],
)  # fmt: skip
def test_places_that_are_off_limits(home: Path, path: str) -> None:
    with pytest.raises(Forbidden):
        Places([], home).resolve(path)


@pytest.mark.skipif(sys.platform == "win32", reason="links need special rights on Windows")
def test_a_link_cannot_lead_outside(home: Path, tmp_path: Path) -> None:
    secret = tmp_path / "outside"
    secret.mkdir()
    (home / "Documents" / "innocent").symlink_to(secret)
    with pytest.raises(Forbidden):
        Places([], home).resolve("~/Documents/innocent/file.txt")


def test_its_own_records_are_off_limits(home: Path) -> None:
    data = home / "Documents" / "nexus-data"
    data.mkdir()
    with pytest.raises(Forbidden):
        Places([], home, data).resolve(str(data / "nexus.sqlite3"))


@given(st.lists(st.sampled_from(["..", ".", "a", "Documents", ".ssh", "b c", "~"]), min_size=1, max_size=7))
def test_no_path_escapes(parts: list[str]) -> None:
    home = Path("/tmp/nexus-home")
    places = Places([], home)
    try:
        found = places.resolve("/".join(["~", *parts]))
    except Forbidden:
        return
    assert found == home or any(root == found or root in found.parents for root in places.roots)
    assert ".ssh" not in found.parts


# -- secrets and limits -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "token=abcdef123456", "password: hunter2", "my password is hunter2", "Authorization: Bearer abc.def.ghi", "postgres://user:s3cret@localhost/db",
        "ghp_abcdefghijklmnopqrstuvwxyz123456", "sk-proj-abcdefghijklmnop", "AKIAIOSFODNN7EXAMPLE1", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.abcdEFGH",
        "-----BEGIN RSA PRIVATE KEY-----\nMIIE\n-----END RSA PRIVATE KEY-----", "DB_PASSWORD='p@ss'", "mon mot de passe est azerty",
    ],
)  # fmt: skip
def test_credentials_are_hidden(text: str) -> None:
    hidden = redact(text)
    assert HIDDEN in hidden
    for secret in ("hunter2", "s3cret", "abcdefghijklmnop", "abcdef123456", "IOSFODNN7", "MIIE", "p@ss", "azerty"):
        assert secret not in hidden


@pytest.mark.parametrize(
    "text", ["the token of my appreciation", "press the key", "port 5432", "prépare Sentinel AI", "sketch-notes"]
)
def test_ordinary_words_stay(text: str) -> None:
    assert not holds_secret(text)


def test_redaction_reaches_nested_values() -> None:
    assert redact({"a": ["token=abcdef123456", 3]}) == {"a": [f"token={HIDDEN}", 3]}


def test_the_rate_limit_lets_a_burst_through_and_stops_a_loop() -> None:
    moment = [0.0]
    limiter = RateLimiter(per_second=2, burst=5, clock=lambda: moment[0])
    assert [limiter.allow("a") for _ in range(7)] == [True] * 5 + [False] * 2
    assert limiter.allow("b")
    moment[0] = 1.0
    assert [limiter.allow("a") for _ in range(3)] == [True, True, False]
