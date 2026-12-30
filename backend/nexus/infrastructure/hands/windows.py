"""Windows: UI Automation describes the controls, SendInput moves and types."""

import contextlib
import ctypes
import os
import queue
import re
import sys
import threading
import time
from collections.abc import Callable, Collection
from concurrent.futures import Future
from ctypes import wintypes
from pathlib import Path, PureWindowsPath
from typing import Any
from uuid import UUID

import psutil

from nexus.infrastructure.hands.base import Control, Hands, HandsError, Window

assert sys.platform == "win32"

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
ole32, shell32 = ctypes.WinDLL("ole32"), ctypes.WinDLL("shell32")

_ROLES = {
    50000: "button",
    50002: "checkbox",
    50003: "combobox",
    50004: "edit",
    50005: "link",
    50007: "listitem",
    50011: "menuitem",
    50013: "radio",
    50019: "tab",
    50020: "text",
    50024: "treeitem",
    50029: "listitem",
    50030: "document",
    50031: "splitbutton",
}
_NAME, _TYPE, _RECT, _ENABLED, _PASSWORD, _OFFSCREEN = 30005, 30003, 30001, 30010, 30019, 30022
_KEY, _HANDLE, _VALUE, _READ_ONLY, _TOGGLED, _CHOSEN, _EXPANDED = 30011, 30020, 30045, 30046, 30086, 30079, 30070
_HAS_VALUE, _HAS_TEXT, _HAS_TOGGLE, _HAS_CHOICE, _HAS_MORE = 30043, 30040, 30041, 30036, 30028
_CAN_BE_SCROLLED_TO = 30035
_PATIENCE = 15.0
_INVOKE, _TOGGLE, _SELECT, _EXPAND, _TEXT, _SET = 10000, 10015, 10010, 10005, 10014, 10002
_CHOSEN_IN = 10001
# The bar of the title, scroll bars and their handles, and the head of a table: they are around everything, and say nothing.
_FRAME = frozenset({50014, 50027, 50034, 50037})
_COMBOBOX, _EDIT, _DOCUMENT, _LIST = 50003, 50004, 50030, 50008
_OWNER = 3  # asked with this, Windows names the window that a dialog belongs to, over all steps
# The Start menu, and the search that opens with it.
_OVER_ALL = frozenset({"startmenuexperiencehost", "searchhost", "searchapp"})
# A field of Windows itself, of its kind for longer texts, and either of them in a program made with Windows Forms.
_A_FIELD = re.compile(r"(?i)(?:WindowsForms10\.)?(?:Edit(?:$|\.)|RichEdit)")
_LINES, _CLOSED = 0x0004, 0x0800  # it has more than one line; it can only be read
# What such a field is told: how long its text is, which part of it is marked, and what comes in the place of that part.
_WM_GETTEXTLENGTH, _EM_SETSEL, _EM_REPLACESEL = 0x000E, 0x00B1, 0x00C2
# What a list of Windows is asked: how many entries it has, how long one is, and what it says.
_CB_GETCOUNT, _CB_GETLBTEXTLEN, _CB_GETLBTEXT = 0x0146, 0x0149, 0x0148
# The folders that every user has. Windows knows them by these numbers, wherever they are.
_OF_THE_USER = UUID("5e6c858f-0e22-4760-9afe-ea3317b67173")
_FOLDERS = {
    "Desktop": UUID("b4bfcc3a-db2c-424c-b029-7fe99a87c641"),
    "Documents": UUID("fdd39ad0-238f-46af-adb4-6c85480369c7"),
    "Downloads": UUID("374de290-123f-4565-9164-39c4925e467b"),
    "Pictures": UUID("33e28130-4e1e-4676-835a-98395c3bc3bb"),
}
# How much of a text is read. A model that runs on this computer holds little more.
_LETTERS = 6000
_VK = {
    "enter": 0x0D,
    "esc": 0x1B,
    "tab": 0x09,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    **{f"f{number}": 0x6F + number for number in range(1, 13)},
    "ctrl": 0x11,
    "shift": 0x10,
    "alt": 0x12,
    "plus": 0xBB,
    "minus": 0xBD,
}


