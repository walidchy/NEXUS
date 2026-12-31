"""macOS: the accessibility layer describes the controls, Quartz moves and types.

macOS asks the user first, once for each: “Accessibility” lets NEXUS read a window and press in it, “Screen Recording” lets
it see one as a picture. Both are given to NEXUS as the user knows it, and the service works in its name.

Places are counted in points, from the upper left corner of the first screen.
"""

import contextlib
import io
import os
import sys
import time
import unicodedata
from collections import Counter
from collections.abc import Callable, Collection, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any, NamedTuple

import AppKit
import objc
import psutil
import Quartz
from ApplicationServices import (
    AXIsProcessTrusted,
    AXUIElementCopyActionNames,
    AXUIElementCopyAttributeValue,
    AXUIElementCopyElementAtPosition,
    AXUIElementCopyMultipleAttributeValues,
    AXUIElementCreateApplication,
    AXUIElementCreateSystemWide,
    AXUIElementGetAttributeValueCount,
    AXUIElementPerformAction,
    AXUIElementSetAttributeValue,
    AXUIElementSetMessagingTimeout,
    AXValueGetType,
    AXValueGetValue,
    AXValueRef,
)
from Foundation import CFPreferencesAppSynchronize, CFPreferencesCopyAppValue, NSBundle

from nexus.domain.language.known import called
from nexus.infrastructure import permissions
from nexus.infrastructure.hands.base import WRITABLE, Control, Drawn, Hands, HandsError, Way, Window

assert sys.platform == "darwin"

