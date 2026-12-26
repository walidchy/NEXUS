"""The one thing a phone is given before it trusts this computer: the certificate to trust.

A phone cannot open an HTTPS page of a computer it does not trust yet, so this page is plain HTTP. That is
why it holds nothing worth reading or changing: a certificate is public, and the user compares its fingerprint
with the screen of the computer before turning it on. It is there only while a phone is being added.
"""

import html
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from starlette.types import Receive, Scope, Send

PAGE = Path(__file__).parent / "page" / "welcome.html"
_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"cache-control", b"no-store"),
    (
        b"content-security-policy",
        b"default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    ),
]


@dataclass
class Welcome:
    """An ASGI application with two answers, both behind a ticket that is on the screen of the computer."""

    certificate: bytes
    computer: str
    came_from: Callable[[int], str | None]
    ticket: str = field(default_factory=lambda: secrets.token_urlsafe(18))

    @property
    def file(self) -> str:
        return f"NEXUS-{re.sub(r'[^A-Za-z0-9-]+', '-', self.computer).strip('-') or 'computer'}.crt"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return
        client = scope.get("client")
        known = client is not None and self.came_from(int(client[1])) is not None
        path = str(scope["path"])
        wanted, _, rest = path.removeprefix("/").partition("/")
        allowed = (
            known
            and scope["method"] == "GET"
            and not scope.get("query_string")
            and secrets.compare_digest(wanted.encode(), self.ticket.encode())
        )
        if allowed and rest == "":
            page = PAGE.read_text(encoding="utf-8").replace("{computer}", html.escape(self.computer))
            page = page.replace("{link}", f"/{self.ticket}/{self.file}")
            await _answer(send, 200, b"text/html; charset=utf-8", page.encode())
        elif allowed and rest == self.file:
            # The kind of file a phone offers to install as a profile.
            await _answer(send, 200, b"application/x-x509-ca-cert", self.certificate)
        else:
            await _answer(send, 404, b"text/plain; charset=utf-8", b"")


async def _answer(send: Send, status: int, kind: bytes, body: bytes) -> None:
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [(b"content-type", kind), (b"content-length", str(len(body)).encode()), *_HEADERS],
        }
    )
    await send({"type": "http.response.body", "body": body})