class _Mouse(ctypes.Structure):
    _fields_ = (
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("data", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("extra", ctypes.c_void_p),
    )


class _Key(ctypes.Structure):
    _fields_ = (
        ("vk", wintypes.WORD),
        ("scan", wintypes.WORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("extra", ctypes.c_void_p),
    )


class _Union(ctypes.Union):
    _fields_ = (("mouse", _Mouse), ("key", _Key))


class _Input(ctypes.Structure):
    _fields_ = (("type", wintypes.DWORD), ("body", _Union))


def _send(events: list[_Input]) -> None:
    array = (_Input * len(events))(*events)
    if user32.SendInput(len(events), array, ctypes.sizeof(_Input)) != len(events):
        # Windows blocks input to programs that run with more rights than NEXUS.
        raise HandsError("Windows does not let NEXUS type into this application.")


def _key(vk: int = 0, scan: int = 0, flags: int = 0) -> _Input:
    return _Input(1, _Union(key=_Key(vk, scan, flags, 0, None)))


def _mouse(flags: int, data: int = 0) -> _Input:
    return _Input(0, _Union(mouse=_Mouse(0, 0, data, flags, 0, None)))


class _Thread(ctypes.Structure):
    """What Windows says about the thread of the window in front: `focus` is the window that gets the keys."""

    _fields_ = (
        ("size", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("active", wintypes.HWND),
        ("focus", wintypes.HWND),
        ("capture", wintypes.HWND),
        ("menu", wintypes.HWND),
        ("moved", wintypes.HWND),
        ("caret", wintypes.HWND),
        ("area", wintypes.RECT),
    )


def _field_with_the_cursor(lines: bool = False) -> int:
    """The field in which the cursor is, if it is a window of its own, as in most programs of some age, and in Notepad.

    Such a field takes a text in one message. The Notepad of Windows 11 has to be written to like this: of letters that come
    as fast as a program types them, it repeats one and loses the others.
    """
    thread = _Thread()
    thread.size = ctypes.sizeof(thread)
    if not user32.GetGUIThreadInfo(0, ctypes.byref(thread)) or not thread.focus:
        return 0
    style = user32.GetWindowLongW(wintypes.HWND(thread.focus), -16)
    if not _A_FIELD.match(_class(thread.focus)) or style & _CLOSED or (lines and not style & _LINES):
        return 0
    return int(thread.focus)


def _tell(window: int, message: int, first: int = 0, second: Any = 0) -> int:
    """Send a message and wait for the answer, but not for ever. What comes with it is a number, a text, or room for one."""
    answer, what = ctypes.c_size_t(), wintypes.LPARAM(second) if isinstance(second, int) else second
    if isinstance(what, str):
        what = ctypes.c_wchar_p(what)
    sent = user32.SendMessageTimeoutW(
        wintypes.HWND(window), message, wintypes.WPARAM(first), what, 0x0002, 5000, ctypes.byref(answer)
    )
    if not sent:
        raise HandsError("This application does not answer.")
    return answer.value


def _class(window: int) -> str:
    name = ctypes.create_unicode_buffer(128)
    user32.GetClassNameW(wintypes.HWND(window), name, 128)
    return name.value


class _Automation:
    """One thread for everything about UI Automation, because its objects belong to a thread.

    An application that hangs also hangs whoever asks it something. The caller then gives up, this
    thread is left behind, and the next request starts a new one.
    """

    def __init__(self) -> None:
        self._work: queue.SimpleQueue[tuple[Callable[[], Any], Future[Any]]] | None = None
        self.elements: dict[int, Any] = {}
        self.client: Any = None
        self.types: Any = None

    def __call__[T](self, work: Callable[[], T]) -> T:
        if self._work is None:
            self._work = queue.SimpleQueue()
            threading.Thread(target=self._serve, args=(self._work,), name="ui automation", daemon=True).start()
        answer: Future[T] = Future()
        self._work.put((work, answer))
        try:
            return answer.result(_PATIENCE)
        except TimeoutError:
            self._work = None
            raise HandsError("This application does not answer.") from None

    def _serve(self, work: "queue.SimpleQueue[tuple[Callable[[], Any], Future[Any]]]") -> None:
        try:
            # Clients of UI Automation belong in the multithreaded apartment. comtypes reads this on import.
            sys.coinit_flags = 0  # type: ignore[attr-defined]
            import comtypes
            import comtypes.client

            comtypes.CoInitializeEx(0)
            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen import UIAutomationClient as types

            self.types = types
            self.client = comtypes.client.CreateObject(
                "{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=types.IUIAutomation
            )
            problem = None
        except Exception as error:
            problem = error
        while work is self._work:
            task, answer = work.get()
            if problem is not None:
                answer.set_exception(HandsError(f"Windows does not describe its controls: {problem}"))
                continue
            try:
                answer.set_result(task())
            except BaseException as error:
                answer.set_exception(error)


class WindowsHands(Hands):
    def __init__(self) -> None:
        self._automation = _Automation()
        with contextlib.suppress(AttributeError, OSError):
            user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

    # -- windows ------------------------------------------------------------------------------

    def windows(self) -> list[Window]:
        own = _own_processes()
        found: list[Window] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visit(handle: int, _: int) -> bool:
            if not user32.IsWindowVisible(handle) or user32.GetWindow(handle, 4):  # owned windows are dialogs
                return True
            cloaked = wintypes.DWORD()
            ctypes.windll.dwmapi.DwmGetWindowAttribute(
                wintypes.HWND(handle), 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
            )
            title = _title(handle)
            if not title or cloaked.value:
                return True
            process = _process(handle)
            if process in own or title == "Program Manager":
                return True
            found.append(Window(handle, title, _program(process)))
            return True

        user32.EnumWindows(visit, 0)
        return found

    def active(self, window: int, others: Collection[int] = ()) -> Window:
        self._exists(window)
        front, process, main = user32.GetForegroundWindow(), _process(window), user32.GetAncestor(window, _OWNER)
        if front and _process(front) == process and _title(front):
            # What a program shows after a button was pressed may also be a window beside this one.
            beside = user32.GetAncestor(front, _OWNER)
            window, main = (window, main) if beside in {main, *others} else (front, beside)
        over = user32.GetLastActivePopup(main)
        # A dialog that has to be answered first shuts off the window below it. Another one, like that for a search, is
        # only meant while the task is in it or it is in front.
        meant = over != main and (over in {front, window} or not user32.IsWindowEnabled(main))
        for found in (over, window, main) if meant else (window, main):
            if user32.IsWindowVisible(found) and _title(found):
                return Window(found, _title(found), _program(process))
        raise HandsError("This window was closed.")

    def show(self, window: int, state: str) -> None:
        self._exists(window)
        if state == "minimise":
            user32.ShowWindow(window, 6)
            return
        user32.ShowWindow(window, 3 if state == "maximise" else 9 if user32.IsIconic(window) else 5)
        self._front(window)

    def _front(self, window: int) -> None:
        front = user32.GetForegroundWindow()
        if front == window:
            return
        if _program(_process(front)).casefold() in _OVER_ALL:
            # Nothing comes in front of the Start menu and its search until they are closed, which Escape does.
            _send([_key(_VK["esc"]), _key(_VK["esc"], flags=2)])
            time.sleep(0.3)
        # Windows lets only that program choose the window in front from which the last input came. The mouse that moves by
        # nothing is input, and so is a tap on Alt, which some programs take for a call of their menu.
        for nudge in ([_mouse(0x0001)], [_key(0x12), _key(0x12, flags=2)]):
            _send(nudge)
            user32.SetForegroundWindow(window)
            for _ in range(10):
                if user32.GetForegroundWindow() == window:
                    return
                time.sleep(0.05)
        raise HandsError("Windows kept this application in the background.")

    def picture(self, window: int) -> Any:
        """Windows draws the window anew for this, so what lies over it is not in the picture."""
        import numpy as np

        area = wintypes.RECT()
        if (
            not user32.IsWindow(window)
            or user32.IsIconic(window)
            or not user32.GetWindowRect(window, ctypes.byref(area))
        ):
            return None
        width, height = area.right - area.left, area.bottom - area.top
        if width < 50 or height < 50:
            return None
        gdi32 = ctypes.WinDLL("gdi32")
        for function in (
            user32.GetWindowDC,
            gdi32.CreateCompatibleDC,
            gdi32.CreateCompatibleBitmap,
            gdi32.SelectObject,
        ):
            function.restype = ctypes.c_void_p
        of_window = ctypes.c_void_p(user32.GetWindowDC(wintypes.HWND(window)))
        memory = ctypes.c_void_p(gdi32.CreateCompatibleDC(of_window))
        bitmap = ctypes.c_void_p(gdi32.CreateCompatibleBitmap(of_window, width, height))
        before = ctypes.c_void_p(gdi32.SelectObject(memory, bitmap))
        try:
            # 2 is PW_RENDERFULLCONTENT: without it a browser, which draws with the graphics card, comes out black.
            if not user32.PrintWindow(wintypes.HWND(window), memory, 2):
                return None
            # 40 bytes of BITMAPINFOHEADER: its size, width, height (negative: from the top), planes, bits per point.
            header = (ctypes.c_uint32 * 10)(40, width, (-height) & 0xFFFFFFFF, 1 | (32 << 16), 0, 0, 0, 0, 0, 0)
            points = np.empty((height, width, 4), dtype=np.uint8)
            # A bitmap is read while no device holds it.
            gdi32.SelectObject(memory, before)
            rows = gdi32.GetDIBits(memory, bitmap, 0, height, points.ctypes.data_as(ctypes.c_void_p), header, 0)
            if rows != height or not points[:, :, :3].any():
                return None
            return points[:, :, :3].copy()
        finally:
            gdi32.SelectObject(memory, before)
            gdi32.DeleteObject(bitmap)
            gdi32.DeleteDC(memory)
            user32.ReleaseDC(wintypes.HWND(window), of_window)

    def close(self, window: int) -> None:
        self._exists(window)
        user32.PostMessageW(window, 0x0010, 0, 0)  # WM_CLOSE: the application may still ask to save

    @staticmethod
    def _exists(window: int) -> None:
        if not user32.IsWindow(window):
            raise HandsError("This window was closed.")

    # -- controls -----------------------------------------------------------------------------

    def controls(self, window: int) -> list[Control]:
        self._exists(window)
        return self._answered(window, lambda: self._controls(window))

    def _answered[T](self, window: int, read: Callable[[], T]) -> T:
        for turn in range(4):
            try:
                return self._automation(read)
            except HandsError:
                raise
            except Exception:
                # A window that is opening a list, closing a tab, or going away, has no answer for a moment.
                time.sleep(0.2 * (turn + 1))
        self._exists(window)
        raise HandsError("This application does not say what is in its window.")

    def _controls(self, window: int) -> list[Control]:
        """Every named control in one request. The elements are kept for `press` and `write`."""
        automation, types = self._automation.client, self._automation.types
        cache = automation.CreateCacheRequest()
        for property_id in (_NAME, _TYPE, _RECT, _ENABLED, _PASSWORD, _OFFSCREEN):
            cache.AddProperty(property_id)
        root = automation.ElementFromHandle(window)
        elements = root.FindAllBuildCache(types.TreeScope_Descendants, automation.ControlViewCondition, cache)
        self._automation.elements = {}
        found = []
        for index in range(min(elements.Length, 4000)):
            element = elements.GetElement(index)
            role = _ROLES.get(element.CachedControlType)
            if role is None or element.CachedIsOffscreen:
                continue
            area = element.CachedBoundingRectangle
            self._automation.elements[index] = element
            found.append(
                Control(
                    index,
                    element.CachedName or "",
                    role,
                    bool(element.CachedIsEnabled),
                    bool(element.CachedIsPassword),
                    area.left,
                    area.top,
                    area.right - area.left,
                    area.bottom - area.top,
                )
            )
        return found

    def look(self, window: int) -> list[Control]:
        self._exists(window)
        if user32.IsIconic(window):
            # A minimised window describes nothing of itself.
            user32.ShowWindow(window, 9)
            time.sleep(0.3)
        line = 56 * (user32.GetDpiForWindow(window) or 96) / 96
        return self._answered(window, lambda: self._look(window, line))

    def _look(self, window: int, line: float) -> list[Control]:
        """The tree of the window in one request, read from top to bottom. `line` is the height of a line of a form."""
        automation, types = self._automation.client, self._automation.types
        cache = automation.CreateCacheRequest()
        for property_id in (
            *(_NAME, _TYPE, _RECT, _ENABLED, _PASSWORD, _OFFSCREEN),
            *(_KEY, _HANDLE, _VALUE, _READ_ONLY, _TOGGLED, _CHOSEN),
            *(_EXPANDED, _HAS_VALUE, _HAS_TEXT, _HAS_TOGGLE, _HAS_CHOICE, _HAS_MORE, _CAN_BE_SCROLLED_TO),
        ):
            cache.AddProperty(property_id)
        cache.TreeScope = types.TreeScope_Subtree
        cache.TreeFilter = automation.ControlViewCondition
        self._automation.elements = {}
        found: list[Control] = []
        waiting = [automation.ElementFromHandleBuildCache(window, cache)]
        while waiting and len(self._automation.elements) < 4000:
            element = waiting.pop()
            kind = element.CachedControlType
            if kind in _FRAME:
                continue
            below, named = _children(element), element
            if kind == _COMBOBOX:
                # The field in it is where one writes. Of the rest only the list counts, once it is open.
                field = next((one for one in below if one.CachedControlType == _EDIT), None)
                below = [one for one in below if one.CachedControlType == _LIST]
                element, kind = (field, _EDIT) if field is not None else (element, kind)
            waiting += reversed(below)
            role, beyond = _ROLES.get(kind), bool(element.CachedIsOffscreen)
            if role is None or (beyond and not element.GetCachedPropertyValue(_CAN_BE_SCROLLED_TO)):
                continue
            area, password = element.CachedBoundingRectangle, bool(element.CachedIsPassword)
            value = "" if password else self._holds(element, kind)
            if kind in {_EDIT, _DOCUMENT} and element.GetCachedPropertyValue(_READ_ONLY) and not password:
                role = "text"  # it can be read, and not written into
            number = len(self._automation.elements)
            self._automation.elements[number] = element
            found.append(
                Control(
                    number,
                    element.CachedName or named.CachedName or "",
                    role,
                    enabled=bool(element.CachedIsEnabled),
                    password=password,
                    left=area.left,
                    top=area.top,
                    width=area.right - area.left,
                    height=area.bottom - area.top,
                    value=value,
                    state=_stands(element, role),
                    long=kind == _DOCUMENT or (kind == _EDIT and _takes_lines(element, area.bottom - area.top, line)),
                    key=named.CachedAutomationId or element.CachedAutomationId or "",
                    choices=_choices(element.GetCachedPropertyValue(_HANDLE)) if kind == _COMBOBOX else (),
                    beyond=beyond,
                )
            )
        return found

    def _holds(self, element: Any, kind: int) -> str:
        """The text of a field, or what a list stands at."""
        if element.GetCachedPropertyValue(_HAS_VALUE):
            return str(element.GetCachedPropertyValue(_VALUE) or "")[:_LETTERS]
        if kind == _COMBOBOX:
            with contextlib.suppress(Exception):
                list_ = element.GetCurrentPattern(_CHOSEN_IN)
                chosen = list_.QueryInterface(
                    self._automation.types.IUIAutomationSelectionPattern
                ).GetCurrentSelection()
                return ", ".join(chosen.GetElement(index).CurrentName or "" for index in range(chosen.Length))
        if kind in {_EDIT, _DOCUMENT} and element.GetCachedPropertyValue(_HAS_TEXT):
            with contextlib.suppress(Exception):
                text = element.GetCurrentPattern(_TEXT).QueryInterface(self._automation.types.IUIAutomationTextPattern)
                return str(text.DocumentRange.GetText(_LETTERS) or "")
        return ""

    def press(self, window: int, control: Control) -> None:
        with contextlib.suppress(HandsError):
            # A list or a menu that opens in a window behind another one shuts again at once.
            self._front(window)
        if self._automation(lambda: self._activate(control)):
            return
        # Some controls only react to a real click.
        if control.beyond:
            raise HandsError("That is out of sight, and cannot be pressed there.")
        self._front(window)
        x, y = control.center
        user32.SetCursorPos(x, y)
        _send([_mouse(0x0002), _mouse(0x0004)])

    def _activate(self, control: Control) -> bool:
        """Press through the accessibility layer, which works even when something covers the control."""
        element, types = self._automation.elements.get(control.id), self._automation.types
        for pattern_id, interface, method in (
            (_INVOKE, "IUIAutomationInvokePattern", "Invoke"),
            (_TOGGLE, "IUIAutomationTogglePattern", "Toggle"),
            (_SELECT, "IUIAutomationSelectionItemPattern", "Select"),
            (_EXPAND, "IUIAutomationExpandCollapsePattern", "Expand"),
        ):
            with contextlib.suppress(Exception):
                pattern = element.GetCurrentPattern(pattern_id) if element else None
                if pattern:
                    getattr(pattern.QueryInterface(getattr(types, interface)), method)()
                    return True
        return False

    def write(self, window: int, text: str, control: Control | None) -> None:
        self._front(window)
        if control is not None:
            self._enter(control)
        self._type(text)

    def fill(self, window: int, text: str, control: Control, after: bool = False) -> None:
        if control.role == "combobox" and self._automation(lambda: self._choose(control, text)):
            return
        self._front(window)
        self._enter(control)
        if field := _field_with_the_cursor():
            _tell(field, _EM_SETSEL, _tell(field, _WM_GETTEXTLENGTH) if after else 0, -1)
        else:
            held, key = _VK["ctrl"], _VK["end"] if after else ord("A")
            _send([_key(held), _key(key), _key(key, flags=2), _key(held, flags=2)])
            time.sleep(0.05)
        self._type(text)

    def _choose(self, control: Control, text: str) -> bool:
        """Put a list to this entry. Lists take no letters that a program types, but they can be told."""
        automation, types = self._automation.client, self._automation.types
        element = self._automation.elements.get(control.id)
        if element is None:
            return False
        with contextlib.suppress(Exception):
            value = element.GetCurrentPattern(_SET).QueryInterface(types.IUIAutomationValuePattern)
            if not value.CurrentIsReadOnly:
                value.SetValue(text)
                return True
        with contextlib.suppress(Exception):
            shown = element.GetCurrentPattern(_EXPAND).QueryInterface(types.IUIAutomationExpandCollapsePattern)
            shown.Expand()
            time.sleep(0.3)
            entry = element.FindFirst(types.TreeScope_Descendants, automation.CreatePropertyCondition(_NAME, text))
            if entry:
                entry.GetCurrentPattern(_SELECT).QueryInterface(types.IUIAutomationSelectionItemPattern).Select()
            shown.Collapse()
            return bool(entry)
        return False

    def _enter(self, control: Control) -> None:
        """Put the cursor into this field."""
        if element := self._automation.elements.get(control.id):
            self._automation(element.SetFocus)
            time.sleep(0.05)

    def _type(self, text: str) -> None:
        if (field := _field_with_the_cursor("\n" in text)) and not self.interrupted():
            _tell(field, _EM_REPLACESEL, 1, text.replace("\n", "\r\n"))
            return
        events = []
        for unit in memoryview(text.encode("utf-16-le")).cast("H"):
            if unit == 0x0A:
                events += [_key(_VK["enter"]), _key(_VK["enter"], flags=2)]
            else:
                events += [_key(scan=unit, flags=4), _key(scan=unit, flags=6)]
        for start in range(0, len(events), 40):
            if self.interrupted():
                raise HandsError("You pressed Escape, so NEXUS stopped typing.")
            _send(events[start : start + 40])
            time.sleep(0.01)

    def keys(self, window: int, combination: str) -> None:
        self._front(window)
        codes = [_VK.get(part) or ord(part.upper()) for part in combination.split("+")]
        _send([*(_key(code) for code in codes), *(_key(code, flags=2) for code in reversed(codes))])

    def scroll(self, window: int, amount: int) -> None:
        self._front(window)
        area = wintypes.RECT()
        user32.GetWindowRect(window, ctypes.byref(area))
        user32.SetCursorPos((area.left + area.right) // 2, (area.top + area.bottom) // 2)
        step = -120 if amount > 0 else 120
        for _ in range(abs(amount) * 5):
            _send([_mouse(0x0800, step & 0xFFFFFFFF)])
            time.sleep(0.015)

    def pointer(self) -> tuple[int, int]:
        point = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(point))
        return point.x, point.y

    def folder(self, name: str, home: Path) -> Path | None:
        if name not in _FOLDERS or _place_of(_OF_THE_USER) != home:
            return None
        return _place_of(_FOLDERS[name])

    def interrupted(self) -> bool:
        return super().interrupted() or bool(user32.GetAsyncKeyState(_VK["esc"]) & 0x8000)


def _place_of(folder: UUID) -> Path | None:
    """Where Windows has this folder now, or nothing if it is not there."""
    found = ctypes.c_wchar_p()
    failed = shell32.SHGetKnownFolderPath(folder.bytes_le, 0, None, ctypes.byref(found))
    try:
        return Path(os.path.realpath(found.value)) if not failed and found.value else None
    finally:
        ole32.CoTaskMemFree(found)


def _title(window: int) -> str:
    size = user32.GetWindowTextLengthW(window)
    text = ctypes.create_unicode_buffer(size + 1)
    user32.GetWindowTextW(window, text, size + 1)
    return text.value


def _process(window: int) -> int:
    number = wintypes.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(number))
    return number.value


def _program(process: int) -> str:
    """The name of its file, without the end: `notepad`."""
    with contextlib.suppress(psutil.Error):
        return PureWindowsPath(psutil.Process(process).name()).stem
    return ""


def _children(element: Any) -> list[Any]:
    found = element.GetCachedChildren()
    return [found.GetElement(index) for index in range(found.Length)] if found else []


def _stands(element: Any, role: str) -> str:
    """How a box, one of several, or something that opens stands at this moment."""
    if role in {"radio", "tab", "listitem", "treeitem"} and element.GetCachedPropertyValue(_HAS_CHOICE):
        return "chosen" if element.GetCachedPropertyValue(_CHOSEN) else ""
    if role in {"checkbox", "button", "menuitem"} and element.GetCachedPropertyValue(_HAS_TOGGLE):
        return {0: "off", 1: "on"}.get(element.GetCachedPropertyValue(_TOGGLED), "mixed")
    if role in {"menuitem", "combobox", "splitbutton", "button"} and element.GetCachedPropertyValue(_HAS_MORE):
        return {0: "closed", 1: "open"}.get(element.GetCachedPropertyValue(_EXPANDED), "")
    return ""


def _choices(list_: int) -> tuple[str, ...]:
    """The entries of a list of Windows itself. While such a list is open, its window cannot be read."""
    if not list_ or "combobox" not in _class(list_).casefold():
        return ()
    found = []
    with contextlib.suppress(HandsError):
        for index in range(min(_tell(list_, _CB_GETCOUNT), 24)):
            text = ctypes.create_unicode_buffer(min(_tell(list_, _CB_GETLBTEXTLEN, index), 400) + 1)
            if len(text) <= 400:
                _tell(list_, _CB_GETLBTEXT, index, text)
                found.append(text.value)
    return tuple(filter(str.isprintable, filter(None, found)))


def _takes_lines(element: Any, height: int, line: float) -> bool:
    """Whether Enter makes a new line in this field. A plain field of Windows says so. Others are asked for their height."""
    handle = element.GetCachedPropertyValue(_HANDLE)
    if handle and _A_FIELD.match(_class(handle)):
        return bool(user32.GetWindowLongW(handle, -16) & _LINES)
    return height > line


def _own_processes() -> set[int]:
    """This service, the window that started it and the pages inside it.

    An application NEXUS opened is its child too, and is exactly what the user wants to operate.
    """
    own = {os.getpid()}
    with contextlib.suppress(psutil.Error):
        me = psutil.Process()
        parent = me.parent()
        shell = parent if parent and parent.name().lower().startswith("nexus") else me
        own.add(shell.pid)
        for child in shell.children(recursive=True):
            with contextlib.suppress(psutil.Error):
                if child.name().lower().startswith(("msedgewebview2", "nexus")):
                    own.add(child.pid)
    return own