_ROLES = {
    "AXButton": "button",
    "AXMenuButton": "button",
    "AXDisclosureTriangle": "button",
    "AXCheckBox": "checkbox",
    "AXRadioButton": "radio",
    "AXPopUpButton": "combobox",
    "AXComboBox": "combobox",
    "AXTextField": "edit",
    "AXTextArea": "edit",
    "AXLink": "link",
    "AXMenuItem": "menuitem",
    "AXMenuBarItem": "menuitem",
    "AXStaticText": "text",
    "AXHeading": "text",
    "AXRow": "listitem",
}
# Their own kind says more than their role does.
_BY_KIND = {"AXTabButton": "tab", "AXOutlineRow": "treeitem", "AXSwitch": "checkbox", "AXToggle": "checkbox"}
# What is around everything and says nothing: the bars for scrolling, and the three buttons that every window has.
_FRAME = frozenset({"AXScrollBar", "AXValueIndicator", "AXSplitter", "AXGrowArea", "AXRuler"})
_OF_THE_WINDOW = frozenset({"AXCloseButton", "AXMinimizeButton", "AXZoomButton", "AXFullScreenButton"})
# What holds everything else. A place that is only in one of these has no name of its own.
_AROUND = frozenset({"AXWindow", "AXSheet", "AXDrawer", "AXWebArea", "AXScrollArea", "AXApplication"})
# Nothing is looked for inside of these: what they say is said by themselves.
_CLOSED = frozenset({"AXButton", "AXCheckBox", "AXRadioButton", "AXTextField", "AXTextArea", "AXStaticText", "AXLink"})
_ASKED = (
    *("AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue", "AXEnabled", "AXPosition", "AXSize"),
    *("AXChildren", "AXVisibleRows", "AXIdentifier", "AXDOMIdentifier", "AXPlaceholderValue", "AXHelp"),
    *("AXSelected", "AXExpanded", "AXHasPopup", "AXTitleUIElement"),
)
_A_POINT, _A_SIZE, _AN_ERROR = 1, 2, 5
# The program answers nothing while a menu of its is open, and the menu is open all the same.
_BUSY = -25204
_PATIENCE, _MOST, _LETTERS = 12.0, 4000, 6000
# Seconds a browser is given to describe its page, and seconds after which one that has stopped is told again.
_TO_WAKE, _DOZES = 5.0, 20.0
# So many rows are read of a list that is longer than its place. And so far from a field its name may stand, in points.
_A_SHORT_LIST = 60
_BESIDE, _TOUCH = 60, 6
# The field for the name in the panel that saves a file, and the whole panel that opens one, as macOS calls them.
_SAVES, _OPENS = "saveAsNameTextField", "open-panel"
_KEYS = {
    **{"enter": 36, "esc": 53, "tab": 48, "space": 49, "backspace": 51, "delete": 117},
    **{"up": 126, "down": 125, "left": 123, "right": 124, "home": 115, "end": 119, "pageup": 116, "pagedown": 121},
    **{"f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98, "f8": 100, "f9": 101, "f10": 109},
    **{"f11": 103, "f12": 111, "plus": 24, "minus": 27},
    **dict(zip("asdfghjkl", (0, 1, 2, 3, 5, 4, 38, 40, 37), strict=True)),
    **dict(zip("zxcvbnm", (6, 7, 8, 9, 11, 45, 46), strict=True)),
    **dict(zip("qwertyuiop", (12, 13, 14, 15, 17, 16, 32, 34, 31, 35), strict=True)),
    **dict(zip("1234567890", (18, 19, 20, 21, 23, 22, 26, 28, 25, 29), strict=True)),
    **{",": 43, ".": 47, "/": 44, "`": 50},
}
# A key is a place on the keyboard, and other letters lie there in other countries: where an American writes A, a French
# keyboard has Q, and “select all” would be “quit”.
_IN_FRENCH = {"a": 12, "q": 0, "z": 13, "w": 6, "m": 41, ",": 46}
_IN_GERMAN = {"y": 6, "z": 16}
_HELD = {
    "ctrl": Quartz.kCGEventFlagMaskCommand,
    "cmd": Quartz.kCGEventFlagMaskCommand,
    "win": Quartz.kCGEventFlagMaskCommand,
    "shift": Quartz.kCGEventFlagMaskShift,
    "alt": Quartz.kCGEventFlagMaskAlternate,
}
# What these do on Windows, others do on a Mac.
_ELSEWHERE = {
    **{"ctrl+y": "ctrl+shift+z", "f5": "ctrl+r", "ctrl+f5": "ctrl+shift+r", "alt+f4": "ctrl+q", "ctrl+f4": "ctrl+w"},
    **{"ctrl+home": "ctrl+up", "ctrl+end": "ctrl+down", "alt+left": "ctrl+left", "alt+right": "ctrl+right"},
}
# One page back, and one forward: in every browser and in the Finder.
_IN_THE_MENU = {"alt+left": "[", "alt+right": "]"}
_ON_SCREEN = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
_ALL = Quartz.kCGWindowListOptionAll | Quartz.kCGWindowListExcludeDesktopElements
_A_MENU = 101  # the layer on which macOS shows menus


class _Area(NamedTuple):
    left: float
    top: float
    right: float
    bottom: float

    def within(self, other: "_Area") -> "_Area":
        return _Area(
            max(self.left, other.left),
            max(self.top, other.top),
            min(self.right, other.right),
            min(self.bottom, other.bottom),
        )

    def holds(self, x: float, y: float) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom


class MacHands(Hands):
    def __init__(self) -> None:
        # A program that hangs keeps nobody waiting for longer than this.
        AXUIElementSetMessagingTimeout(AXUIElementCreateSystemWide(), 3.0)
        self._elements: dict[int, Any] = {}
        self._woken: dict[int, float] = {}
        self._names: dict[int, str] = {}
        self._minimised: tuple[float, list[Window]] = (float("-inf"), [])
        self._beneath_another = 0

    # -- windows ------------------------------------------------------------------------------

    def windows(self) -> list[Window]:
        own, found = _own_processes(), list[Window]()
        shown = [
            one
            for one in _shown()
            if not one["kCGWindowLayer"]
            and one["kCGWindowOwnerPID"] not in own
            and one["kCGWindowBounds"]["Width"] >= 60
            and one["kCGWindowBounds"]["Height"] >= 40
        ]
        of_each = Counter(one["kCGWindowOwnerPID"] for one in shown)
        titles: dict[int, dict[int, str]] = {}
        for one in shown:
            process, number, title = one["kCGWindowOwnerPID"], one["kCGWindowNumber"], one.get("kCGWindowName")
            if (not title or of_each[process] > 1) and AXIsProcessTrusted():
                if process not in titles:
                    called = one["kCGWindowOwnerName"]
                    titles[process] = {_number(it): _titled(it, called) for it in _windows_of(process)}
                # A sheet is drawn as a window of its own. For everybody else it is a part of the window it hangs in.
                if titles[process] and number not in titles[process]:
                    continue
                # Its name is told only to who may see the screen. The program itself tells it to who may work in it, and
                # many have none: then it is that of the program.
                title = title or titles[process].get(number)
            if title:
                found.append(Window(number, str(title), self._program(process)))
        there = {window.id for window in found}
        return found + [window for window in self._out_of_sight(own) if window.id not in there]

    def _out_of_sight(self, own: set[int]) -> list[Window]:
        """The windows that lie in the Dock. They are looked for once in a second at most."""
        at, found = self._minimised
        if time.monotonic() - at < 1.0 or not AXIsProcessTrusted():
            return found
        hidden = Quartz.CGWindowListCopyWindowInfo(_ALL, Quartz.kCGNullWindowID) or ()
        processes = {
            one["kCGWindowOwnerPID"]
            for one in hidden
            if not one["kCGWindowLayer"]
            and not one.get("kCGWindowIsOnscreen")
            and one["kCGWindowBounds"]["Height"] > 99
        }
        found = [
            Window(_number(one), title, self._program(process))
            for process in processes - own
            for one in _windows_of(process)
            if _get(one, "AXMinimized") and (title := _text(_get(one, "AXTitle")))
        ]
        self._minimised = time.monotonic(), found
        return found

    def active(self, window: int, others: Collection[int] = ()) -> Window:
        """What is in front of this window: itself, another one of its program, or a sheet that hangs in it and has to be
        answered first. A sheet has a number of its own, like a dialog of Windows."""
        process = _process(window)
        front = _with_the_keys(process)
        number = _number(front) if front is not None else 0
        called = str(_about(window)["kCGWindowOwnerName"])
        if number and number != window and number not in others:
            return Window(number, _titled(front, called), self._program(process))
        return Window(window, _titled(self._element(window), called), self._program(process))

    def _element(self, window: int) -> Any:
        """This window, or this sheet, as the accessibility layer has it."""
        _allowed()
        process = _process(window)
        self._wake(process)
        waiting = _windows_of(process)
        while waiting:
            one = waiting.pop(0)
            if _number(one) == window:
                return one
            waiting += _sheets_of(one)
        raise HandsError("This window was closed.")

    def _wake(self, process: int) -> None:
        """Browsers, and programs that are made like one, describe their pages only to who says that it needs them."""
        if process in self._woken:
            return
        program, until = AXUIElementCreateApplication(process), time.monotonic() + _TO_WAKE
        ways = "AXManualAccessibility", "AXEnhancedUserInterface"
        while _BUSY in [AXUIElementSetAttributeValue(program, way, True) for way in ways]:
            if time.monotonic() > until:
                return  # it is still starting
            time.sleep(0.2)
        self._woken[process] = time.monotonic()
        # Chrome says that it knows neither of the two, and begins two seconds after it was told.
        while _is_made_of_pages(process) and not _describes_its_page(process) and time.monotonic() < until:
            time.sleep(0.1)

    def _program(self, process: int) -> str:
        """The name by which NEXUS knows the program, in small letters: `google chrome`."""
        if process not in self._names:
            running = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(process)
            package = str(running.bundleIdentifier() or "") if running is not None else ""
            name = ""
            with contextlib.suppress(psutil.Error):
                name = str(psutil.Process(process).name())
            self._names[process] = called(package, name)
        return self._names[process]

    def show(self, window: int, state: str) -> None:
        element = self._element(window)
        if state == "minimise":
            _set(element, "AXMinimized", True)
            self._minimised = float("-inf"), []
            return
        self._front(window)
        if state == "maximise":
            screen = AppKit.NSScreen.mainScreen()
            shown, whole = screen.visibleFrame(), AppKit.NSScreen.screens()[0].frame()
            # AppKit counts from the lower left corner, and everybody else from the upper one.
            place = Quartz.CGPointMake(shown.origin.x, whole.size.height - shown.origin.y - shown.size.height)
            from ApplicationServices import AXValueCreate

            _set(element, "AXPosition", AXValueCreate(_A_POINT, place))
            _set(element, "AXSize", AXValueCreate(_A_SIZE, shown.size))

    def _front(self, window: int) -> None:
        element, process = self._element(window), _process(window)
        program = AXUIElementCreateApplication(process)
        if _get(element, "AXMinimized"):
            _set(element, "AXMinimized", False)
            self._minimised = float("-inf"), []
        for tries in range(4):
            if self._leads(program, process, window, tries > 1):
                return
            _set(program, "AXFrontmost", True)
            AXUIElementPerformAction(element, "AXRaise")
            _set(element, "AXMain", True)
            for _ in range(10):
                if self._leads(program, process, window):
                    return
                time.sleep(0.05)
        if _get(program, "AXFrontmost") and _process(_in_front()) == process:
            return
        raise HandsError("macOS kept this application in the background.")

    def _leads(self, program: Any, process: int, window: int, tried: bool = False) -> bool:
        """Whether what is typed goes to this window, and nothing lies before it but its own sheets."""
        if not _get(program, "AXFrontmost"):
            return False
        if (front := _in_front()) == window:
            return True
        # The window of another program can stay on top of a corner of this one, whatever is tried. It has the keyboard
        # all the same, and a press asks again whom its place belongs to.
        covered = _process(front) != process
        if covered and not tried and window != self._beneath_another:
            return False
        if not _belongs_to(_with_the_keys(process), window):
            return False
        self._beneath_another = window if covered else 0
        return True

    def close(self, window: int) -> None:
        """Its red button. A program goes on without a window on a Mac, so with the last one it is told to quit, as its
        menu does: it may still ask to save. Only the Finder is always there."""
        element, process = self._element(window), _process(window)
        if len(_windows_of(process)) == 1 and self._program(process) != "finder":
            running = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(process)
            if running is not None and running.terminate():
                return
        button = _get(element, "AXCloseButton")
        if button is None or AXUIElementPerformAction(button, "AXPress"):
            self.keys(window, "ctrl+w")

    # -- controls -----------------------------------------------------------------------------

    def controls(self, window: int) -> list[Control]:
        return self._read(window)

    def look(self, window: int) -> list[Control]:
        element = self._element(window)
        if _get(element, "AXMinimized"):
            self._front(window)
        return self._read(window)

    def _read(self, window: int) -> list[Control]:
        """The tree of the window, read from top to bottom, and the menus of its program behind it."""
        element, process, page = self._element(window), _process(window), False
        # A sheet has to be answered before anything else in the window can be used.
        first = _topmost(element)
        self._elements = {}
        found: list[Control] = []
        everywhere = _Area(float("-inf"), float("-inf"), float("inf"), float("inf"))
        waiting: list[tuple[Any, _Area]] = [(first, everywhere)]
        until = time.monotonic() + _PATIENCE
        while waiting and len(self._elements) < _MOST and time.monotonic() < until:
            one, seen_through = waiting.pop()
            told = _tell(one)
            role, kind = str(told.get("AXRole") or ""), str(told.get("AXSubrole") or "")
            if role in _FRAME or kind in _OF_THE_WINDOW or not role:
                continue
            area = _area(told)
            page = page or (role == "AXWebArea" and bool(told.get("AXChildren")))
            if role in {"AXScrollArea", "AXWebArea"} and area:
                seen_through = seen_through.within(area)
            if role not in _CLOSED:
                waiting += ((child, seen_through) for child in reversed(_inside(one, told)))
            self._add(found, one, told, area, seen_through)
        if not page and self._dozes(process):
            return self._read(window)
        found = [_called_by_what_is_beside(one, found) for one in found]
        if _get(first, "AXIdentifier") == _OPENS and (area := _area(_tell(first))):
            # The panel that opens a file has no field for its name, and takes one all the same.
            place = int(area.left), int(area.top), int(area.right - area.left), int(area.bottom - area.top)
            self._elements[len(self._elements)] = first
            found.insert(0, Control(len(self._elements) - 1, "File name", "edit", True, False, *place, key=_OPENS))
        self._menus(found, process)
        return found

    def _dozes(self, process: int) -> bool:
        """A browser stops describing its pages when nobody has asked for a while. Then it is told once more."""
        dozes = (
            time.monotonic() - self._woken.get(process, 0) > _DOZES
            and _is_made_of_pages(process)
            and not _describes_its_page(process)
        )
        if dozes:
            del self._woken[process]
        return dozes

    def _add(self, found: list[Control], element: Any, told: dict[str, Any], area: _Area | None, seen: _Area) -> None:
        control = _described(len(self._elements), element, told, area)
        if control is None or area is None or control.width < 1 or control.height < 1:
            return
        if not seen.holds(*control.center):
            if control.role == "text":
                return
            control = replace(control, beyond=True)
        self._elements[control.id] = element
        found.append(control)

    def _menus(self, found: list[Control], process: int) -> None:
        """The bar at the top of the screen belongs to the program in front. Of a menu that is open, its entries too."""
        bar = _get(AXUIElementCreateApplication(process), "AXMenuBar")
        for index, item in enumerate(_get(bar, "AXChildren") or () if bar is not None else ()):
            told = _tell(item)
            control = _described(len(self._elements), item, told, _area(told))
            if not index or control is None or not control.name:
                continue  # the first one is the apple, which has nothing to do with this program
            is_open = bool(told.get("AXSelected"))
            self._elements[control.id] = item
            found.append(replace(control, state="open" if is_open else "closed"))
            for menu in (told.get("AXChildren") or ()) if is_open else ():
                for entry in _get(menu, "AXChildren") or ():
                    about = _tell(entry)
                    one = _described(len(self._elements), entry, about, _area(about))
                    if one is not None and one.name:
                        self._elements[one.id] = entry
                        found.append(replace(one, state="on" if _get(entry, "AXMenuItemMarkChar") else ""))

    def press(self, window: int, control: Control) -> None:
        with contextlib.suppress(HandsError):
            self._front(window)
        element = self._elements.get(control.id)
        if element is not None and self._activate(element, control):
            return
        # Some controls only react to a real click.
        self._front(window)
        place = self._into_sight(window, control) if control.beyond and element is not None else control.center
        _is_there(window, place)
        self._click(place)

    def _into_sight(self, window: int, control: Control) -> tuple[int, int]:
        """Turn the wheel over what holds this until it can be seen, and say where it is then."""
        element, seen = self._elements[control.id], None
        looks = 3
        for _ in range(30):
            seen = seen or _around(element)
            area = _area(_tell(element)) if seen else None
            if seen is None or area is None:
                # The list was drawn anew, and has another row in the place of this one.
                element, looks = self._again(window, control) if looks else None, looks - 1
                if element is None:
                    break
                seen = None
                continue
            middle = int(area.left + area.right) // 2, int(area.top + area.bottom) // 2
            if seen.top + 8 <= middle[1] < seen.bottom - 8:
                return middle
            over = int(seen.left + seen.right) // 2, int(seen.top + seen.bottom) // 2
            _is_there(window, over)
            self._move(over)
            far = max(-300, min(300, over[1] - middle[1]))
            turn = Quartz.CGEventCreateScrollWheelEvent(None, Quartz.kCGScrollEventUnitPixel, 1, far)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, turn)
            time.sleep(0.12)
        raise HandsError("That is out of sight, and could not be brought into it.")

    def _again(self, window: int, control: Control) -> Any:
        """What stands for this control now, or nothing where two are called alike: nobody could say which of them was meant.
        Whoever has a list of the window keeps the one they have."""
        kept = self._elements
        try:
            same = (control.role, control.name, control.key)
            found = [one for one in self.look(window) if (one.role, one.name, one.key) == same]
            return self._elements.get(found[0].id) if len(found) == 1 else None
        finally:
            self._elements = kept

    @staticmethod
    def _activate(element: Any, control: Control) -> bool:
        """Press through the accessibility layer, which works even when something covers the control."""
        if control.beyond:
            AXUIElementPerformAction(element, "AXScrollToVisible")
            time.sleep(0.2)
        failed, actions = AXUIElementCopyActionNames(element, None)
        known = set(actions or ()) if not failed else set()
        if control.role in {"listitem", "treeitem"} and "AXPress" not in known:
            # The Finder says yes, and chooses nothing. There it takes a real click.
            return _set(element, "AXSelected", True) and bool(_get(element, "AXSelected"))
        opens = control.role in {"combobox", "menuitem"} or control.state in {"closed", "open"}
        for action in ("AXPress", "AXPick", "AXConfirm"):
            if action in known:
                if opens:
                    AXUIElementSetMessagingTimeout(element, 0.7)
                done = AXUIElementPerformAction(element, action)
                return done == 0 or (opens and done == _BUSY)
        return control.role in {"edit", "document"} and not AXUIElementSetAttributeValue(element, "AXFocused", True)

    def write(self, window: int, text: str, control: Control | None) -> None:
        self._front(window)
        if control is not None:
            self._enter(window, control)
        self._put(window, text)

    def fill(self, window: int, text: str, control: Control, after: bool = False) -> None:
        self._front(window)
        element = self._elements.get(control.id)
        if control.role == "combobox" and element is not None and _get(element, "AXRole") == "AXPopUpButton":
            self._choose(element, text)
            return
        if control.key in {_SAVES, _OPENS} and text.startswith("/"):
            self._name(window, text)
            return
        self._enter(window, control)
        self._tap(125 if after else _place_of("a"), Quartz.kCGEventFlagMaskCommand)
        time.sleep(0.05)
        self._put(window, text)

    def _name(self, window: int, path: str) -> None:
        """Tell a panel for files where, and how the file is called. With Command, Shift and G it asks for a whole path, and
        takes the folder and the name from it, also that of a file which is not there yet."""
        panel = _topmost(self._element(window))

        def until(asks: bool) -> None:
            ends = time.monotonic() + 3
            while (_topmost(self._element(window)) != panel) is not asks:
                if time.monotonic() > ends:
                    raise HandsError("The panel for files did not take the name.")
                time.sleep(0.05)

        self._tap(_place_of("g"), Quartz.kCGEventFlagMaskCommand | Quartz.kCGEventFlagMaskShift)
        until(asks=True)
        self._type(path)
        time.sleep(0.4)  # it looks for what is there under such a name
        self._tap(_KEYS["enter"])
        try:
            until(asks=False)
        except HandsError:
            self._tap(_KEYS["esc"])  # it knows no such folder, and would go on asking
            raise

    def _choose(self, element: Any, text: str) -> None:
        """Put a list to this entry: it is opened, and the entry pressed."""
        wanted = text.strip().casefold()
        AXUIElementSetMessagingTimeout(element, 0.7)
        AXUIElementPerformAction(element, "AXPress")
        until, told = time.monotonic() + 1, False
        while time.monotonic() < until and not told:
            for menu in _get(element, "AXChildren") or ():
                for entry in _get(menu, "AXChildren") or ():
                    name = _text(_get(entry, "AXTitle")).strip().casefold()
                    told = told or bool(name)
                    if name == wanted:
                        AXUIElementPerformAction(entry, "AXPress")
                        return
            time.sleep(0.1)
        if not told:
            # The list of a page says nothing of its entries. It goes to the one whose first letters are typed.
            self._type(text.strip())
            time.sleep(0.2)
            self._tap(_KEYS["enter"])
            time.sleep(0.3)
            if _text(_get(element, "AXValue")).strip().casefold() == wanted:
                return
        self._tap(_KEYS["esc"])
        raise HandsError(f"This list has no “{text}”.")

    def _enter(self, window: int, control: Control) -> None:
        """Put the cursor into this field."""
        element = self._elements.get(control.id)
        if element is None:
            return
        if control.beyond:
            AXUIElementPerformAction(element, "AXScrollToVisible")
            time.sleep(0.2)
        _set(element, "AXFocused", True)
        time.sleep(0.05)
        if not _get(element, "AXFocused"):
            told = _tell(element)
            if area := _area(told):
                middle = int(area.left + area.right) // 2, int(area.top + area.bottom) // 2
                _is_there(window, middle)
                self._click(middle)
                time.sleep(0.05)

    def _put(self, window: int, text: str) -> None:
        """Write where the cursor is. A program of macOS puts right what is typed into a page, and a word of Darija became
        “China”. Such a page takes the text as a whole, and leaves it as it is. A browser wants to see keys, and does not
        correct them."""
        page = _get(AXUIElementCreateApplication(_process(window)), "AXFocusedUIElement")
        if page is not None and _get(page, "AXRole") == "AXTextArea" and not _on_a_page_of_the_web(page):
            if self.interrupted():
                raise HandsError("You pressed Escape, so NEXUS stopped typing.")
            if _set(page, "AXSelectedText", text):
                there = _get(page, "AXValue")
                if not isinstance(there, str) or text.strip() in there:
                    return
        self._type(text)

    def _type(self, text: str) -> None:
        """Every letter is a key of its own, as a game or a page that draws itself wants it. What a key means is told with
        it, so any letter can be typed on any keyboard. A new line is the key for it."""
        for number, line in enumerate(text.split("\n")):
            if number:
                self._tap(_KEYS["enter"])
            for count, letter in enumerate(_letters(line)):
                if not count % 20 and self.interrupted():
                    raise HandsError("You pressed Escape, so NEXUS stopped typing.")
                place = _KEYS.get(letter.casefold(), 0) if letter.isalpha() else 0
                for down in (True, False):
                    event = Quartz.CGEventCreateKeyboardEvent(None, place, down)
                    Quartz.CGEventSetFlags(event, 0)
                    Quartz.CGEventKeyboardSetUnicodeString(event, len(letter.encode("utf-16-le")) // 2, letter)
                    Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
                time.sleep(0.003)

    @staticmethod
    def _tap(place: int, held: int = 0) -> None:
        for down in (True, False):
            event = Quartz.CGEventCreateKeyboardEvent(None, place, down)
            Quartz.CGEventSetFlags(event, held)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
            time.sleep(0.01)

    def keys(self, window: int, combination: str) -> None:
        """`ctrl+s` is Command and S here. Only the way from one tab to the next is Control on a Mac, too."""
        self._front(window)
        said = combination.casefold()
        if said in _IN_THE_MENU and self._from_the_menu(_process(window), _IN_THE_MENU[said]):
            return
        if said == "f11":
            both = Quartz.kCGEventFlagMaskControl | Quartz.kCGEventFlagMaskCommand
            self._tap(_place_of("f"), both)
            return
        parts = _ELSEWHERE.get(said, said).split("+")
        held = 0
        for part in parts[:-1]:
            control = part == "ctrl" and parts[-1] == "tab"
            held |= Quartz.kCGEventFlagMaskControl if control else _HELD.get(part, 0)
        self._tap(_place_of(parts[-1]), held)
        time.sleep(0.05)

    def _from_the_menu(self, process: int, sign: str) -> bool:
        """Press what the menu of this program does with Command and this sign. On many keyboards no key has the sign."""
        bar = _get(AXUIElementCreateApplication(process), "AXMenuBar")
        for item in (_get(bar, "AXChildren") or ())[1:] if bar is not None else ():
            for entry in (one for menu in _get(item, "AXChildren") or () for one in _get(menu, "AXChildren") or ()):
                # Nothing else is held with it: 0 is Command alone.
                if _get(entry, "AXMenuItemCmdChar") != sign or _get(entry, "AXMenuItemCmdModifiers"):
                    continue
                if not _get(entry, "AXEnabled"):
                    # A program works out what can be chosen when the menu opens, and not before.
                    AXUIElementSetMessagingTimeout(item, 0.7)
                    AXUIElementPerformAction(item, "AXPress")
                    until = time.monotonic() + 0.6
                    while not _get(entry, "AXEnabled"):
                        if time.monotonic() > until:
                            self._tap(_KEYS["esc"])  # there is no page to go to
                            return True
                        time.sleep(0.05)
                AXUIElementSetMessagingTimeout(entry, 0.7)
                return AXUIElementPerformAction(entry, "AXPress") in {0, _BUSY}
        return False

    def scroll(self, window: int, amount: int) -> None:
        self._front(window)
        area = _frame(window)
        self._move((int(area.left + area.right) // 2, int(area.top + area.bottom) // 2))
        self._turn(-1 if amount > 0 else 1, abs(amount) * 5)

    @staticmethod
    def _turn(way: int, times: int) -> None:
        for _ in range(times):
            event = Quartz.CGEventCreateScrollWheelEvent(None, Quartz.kCGScrollEventUnitLine, 1, 3 * way)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
            time.sleep(0.015)

    # -- the mouse ----------------------------------------------------------------------------

    @staticmethod
    def _mouse(kind: int, at: tuple[int, int], button: int = Quartz.kCGMouseButtonLeft, count: int = 1) -> None:
        event = Quartz.CGEventCreateMouseEvent(None, kind, at, button)
        Quartz.CGEventSetIntegerValueField(event, Quartz.kCGMouseEventClickState, count)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)

    def _move(self, at: tuple[int, int]) -> None:
        self._mouse(Quartz.kCGEventMouseMoved, at)
        time.sleep(0.06)  # a page lights up what the pointer is on before it takes a press

    def _click(self, at: tuple[int, int], way: Way = "click") -> None:
        self._move(at)
        other = way == "right"
        button = Quartz.kCGMouseButtonRight if other else Quartz.kCGMouseButtonLeft
        down = Quartz.kCGEventRightMouseDown if other else Quartz.kCGEventLeftMouseDown
        up = Quartz.kCGEventRightMouseUp if other else Quartz.kCGEventLeftMouseUp
        for count in (1, 2) if way == "double" else (1,):
            self._mouse(down, at, button, count)
            time.sleep(0.02)
            self._mouse(up, at, button, count)

    def point(self, window: int, way: Way, at: tuple[int, int], to: tuple[int, int] | None = None) -> None:
        self._front(window)
        for place in filter(None, (at, to)):
            _is_there(window, place)
        if way in {"up", "down"}:
            self._move(at)
            self._turn(1 if way == "up" else -1, 5)
        elif way == "drag" and to:
            self._pull(at, to)
        else:
            self._click(at, way)
        time.sleep(0.08)

    def _pull(self, at: tuple[int, int], to: tuple[int, int]) -> None:
        self._move(at)
        self._mouse(Quartz.kCGEventLeftMouseDown, at)
        now = at
        try:
            for step in range(1, 21):
                if self.interrupted():
                    raise HandsError("You pressed Escape, so NEXUS let go.")
                now = at[0] + (to[0] - at[0]) * step // 20, at[1] + (to[1] - at[1]) * step // 20
                self._mouse(Quartz.kCGEventLeftMouseDragged, now)
                time.sleep(0.02)
        finally:
            self._mouse(Quartz.kCGEventLeftMouseUp, now)

    def pointer(self) -> tuple[int, int]:
        place = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
        return int(place.x), int(place.y)

    # -- by sight -----------------------------------------------------------------------------

    def beneath(self, window: int, at: tuple[int, int]) -> list[Control]:
        _allowed()
        self._front(window)
        program = AXUIElementCreateApplication(_process(window))
        failed, element = AXUIElementCopyElementAtPosition(program, float(at[0]), float(at[1]), None)
        found: list[Control] = []
        while not failed and element is not None and len(found) < 5:
            told = _tell(element)
            around = told.get("AXRole") in _AROUND
            if found and around:
                break
            one = _described(0, element, told, _area(told), whatever=True)
            if one is not None:
                found.append(replace(one, role="window") if around else one)
            if around:
                break
            element = _get(element, "AXParent")
        return found

    def in_hand(self, window: int) -> Control | None:
        self._front(window)
        element = _get(AXUIElementCreateApplication(_process(window)), "AXFocusedUIElement")
        if element is None:
            return None
        told = _tell(element)
        return _described(0, element, told, _area(told), whatever=True)

    def picture(self, window: int) -> Drawn | None:
        """macOS draws one window by itself, without what lies over it. A menu that is open is a window of its own, and
        goes into the picture where it stands."""
        import numpy as np

        if not permissions.sees():
            permissions.remind("screen")
            raise HandsError(permissions.SCREEN)
        frame = _frame(window)
        if min(frame.right - frame.left, frame.bottom - frame.top) < 50:
            return None
        parts = [
            (area, drawn)
            for number in (window, *_menus_over(_process(window)))
            if (area := _frame(number)) and (drawn := _painted(number, area)) is not None
        ]
        if not parts or parts[0][0] != frame:
            return None
        left, top = int(min(area.left for area, _ in parts)), int(min(area.top for area, _ in parts))
        right, bottom = max(int(a.left) - left + d.shape[1] for a, d in parts), 0
        bottom = max(int(a.top) - top + d.shape[0] for a, d in parts)
        whole = np.zeros((bottom, right, 3), dtype=np.uint8)
        for area, drawn in parts:
            y, x = int(area.top) - top, int(area.left) - left
            whole[y : y + drawn.shape[0], x : x + drawn.shape[1]] = drawn
        return Drawn(whole, left, top, (int(frame.left), int(frame.top), int(frame.right), int(frame.bottom)))

    def animates(self) -> bool:
        return not AppKit.NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion()

    def interrupted(self) -> bool:
        pressed = Quartz.CGEventSourceKeyState(Quartz.kCGEventSourceStateHIDSystemState, _KEYS["esc"])
        return super().interrupted() or bool(pressed)


def _allowed() -> None:
    if not AXIsProcessTrusted():
        permissions.remind("accessibility")
        raise HandsError(permissions.OTHERS)


# -- the accessibility layer ------------------------------------------------------------------


def _get(element: Any, name: str) -> Any:
    failed, value = AXUIElementCopyAttributeValue(element, name, None)
    return None if failed else value


def _set(element: Any, name: str, value: Any) -> bool:
    return not AXUIElementSetAttributeValue(element, name, value)


def _with_the_keys(process: int) -> Any:
    """The window, or the sheet, to which goes what is typed."""
    front = _get(AXUIElementCreateApplication(process), "AXFocusedWindow")
    return None if front is None else _topmost(front)


def _sheets_of(window: Any) -> list[Any]:
    return [one for one in _get(window, "AXChildren") or () if _get(one, "AXRole") == "AXSheet"]


def _is_made_of_pages(process: int) -> bool:
    """Whether this is Chrome, one of its relatives, or a program that shows a page in a window of its own. Each of them
    brings along a helper that draws the pages."""
    running = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(process)
    place = running.bundleURL() if running is not None else None
    if place is None:
        return False
    parts = Path(str(place.path())) / "Contents/Frameworks"
    helper = "*Helper (Renderer).app"
    return any(any(parts.glob(where)) for where in (helper, f"*.framework/Versions/*/Helpers/{helper}"))


def _describes_its_page(process: int) -> bool:
    waiting, looked = _windows_of(process)[:1], 0
    while waiting and looked < 400:
        one, looked = waiting.pop(0), looked + 1
        inside = _get(one, "AXChildren") or ()
        if _get(one, "AXRole") == "AXWebArea":
            return bool(inside)
        waiting += inside
    return False


def _on_a_page_of_the_web(element: Any) -> bool:
    for _ in range(60):
        if element is None or (role := _get(element, "AXRole")) in {"AXWindow", "AXSheet"}:
            return False
        if role == "AXWebArea":
            return True
        element = _get(element, "AXParent")
    return True


def _topmost(window: Any) -> Any:
    """The sheet that has to be answered first, or the window itself. A sheet can have one of its own."""
    sheet = next(iter(_sheets_of(window)), None)
    return window if sheet is None else _topmost(sheet)


def _belongs_to(front: Any, window: int) -> bool:
    """Whether this is the window, or a sheet that hangs in it."""
    while front is not None:
        if _number(front) == window:
            return True
        front = _get(front, "AXParent") if _get(front, "AXRole") == "AXSheet" else None
    return False


def _tell(element: Any) -> dict[str, Any]:
    """Everything that is asked of a control, in one request. What it does not have is left out."""
    failed, values = AXUIElementCopyMultipleAttributeValues(element, _ASKED, 0, None)
    if failed or not values:
        return {}
    return {
        name: value
        for name, value in zip(_ASKED, values, strict=False)
        if value is not None and not (isinstance(value, AXValueRef) and AXValueGetType(value) == _AN_ERROR)
    }


def _inside(element: Any, told: dict[str, Any]) -> Any:
    """What it holds. Of a long list only what can be seen, and a short one as a whole: the rest of it has to be scrolled
    to, and can be chosen all the same."""
    seen = told.get("AXVisibleRows")
    if seen:
        failed, count = AXUIElementGetAttributeValueCount(element, "AXRows", None)
        if not failed and len(seen) < count <= _A_SHORT_LIST:
            return _get(element, "AXRows") or seen
    return seen or told.get("AXChildren") or ()


def _around(element: Any) -> _Area | None:
    """The part of the window in which this can be seen, if it is in one that scrolls."""
    while element is not None and _get(element, "AXRole") != "AXScrollArea":
        element = _get(element, "AXParent")
    return _area(_tell(element)) if element is not None else None


def _area(told: dict[str, Any]) -> _Area | None:
    place, size = told.get("AXPosition"), told.get("AXSize")
    if not isinstance(place, AXValueRef) or not isinstance(size, AXValueRef):
        return None
    (one, at), (other, large) = AXValueGetValue(place, _A_POINT, None), AXValueGetValue(size, _A_SIZE, None)
    return _Area(at.x, at.y, at.x + large.width, at.y + large.height) if one and other else None


def _text(value: Any) -> str:
    return str(value) if isinstance(value, str) else ""


def _named(element: Any, told: dict[str, Any], role: str) -> str:
    """What a control is called: by itself, by the words beside it, or by what stands in it."""
    if role == "text":
        return _text(told.get("AXValue")) or _text(told.get("AXTitle")) or _text(told.get("AXDescription"))
    for name in ("AXTitle", "AXDescription"):
        if said := _text(told.get(name)).strip():
            return said
    if (beside := told.get("AXTitleUIElement")) is not None:
        said = _text(_get(beside, "AXValue")) or _text(_get(beside, "AXTitle"))
        if said.strip():
            return said.strip()
    if role in {"link", "listitem", "treeitem", "button", "tab", "menuitem"} and (inside := _written_in(element)):
        return inside
    looks_for = "Search" if told.get("AXSubrole") == "AXSearchField" else ""
    return _text(told.get("AXPlaceholderValue")) or _text(told.get("AXHelp")) or looks_for


def _called_by_what_is_beside(control: Control, seen: list[Control]) -> Control:
    """A field without a name has it from the words on its left, as whoever fills it in reads it."""
    if control.name or control.role not in WRITABLE:
        return control
    middle = control.top + control.height // 2
    beside = [
        text
        for text in seen
        if text.role == "text"
        and text.top <= middle <= text.top + text.height
        and 0 <= control.left + _TOUCH - text.left - text.width <= _BESIDE
    ]
    nearest = max(beside, key=lambda text: text.left + text.width, default=None)
    return control if nearest is None else replace(control, name=nearest.name.strip(" :*\n"))


def _titled(window: Any, called: str) -> str:
    """What stands on a window, or else what it shows, or else what its program is called. A sheet says what it is for."""
    said = _text(_get(window, "AXTitle"))
    if not said and _get(window, "AXRole") == "AXSheet":
        said = _text(_get(window, "AXDescription")).capitalize()
    return said or _chosen_in(window) or called


def _chosen_in(window: Any) -> str:
    """The page that a window shows, by what is chosen at its side. The settings of macOS have no other title."""
    waiting, looked = [window], 0
    while waiting and looked < 40:
        one, looked = waiting.pop(0), looked + 1
        role = _get(one, "AXRole")
        if role == "AXOutline":
            return next(filter(None, map(_written_in, _get(one, "AXSelectedRows") or ())), "")
        if role in {"AXWindow", "AXGroup", "AXSplitGroup", "AXScrollArea"}:
            waiting += _get(one, "AXChildren") or ()
    return ""


def _written_in(element: Any) -> str:
    """The words inside of a row, a link or a button, as far as they are few. A sign beside them has a name too, which is
    only told where there are no words."""
    found, signs, waiting, looked = list[str](), list[str](), [element], 0
    while waiting and looked < 24 and len(found) < 6:
        told, looked = _tell(waiting.pop(0)), looked + 1
        words = told.get("AXRole") in {"AXStaticText", "AXTextField"}
        said = _text(told.get("AXValue" if words else "AXDescription")).strip()
        if said and (words or looked > 1):
            (found if words else signs).append(said)
        else:
            waiting += told.get("AXChildren") or ()
    return " ".join(found or signs)


def _described(
    number: int, element: Any, told: dict[str, Any], area: _Area | None, whatever: bool = False
) -> Control | None:
    """What the program says of a control. `whatever` it is, also where it has no part in a form."""
    kind = _text(told.get("AXSubrole"))
    role = _BY_KIND.get(kind) or _ROLES.get(_text(told.get("AXRole")), "")
    # A picture that can be chosen is a file in a folder that shows its files as pictures.
    if told.get("AXRole") == "AXImage" and "AXSelected" in told and told.get("AXTitle"):
        role = "listitem"
    if (not role and not whatever) or area is None:
        return None
    password, value = kind == "AXSecureTextField", told.get("AXValue")
    # A button that opens a menu is of the same kind as a list, and holds nothing that was chosen.
    if told.get("AXRole") == "AXPopUpButton" and not _text(value):
        role = "button"
    lists = role == "combobox"
    held = _text(value)[:_LETTERS] if role in {"edit", "combobox"} and not password else ""
    return Control(
        number,
        _named(element, told, role),
        role,
        enabled=bool(told.get("AXEnabled", True)),
        password=password,
        left=int(area.left),
        top=int(area.top),
        width=int(area.right - area.left),
        height=int(area.bottom - area.top),
        value=held,
        state=_stands(role, _text(told.get("AXRole")), told),
        long=told.get("AXRole") == "AXTextArea",
        key=_text(told.get("AXIdentifier")) or _text(told.get("AXDOMIdentifier")),
        choices=_choices(told) if lists else (),
    )


def _stands(role: str, own: str, told: dict[str, Any]) -> str:
    """How a box, one of several, or something that opens stands at this moment."""
    value = told.get("AXValue")
    if role == "checkbox":
        return {0: "off", 1: "on"}.get(int(value), "mixed") if isinstance(value, int | float) else ""
    if role in {"radio", "tab"}:
        return "chosen" if value or told.get("AXSelected") else ""
    if role in {"listitem", "treeitem"}:
        return "chosen" if told.get("AXSelected") else ""
    if own == "AXDisclosureTriangle":
        return "open" if value else "closed"
    if own in {"AXPopUpButton", "AXMenuButton"}:
        return "closed"
    if role != "button":
        return ""
    # A page says of every button that it is not open. Of one that opens nothing, that means nothing.
    return "open" if told.get("AXExpanded") else "closed" if told.get("AXHasPopup") else ""


def _choices(told: dict[str, Any]) -> tuple[str, ...]:
    """The entries of a list, where it tells them without being opened."""
    entries = [entry for menu in (told.get("AXChildren") or ())[:1] for entry in (_get(menu, "AXChildren") or ())[:24]]
    return tuple(filter(None, (_text(_get(entry, "AXTitle")) for entry in entries)))


def _windows_of(process: int) -> list[Any]:
    return list(_get(AXUIElementCreateApplication(process), "AXWindows") or ())


def _numbered() -> Callable[[Any], int]:
    """How to learn the number that Quartz has for a window of the accessibility layer. macOS has a call for it, and says
    nothing of it. Every program that arranges windows uses it."""
    known: dict[str, Any] = {}
    with contextlib.suppress(Exception):
        library = NSBundle.bundleWithIdentifier_("com.apple.HIServices")
        objc.loadBundleFunctions(library, known, [("_AXUIElementGetWindow", b"i^{__AXUIElement=}o^I")])
    ask = known.get("_AXUIElementGetWindow")

    def number(element: Any) -> int:
        if ask is not None:
            failed, found = ask(element, None)
            return 0 if failed else int(found)
        return _by_its_place(element)

    return number


def _by_its_place(element: Any) -> int:
    """The same by where the window is, for a macOS that has no such call any more."""
    told, wanted = _tell(element), 0
    area = _area(told)
    for one in Quartz.CGWindowListCopyWindowInfo(_ALL, Quartz.kCGNullWindowID) or ():
        place = one["kCGWindowBounds"]
        if area and (place["X"], place["Y"], place["Width"], place["Height"]) == (
            *(area.left, area.top),
            *(area.right - area.left, area.bottom - area.top),
        ):
            wanted = wanted or int(one["kCGWindowNumber"])
    return wanted


_number = _numbered()


# -- what Quartz knows of a window ------------------------------------------------------------


def _about(window: int) -> Any:
    found = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionIncludingWindow, window) if window else ()
    if not found:
        raise HandsError("This window was closed.")
    return found[0]


def _process(window: int) -> int:
    return int(_about(window)["kCGWindowOwnerPID"])


def _frame(window: int) -> _Area:
    place = _about(window)["kCGWindowBounds"]
    return _Area(place["X"], place["Y"], place["X"] + place["Width"], place["Y"] + place["Height"])


def _shown() -> Iterator[Any]:
    """Everything that is on the screen, from front to back."""
    yield from Quartz.CGWindowListCopyWindowInfo(_ON_SCREEN, Quartz.kCGNullWindowID) or ()


def _in_front() -> int:
    return next((int(one["kCGWindowNumber"]) for one in _shown() if not one["kCGWindowLayer"]), 0)


def _menus_over(process: int) -> list[int]:
    """The menus and lists that a program has open, the lowest first."""
    found = [
        int(one["kCGWindowNumber"])
        for one in _shown()
        if one["kCGWindowOwnerPID"] == process and one["kCGWindowLayer"] >= _A_MENU
    ]
    return found[::-1]


def _is_there(window: int, at: tuple[int, int]) -> None:
    """Whether a press at this place reaches this program. The windows of NEXUS let the mouse through while it works."""
    own, process = _own_processes(), _process(window)
    for one in _shown():
        place = one["kCGWindowBounds"]
        inside = _Area(place["X"], place["Y"], place["X"] + place["Width"], place["Y"] + place["Height"]).holds(*at)
        if not inside or one["kCGWindowOwnerPID"] in own or not one.get("kCGWindowAlpha", 1):
            continue
        if one["kCGWindowOwnerPID"] == process:
            return
        # The bar at the top, the Dock and notices are drawn over everything, and mostly through.
        if one["kCGWindowLayer"] <= 0:
            break
    raise HandsError("Something else lies over that place of the window, so nothing was done there.")


def _painted(window: int, area: _Area) -> Any:
    """The window as macOS draws it for whoever asks, with one point of the picture for each point of the screen."""
    import numpy as np
    from PIL import Image

    size = max(1, round(area.right - area.left)), max(1, round(area.bottom - area.top))
    if (drawn := permissions.picture(window)) is None:
        return None
    with Image.open(io.BytesIO(drawn)) as picture:
        whole = picture.convert("RGB")
        points = np.asarray(whole if whole.size == size else whole.resize(size, Image.Resampling.LANCZOS))
    return points[:, :, ::-1].copy()


def _letters(line: str) -> Iterator[str]:
    """One after the other, each with the signs that belong to it."""
    now = ""
    for sign in line:
        belongs = unicodedata.combining(sign) or sign in "\u200d\ufe0f" or now.endswith("\u200d")
        if now and not belongs:
            yield now
            now = ""
        now += sign
    if now:
        yield now


def _place_of(key: str) -> int:
    """Where a key lies on this keyboard."""
    if len(key) == 1:
        CFPreferencesAppSynchronize("com.apple.HIToolbox")
        layout = str(CFPreferencesCopyAppValue("AppleCurrentKeyboardLayoutInputSourceID", "com.apple.HIToolbox") or "")
        other = _IN_FRENCH if any(name in layout for name in ("French", "AZERTY", "Belgian")) else {}
        other = _IN_GERMAN if any(name in layout for name in ("German", "QWERTZ", "Austrian", "Swiss")) else other
        if key in other:
            return other[key]
    if key not in _KEYS:
        raise HandsError(f"There is no key “{key}”.")
    return _KEYS[key]


def _own_processes() -> set[int]:
    """This service, and the window that started it."""
    own = {os.getpid()}
    with contextlib.suppress(psutil.Error):
        parent = psutil.Process().parent()
        if parent and parent.name().casefold().startswith("nexus"):
            own.add(parent.pid)
    return own
