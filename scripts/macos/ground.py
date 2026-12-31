"""Draws what lies behind the two icons when the image for a Mac is opened.

    pip install pillow numpy
    python scripts/macos/ground.py        # needs `npm ci` in desktop, for the typeface

It says the one thing that nobody can guess: how NEXUS is allowed at its first start. The Finder writes the names of the
icons over it, black in the light look of macOS and perhaps white in the dark one, so each lies on a tone that is as far
from black as from white.
"""

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parents[2]
FONT = HERE / "desktop/node_modules/@fontsource-variable/archivo/files/archivo-latin-wght-normal.woff2"
OUT = HERE / "desktop/src-tauri/macos/image.tiff"
# The window that `tauri.macos.conf.json` asks for, without its title. The icons stand in it at these places.
WIDE, HIGH = 660, 392
ICONS, NAMES = ((180, 118), (480, 118)), (80, 118)
VOID, SLAB, LINE, INK, SOFT = "#05060d", "#12162a", "#2b3150", "#eceefb", "#abb2d2"
ACCENT, BETWEEN = "#b9b3ff", "#6f7596"
# So many points are drawn for one that is shown.
FINE = 8
# A word between two stars is the name of a button or of a page, and stands out.
TOLD = (
    (
        "The first time, macOS stops it",
        "No account at Apple stands behind NEXUS. Choose *Done*, and not Move to Trash. Then open *System Settings*, "
        "*Privacy & Security*, go down to its end, and press *Open Anyway*, there and in the question that follows.",
    ),
    (
        "La première fois, macOS l’arrête",
        "Aucun compte chez Apple n’est derrière NEXUS. Choisissez *Terminé*, et pas Placer dans la corbeille. Puis, "
        "dans *Réglages Système*, *Confidentialité et sécurité*, tout en bas, cliquez sur *Ouvrir quand même*, là et "
        "dans la question qui suit.",
    ),
)


def font(size: float, weight: int) -> ImageFont.FreeTypeFont:
    face = ImageFont.truetype(str(FONT), size * FINE)
    face.set_variation_by_axes([weight])
    return face


def colour(tone: str) -> tuple[int, ...]:
    return tuple(int(tone[at : at + 2], 16) for at in (1, 3, 5))


def ground(times: int) -> Image.Image:
    """Light falls on it from above, between the two icons."""
    wide, high = WIDE * times, HIGH * times
    down, across = np.mgrid[0:high, 0:wide]
    far = np.hypot((across - wide / 2) / (wide * 0.62), (down + high * 0.1) / (high * 1.05)).clip(0, 1)[..., None]
    tone = np.array(colour(SLAB)) * (1 - far) + np.array(colour(VOID)) * far
    # A fine pattern between one tone and the next, or their slow change is seen in steps.
    square = np.array([[0]])
    for _ in range(3):
        square = np.block([[4 * square, 4 * square + 2], [4 * square + 3, 4 * square + 1]])
    tone += (square[down % 8, across % 8] / 64 - 0.5)[..., None]
    return Image.fromarray(tone.round().clip(0, 255).astype(np.uint8))


def written(pen: ImageDraw.ImageDraw, text: str, left: float, top: float, width: float) -> None:
    """A paragraph, broken where the next word would go too far."""
    usual, strong = font(12.5, 420), font(12.5, 640)
    x, y, loud = left * FINE, top * FINE, False
    for word in text.split(" "):
        begins, ends = word.startswith("*"), word.rstrip(".,").endswith("*")
        loud = loud or begins
        face, plain = strong if loud else usual, word.replace("*", "")
        if x + pen.textlength(plain, face) > (left + width) * FINE:
            x, y = left * FINE, y + 18 * FINE
        pen.text((x, y), plain, INK if loud else SOFT, face, anchor="ls")
        x += pen.textlength(plain + " ", face)
        loud = loud and not ends


def marks() -> Image.Image:
    """Everything that is drawn over the ground, much larger than it is shown."""
    picture = Image.new("RGBA", (WIDE * FINE, HIGH * FINE), (*colour(SOFT), 0))
    pen = ImageDraw.Draw(picture)

    def line(*places: tuple[float, float], tone: str, width: float) -> None:
        pen.line([(x * FINE, y * FINE) for x, y in places], tone, round(width * FINE), joint="curve")

    for (x, y), name in zip(ICONS, NAMES, strict=True):
        box = [(x - name / 2) * FINE, (y + 72) * FINE, (x + name / 2) * FINE, (y + 96) * FINE]
        pen.rounded_rectangle(box, 12 * FINE, fill=BETWEEN)
    y = ICONS[0][1]
    line((276, y), (383, y), tone=ACCENT, width=1.5)
    line((375, y - 9), (384, y), (375, y + 9), tone=ACCENT, width=1.5)
    line((40, 234), (WIDE - 40, 234), tone=LINE, width=1)
    for left, (heading, text) in zip((40, 346), TOLD, strict=True):
        pen.text((left * FINE, 264 * FINE), heading, INK, font(14, 640), anchor="ls")
        written(pen, text, left, 286, 274)
    return picture


def main() -> None:
    usual, sharp = ground(1), ground(2)
    over = marks()
    for picture in (usual, sharp):
        small = over.resize(picture.size, Image.Resampling.LANCZOS)
        picture.paste(small, mask=small)
    # Two pictures in one file: the second is taken by every screen with fine points.
    sharp.encoderinfo = {"dpi": (144, 144), "compression": "tiff_deflate"}
    usual.save(OUT, save_all=True, append_images=[sharp], dpi=(72, 72), compression="tiff_deflate")
    print(OUT, OUT.stat().st_size)


if __name__ == "__main__":
    main()
