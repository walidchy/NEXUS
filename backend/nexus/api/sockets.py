"""Two live connections: events for the interface, and the microphone."""

import asyncio
import contextlib
import json
import logging
from typing import Any, Literal

import numpy as np
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from nexus.bootstrap import Nexus
from nexus.domain.lifecycle import Phase
from nexus.voice.engine import Session, VoiceError

log = logging.getLogger(__name__)
sockets = APIRouter()
MAX_BLOCK = 64_000


@sockets.websocket("/events")
async def events(socket: WebSocket) -> None:
    app: Nexus = socket.app.state.nexus
    if not await socket.app.state.guard.socket(socket):
        return
    async with app.bus.subscribe(watching=True) as queue:

        async def outgoing() -> None:
            while True:
                event = await queue.get()
                await socket.send_text(event.model_dump_json())

        sender = asyncio.create_task(outgoing(), name="events")
        try:
            while True:
                await socket.receive_text()  # nothing is expected; this notices when the window closes
        except WebSocketDisconnect:
            pass
        finally:
            sender.cancel()
            with contextlib.suppress(asyncio.CancelledError, WebSocketDisconnect, RuntimeError):
                await sender


@sockets.websocket("/voice")
async def voice(socket: WebSocket) -> None:
    """16 kHz mono PCM comes in as binary, what was understood goes out as JSON."""
    app: Nexus = socket.app.state.nexus
    if not await socket.app.state.guard.socket(socket):
        return
    session: Session | None = None
    pending: asyncio.Queue[np.ndarray] = asyncio.Queue(maxsize=8)

    async def reader() -> None:
        """Transcribing takes longer than listening, so it has its own queue."""
        while True:
            samples = await pending.get()
            if session is None:
                continue
            try:
                heard, called = await session.understand(samples)
            except VoiceError as error:
                await socket.send_json({"type": "error", "message": str(error)})
                continue
            if called:
                await socket.send_json({"type": "awake"})
            if heard:
                await socket.send_json(
                    {
                        "type": "heard",
                        "text": heard.text,
                        "language": heard.language,
                        "seconds": heard.seconds,
                    }
                )
            elif session.mode == "push":
                await socket.send_json({"type": "nothing"})

    worker = asyncio.create_task(reader(), name="hearing")
    try:
        while True:
            message = await socket.receive()
            if message["type"] == "websocket.disconnect":
                break
            if message.get("bytes") is not None and session:
                block = message["bytes"]
                if len(block) > MAX_BLOCK or not app.settings.current.voice.microphone:
                    continue
                change, finished = await asyncio.to_thread(session.feed, block)
                if change is not None:
                    await socket.send_json({"type": "speech", "active": change})
                for samples in finished:
                    with contextlib.suppress(asyncio.QueueFull):
                        pending.put_nowait(samples)
            elif message.get("text"):
                session = await _control(socket, app, session, message["text"], pending)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        worker.cancel()
        with contextlib.suppress(asyncio.CancelledError, WebSocketDisconnect, RuntimeError):
            await worker
        if app.operator.lifecycle.phase is Phase.LISTENING:
            app.operator.enter(Phase.IDLE)


async def _control(
    socket: WebSocket,
    app: Nexus,
    session: Session | None,
    text: str,
    pending: "asyncio.Queue[np.ndarray]",
) -> Session | None:
    try:
        order: dict[str, Any] = json.loads(text)
    except ValueError:
        return session
    if order.get("type") == "start":
        if not app.settings.current.voice.microphone:
            await socket.send_json({"type": "error", "message": "The microphone is off. Turn it on in Settings."})
            return None
        mode: Literal["push", "wake"] = "wake" if order.get("mode") == "wake" else "push"
        try:
            session = await asyncio.to_thread(app.voice.session, mode)
        except VoiceError as error:
            await socket.send_json({"type": "error", "message": str(error)})
            return None
        if mode == "push":
            app.operator.enter(Phase.LISTENING)
        await socket.send_json({"type": "ready", "mode": mode})
    elif order.get("type") == "stop" and session:
        finished = await asyncio.to_thread(session.flush)
        for samples in finished:
            await pending.put(samples)
        if not finished:
            await socket.send_json({"type": "nothing"})
            if app.operator.lifecycle.phase is Phase.LISTENING:
                app.operator.enter(Phase.IDLE)
    return session
