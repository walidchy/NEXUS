"""One look at the screen, only when asked. Nothing is recorded and no picture is kept."""

import asyncio
import contextlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from nexus.application.bus import Bus
from nexus.tools.base import ToolError

if TYPE_CHECKING:
    from nexus.infrastructure.hands import Hands
    from nexus.settings import SettingsStore


@dataclass(frozen=True, slots=True)
class Line:
    text: str
    left: int
    top: int
    width: int
    height: int
    confidence: float


@dataclass(frozen=True, slots=True)
class ScreenReading:
    text: str
    window: str | None = None
    lines: list[Line] = field(default_factory=list)
    width: int = 0
    height: int = 0


class Camera(Protocol):
    def capture(self) -> tuple[Any, str | None]:
        """The picture as an array, and the title of the window in front."""


class ScreenCamera:
    """`hands` knows the windows of other programs. Without them the whole screen is taken, as it is."""

    def __init__(self, hands: "Hands | None" = None) -> None:
        self._hands = hands

    def capture(self) -> tuple[Any, str | None]:
        # “What is on my screen?” is asked into the window of NEXUS, which then lies in front of what is meant. So the
        # picture is of the window in front that is not its own, drawn without what covers it.
        first = None
        if self._hands is not None and self._hands.reach:
            with contextlib.suppress(Exception):
                first = next(iter(self._hands.windows()), None)
                if first is not None and (picture := self._hands.picture(first.id)) is not None:
                    return picture, first.title
        try:
            import mss
            import numpy as np
        except ImportError as error:
            raise ToolError("Screen reading is not installed.") from error
        try:
            with mss.mss() as screen:
                shot = screen.grab(screen.monitors[1])
                picture = np.asarray(shot, dtype=np.uint8)[:, :, :3]
        except Exception as error:
            raise ToolError("The screen could not be captured on this computer.") from error
        return picture, first.title if first is not None else front_window()


def picture_of_the_screen(path: Path) -> None:
    """All screens in one picture, in a file the user asked for."""
    try:
        import mss
        import mss.tools
    except ImportError as error:
        raise ToolError("Pictures of the screen are not installed.") from error
    try:
        with mss.mss() as screen:
            shot = screen.grab(screen.monitors[0])
            mss.tools.to_png(shot.rgb, shot.size, output=str(path))
    except Exception as error:
        raise ToolError("The screen could not be captured on this computer.") from error


def front_window() -> str | None:
    import sys

    if sys.platform != "win32":
        return None
    import ctypes

    user = ctypes.windll.user32
    handle = user.GetForegroundWindow()
    size = user.GetWindowTextLengthW(handle)
    text = ctypes.create_unicode_buffer(size + 1)
    user.GetWindowTextW(handle, text, size + 1)
    return text.value or None


class Reader(Protocol):
    def read(self, picture: Any) -> list[Line]: ...


class RapidReader:
    """RapidOCR with its bundled models: it works offline and needs no graphics card."""

    def __init__(self) -> None:
        self._engine: Any = None

    def read(self, picture: Any) -> list[Line]:
        if self._engine is None:
            try:
                from rapidocr import RapidOCR
            except ImportError as error:
                raise ToolError("Screen reading is not installed.") from error
            self._engine = RapidOCR(params={"Global.log_level": "critical"})
        found = self._engine(picture)
        lines = []
        for box, text, confidence in zip(found.boxes, found.txts, found.scores, strict=True) if found.txts else ():
            xs, ys = [point[0] for point in box], [point[1] for point in box]
            lines.append(
                Line(
                    text,
                    int(min(xs)),
                    int(min(ys)),
                    int(max(xs) - min(xs)),
                    int(max(ys) - min(ys)),
                    float(confidence),
                )
            )
        return lines


class Vision:
    def __init__(
        self,
        settings: "SettingsStore",
        bus: Bus,
        camera: Camera | None = None,
        reader: Reader | None = None,
    ) -> None:
        self._settings, self._bus = settings, bus
        self._camera, self._reader = camera or ScreenCamera(), reader or RapidReader()

    async def read(self) -> ScreenReading:
        """Capture once, read the text, drop the picture. The interface shows when this happens."""
        if not self._settings.current.vision:
            raise ToolError("Screen reading is off. Turn it on in Settings.")
        self._bus.publish("vision.capture", {"active": True})
        try:
            picture, window = await asyncio.to_thread(self._camera.capture)
            lines = await asyncio.to_thread(self._reader.read, picture)
        finally:
            self._bus.publish("vision.capture", {"active": False})
        height, width = picture.shape[:2]
        return ScreenReading(_in_order(lines), window, lines, width, height)


def _in_order(lines: list[Line]) -> str:
    """Reading order: rows from top to bottom, words of one row from left to right."""
    rows: list[list[Line]] = []
    for line in sorted(lines, key=lambda item: item.top):
        row = next(
            (row for row in rows if abs(row[0].top - line.top) < max(row[0].height, line.height) * 0.6),
            None,
        )
        if row is None:
            rows.append([line])
        else:
            row.append(line)
    return "\n".join("  ".join(item.text for item in sorted(row, key=lambda item: item.left)) for row in rows)
