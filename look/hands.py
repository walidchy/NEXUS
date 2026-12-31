"""What the hands for a Mac make of real programs. It prints everything, and stops at nothing."""
import faulthandler, subprocess, sys, time, traceback
from pathlib import Path

faulthandler.dump_traceback_later(45, repeat=True)
PART = sys.argv[2] if len(sys.argv) > 2 else ""

sys.path.insert(0, "backend")
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)

from ApplicationServices import AXIsProcessTrusted
import Quartz
print("trusted:", AXIsProcessTrusted(), " screen:", Quartz.CGPreflightScreenCaptureAccess())

from nexus.infrastructure.hands.macos import MacHands
from nexus.infrastructure.hosts.macos import MacHost
from nexus.infrastructure.hands.base import find_control, CLICKABLE, WRITABLE

hands, host = MacHands(), MacHost()

def step(name, part=""):
    def run(work):
        if PART and part != PART: return
        began = time.monotonic()
        try:
            print(f"\n=== {name}", flush=True); said = work()
            print(f"    -> {said!r}  ({time.monotonic() - began:.2f} s)", flush=True)
        except Exception as error:
            print(f"    !! {type(error).__name__}: {error}  ({time.monotonic() - began:.2f} s)", flush=True); traceback.print_exc()
    return run

def shot(name): subprocess.run(["screencapture", "-x", str(OUT / f"{name}.png")])
def windows(): return [(w.id, w.app, w.title) for w in hands.windows()]
def the(app):
    for _ in range(60):
        found = [w for w in hands.windows() if w.app == app.casefold()]
        if found: return found[0]
        time.sleep(0.25)
    raise RuntimeError(f"{app} has no window: {windows()}")
def told(controls, most=70):
    for c in controls[:most]:
        print("     ", c.id, c.role, repr(c.name[:60]), f"{c.left},{c.top} {c.width}x{c.height}", repr(c.value[:60]) if c.value else "", c.state, "beyond" if c.beyond else "", "off" if not c.enabled else "", "long" if c.long else "", c.key[:30])
    return len(controls)

def raw(element, deep=0, most=[0]):
    from nexus.infrastructure.hands import macos as m
    if deep == 0: most[0] = 0
    most[0] += 1
    if most[0] > 260 or deep > 14: return
    told = m._tell(element); area = m._area(told)
    failed, actions = m.AXUIElementCopyActionNames(element, None)
    print("     ", "  " * deep, told.get("AXRole"), told.get("AXSubrole") or "", {k[2:]: str(v)[:50] for k, v in told.items() if k in ("AXTitle", "AXDescription", "AXValue", "AXHelp", "AXIdentifier", "AXSelected")}, tuple(int(x) for x in area) if area else None, [a[2:] for a in actions or ()])
    for child in told.get("AXVisibleRows") or told.get("AXChildren") or (): raw(child, deep + 1)

def quartz():
    import Quartz
    for one in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, 0):
        print("      Q", one["kCGWindowNumber"], one["kCGWindowOwnerName"], repr(one.get("kCGWindowName")), one["kCGWindowLayer"], dict(one["kCGWindowBounds"]), one.get("kCGWindowAlpha"))

@step("programs", "base")
def _():
    found = host.applications()
    print("   ", [(a.name, a.file, a.package) for a in found][:90]); return len(found)

@step("the path of the shell", "base")
def _():
    import os; time.sleep(3); return os.environ["PATH"]

@step("windows now", "base")
def _(): return windows()

@step("TextEdit opens", "textedit")
def _():
    file = OUT / "letter.txt"; file.write_text("Dear Sara,\n")
    subprocess.run(["open", "-a", "TextEdit", str(file)]); w = the("TextEdit"); time.sleep(1); shot("textedit"); return w

@step("TextEdit is read", "textedit")
def _(): return told(hands.look(the("TextEdit").id))

@step("TextEdit is written to", "textedit")
def _():
    w = the("TextEdit"); field = next(c for c in hands.look(w.id) if c.role in WRITABLE)
    hands.fill(w.id, "Thursday is fine. Ça va très bien, à jeudi.\nSee you!", field, after=True); time.sleep(0.5); shot("written")
    return next(c for c in hands.look(w.id) if c.role in WRITABLE).value

