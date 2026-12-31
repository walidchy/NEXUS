"""Whether the small window takes a click where it is drawn, and lets it through where it is empty."""
import subprocess, sys, time
from pathlib import Path
sys.path.insert(0, "scripts/macos")
import AppKit, Quartz
import check_install as c
OUT = Path("out"); OUT.mkdir(exist_ok=True)
def shot(name): subprocess.run(["screencapture", "-x", str(OUT / f"{name}.png")])
def every():
    kinds = Quartz.kCGWindowListOptionOnScreenOnly
    return {one["kCGWindowNumber"]: (one["kCGWindowOwnerName"], one["kCGWindowLayer"], tuple(int(one["kCGWindowBounds"][k]) for k in ("X", "Y", "Width", "Height")), one.get("kCGWindowAlpha")) for one in Quartz.CGWindowListCopyWindowInfo(kinds, 0)}
def move(x, y):
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, Quartz.CGEventCreateMouseEvent(None, Quartz.kCGEventMouseMoved, (x, y), 0)); time.sleep(0.35)
def click(x, y):
    move(x, y)
    for kind in (Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp):
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, Quartz.CGEventCreateMouseEvent(None, kind, (x, y), Quartz.kCGMouseButtonLeft)); time.sleep(0.08)
def at(x, y):
    high = AppKit.NSScreen.screens()[0].frame().size.height; mouse = AppKit.NSEvent.mouseLocation()
    number = AppKit.NSWindow.windowNumberAtPoint_belowWindowWithWindowNumber_(AppKit.NSMakePoint(x, high - y), 0)
    return f"mouse {int(mouse.x)},{int(high - mouse.y)}; at {int(x)},{int(y)} is {number} {every().get(number)}"
def typed(words):
    for letter in words:
        for down in (True, False):
            event = Quartz.CGEventCreateKeyboardEvent(None, 0, down); Quartz.CGEventKeyboardSetUnicodeString(event, 1, letter); Quartz.CGEventSetFlags(event, 0); Quartz.CGEventPost(Quartz.kCGHIDEventTap, event); time.sleep(0.02)

for one in [*c.named(c.WINDOW), *c.named(c.SERVICE)]: one.kill()
time.sleep(2)
print("before NEXUS"); print("  the desktop:", at(300, 400)); print("  the Dock:", at(512, 740)); print("  the bar:", at(300, 10))
subprocess.run(["open", "-a", "TextEdit", "/etc/hosts"], check=True); time.sleep(5); print("  a window of TextEdit:", [v for v in every().values() if v[0] == "TextEdit"])
subprocess.run(["open", "-a", str(c.APPLICATION), "--args", "--hidden"], check=True)
c.until(c.port, 90, "It never listened"); time.sleep(4)
c.press(c.SPACE); time.sleep(4); shot("small")
print("all windows:"); [print("   ", number, what) for number, what in every().items()]
small = c.windows()[0]; print("small", small)
middle = small["X"] + small["Width"] / 2
for down in (0.1, 0.5, 0.8, 0.88, 0.9, 0.92, 0.94, 0.95, 0.96, 0.98, 0.99):
    y = small["Y"] + small["Height"] * down; move(middle, y); print(f"  {down:.2f}: {at(middle, y)}")
typed("what time is it"); time.sleep(1); shot("written")
right = small["X"] + small["Width"] - 35 - 0
from_below = small["Y"] + small["Height"] - 32
for x in (right,): print("  the arrow:", x, from_below); click(x, from_below)
time.sleep(4); shot("after the arrow")
print("after the click on the arrow", c.windows())
# The empty part: what is below takes the click.
click(middle, small["Y"] + 40); time.sleep(1.5); shot("after the empty part")
print("in front:", AppKit.NSWorkspace.sharedWorkspace().frontmostApplication().localizedName(), c.windows())
