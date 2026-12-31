"""How the panels of a Mac for saving and opening a file are used, and whether what is typed arrives as it was given."""
import sys
sys.argv = [sys.argv[0], sys.argv[1], "nothing"]
sys.path.insert(0, "look")
from hands import *  # noqa: F403
from nexus.infrastructure.hands import macos as m
from nexus.tools.window import view

def it(name):
    def run(work):
        began = time.monotonic()
        try:
            print(f"\n=== {name}", flush=True); print(f"    -> {work()!r}  ({time.monotonic() - began:.2f} s)", flush=True)
        except Exception as error:
            print(f"    !! {type(error).__name__}: {error}  ({time.monotonic() - began:.2f} s)", flush=True); traceback.print_exc()
    return run

target = OUT / "Letters"; target.mkdir(exist_ok=True)
WORDS = "wach labas 3lik, teh adn i dont kno. milk\nchno derti lyoum, é à ç خبز"
def page(w): return next(c for c in hands.look(w.id) if c.long)
def files(): return [(f.name, f.read_bytes()[:60]) for f in sorted(target.iterdir()) if f.is_file()]

@it("a new letter, typed as keys")
def _():
    subprocess.run(["open", "-a", "TextEdit"]); time.sleep(4); w = the("TextEdit"); hands.fill(w.id, WORDS, page(w)); time.sleep(1); shot("typed"); said = page(w).value; return said == WORDS, said

@it("the same as chosen text")
def _():
    w = the("TextEdit"); hands.keys(w.id, "ctrl+a"); time.sleep(0.2); field = hands._elements[page(w).id]
    print("    settable:", m._set(field, "AXSelectedText", WORDS)); time.sleep(0.6); shot("chosen"); said = page(w).value; hands._tap(6, Quartz.kCGEventFlagMaskCommand); time.sleep(0.5); undone = page(w).value; return said == WORDS, said, "undone:", undone

@it("it is saved under a whole path")
def _():
    w = the("TextEdit"); print("   ", windows()); hands.keys(w.id, "ctrl+s"); time.sleep(1.5); print("   ", windows()); seen = hands.look(w.id); told(seen, 12); print("    saves:", view.saves(seen), "for a file:", view.for_a_file(seen))
    hands.fill(w.id, str(target / "shopping list.txt"), next(c for c in seen if c.key in view.FILE_FIELD)); shot("named"); seen = hands.look(w.id); told(seen, 12)
    hands.press(w.id, next(c for c in seen if c.key in view.GO_ON)); time.sleep(2); shot("saved"); print("   ", files(), windows()); told(hands.look(w.id), 14); raw(m._topmost(hands._element(w.id))) if m._topmost(hands._element(w.id)) != hands._element(w.id) else None

@it("its question is answered")
def _():
    w = the("TextEdit"); seen = hands.look(w.id); button = next((c for c in seen if c.role == "button" and c.name.startswith("Use")), None); print("   ", button)
    if button: hands.press(w.id, button); time.sleep(2); shot("answered")
    return files(), windows()

@it("a plain letter is saved as text")
def _():
    w = the("TextEdit"); hands.keys(w.id, "ctrl+n"); time.sleep(1.5); w = the("TextEdit"); hands.keys(w.id, "ctrl+shift+t"); time.sleep(0.7); hands.fill(w.id, "bread", page(w)); hands.keys(w.id, "ctrl+s"); time.sleep(1.5); seen = hands.look(w.id); told(seen, 12)
    hands.fill(w.id, str(target / "plain.txt"), next(c for c in seen if c.key in view.FILE_FIELD)); seen = hands.look(w.id); told(seen, 12); hands.press(w.id, next(c for c in seen if c.key in view.GO_ON)); time.sleep(2); shot("plain"); return files(), windows()

@it("a folder that is not there")
def _():
    w = the("TextEdit"); hands.keys(w.id, "ctrl+n"); time.sleep(1.5); w = the("TextEdit"); hands.fill(w.id, "x", page(w)); hands.keys(w.id, "ctrl+s"); time.sleep(1.5); seen = hands.look(w.id)
    try: hands.fill(w.id, str(target / "nowhere" / "x.txt"), next(c for c in seen if c.key in view.FILE_FIELD))
    except Exception as error: print("    ", type(error).__name__, error)
    shot("nowhere"); told(hands.look(w.id), 20); hands._tap(53); time.sleep(0.7); hands._tap(53); time.sleep(0.7); shot("nowhere-left"); print("   ", windows())

