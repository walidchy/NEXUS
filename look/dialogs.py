"""How the panels of a Mac for saving and opening a file describe themselves. It prints everything, and stops at nothing."""
import sys
sys.argv = [sys.argv[0], sys.argv[1], "nothing"]
sys.path.insert(0, "look")
from hands import *  # noqa: F403
PART = ""

def shows(name, w, deep=True):
    from nexus.infrastructure.hands import macos as m
    shot(name); time.sleep(0.3); element = hands._element(w.id); sheet = next((one for one in m._get(element, "AXChildren") or () if m._get(one, "AXRole") == "AXSheet"), None)
    print("    sheet:", sheet is not None); raw(sheet or element); print("    -- read"); told(hands.look(w.id), 60)

def dialogs_step(name):
    def run(work):
        began = time.monotonic()
        try:
            print(f"\n=== {name}", flush=True); print(f"    -> {work()!r}  ({time.monotonic() - began:.2f} s)", flush=True)
        except Exception as error:
            print(f"    !! {type(error).__name__}: {error}  ({time.monotonic() - began:.2f} s)", flush=True); traceback.print_exc()
    return run

target = OUT / "Letters"; target.mkdir(exist_ok=True)

@dialogs_step("a new letter")
def _():
    subprocess.run(["open", "-a", "TextEdit"]); time.sleep(4); quartz(); w = the("TextEdit"); told(hands.look(w.id), 40); shot("new"); return w

@dialogs_step("something is written, and Command S")
def _():
    w = the("TextEdit"); field = next(c for c in hands.look(w.id) if c.long); hands.fill(w.id, "milk\neggs", field); hands.keys(w.id, "ctrl+s"); time.sleep(2.5); quartz(); shows("save", w)

@dialogs_step("the way to a folder")
def _():
    w = the("TextEdit"); hands._tap(5, Quartz.kCGEventFlagMaskCommand | Quartz.kCGEventFlagMaskShift); time.sleep(1.5); quartz(); shows("goto", w); hands._type(str(target)); time.sleep(1.5); shot("goto-typed"); told(hands.look(w.id), 40)
    hands._tap(36); time.sleep(1.5); shows("goto-done", w)

@dialogs_step("its name, and Save")
def _():
    w = the("TextEdit"); name = next(c for c in hands.look(w.id) if c.role == "edit"); print("   ", name); hands.fill(w.id, "shopping list.txt", name); time.sleep(0.6); shot("named"); told(hands.look(w.id), 40)
    ok = next(c for c in hands.look(w.id) if c.key == "OKButton" or c.name == "Save"); print("   ", ok); hands.press(w.id, ok); time.sleep(2); shot("saved"); print("   ", list(target.iterdir())); quartz(); shows("after", w); return windows()

@dialogs_step("the same with the whole path as the name")
def _():
    w = the("TextEdit"); hands.keys(w.id, "ctrl+n"); time.sleep(2); w = the("TextEdit"); field = next(c for c in hands.look(w.id) if c.long); hands.fill(w.id, "bread", field); hands.keys(w.id, "ctrl+s"); time.sleep(2)
    name = next(c for c in hands.look(w.id) if c.role == "edit"); hands.fill(w.id, str(target / "second.txt"), name); time.sleep(1.5); quartz(); shows("path", w); hands._tap(36); time.sleep(1.5); shows("path-return", w); hands._tap(36); time.sleep(1.5); shot("path-again"); return list(target.iterdir())

@dialogs_step("the panel for opening")
def _():
    hands._tap(53); time.sleep(0.5); w = the("TextEdit"); hands.keys(w.id, "ctrl+o"); time.sleep(2.5); quartz(); print("   ", windows())
    for one in hands.windows():
        if one.app == "textedit": print("  ==", one); shows("open", one)

@dialogs_step("a file is named in it")
def _():
    hands._tap(5, Quartz.kCGEventFlagMaskCommand | Quartz.kCGEventFlagMaskShift); time.sleep(1.5); hands._type(str(target / "shopping list.txt")); time.sleep(1.2); hands._tap(36); time.sleep(1.5); shot("open-chosen"); quartz()
    for one in hands.windows():
        if one.app == "textedit": print("  ==", one); told(hands.look(one.id), 40)
    hands._tap(36); time.sleep(2); shot("opened"); return windows()

@dialogs_step("a window that is not saved is closed")
def _():
    w = the("TextEdit"); field = next(c for c in hands.look(w.id) if c.long); hands.fill(w.id, "more", field, after=True); hands.keys(w.id, "ctrl+n"); time.sleep(1.5); w = the("TextEdit"); field = next(c for c in hands.look(w.id) if c.long); hands.fill(w.id, "unsaved", field)
    hands.close(w.id); time.sleep(2); quartz(); shows("ask", w); return windows()
