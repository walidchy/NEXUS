"""One look at the screen, only when asked. Nothing is recorded and no picture is kept.

What is on the screen is read into words on this computer. A model that can see is shown the picture itself, of the one
window it works in: only with full access, and never with what a field for a password or a card holds.
"""

import asyncio
import base64
import contextlib
import io
import math
import sys
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Protocol

from nexus.application.bus import Bus
from nexus.infrastructure import hardware

if TYPE_CHECKING:
    from nexus.infrastructure.hands import Control, Drawn, Hands
    from nexus.settings import SettingsStore

# The largest picture that every model takes in as it is: by its longer side, and by the squares of 28 points it is cut
# into. A larger one would be made smaller on the way, and what the model points at would be somewhere else.
_SIDE, _SQUARE, _SQUARES = 1568, 28, 1568
# Letters stay sharp at this, and a window takes 40 to 90 kilobytes. It is sent again with every step.
_FORMAT, _KIND, _QUALITY = "WEBP", "image/webp", 80


class VisionError(Exception):
    """Something cannot be looked at or read, in words for the user."""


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


@dataclass(frozen=True, slots=True)
class Look:
    """A picture of a window as a model is shown it, and how its points lie on the screen."""

    data: str
    kind: str
    width: int
    height: int
    # The same as it was taken. What stands at one place is read from it.
    drawn: "Drawn"
    # So many points of the screen are one point of the picture.
    scale: float

    def place(self, x: int, y: int) -> tuple[int, int]:
        """Where on the screen this point of the picture is."""
        return self.drawn.left + int((x + 0.5) * self.scale), self.drawn.top + int((y + 0.5) * self.scale)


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
                if first is not None and (drawn := self._hands.picture(first.id)) is not None:
                    return drawn.points, first.title
        if sys.platform == "darwin":
            return _read_from_a_mac(), first.title if first is not None else front_window()
        try:
            import mss
            import numpy as np
        except ImportError as error:
            raise VisionError("Screen reading is not installed.") from error
        try:
            with mss.mss() as screen:
                shot = screen.grab(screen.monitors[1])
                picture = np.asarray(shot, dtype=np.uint8)[:, :, :3]
        except Exception as error:
            raise VisionError("The screen could not be captured on this computer.") from error
        return picture, first.title if first is not None else front_window()


def _by_the_mac(path: Path) -> None:
    """macOS lets a program see the screen when the user has allowed it, and has a small program of its own for it."""
    import subprocess

    try:
        import Quartz
    except ImportError as error:
        raise VisionError("Pictures of the screen are not installed.") from error
    if not Quartz.CGPreflightScreenCaptureAccess():
        Quartz.CGRequestScreenCaptureAccess()
        raise VisionError(
            "macOS does not let NEXUS see the screen yet. Allow it in System Settings, Privacy & Security, "
            "Screen Recording, and start NEXUS again."
        )
    done = subprocess.run(["/usr/sbin/screencapture", "-x", str(path)], capture_output=True, timeout=20, check=False)
    if done.returncode or not path.is_file():
        raise VisionError("The screen could not be captured on this computer.")


def picture_of_the_screen(path: Path) -> None:
    """All screens in one picture, in a file the user asked for."""
    if sys.platform == "darwin":
        _by_the_mac(path)
        return
    try:
        import mss
        import mss.tools
    except ImportError as error:
        raise VisionError("Pictures of the screen are not installed.") from error
    try:
        with mss.mss() as screen:
            shot = screen.grab(screen.monitors[0])
            mss.tools.to_png(shot.rgb, shot.size, output=str(path))
    except Exception as error:
        raise VisionError("The screen could not be captured on this computer.") from error


def front_window() -> str | None:
    if sys.platform == "darwin":
        with contextlib.suppress(ImportError):
            import AppKit

            program = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
            return str(program.localizedName()) if program is not None else None
    if sys.platform != "win32":
        return None
    import ctypes

    user = ctypes.windll.user32
    handle = user.GetForegroundWindow()
    size = user.GetWindowTextLengthW(handle)
    text = ctypes.create_unicode_buffer(size + 1)
    user.GetWindowTextW(handle, text, size + 1)
    return text.value or None


def _read_from_a_mac() -> Any:
    """The first screen as an array. The picture lies on the disk for a moment, in a folder that nobody else can read."""
    import numpy as np
    from PIL import Image

    with tempfile.TemporaryDirectory(prefix="nexus-") as folder:
        file = Path(folder) / "screen.png"
        _by_the_mac(file)
        with Image.open(file) as drawn:
            return np.asarray(drawn.convert("RGB"), dtype=np.uint8)[:, :, ::-1]


class Reader(Protocol):
    def read(self, picture: Any, words: bool = False) -> list[Line]:
        """What is written in it, line by line, or word by word."""


