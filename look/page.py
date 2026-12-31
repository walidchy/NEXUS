"""How long each look at a page of a browser takes on a Mac, and what is seen."""
import cProfile, io, pstats, sys, time
from pathlib import Path
sys.path.insert(0, "backend"); import os; os.chdir("backend"); os.environ["NEXUS_DESKTOP_TESTS"] = "1"
import tempfile, asyncio
from ApplicationServices import AXUIElementCreateApplication, AXUIElementSetAttributeValue
from nexus.infrastructure.hands import macos
from tests.desktop import help as H
from tests.desktop.test_programs import CHAT
def took(name, work):
    began = time.perf_counter(); value = work(); print(f"{time.perf_counter() - began:7.3f} s  {name}", flush=True); return value
for browser in (H.EDGE, H.CHROME):
    print("=====", browser.name)
    folder = Path(tempfile.mkdtemp())
    with H.page_of(browser, folder, CHAT, "Messages"):
        hands = macos.MacHands()
        windows = took("windows", hands.windows); print(windows)
        window = next(w for w in windows if w.title.startswith("Messages")); process = macos._process(window.id)
        program = AXUIElementCreateApplication(process)
        for name in ("AXManualAccessibility", "AXEnhancedUserInterface"): print(name, took(name, lambda: AXUIElementSetAttributeValue(program, name, True)))
        took("wake", lambda: hands._wake(process)); print("woken:", hands._woken)
        for n in range(4):
            seen = took("look", lambda: hands.look(window.id)); print("   ", len(seen), "controls,", len(hands._elements), "elements", flush=True)
        for c in seen: print("     ", c.id, c.role, repr(c.name[:70]), repr(c.value[:30]), c.state, "beyond" if c.beyond else "", c.key[:20])
        took("front", lambda: hands._front(window.id)); took("active", lambda: hands.active(window.id))
        field = next((c for c in seen if c.name == "Search" and c.role == "edit"), None)
        if field: took("fill", lambda: hands.fill(window.id, "salil", field))
        after = took("look", lambda: hands.look(window.id)); print([c.name for c in after if c.role == "button"][-8:])
        one = next((c for c in after if c.name == "Salil Al Majd" and c.role == "button"), None)
        if one: took("press", lambda: hands.press(window.id, one))
        print([w.title for w in hands.windows()], [c.name for c in hands.look(window.id) if c.role == "text"][-6:])
        prof = cProfile.Profile(); prof.enable(); hands.look(window.id); hands.active(window.id); prof.disable()
        out = io.StringIO(); pstats.Stats(prof, stream=out).sort_stats("tottime").print_stats(14); print(out.getvalue()[:3500])
