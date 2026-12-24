"""Who may talk to this service: the window that started it, from this computer, at a sane pace."""

import secrets
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, WebSocket, status
from starlette.types import ASGIApp, Receive, Scope, Send

from nexus.security.limits import RateLimiter

LOCAL = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})
# The window's own address: WebView2 on Windows, then macOS and Linux.
WINDOW_ORIGINS = frozenset({"http://tauri.localhost", "https://tauri.localhost", "tauri://localhost"})
MAX_BODY = 2_000_000


class Guard:
    def __init__(self, token: str, dev_origins: frozenset[str] = frozenset()) -> None:
        if len(token) < 32:
            raise ValueError("The token is too short.")
        self._token = token
        self.origins = WINDOW_ORIGINS | dev_origins
        self._limiter = RateLimiter(per_second=40, burst=160)
        self._orders = RateLimiter(per_second=2, burst=10)

    def knows(self, token: str) -> bool:
        return secrets.compare_digest(token.encode(), self._token.encode())

    def origin_allowed(self, origin: str | None, host: str) -> bool:
        """A page from the web must not reach this service, even if it learns the port."""
        if origin is None:
            return True  # not a browser; the token still decides
        return origin in self.origins or origin == f"http://{host}"

    async def http(self, request: Request) -> None:
        """A dependency on every route. A new route is protected without anyone remembering to do so."""
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not self.knows(token):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This request does not come from NEXUS.")
        if not self._limiter.allow("http"):
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests. Wait a moment.")

    def order(self) -> None:
        """Orders are slower than readings: a stuck key or a loop is stopped here."""
        if not self._orders.allow("orders"):
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests at once. Wait a moment.")

    async def socket(self, socket: WebSocket) -> bool:
        """The token travels as a subprotocol: addresses end up in logs and histories."""
        offered = [part.strip() for part in socket.headers.get("sec-websocket-protocol", "").split(",")]
        allowed = len(offered) == 2 and offered[0] == "nexus" and self.knows(offered[1])
        if not allowed or not self.origin_allowed(socket.headers.get("origin"), socket.headers.get("host", "")):
            await socket.close(status.WS_1008_POLICY_VIOLATION)
            return False
        await socket.accept(subprotocol="nexus")
        return True


class LocalOnly:
    """Refuses requests for another host name (DNS rebinding), from other pages, or far too large."""

    def __init__(self, app: ASGIApp, guard: Guard) -> None:
        self.app, self._guard = app, guard

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = {key.decode("latin-1"): value.decode("latin-1") for key, value in scope["headers"]}
            host = headers.get("host", "")
            name = urlsplit(f"//{host}").hostname or ""
            size = headers.get("content-length", "0")
            if name not in LOCAL or not self._guard.origin_allowed(headers.get("origin"), host):
                await _refuse(send, 403, b'{"detail":"This service only answers on this computer."}')
                return
            if size.isdigit() and int(size) > MAX_BODY:
                await _refuse(send, 413, b'{"detail":"This request is too large."}')
                return
        await self.app(scope, receive, send)


async def _refuse(send: Send, code: int, body: bytes) -> None:
    await send(
        {
            "type": "http.response.start",
            "status": code,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
        }
    )
    await send({"type": "http.response.body", "body": body})
