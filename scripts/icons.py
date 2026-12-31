"""Draws the icon of NEXUS, its core in a ring, for every place that shows it.

    pip install pillow
    python scripts/icons.py        # needs rsvg-convert, from librsvg

There is room for the whole net of the core from 64 pixels up. Below that six arms stand for it, and below 32 pixels only
the ring and the light in the middle are left, which is also what the icon near the clock is made of.
"""

import io
import itertools
import math
import subprocess
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent.parent
ICONS, WINDOW, PHONE = HERE / "desktop/src-tauri/icons", HERE / "desktop/public", HERE / "backend/nexus/phone/page"
CYAN, ICE, GOLD, GREY, CORAL = "#41e4f4", "#d9fbff", "#ffc56b", "#8fa6b3", "#ff7a66"

PAINT = f"""<radialGradient id="night" cx=".5" cy=".36" r=".78"><stop offset="0" stop-color="#14303b"/>\
<stop offset=".55" stop-color="#0a171d"/><stop offset="1" stop-color="#04090c"/></radialGradient>
<linearGradient id="rim" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#7fefff" stop-opacity=".75"/>\
<stop offset=".45" stop-color="#2b6d7c" stop-opacity=".35"/><stop offset="1" stop-color="#16333c" stop-opacity=".5"/>\
</linearGradient>
<radialGradient id="light"><stop offset="0" stop-color="#fff"/><stop offset=".34" stop-color="#e4fcff"/>\
<stop offset=".62" stop-color="{CYAN}"/><stop offset="1" stop-color="{CYAN}" stop-opacity="0"/></radialGradient>
<radialGradient id="halo"><stop offset="0" stop-color="{CYAN}" stop-opacity=".62"/>\
<stop offset=".45" stop-color="{CYAN}" stop-opacity=".2"/><stop offset="1" stop-color="{CYAN}" stop-opacity="0"/>\
</radialGradient>
<filter id="soft" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation="9"/></filter>"""
DISC = (
    '<circle cx="512" cy="512" r="484" fill="url(#night)"/>'
    '<circle cx="512" cy="512" r="478" fill="none" stroke="url(#rim)" stroke-width="12"/>'
)
# On a Mac every icon is a square with round corners, of this size. From macOS 26 on one of another shape is made smaller
# and put on a grey plate.
PLATE = (
    '<rect x="100" y="100" width="824" height="824" rx="186" fill="url(#night)"/>'
    '<rect x="106" y="106" width="812" height="812" rx="180" fill="none" stroke="url(#rim)" stroke-width="12"/>'
)
Point = tuple[float, float, float]


def drawing(*parts: str) -> str:
    body = "\n".join(parts)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024"><defs>{PAINT}</defs>\n{body}</svg>\n'


def circle(radius: float, fill: str, more: str = "", at: tuple[float, float] = (512, 512)) -> str:
    return f'<circle cx="{at[0]:.0f}" cy="{at[1]:.0f}" r="{radius:.1f}" fill="{fill}"{more}/>'


def on(radius: float, degrees: float) -> tuple[float, float]:
    """A point on a circle around the middle. 0 is up."""
    turned = math.radians(degrees - 90)
    return 512 + radius * math.cos(turned), 512 + radius * math.sin(turned)


def arc(radius: float, begin: float, end: float, width: float, tone: str, more: str = "") -> str:
    (x1, y1), (x2, y2) = on(radius, begin), on(radius, end)
    path = f"M{x1:.0f} {y1:.0f}A{radius} {radius} 0 {int(end - begin > 180)} 1 {x2:.0f} {y2:.0f}"
    return f'<path d="{path}" fill="none" stroke="{tone}" stroke-width="{width}"{more}/>'


def ring(radius: float, width: float, gap: float, tick: float, tone: str = CYAN, mark: str = GOLD) -> str:
    """Two halves, and a mark above and below between them. `gap` and `tick` are degrees to each side."""
    halves = [arc(radius, side + gap, side + 180 - gap, width, tone) for side in (0, 180)]
    return "".join(halves + [arc(radius, side - tick, side + tick, width, mark) for side in (0, 180)])


def net() -> tuple[list[Point], list[tuple[int, int]]]:
    """A ball of 42 points, the corners of an icosahedron and the middles of its edges, and the lines between neighbours."""
    gold = (1 + 5**0.5) / 2
    flat = [(0, one, other * gold) for one in (-1, 1) for other in (-1, 1)]
    corners = [(point[turn], point[turn - 1], point[turn - 2]) for turn in range(3) for point in flat]
    middles = [
        ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2)
        for a, b in itertools.combinations(corners, 2)
        if math.dist(a, b) < 2.1
    ]
    points = [(x / size, y / size, z / size) for x, y, z in corners + middles if (size := math.hypot(x, y, z))]
    return points, [(a, b) for a, b in itertools.combinations(range(42), 2) if math.dist(points[a], points[b]) < 0.7]


def turned(point: Point) -> Point:
    x, y, z = point
    y, z = y * math.cos(0.42) - z * math.sin(0.42), y * math.sin(0.42) + z * math.cos(0.42)
    x, z = x * math.cos(0.55) + z * math.sin(0.55), -x * math.sin(0.55) + z * math.cos(0.55)
    return x * math.cos(0.2) - y * math.sin(0.2), x * math.sin(0.2) + y * math.cos(0.2), z


