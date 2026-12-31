"""API keys live in the system's own store: Credential Manager on Windows, Keychain on macOS."""

import contextlib
import logging
import os
import threading
from collections.abc import Callable

import keyring
from keyring.errors import KeyringError

from nexus.security.keychain import Entry, Keychain, keychain

SERVICE = "NEXUS"
log = logging.getLogger(__name__)


class SecretStore:
    """Values go in and are used here. Nothing returns them to the interface."""

    def __init__(self) -> None:
        self._session: dict[str, str] = {}
        # Told, on some thread, when the system has answered whether it hands out what it had locked.
        self.answered: Callable[[], object] = lambda: None

    def get(self, name: str) -> str | None:
        return _stated(name) or self._kept(name)

    def _kept(self, name: str) -> str | None:
        with contextlib.suppress(KeyringError):
            found = keyring.get_password(SERVICE, name)
            if found:
                return found
        return self._session.get(name)

    def set(self, name: str, value: str) -> bool:
        """Returns False when the system has no store: the key is then kept until NEXUS closes."""
        try:
            keyring.set_password(SERVICE, name, value)
        except KeyringError:
            self._session[name] = value
            return False
        return True

    def remove(self, name: str) -> None:
        self._session.pop(name, None)
        with contextlib.suppress(KeyringError):
            keyring.delete_password(SERVICE, name)

    def has(self, name: str) -> bool:
        return self.get(name) is not None

    def locked(self, name: str) -> bool:
        """Whether there is such a key, and the system has not handed it out."""
        return False

    def ask(self) -> None:
        """Let the system ask the user once more, after a no."""


class OnAMac(SecretStore):
    """The same with the keychain of a Mac, which asks the user after each update.

    Nobody here waits for the answer: until it is there, a key is locked. As long as the question stands, macOS lets nobody in
    this program use the keychain, for anything. So one thread waits, and the others leave the keychain alone."""

    def __init__(self, chain: Keychain) -> None:
        super().__init__()
        self._chain, self._lock = chain, threading.RLock()
        # What is in the entry. Nothing, as long as it was not read.
        self._keys: dict[str, str] | None = None
        self._named: frozenset[str] = frozenset()
        # What was changed while it was locked. Nothing stands for a key that was removed.
        self._later: dict[str, str | None] = {}
        self._asks = self._refused = False

    def _kept(self, name: str) -> str | None:
        with self._lock:
            self._look()
            if name in self._later:
                return self._later[name]
            if self._keys is not None:
                return self._keys.get(name)
            if name in self._named and not self._refused:
                self.ask()
            return None

    def set(self, name: str, value: str) -> bool:
        return self._change(name, value)

    def remove(self, name: str) -> None:
        self._change(name, None)

    def has(self, name: str) -> bool:
        with self._lock:
            self._look()
            if _stated(name) or self._later.get(name):
                return True
            return name not in self._later and name in (self._named if self._keys is None else self._keys)

    def locked(self, name: str) -> bool:
        with self._lock:
            self._look()
            return self._keys is None and name in self._named and name not in self._later and not _stated(name)

    def ask(self) -> None:
        with self._lock:
            self._look()
            if self._keys is None and not self._asks:
                self._refused = False
                self._apart(self._wait)

    def _look(self) -> None:
        """Read the entry, if that takes no question."""
        if self._keys is not None or self._asks or self._refused:
            return
        entry = self._newest()
        self._named = entry.names if entry else frozenset()
        self._keys = self._chain.read(entry) if entry else {}

    def _wait(self) -> None:
        entry = self._newest()
        keys = self._chain.read(entry, ask=True) if entry else {}
        with self._lock:
            self._asks, self._refused = False, keys is None
            if keys is None:
                log.info("The keychain was not opened for this version")
            if keys is not None or self._is_not_needed():
                self._open_with(keys or {})
        self.answered()

    def _newest(self) -> Entry | None:
        return next(iter(self._chain.entries()), None)

    def _change(self, name: str, value: str | None) -> bool:
        with self._lock:
            self._look()
            if self._keys is not None:
                return self._open_with({**self._keys, name: value})
            self._later[name] = value
            if not self._asks and self._is_not_needed():
                return self._open_with({})
            if value is not None:
                self.ask()
            return False

    def _is_not_needed(self) -> bool:
        """Whether everything that is locked was replaced or removed meanwhile."""
        return self._named <= self._later.keys()

    def _open_with(self, keys: "dict[str, str | None] | dict[str, str]") -> bool:
        """From now on these are the keys, with what was changed meanwhile."""
        self._keys = {name: key for name, key in {**keys, **self._later}.items() if key is not None}
        self._later, self._named = {}, frozenset(self._keys)
        if self._asks:
            return False  # whoever waits there keeps these as well
        if self._keep(self._keys):
            return True
        self._apart(self._keep_after_a_question)
        return False

    def _keep(self, keys: dict[str, str], ask: bool = False) -> bool:
        """Put them into an entry of their own, and let the ones before it go."""
        before = self._chain.entries()
        if not self._chain.write(keys, ask):
            return False
        for entry in before:
            self._chain.remove(entry)
        return True

    def _keep_after_a_question(self) -> None:
        """The keychain is locked, or macOS finds none, and asks the user about it. Until then the keys are used as they are."""
        kept, keys = True, self._keys
        while kept:
            kept = self._keep(keys or {}, ask=True)
            with self._lock:
                if not kept or keys == self._keys:
                    self._asks = False
                    break
                keys = self._keys  # changed while the question stood
        if not kept:
            log.info("The keychain did not take the keys, so they are gone when NEXUS closes")

    def _apart(self, waits: Callable[[], None]) -> None:
        self._asks = True
        threading.Thread(target=waits, name="the keychain asks", daemon=True).start()


def _stated(name: str) -> str | None:
    return os.environ.get(f"NEXUS_{name.upper()}") or None


def secret_store() -> SecretStore:
    chain = keychain()
    return OnAMac(chain) if chain else SecretStore()
