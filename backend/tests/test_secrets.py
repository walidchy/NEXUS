"""Where the keys are kept. On a Mac every version of NEXUS is another program for the keychain, and the user is asked before
it may read what the version before has kept."""

import asyncio
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest

from nexus import bootstrap
from nexus.application.day import NotConnected
from nexus.bootstrap import Nexus, build
from nexus.phone.identity import Identity
from nexus.providers.claude import Claude
from nexus.security.keychain import Entry, keychain
from nexus.security.secrets import OnAMac, SecretStore, secret_store
from tests.fakes import FakeHands, FakeHost, FakeWeb

CLAUDE, MAIL = "claude_key", "mail sara@example.com imap.example.com"


@dataclass
class Chain:
    """A keychain as one version sees it. All of them share the entries, each with the version that wrote it."""

    version: str = "1.2.0"
    entries_: list[tuple[str, Entry, dict[str, str]]] = field(default_factory=list)
    asked: list[str] = field(default_factory=list)
    # The user in front of the question of macOS: what they answer, once they do.
    answer: threading.Event = field(default_factory=threading.Event)
    says: bool = True
    stands: bool = False
    # Whether the user has locked it. macOS then asks for its password, and what is in it can still be seen by name.
    shut: bool = False

    def free(self) -> None:
        assert not self.stands, "as long as the question stands, this would wait with it"

    def entries(self) -> list[Entry]:
        self.free()
        return [entry for _, entry, _ in reversed(self.entries_)]

    def read(self, entry: Entry, ask: bool = False) -> dict[str, str] | None:
        self.free()
        owner, _, keys = next(one for one in self.entries_ if one[1] == entry)
        if owner == self.version:
            return dict(keys)
        if not ask:
            return None
        return dict(keys) if self._question(entry.account) else None

    def _question(self, about: str) -> bool:
        self.asked.append(about)
        self.stands = True
        answered = self.answer.wait(5)  # some tests are over before that
        self.stands = False
        return answered and self.says

    def write(self, keys: dict[str, str], ask: bool = False) -> bool:
        self.free()
        if self.shut and not (ask and self._question("the keychain itself")):
            return False
        self.shut = False
        entry = Entry(f"keys {len(self.entries_)} {self.version}", frozenset(keys))
        self.entries_.append((self.version, entry, dict(keys)))
        return True

    def remove(self, entry: Entry) -> None:
        self.free()
        self.entries_[:] = [one for one in self.entries_ if one[1] != entry]

    def updated(self, version: str = "1.2.1") -> "Chain":
        return replace(self, version=version, asked=[], answer=threading.Event())


def until(true: Callable[[], object]) -> None:
    ends = time.monotonic() + 5
    while not true():
        assert time.monotonic() < ends, "it did not come to that"
        time.sleep(0.005)


def opened(chain: Chain) -> tuple[OnAMac, threading.Event]:
    store, told = OnAMac(chain), threading.Event()
    store.answered = told.set
    return store, told


@pytest.fixture
def chain() -> Chain:
    """What a version before has kept: two keys."""
    chain = Chain()
    store, _ = opened(chain)
    assert store.set(CLAUDE, "sk-one")
    assert store.set(MAIL, "word")
    return chain


def test_what_was_kept_is_read_without_a_question_by_the_same_version(chain: Chain) -> None:
    store, _ = opened(chain)
    assert (store.get(CLAUDE), store.get(MAIL), store.get("openai_key")) == ("sk-one", "word", None)
    assert chain.asked == []
    assert len(chain.entries()) == 1


def test_an_update_costs_one_question_and_nobody_waits_for_the_answer(chain: Chain) -> None:
    after = chain.updated()
    store, told = opened(after)
    assert store.has(CLAUDE)
    assert after.asked == [], "that there is a key can be seen without a question"
    assert store.get(CLAUDE) is None
    assert store.get(MAIL) is None
    assert store.locked(CLAUDE)
    after.answer.set()
    assert told.wait(5)
    assert (store.get(CLAUDE), store.get(MAIL)) == ("sk-one", "word")
    assert not store.locked(CLAUDE)
    assert len(after.asked) == 1
    # They belong to this version now, and it is never asked again.
    again, _ = opened(after)
    assert again.get(CLAUDE) == "sk-one"
    assert len(after.asked) == len(after.entries()) == 1


def test_whoever_has_no_key_is_never_asked(chain: Chain) -> None:
    after = chain.updated()
    store, _ = opened(after)
    assert store.get("openai_key") is None
    assert not store.locked("openai_key")
    assert OnAMac(Chain()).get(CLAUDE) is None
    assert after.asked == []


def test_after_a_no_it_stays_locked_until_somebody_wants_the_question_again(chain: Chain) -> None:
    after = chain.updated()
    after.says = False
    after.answer.set()
    store, told = opened(after)
    assert store.get(CLAUDE) is None
    assert told.wait(5)
    assert store.get(CLAUDE) is None
    assert store.locked(CLAUDE)
    assert len(after.asked) == 1, "a no is not asked about once more by itself"
    after.says = True
    told.clear()
    store.ask()
    assert told.wait(5)
    assert store.get(CLAUDE) == "sk-one"


def test_a_key_that_is_changed_while_it_is_locked_works_at_once_and_is_kept_with_the_others(chain: Chain) -> None:
    after = chain.updated()
    store, told = opened(after)
    assert store.set(CLAUDE, "sk-two") is False, "it cannot be kept for good yet"
    assert store.get(CLAUDE) == "sk-two"
    assert not store.locked(CLAUDE)
    after.answer.set()
    assert told.wait(5)
    again, _ = opened(after)
    assert (again.get(CLAUDE), again.get(MAIL)) == ("sk-two", "word")


