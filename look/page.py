"""When a browser of a Mac begins to describe its page, and whether it goes on."""
import sys, time, tempfile, os
from pathlib import Path
sys.path.insert(0, "backend"); os.chdir("backend"); os.environ["NEXUS_DESKTOP_TESTS"] = "1"
from ApplicationServices import AXUIElementCreateApplication, AXUIElementSetAttributeValue
from nexus.infrastructure.hands import macos
from tests.desktop import help as H
from tests.desktop.test_programs import CHAT
FIREFOX = Path("/Applications/Firefox.app/Contents/MacOS/firefox")
def took(name, work):
    began = time.perf_counter(); value = work(); print(f"{time.perf_counter() - began:7.3f} s  {name}", flush=True); return value
def described(hands, window): return [(c.role, c.name[:40]) for c in hands.look(window.id) if c.name in {"Search", "Sara Alami", "Message", "Send"}]
for browser in (H.EDGE, H.CHROME):
    print("=====", browser.name)
    with H.page_of(browser, Path(tempfile.mkdtemp()), CHAT, "Messages"):
        hands = macos.MacHands(); window = next(w for w in hands.windows() if w.title.startswith("Messages")); process = macos._process(window.id)
        print("made of pages:", took("made of pages", lambda: macos._is_made_of_pages(process)))
        began = time.monotonic(); by_itself = None
        while time.monotonic() < began + 4 and by_itself is None:
            if macos._describes_its_page(process): by_itself = time.monotonic() - began
            time.sleep(0.05)
        print("by itself after", by_itself)
        took("one question", lambda: macos._describes_its_page(process))
        print(took("first look", lambda: described(hands, window))); print(took("second look", lambda: described(hands, window)))
        # Somebody uses it for a while, and nobody asks what it says.
        area = macos._frame(window.id); place = int(area.left + area.right) // 2, int(area.bottom) - 60
        for n in range(8): hands._click(place); hands._turn(-1, 1); time.sleep(5)
        print("40 s later, used by somebody:", took("one question", lambda: macos._describes_its_page(process)))
        print(took("look", lambda: described(hands, window))); print(took("look", lambda: described(hands, window)))
