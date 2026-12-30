"""Reading the screen: only when it is allowed and asked, with a visible mark, and offline."""

from typing import Any

import numpy as np
import pytest

from nexus.application.bus import Bus
from nexus.bootstrap import Nexus
from nexus.infrastructure.hands import Drawn
from nexus.infrastructure.vision import Line, RapidReader, ScreenCamera, Vision, _label
from nexus.tools.base import ToolError
from tests.fakes import FakeHands

LINES = ("npm run dev", "Error: connect ECONNREFUSED 127.0.0.1:5432", "Impossible de se connecter à la base de données")


class StillCamera:
    def __init__(self) -> None:
        self.picture, self.taken = np.zeros((240, 1000, 3), dtype=np.uint8), 0

    def capture(self) -> tuple[Any, str | None]:
        self.taken += 1
        return self.picture, "Terminal"


class FixedReader:
    def read(self, picture: Any) -> list[Line]:
        return [Line(text, 40, 60 + index * 34, 400, 20, 0.99) for index, text in enumerate(LINES)]


async def test_nothing_is_captured_while_it_is_off(nexus: Nexus) -> None:
    camera = StillCamera()
    vision = Vision(nexus.settings, Bus(), camera, FixedReader())
    with pytest.raises(ToolError, match="off"):
        await vision.read()
    assert camera.taken == 0


async def test_a_mark_is_shown_for_as_long_as_it_looks(nexus: Nexus) -> None:
    nexus.settings.update({"vision": True})
    bus, camera = Bus(), StillCamera()
    async with bus.subscribe() as events:
        reading = await Vision(nexus.settings, bus, camera, FixedReader()).read()
        seen = [events.get_nowait() for _ in range(events.qsize())]
    assert camera.taken == 1
    assert "ECONNREFUSED" in reading.text
    assert [event.data["active"] for event in seen if event.type == "vision.capture"] == [True, False]


def test_the_window_behind_nexus_is_what_is_read() -> None:
    """Asked into its own window what is on the screen, it read itself, and said that NEXUS was in front."""

    class Behind(FakeHands):
        def picture(self, window: int) -> Drawn:
            return Drawn(np.full((300, 400, 3), window, dtype=np.uint8))

    picture, title = ScreenCamera(Behind()).capture()
    assert (picture.shape, int(picture[0, 0, 0]), title) == ((300, 400, 3), 7, "Draft - Mail")


def test_the_real_reader_reads_a_terminal() -> None:
    pytest.importorskip("rapidocr")
    from PIL import Image, ImageDraw, ImageFont

    picture = Image.new("RGB", (1000, 240), (24, 24, 24))
    pen, font = ImageDraw.Draw(picture), ImageFont.load_default(size=22)
    for index, line in enumerate(LINES):
        pen.text((30, 30 + index * 56), line, (225, 225, 225), font=font)
    text = "\n".join(line.text for line in RapidReader().read(np.asarray(picture)[:, :, ::-1]))
    assert "ECONNREFUSED" in text
    assert "5432" in text
    assert "connecter" in text


# -- what is written at one place ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("at", "said"),
    [
        ((100, 30), "Buy now"),
        ((76, 30), "Buy now"),  # between the two words
        ((20, 30), "Buy now"),  # in the space of the button beside them
        ((170, 30), "Cancel"),
        ((240, 30), ""),
        ((60, 110), "Delete the whole project"),  # a label in two lines
        ((60, 60), ""),
    ],
)
def test_a_label_is_read_whole_and_no_more_than_that(at: tuple[int, int], said: str) -> None:
    words = [
        Line("Buy", 40, 18, 32, 22, 0.9),
        Line("now", 80, 18, 40, 22, 0.9),
        # The next button stands close by.
        Line("Cancel", 150, 20, 50, 20, 0.9),
        Line("Delete", 30, 90, 46, 18, 0.9),
        Line("the", 82, 90, 24, 18, 0.9),
        Line("whole", 30, 112, 40, 18, 0.9),
        Line("project", 76, 112, 50, 18, 0.9),
    ]
    assert _label(words, *at) == said