def test_nobody_is_asked_for_keys_that_are_all_replaced_or_removed(chain: Chain) -> None:
    after = chain.updated()
    store, _ = opened(after)
    store.remove(MAIL)
    assert store.set(CLAUDE, "sk-two")
    again, _ = opened(after)
    assert (again.get(CLAUDE), again.has(MAIL)) == ("sk-two", False)
    assert after.asked == []
    assert len(after.entries()) == 1, "nothing is left of what cannot be read"


def test_all_of_them_replaced_while_the_question_stands_are_kept_after_a_no(chain: Chain) -> None:
    after = chain.updated()
    after.says = False
    store, told = opened(after)
    assert store.get(CLAUDE) is None  # and macOS asks
    store.remove(MAIL)
    assert store.set(CLAUDE, "sk-two") is False
    assert store.get(CLAUDE) == "sk-two"
    after.answer.set()
    assert told.wait(5)
    again, _ = opened(after)
    assert (again.get(CLAUDE), again.has(MAIL)) == ("sk-two", False)


def test_nobody_waits_while_macos_asks_before_a_key_is_saved() -> None:
    """The keychain was locked, and the whole of NEXUS stood still until its password was typed."""
    chain = Chain(shut=True)
    store, _ = opened(chain)
    assert store.set(CLAUDE, "sk-one") is False, "it is not kept for good yet"
    assert store.get(CLAUDE) == "sk-one", "and can be used"
    until(lambda: chain.stands)
    assert store.set(MAIL, "word") is False
    assert (store.get(MAIL), store.locked(MAIL), chain.asked) == ("word", False, ["the keychain itself"])
    chain.answer.set()
    until(lambda: chain.entries_ and chain.entries_[-1][2].keys() == {CLAUDE, MAIL})
    until(lambda: len(chain.entries_) == 1 and not store._asks)
    again, _ = opened(chain)
    assert (again.get(CLAUDE), again.get(MAIL)) == ("sk-one", "word")
    assert len(chain.asked) == 1


def test_a_keychain_that_stays_shut_is_asked_about_again_with_the_next_change_only() -> None:
    chain = Chain(shut=True, says=False)
    chain.answer.set()
    store, _ = opened(chain)
    assert store.set(CLAUDE, "sk-one") is False
    until(lambda: chain.asked and not store._asks)
    assert store.get(CLAUDE) == "sk-one", "as long as NEXUS is open"
    assert (chain.entries_, chain.asked) == ([], ["the keychain itself"])
    chain.says = True
    assert store.set(CLAUDE, "sk-two") is False
    until(lambda: len(chain.entries_) == 1)
    assert chain.entries_[0][2] == {CLAUDE: "sk-two"}


def test_a_key_from_the_surroundings_comes_first(chain: Chain, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NEXUS_CLAUDE_KEY", "sk-stated")
    store, _ = opened(chain.updated())
    assert store.get(CLAUDE) == "sk-stated"
    assert not store.locked(CLAUDE)


def test_elsewhere_and_in_a_test_no_keychain_is_touched() -> None:
    assert keychain() is None
    assert type(secret_store()) is SecretStore


# -- what the rest of NEXUS makes of it ------------------------------------------------------------


@pytest.fixture
def after(chain: Chain) -> Chain:
    return chain.updated()


@pytest.fixture
async def locked(tmp_path: Path, after: Chain, monkeypatch: pytest.MonkeyPatch) -> Nexus:
    """NEXUS after an update, with Claude chosen and a mailbox connected, while macOS asks."""
    monkeypatch.setattr(bootstrap, "secret_store", lambda: OnAMac(after))
    host = FakeHost()
    nexus = build(tmp_path / "data", host=host, hands=FakeHands(), applications=host.applications(), web=FakeWeb())
    nexus.settings.update({"model": {"provider": "claude"}, "day": {"mail": "sara@example.com", "mail_server": ""}})
    monkeypatch.setattr("nexus.application.day._mail_key", lambda address, server: MAIL)
    await nexus.mind.reconfigure()
    return nexus


async def test_while_macos_asks_the_service_says_so_instead_of_the_key_is_missing(locked: Nexus) -> None:
    status = await locked.mind.status()
    assert status["key_saved"]
    assert status["resting"]["why"] == "locked"
    assert "password of this Mac" in status["resting"]["problem"]
    reply = await locked.operator.submit("what do you think of the sea?")
    await locked.operator.wait()
    said = locked.conversations.messages(reply.conversation)[-1]["text"]
    assert said.startswith("macOS asks for the password of this Mac before I may use the key of Claude.")
    assert locked.box.day.has_mail
    with pytest.raises(NotConnected, match="password of this Mac"):
        locked.box.day._box()
    locked.database.close()


async def test_the_service_thinks_again_as_soon_as_the_user_has_said_yes(locked: Nexus, after: Chain) -> None:
    await locked.start()
    try:
        assert not isinstance(locked.mind.model, Claude)
        async with locked.bus.subscribe() as events:
            after.answer.set()
            async with asyncio.timeout(5):
                while (await events.get()).type != "mind.changed":
                    pass
        assert isinstance(locked.mind.model, Claude)
        assert locked.mind.resting is None
    finally:
        await locked.close()


async def test_phone_link_says_what_it_waits_for(nexus: Nexus) -> None:
    kept = ("1.2.0", Entry("keys", frozenset({"phone_authority"})), {"phone_authority": "x"})
    nexus.phone._secrets = OnAMac(Chain("1.2.1", [kept]))
    nexus.phone._kept.enabled = True
    nexus.phone._kept.identity = Identity.create("desk").public
    await nexus.phone._settle()
    assert nexus.phone.view.state == "locked"
    assert "password of this Mac" in nexus.phone.view.problem
