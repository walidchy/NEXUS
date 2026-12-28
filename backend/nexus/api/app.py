"""Assembles the service: guard first, then routes, then the built interface if there is one."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.staticfiles import StaticFiles

from nexus import __version__
from nexus.api.guard import Guard, LocalOnly
from nexus.api.routes import router
from nexus.api.sockets import sockets
from nexus.bootstrap import Nexus

log = logging.getLogger(__name__)
_POLICY = (
    "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "media-src 'self' blob:; font-src 'self' data:; connect-src 'self' ws://127.0.0.1:* ws://localhost:*; worker-src 'self' blob:; "
    "frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'none'"
)


def create_app(
    nexus: Nexus,
    token: str,
    dev_origins: frozenset[str] = frozenset(),
    interface: Path | None = None,
) -> FastAPI:
    guard = Guard(token, dev_origins)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        asyncio.get_running_loop().set_exception_handler(told)
        await nexus.start()
        yield
        await nexus.close()

    app = FastAPI(
        title="NEXUS",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.nexus, app.state.guard, app.state.tasks = nexus, guard, set()
    app.include_router(router, prefix="/api", dependencies=[Depends(guard.http)])
    app.include_router(sockets, prefix="/api")

    @app.get("/health", include_in_schema=False)
    async def health() -> dict[str, str]:
        """The only open door. It says that the service is up and nothing else."""
        return {"status": "ok"}

    @app.exception_handler(Exception)
    async def unexpected(request: Request, error: Exception) -> JSONResponse:
        log.error("%s %s failed", request.method, request.url.path, exc_info=error)
        return JSONResponse(
            {"detail": "Something unexpected went wrong. The details are in the log."},
            status_code=500,
        )

    @app.middleware("http")
    async def headers(request: Request, call_next: Any) -> Any:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api"):
            response.headers["Cache-Control"] = "no-store"
        else:
            response.headers["Content-Security-Policy"] = _POLICY
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(guard.origins),
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["authorization", "content-type"],
        max_age=600,
    )
    app.add_middleware(LocalOnly, guard=guard)
    if interface and (interface / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=interface / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def page(path: str) -> FileResponse:
            wanted = (interface / path).resolve()
            inside = wanted.is_relative_to(interface.resolve()) and wanted.is_file()
            return FileResponse(wanted if inside else interface / "index.html")

    return app


def told(loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
    """What went wrong where nobody waited for it. It goes to the log, but for one thing that is no error.

    On Windows a connection that the other side ends by closing its program, such as a window or a browser, raises
    once more while its socket is put away. Nothing is lost by it, and nobody can do anything about it.
    """
    error = context.get("exception")
    if isinstance(error, ConnectionError) and "_call_connection_lost" in str(context.get("message")):
        log.debug("The other side of a connection was gone: %s", error)
        return
    loop.default_exception_handler(context)


async def drain(app: FastAPI) -> None:
    await asyncio.gather(*app.state.tasks, return_exceptions=True)