@step("TextEdit keeps it", "textedit")
def _():
    w = the("TextEdit"); hands.keys(w.id, "ctrl+s"); time.sleep(1); return (OUT / "letter.txt").read_text()

@step("a menu of TextEdit", "textedit")
def _():
    w = the("TextEdit"); menu = find_control(hands.look(w.id), "Format", frozenset({"menuitem"})); hands.press(w.id, menu); time.sleep(0.5); shot("menu")
    n = told([c for c in hands.look(w.id) if c.role == "menuitem"]); hands.keys(w.id, "esc"); return n

@step("a picture of TextEdit", "textedit")
def _():
    from PIL import Image
    drawn = hands.picture(the("TextEdit").id); Image.fromarray(drawn.points[:, :, ::-1]).save(OUT / "picture.png"); return drawn.points.shape, drawn.left, drawn.top, drawn.frame

@step("TextEdit is closed", "textedit")
def _():
    hands.close(the("TextEdit").id); time.sleep(1.5); return windows()

@step("Calculator", "calculator")
def _():
    subprocess.run(["open", "-a", "Calculator"]); w = the("Calculator"); time.sleep(1); told(hands.look(w.id))
    for name in ("7", "Multiply", "6", "Equals"):
        hands.press(w.id, find_control(hands.look(w.id), name, CLICKABLE)); time.sleep(0.2)
    shot("calculator"); return [c.name for c in hands.look(w.id) if c.role == "text"]

@step("Calculator by mouse", "calculator")
def _():
    w = the("Calculator"); eight = find_control(hands.look(w.id), "8", CLICKABLE); hands.point(w.id, "click", eight.center); time.sleep(0.4)
    print("    beneath:", [(c.role, c.name) for c in hands.beneath(w.id, eight.center)]); shot("calculator2"); return [c.name for c in hands.look(w.id) if c.role == "text"]

PAGE = """<!doctype html><title>Order - Shop</title><body style="font:18px sans-serif">
<h1>Your order</h1><p>Two cups of tea.</p>
<label>Full name <input id=name></label><br><label>Note <textarea id=note rows=4></textarea></label><br>
<label><input type=checkbox id=gift> As a gift</label><br><label>Size <select id=size><option>Small<option>Large</select></label><br>
<button onclick="document.title='Kept '+document.getElementById('name').value+' '+document.getElementById('note').value+' '+document.getElementById('gift').checked+' '+document.getElementById('size').value+' - Shop'">Keep</button>
<a href="#more">More about tea</a><input type=password aria-label=Password><div style="height:1800px"></div><button>Far down</button>"""
page = OUT / "order.html"; page.write_text(PAGE)

