"""Stand-ins for the operating system, other applications and language models."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from nexus.infrastructure.hands import Control, Hands, Window
from nexus.infrastructure.hosts import Application, Host, HostError
from nexus.providers.base import LanguageModel, Turn


class FakeHost(Host):
    name = "test"

    def __init__(self) -> None:
        self.opened: list[str] = []
        self.started: list[str] = []
        self.refuse: str | None = None
        self.volume = 50
        self.media: list[str] = []

    def editor(self, chosen: str = "auto") -> tuple[str, str] | None:
        return "/usr/bin/code", "VS Code"

    async def spawn(self, argv: list[str], cwd: Path | None = None) -> int:
        self.opened.append(argv[-1])
        return 4242

    async def open_address(self, address: str) -> None:
        self.opened.append(address)

    async def open_path(self, path: Path) -> None:
        self.opened.append(str(path))

    def applications(self) -> list[Application]:
        return [Application("google chrome", "Google Chrome", "chrome"), Application("spotify", "Spotify", "spotify")]

    async def launch(self, application: Application) -> None:
        self.opened.append(application.id)

    async def start_service(self, service: str) -> str:
        if self.refuse:
            raise HostError(self.refuse)
        self.started.append(service)
        return service

    async def stop_service(self, service: str) -> str:
        self.started.append(f"stop {service}")
        return service

    async def set_volume(self, action: str, amount: float) -> int | None:
        if action == "set":
            self.volume = max(0, min(100, round(amount)))
            return self.volume
        if action == "change":
            self.volume = max(0, min(100, self.volume + round(amount)))
            return None
        self.media.append(action)
        return None

    async def media_key(self, action: str) -> None:
        self.media.append(action)


class FakeHands(Hands):
    """One window with a few controls. The mouse can be made to move."""

    def __init__(self) -> None:
        self.window = Window(7, "Draft - Mail", "mail")
        self.items = [
            Control(1, "Save draft", "button", left=10, top=10, width=80, height=20),
            Control(2, "Send", "button", left=100, top=10, width=60, height=20),
            Control(3, "Subject", "edit", left=10, top=40, width=300, height=20),
            Control(4, "Attach", "button", enabled=False, left=200, top=10, width=60, height=20),
        ]
        self.done: list[tuple[str, str]] = []
        self.mouse = (0, 0)
        self.moves = 0

    def windows(self) -> list[Window]:
        return [self.window, Window(8, "Inbox - Chrome", "chrome")]

    def controls(self, window: int) -> list[Control]:
        return self.items

    def show(self, window: int, state: str) -> None:
        self.done.append((state, str(window)))

    def close(self, window: int) -> None:
        self.done.append(("close", str(window)))

    def press(self, window: int, control: Control) -> None:
        self.done.append(("press", control.name))

    def write(self, window: int, text: str, control: Control | None) -> None:
        self.done.append(("write", text))

    def keys(self, window: int, combination: str) -> None:
        self.done.append(("keys", combination))

    def scroll(self, window: int, amount: int) -> None:
        self.done.append(("scroll", str(amount)))

    def pointer(self) -> tuple[int, int]:
        self.mouse = (self.mouse[0] + self.moves, self.mouse[1])
        return self.mouse


class FakeModel(LanguageModel):
    """Answers with what the test says, and remembers what it was asked."""

    label = "Test model"
    private = True

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.asked: list[list[Turn]] = []

    async def ready(self) -> bool:
        return True

    async def stream(
        self, turns: list[Turn], schema: dict[str, Any] | None = None, limit: int = 600
    ) -> AsyncIterator[str]:
        self.asked.append(turns)
        for piece in (self.answers.pop(0) if self.answers else "").split(" "):
            await asyncio.sleep(0)
            yield piece + " "
