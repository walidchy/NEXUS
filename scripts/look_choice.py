"""How a list to choose from takes a choice, in a real window. A look, and no test."""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, ".")
from nexus.infrastructure.hands import windows as module
from nexus.infrastructure.hands.windows import WindowsHands
from tests.test_windows_desktop import FORMS

hands = WindowsHands()
T0 = time.monotonic()


def say(*what: object) -> None:
    print(f"{time.monotonic() - T0:6.1f} s ", *what, flush=True)


def the_choice(window: int):
    return next(one for one in hands.look(window) if one.name == "Language")


def main() -> None:
    folder = Path(tempfile.mkdtemp())
    (folder / "form.cs").write_text(FORMS)
    built = folder / "program.exe"
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", f"Add-Type -Path '{folder / 'form.cs'}' -ReferencedAssemblies System.Windows.Forms,System.Drawing -OutputAssembly '{built}' -OutputType WindowsApplication"],
        check=True,
    )
    running = subprocess.Popen([str(built), str(folder), "preferences"])
    time.sleep(3)
    window = hands.target("Paper")
    say(window)
    tab = next(one for one in hands.look(window.id) if one.name == "Writing")
    hands.press(window.id, tab)
    time.sleep(0.7)
    for one in hands.look(window.id):
        print("      ", one)
    choice = the_choice(window.id)

    def patterns() -> list[str]:
        element = hands._automation.elements[choice.id]
        found = []
        for id, name in {10000: "Invoke", 10002: "Value", 10005: "Expand", 10001: "Selection", 10010: "SelectItem", 10018: "Legacy"}.items():
            try:
                if element.GetCurrentPattern(id):
                    found.append(name)
            except Exception as error:
                found.append(f"{name}!{error}")
        found.append(f"read only: {element.GetCurrentPropertyValue(30046)}")
        found.append(f"class {element.CurrentClassName} handle {element.CurrentNativeWindowHandle}")
        return found

    say("patterns", hands._automation(patterns))

    def value(text: str) -> str:
        types = hands._automation.types
        element = hands._automation.elements[choice.id]
        element.GetCurrentPattern(10002).QueryInterface(types.IUIAutomationValuePattern).SetValue(text)
        return "ok"

    for name, way in {
        "SetValue": lambda: hands._automation(lambda: value("French")),
        "typed after SetFocus": lambda: (hands._front(window.id), hands._enter(the_choice(window.id)), say("   focus", focus()), hands._type("French")),
        "fill": lambda: hands.fill(window.id, "French", the_choice(window.id)),
    }.items():
        try:
            way()
        except Exception as error:
            say(name, "failed:", repr(error))
        time.sleep(0.6)
        say(name, "->", the_choice(window.id))
        reset(window.id)
    say("expand and choose")
    hands.press(window.id, the_choice(window.id))
    time.sleep(0.6)
    for one in hands.look(window.id):
        print("      ", one)
    say("active", hands.active(window.id))
    entry = next((one for one in hands.look(window.id) if one.role == "listitem" and one.name == "French"), None)
    if entry:
        hands.press(window.id, entry)
        time.sleep(0.6)
        say("after the entry", the_choice(window.id))
        for one in hands.look(window.id):
            print("      ", one)
    running.kill()


def reset(window: int) -> None:
    hands.keys(window, "home")
    time.sleep(0.3)
    say("   reset", the_choice(window).value)


def focus() -> str:
    thread = module._Thread()
    thread.size = module.ctypes.sizeof(thread)
    module.user32.GetGUIThreadInfo(0, module.ctypes.byref(thread))
    return f"{thread.focus} {module._class(thread.focus or 0)}"


try:
    main()
except BaseException:
    import traceback

    traceback.print_exc()
sys.stdout.flush()
os._exit(0)
