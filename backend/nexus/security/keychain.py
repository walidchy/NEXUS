"""The keychain of a Mac, in which every version of NEXUS is somebody else.

macOS knows a program by its signature, and NEXUS is signed anew with each version. Of what the version before has put there
this one may read the name and nothing more. Before macOS hands out the rest it asks the user for the password of the Mac,
whoever reads waits as long as that question stands, and what belongs to another can be neither changed nor deleted.

So all keys are in one entry, which makes it one question for an update and not one for each key. What it brings goes into an
entry of this version's own, and nobody is asked about that.
"""

import json
import subprocess
import sys
import threading
from secrets import token_hex
from typing import Any, NamedTuple, Protocol

SERVICE = "NEXUS"


class Entry(NamedTuple):
    """An entry, as far as anybody may see it."""

    account: str
    names: frozenset[str]
    """Which keys are in it. They stand beside it, where they can be read without a question."""


class Keychain(Protocol):
    def entries(self) -> list[Entry]:
        """What NEXUS has kept, the newest first. Nobody is asked."""

    def read(self, entry: Entry, ask: bool = False) -> dict[str, str] | None:
        """The keys in it. Without `ask`, nothing where the user would have to be asked. With it this waits for the answer,
        and nothing means no."""

    def write(self, keys: dict[str, str]) -> bool:
        """Put them into a new entry that belongs to this version."""

    def remove(self, entry: Entry) -> None: ...


class MacKeychain:
    def __init__(self) -> None:
        self._quiet = threading.Lock()

    def entries(self) -> list[Entry]:
        import Security as mac

        every = {
            **_ours(),
            mac.kSecMatchLimit: mac.kSecMatchLimitAll,
            mac.kSecReturnAttributes: True,
        }
        failed, found = mac.SecItemCopyMatching(every, None)
        if failed or not found:
            return []
        newest = sorted(found, key=lambda one: one[mac.kSecAttrModificationDate].timeIntervalSince1970(), reverse=True)
        return [Entry(str(one[mac.kSecAttrAccount]), _names(one.get(mac.kSecAttrComment))) for one in newest]

    def read(self, entry: Entry, ask: bool = False) -> dict[str, str] | None:
        import Security as mac

        wanted = {
            **_ours(entry.account),
            mac.kSecMatchLimit: mac.kSecMatchLimitOne,
            mac.kSecReturnData: True,
        }
        if ask:
            failed, found = mac.SecItemCopyMatching(wanted, None)
        else:
            with self._quiet:
                # For the whole program, and for this moment.
                mac.SecKeychainSetUserInteractionAllowed(False)
                try:
                    failed, found = mac.SecItemCopyMatching(wanted, None)
                finally:
                    mac.SecKeychainSetUserInteractionAllowed(True)
        return None if failed else {str(name): str(key) for name, key in json.loads(bytes(found)).items()}

    def write(self, keys: dict[str, str]) -> bool:
        import Security as mac

        new = {
            **_ours(f"keys {token_hex(4)}"),
            mac.kSecAttrLabel: SERVICE,
            mac.kSecAttrComment: json.dumps(sorted(keys)),
            mac.kSecValueData: json.dumps(keys).encode(),
        }
        failed, _ = mac.SecItemAdd(new, None)
        return not failed

    def remove(self, entry: Entry) -> None:
        import Security as mac

        if mac.SecItemDelete(_ours(entry.account)):
            # It is not ours. The tool of macOS may delete it, and shows nothing of what is in it.
            words = ["/usr/bin/security", "delete-generic-password", "-s", SERVICE, "-a", entry.account]
            subprocess.run(words, stdin=subprocess.DEVNULL, capture_output=True, timeout=10, check=False)


def _ours(account: str = "") -> dict[Any, Any]:
    import Security as mac

    of_nexus = {mac.kSecClass: mac.kSecClassGenericPassword, mac.kSecAttrService: SERVICE}
    return {**of_nexus, mac.kSecAttrAccount: account} if account else of_nexus


def _names(beside: Any) -> frozenset[str]:
    try:
        return frozenset(map(str, json.loads(str(beside or "[]"))))
    except ValueError:
        return frozenset()


LOCKED = "After an update macOS asks for the password of this Mac before NEXUS may use {what}. Type it there and choose Allow."
"""What the user is told as long as that question stands."""


def keychain() -> Keychain | None:
    """The one of this computer, if it is a Mac and nobody has chosen another place for keys."""
    if sys.platform != "darwin":
        return None
    import keyring

    return MacKeychain() if type(keyring.get_keyring()).__module__ == "keyring.backends.macOS" else None