@it("a file is opened in the panel")
def _():
    w = the("TextEdit"); hands.keys(w.id, "ctrl+o"); time.sleep(2.5); shot("open"); print("   ", windows()); w = hands.active(w.id); print("   ", w); seen = hands.look(w.id); told(seen, 40); print("    saves:", view.saves(seen), "for a file:", view.for_a_file(seen), [c.name for c in view.in_numbers(seen)])
    hands.fill(w.id, str(target / "plain.txt"), next(c for c in seen if c.key in view.FILE_FIELD)); time.sleep(0.5); shot("open-chosen"); hands.press(w.id, next(c for c in hands.look(w.id) if c.key in view.GO_ON)); time.sleep(2); shot("opened"); return windows()

@it("a window that is not saved is closed")
def _():
    w = the("TextEdit"); hands.keys(w.id, "ctrl+n"); time.sleep(1.5); w = the("TextEdit"); hands.fill(w.id, "unsaved", page(w)); time.sleep(0.5)
    hands.close(w.id); time.sleep(2); shot("ask"); print("   ", windows()); told(hands.look(w.id), 20); hands._tap(53); return windows()

PAGE = """<!doctype html><meta charset=utf-8><title>Write</title><body style="font:18px sans-serif"><input id=a aria-label=Line size=60><br><textarea id=b aria-label=Page rows=4 cols=60></textarea><br><div id=c contenteditable aria-label=Editor role=textbox aria-multiline=true style="border:1px solid;min-height:60px"></div><p id=n>0</p>
<script>let n=0;for(const e of document.querySelectorAll('input,textarea,div'))e.addEventListener('input',()=>{n+=1;document.title='Write '+n})</script>"""
write = OUT / "write.html"; write.write_text(PAGE)

for app in ("Safari", "Google Chrome", "Firefox"):
    @it(f"{app}: typed as keys, and as chosen text")
    def _():
        if app == "Firefox":
            profile = OUT / "firefox"; profile.mkdir(exist_ok=True); (profile / "user.js").write_text('user_pref("browser.preonboarding.enabled", false);\nuser_pref("browser.aboutwelcome.enabled", false);\nuser_pref("browser.shell.checkDefaultBrowser", false);\n')
            subprocess.run(["open", "-a", app, "--args", "-profile", str(profile), "-no-remote"], timeout=40); time.sleep(8)
        subprocess.run(["open", "-a", app, str(write)], timeout=40); w = the(app); ends = time.monotonic() + 25
        while time.monotonic() < ends:
            w = next((x for x in hands.windows() if x.app == app.casefold() and x.title.startswith("Write")), w)
            if any(c.name == "Page" for c in hands.look(w.id)): break
            time.sleep(0.5)
        for name in ("Line", "Page", "Editor"):
            words = WORDS.replace("\n", " ") if name == "Line" else WORDS
            field = next((c for c in hands.look(w.id) if c.name == name and c.role == "edit"), None)
            if field is None: print("    no", name); continue
            hands.fill(w.id, words, field); time.sleep(0.8); said = next(c for c in hands.look(w.id) if c.name == name and c.role == "edit").value; print("    keys  ", name, said == words, repr(said))
            fresh = next(c for c in hands.look(w.id) if c.name == name and c.role == "edit"); hands._enter(w.id, fresh); hands.keys(w.id, "ctrl+a"); before = hands.active(w.id).title
            print("    chosen", name, "settable:", m._set(hands._elements[fresh.id], "AXSelectedText", words)); time.sleep(0.6); said = next(c for c in hands.look(w.id) if c.name == name and c.role == "edit").value; print("          ", said == words, repr(said), before, "->", hands.active(w.id).title)
        shot(f"write-{app}"); hands.close(w.id); time.sleep(1.5); return windows()

@it("Privacy & Security in the settings, which is further down")
def _():
    subprocess.run(["open", "-a", "System Settings"], timeout=20); time.sleep(6); w = the("System Settings"); rows = [c for c in hands.look(w.id) if c.role == "treeitem"]; print("   ", [(c.name, c.beyond) for c in rows])
    row = find_control(hands.look(w.id), "Privacy & Security", frozenset({"treeitem"})); hands.press(w.id, row); time.sleep(2.5); shot("privacy"); return hands.active(w.id)