def core() -> str:
    """The net, with what is behind it fainter than what is in front."""
    points, lines = net()
    seen = [turned(point) for point in points]
    parts = []
    for a, b in sorted(lines, key=lambda line: seen[line[0]][2] + seen[line[1]][2]):
        (x1, y1, z1), (x2, y2, z2) = seen[a], seen[b]
        front = ((z1 + z2) / 2 + 1) / 2
        ends = (
            f'x1="{512 + 292 * x1:.0f}" y1="{512 + 292 * y1:.0f}" x2="{512 + 292 * x2:.0f}" y2="{512 + 292 * y2:.0f}"'
        )
        shade = f'stroke-opacity="{0.12 + 0.8 * front**1.6:.2f}" stroke-width="{10 * (0.45 + 0.75 * front):.1f}"'
        parts.append(f'<line {ends} stroke="{CYAN}" {shade} stroke-linecap="round"/>')
    for x, y, z in seen:
        if (front := (z + 1) / 2) > 0.45:
            faint = f' fill-opacity="{front:.2f}"'
            parts.append(circle(15 * (0.4 + front * 0.8), ICE, faint, (512 + 292 * x, 512 + 292 * y)))
    return "".join(parts)


def whole() -> str:
    glow = ' filter="url(#soft)" stroke-opacity=".55"'
    shine = [arc(416, side + 14, side + 166, 34, CYAN, glow) for side in (0, 180)]
    inner = [arc(362, side + 40, side + 118, 9, ICE, ' stroke-opacity=".7"') for side in (0, 180)]
    lamp = circle(185, "url(#light)") + circle(60, "#fff", ' filter="url(#soft)"')
    return "".join([circle(450, "url(#halo)"), *shine, ring(416, 34, 14, 8), *inner, core(), lamp])


def small() -> str:
    arms = ""
    for x, y in (on(262, degrees) for degrees in range(0, 360, 60)):
        arms += f'<path d="M512 512L{x:.0f} {y:.0f}" stroke="{CYAN}" stroke-width="44" stroke-linecap="round"/>'
        arms += circle(40, ICE, at=(x, y))
    lamp = circle(225, "url(#light)") + circle(84, "#fff", ' filter="url(#soft)"')
    return circle(440, "url(#halo)") + ring(388, 70, 24, 6) + arms + lamp


def tiny(tone: str = CYAN, mark: str = GOLD, heart: str = circle(300, "url(#light)")) -> str:
    return ring(378, 104, 26, 9, tone, mark) + heart


TRAY = {
    # Waiting for its name, listening, without a microphone that works, and with the microphone off.
    "rests": tiny("#2ba6b5", "#2ba6b5", circle(150, CYAN)),
    "listens": tiny(heart=circle(210, "#fff")),
    "deaf": tiny(GREY, GREY, circle(160, CORAL)),
    "off": tiny(GREY, GREY, circle(130, "none", f' stroke="{GREY}" stroke-width="64"')),
}


def picture(svg: str, size: int) -> Image.Image:
    made = subprocess.run(["rsvg-convert", "-w", str(size), "-h", str(size)], input=svg.encode(), capture_output=True)
    made.check_returncode()
    return Image.open(io.BytesIO(made.stdout)).convert("RGBA")


def drawn_for(size: int) -> str:
    return whole() if size >= 64 else small() if size >= 32 else tiny()


def fitting(size: int) -> Image.Image:
    return picture(drawing(DISC, drawn_for(size)), size)


def for_a_mac(size: int) -> Image.Image:
    return picture(drawing(PLATE, f'<g transform="translate(92 92) scale(.82)">{drawn_for(size)}</g>'), size)


def main() -> None:
    large, little = drawing(DISC, whole()), drawing(DISC, small())
    (ICONS / "icon.svg").write_text(large, encoding="utf-8")
    for place in (WINDOW / "nexus.svg", PHONE / "icon.svg"):
        place.write_text(little, encoding="utf-8")
    for name, size in {"32x32": 32, "128x128": 128, "128x128@2x": 256, "icon": 512}.items():
        fitting(size).save(ICONS / f"{name}.png", optimize=True)
    windows = [fitting(size) for size in (256, 128, 64, 48, 40, 32, 24, 20, 16)]
    windows[0].save(ICONS / "icon.ico", sizes=[each.size for each in windows], append_images=windows[1:])
    apple = [for_a_mac(size) for size in (1024, 512, 256, 128, 64, 32, 16)]
    apple[0].save(ICONS / "icon.icns", append_images=apple[1:])
    for name, state in TRAY.items():
        picture(drawing(DISC, state), 64).save(ICONS / f"tray-{name}.png", optimize=True)
    # A phone cuts its own shape out of a full square, and Android may keep no more than the middle four fifths.
    square = f'<path d="M0 0H1024V1024H0z" fill="url(#night)"/><g transform="translate(51 51) scale(.9)">{whole()}</g>'
    for size in (180, 512):
        picture(drawing(square), size).convert("RGB").save(PHONE / f"icon-{size}.png", optimize=True)


if __name__ == "__main__":
    main()