for app, file in (("Safari", "Safari"), ("Google Chrome", "Google Chrome"), ("Firefox", "firefox"), ("Microsoft Edge", "Microsoft Edge")):
    @step(f"{app} opens a page", app)
    def _():
        if app == "Firefox":
            profile = OUT / "firefox"; profile.mkdir(exist_ok=True)
            (profile / "user.js").write_text('user_pref("browser.preonboarding.enabled", false);\nuser_pref("browser.aboutwelcome.enabled", false);\nuser_pref("datareporting.policy.dataSubmissionEnabled", false);\nuser_pref("browser.shell.checkDefaultBrowser", false);\n')
            subprocess.run(["open", "-a", app, "--args", "-profile", str(profile), "-no-remote"], timeout=40); time.sleep(8)
        print("    open", flush=True); subprocess.run(["open", "-a", app, str(page)], timeout=40)
        print("    opened", flush=True); w = the(file); print("    there", w, flush=True); ends = time.monotonic() + 25
        while time.monotonic() < ends and not any(c.name == "Keep" for c in hands.look(w.id)): time.sleep(0.5)
        shot(app); return windows()

    @step(f"{app} is read", app)
    def _(): return told(hands.look(the(file).id), 120)

    @step(f"{app}: the form", app)
    def _():
        w = the(file)
        def one(name, roles): return find_control(hands.look(w.id), name, roles)
        hands.fill(w.id, "Walid", one("Full name", WRITABLE)); hands.fill(w.id, "Two lines\nof it", one("Note", WRITABLE))
        print("    password:", [(c.name, c.password) for c in hands.look(w.id) if c.password], flush=True)
        hands.press(w.id, one("As a gift", CLICKABLE)); hands.fill(w.id, "Large", one("Size", frozenset({"combobox"})))
        shot(app + "-form"); hands.press(w.id, one("Keep", CLICKABLE)); time.sleep(0.7); shot(app + "-kept"); return windows()

    @step(f"{app}: far down", app)
    def _():
        w = the(file); far = find_control(hands.look(w.id), "Far down", CLICKABLE); print("   ", far); hands.press(w.id, far); hands.scroll(w.id, 1); time.sleep(0.5); shot(app + "-down"); return True

    @step(f"{app}: back", app)
    def _():
        w = the(file); link = find_control(hands.look(w.id), "More about tea", CLICKABLE); hands.press(w.id, link); time.sleep(0.7)
        def where(): return next((c.value for c in hands.look(w.id) if c.role == "edit" and "order.html" in c.value), "")
        there = where(); hands.keys(w.id, "alt+left"); time.sleep(0.8); back = where(); hands.keys(w.id, "alt+right"); time.sleep(0.8); return there, back, where()

    @step(f"{app}: tabs", app)
    def _():
        w = the(file); hands.keys(w.id, "ctrl+t"); time.sleep(1.5); n = [(c.name, c.state) for c in hands.controls(w.id) if c.role == "tab"]; hands.keys(w.id, "ctrl+w"); time.sleep(1); return n, windows()

    @step(f"{app} is closed", app)
    def _():
        hands.close(the(file).id); time.sleep(2); return windows()

@step("the sound", "base")
def _():
    import asyncio
    return asyncio.run(host.set_volume("set", 40)), asyncio.run(host.set_volume("up", 10))


@step("the Finder", "finder")
def _():
    folder = OUT / "Papers"; folder.mkdir(exist_ok=True); (folder / "plan.txt").write_text("x"); (folder / "tea.txt").write_text("y")
    subprocess.run(["open", str(folder)], timeout=20); w = the("Finder"); time.sleep(1.5); shot("finder")
    told([c for c in hands.look(w.id) if c.role == "listitem"]); plan = find_control(hands.look(w.id), "plan.txt", CLICKABLE); hands.press(w.id, plan); time.sleep(0.5); shot("finder-chosen")
    print("    chosen:", [(c.name, c.state) for c in hands.look(w.id) if c.role == "listitem"]); hands.keys(w.id, "ctrl+o"); time.sleep(3); shot("finder-opened"); print("   ", windows())
    w = the("Finder"); tea = find_control(hands.look(w.id), "tea.txt", CLICKABLE); hands.point(w.id, "double", tea.center); time.sleep(3); shot("finder-double"); print("   ", windows()); return hands.active(w.id)

@step("System Settings", "settings")
def _():
    subprocess.run(["open", "-a", "System Settings"], timeout=20); time.sleep(6); shot("settings"); quartz(); print("   ", windows(), flush=True)
    w = the("System Settings"); told(hands.look(w.id), 12)
    for page in ("Appearance", "Privacy & Security"):
        row = find_control(hands.look(w.id), page, frozenset({"treeitem"})); print("   ", row); hands.press(w.id, row); time.sleep(2.5); shot("settings-" + page.split()[0]); print("   ", hands.active(w.id), windows())
        told([c for c in hands.look(w.id) if c.left > 370 and c.role != "menuitem"], 60)
    return w

@step("Notes", "notes")
def _():
    subprocess.run(["open", "-a", "Notes"], timeout=20); w = the("Notes"); time.sleep(4); shot("notes"); return told(hands.look(w.id), 80)

print("\nwindows at the end:", windows())