class RapidReader:
    """RapidOCR with its bundled models: it works offline and needs no graphics card."""

    # A picture is read as large as it is. Left to itself, RapidOCR makes the part around one button as high as a screen
    # first, and reads for three seconds what it reads as well in a tenth of one. Nothing on a screen stands on its head.
    _ASKED: ClassVar[dict[str, Any]] = {
        "Global.log_level": "critical",
        "Global.use_cls": False,
        "Det.limit_type": "max",
        "Det.limit_side_len": 2560,
    }

    def __init__(self) -> None:
        self._engine: Any = None

    def read(self, picture: Any, words: bool = False) -> list[Line]:
        if self._engine is None:
            try:
                from rapidocr import RapidOCR
            except ImportError as error:
                raise VisionError("Screen reading is not installed.") from error
            # All cores for this would leave none for whatever is on the screen.
            threads = {"EngineConfig.onnxruntime.intra_op_num_threads": hardware.hands()}
            self._engine = RapidOCR(params={**self._ASKED, **threads})
        found = self._engine(picture, return_word_box=words)
        if not found.txts:
            return []
        if words:
            return [_line(box, text, sure) for line in found.word_results for text, sure, box in line if box]
        return [_line(box, text, sure) for box, text, sure in zip(found.boxes, found.txts, found.scores, strict=True)]


def _line(box: Any, text: str, sure: float) -> Line:
    xs, ys = [int(point[0]) for point in box], [int(point[1]) for point in box]
    return Line(text, min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys), float(sure))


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
            raise VisionError("Screen reading is off. Turn it on in Settings.")
        self._bus.publish("vision.capture", {"active": True})
        try:
            picture, window = await asyncio.to_thread(self._camera.capture)
            lines = await asyncio.to_thread(self._reader.read, picture)
        finally:
            self._bus.publish("vision.capture", {"active": False})
        height, width = picture.shape[:2]
        return ScreenReading(_in_order(lines), window, lines, width, height)

    async def look(self, hands: "Hands", window: int, hidden: "Iterable[Control]" = ()) -> Look:
        """A picture of this window for a model that can see. What is `hidden` is black in it."""
        if not self._settings.current.vision:
            raise VisionError("Screen reading is off. Turn it on in Settings.")
        self._bus.publish("vision.capture", {"active": True})
        try:
            return await asyncio.to_thread(_look, hands, window, tuple(hidden))
        finally:
            self._bus.publish("vision.capture", {"active": False})

    def words_at(self, drawn: "Drawn", at: tuple[int, int]) -> str:
        """What is written at this place of a window that does not say it. It is read from the part around it."""
        part = drawn.around(at, 260, 52)
        if min(part.points.shape[:2]) < 8:
            return ""
        try:
            words = self._reader.read(part.points, words=True)
        except VisionError:
            return ""
        return _label(words, at[0] - part.left, at[1] - part.top)


def _label(words: list[Line], x: int, y: int) -> str:
    """The words at this point, with those beside them that belong to them. Two buttons in a row are read as one line, and
    “Buy now” on a wide one as two: so it is put together from single words, by the space between them."""

    def away(word: Line) -> tuple[int, int]:
        aside = max(word.left - x, x - word.left - word.width, 0)
        return aside, max(word.top - y, y - word.top - word.height, 0)

    near = [word for word in words if away(word)[0] <= 24 and away(word)[1] <= 16]
    if not near:
        return ""
    kept = [min(near, key=lambda word: sum(away(word)))]
    while found := next((word for word in words if word not in kept and any(_beside(word, one) for one in kept)), None):
        kept.append(found)
    return " ".join(_in_order(kept).split())


def _beside(one: Line, other: Line) -> bool:
    """Whether two words are of one label: next to each other in a row, or right above one another."""
    high = max(one.height, other.height)
    aside = max(one.left - other.left - other.width, other.left - one.left - one.width)
    apart = max(one.top - other.top - other.height, other.top - one.top - one.height)
    return (apart < -0.4 * min(one.height, other.height) and aside <= 0.6 * high) or (apart <= 0.4 * high and aside < 0)


def _look(hands: "Hands", window: int, hidden: "tuple[Control, ...]") -> Look:
    drawn = hands.picture(window)
    if drawn is None:
        # One that is minimised or lies behind others may show nothing, and is needed in front in any case.
        hands.show(window, "focus")
        drawn = hands.picture(window)
    if drawn is None:
        raise VisionError("This window gives no picture of itself.")
    for one in hidden:
        top, left = one.top - drawn.top, one.left - drawn.left
        drawn.points[max(0, top) : max(0, top + one.height), max(0, left) : max(0, left + one.width)] = 0
    return for_a_model(drawn)


def for_a_model(drawn: "Drawn") -> Look:
    """The picture as it goes to a model: no larger than each of them takes it, and in few bytes."""
    try:
        from PIL import Image
    except ImportError as error:
        raise VisionError("Pictures of the screen are not installed.") from error

    points = drawn.points
    height, width = points.shape[:2]
    scale = _how_much_smaller(width, height)
    size = max(1, int(width / scale)), max(1, int(height / scale))
    picture = Image.fromarray(points[:, :, ::-1].copy())
    if scale > 1:
        picture = picture.resize(size, Image.Resampling.LANCZOS)
    written = io.BytesIO()
    picture.save(written, _FORMAT, quality=_QUALITY, method=2)
    return Look(base64.b64encode(written.getvalue()).decode(), _KIND, *size, drawn, scale)


def _how_much_smaller(width: int, height: int) -> float:
    """By what a picture is divided so that every model takes it as it is. One that is small stays as it is."""
    scale = max(1.0, max(width, height) / _SIDE)
    while math.ceil(width / scale / _SQUARE) * math.ceil(height / scale / _SQUARE) > _SQUARES:
        scale *= 1.005
    return scale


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
