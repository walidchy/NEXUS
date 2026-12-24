"""API keys live in the system's own store: Credential Manager on Windows, Keychain on macOS."""

import contextlib
import os

import keyring
from keyring.errors import KeyringError

SERVICE = "NEXUS"


class SecretStore:
    """Values go in and are used here. Nothing returns them to the interface."""

    def __init__(self) -> None:
        self._session: dict[str, str] = {}

    def get(self, name: str) -> str | None:
        stated = os.environ.get(f"NEXUS_{name.upper()}")
        if stated:
            return stated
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
