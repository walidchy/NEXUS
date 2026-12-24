"""Windows: UI Automation describes the controls, SendInput moves and types."""

import contextlib
import ctypes
import os
import sys
import threading
import time
from ctypes import wintypes
from pathlib import PureWindowsPath
from typing import Any

import psutil

from nexus.infrastructure.hands.base import Control, Hands, HandsError, Window

assert sys.platform == "win32"

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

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
_INVOKE, _TOGGLE, _SELECT, _EXPAND = 10000, 10015, 10010, 10005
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
    "f2": 0x71,
    "f5": 0x74,
    "f11": 0x7A,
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


class WindowsHands(Hands):
    def __init__(self) -> None:
        # COM objects belong to the thread that made them. Tools run in worker threads.
        self._local = threading.local()
        with contextlib.suppress(AttributeError, OSError):
            user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

    def _automation(self) -> tuple[Any, Any]:
        if not hasattr(self._local, "automation"):
            import comtypes
            import comtypes.client

            comtypes.CoInitialize()
            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen import UIAutomationClient as types

            self._local.types = types
            self._local.automation = comtypes.client.CreateObject(
                "{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=types.IUIAutomation
            )
        return self._local.automation, self._local.types

    # -- windows ------------------------------------------------------------------------------

    def windows(self) -> list[Window]:
        own = _own_processes()
        found: list[Window] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visit(handle: int, _: int) -> bool:
            if not user32.IsWindowVisible(handle) or user32.GetWindow(handle, 4):  # owned windows are dialogs
                return True
            size = user32.GetWindowTextLengthW(handle)
            cloaked = wintypes.DWORD()
            ctypes.windll.dwmapi.DwmGetWindowAttribute(
                wintypes.HWND(handle), 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
            )
            if size == 0 or cloaked.value:
                return True
            text = ctypes.create_unicode_buffer(size + 1)
            user32.GetWindowTextW(handle, text, size + 1)
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
            if pid.value in own or text.value == "Program Manager":
                return True
            name = ""
            with contextlib.suppress(psutil.Error):
                name = PureWindowsPath(psutil.Process(pid.value).name()).stem
            found.append(Window(handle, text.value, name))
            return True

        user32.EnumWindows(visit, 0)
        return found

    def show(self, window: int, state: str) -> None:
        self._exists(window)
        if state == "minimise":
            user32.ShowWindow(window, 6)
            return
        user32.ShowWindow(window, 3 if state == "maximise" else 9 if user32.IsIconic(window) else 5)
        self._front(window)

    def _front(self, window: int) -> None:
        if user32.GetForegroundWindow() == window:
            return
        # Windows only lets the active program give focus away. A tap on Alt counts as activity.
        _send([_key(0x12), _key(0x12, flags=2)])
        user32.SetForegroundWindow(window)
        for _ in range(20):
            if user32.GetForegroundWindow() == window:
                return
            time.sleep(0.05)
        raise HandsError("Windows kept this application in the background.")

    def close(self, window: int) -> None:
        self._exists(window)
        user32.PostMessageW(window, 0x0010, 0, 0)  # WM_CLOSE: the application may still ask to save

    @staticmethod
    def _exists(window: int) -> None:
        if not user32.IsWindow(window):
            raise HandsError("This window was closed.")

    # -- controls -----------------------------------------------------------------------------

    def controls(self, window: int) -> list[Control]:
        """Every named control in one request. The elements stay in this thread for `press`."""
        self._exists(window)
        automation, types = self._automation()
        cache = automation.CreateCacheRequest()
        for property_id in (_NAME, _TYPE, _RECT, _ENABLED, _PASSWORD, _OFFSCREEN):
            cache.AddProperty(property_id)
        root = automation.ElementFromHandle(window)
        elements = root.FindAllBuildCache(types.TreeScope_Descendants, automation.ControlViewCondition, cache)
        self._local.elements = {}
        found = []
        for index in range(min(elements.Length, 4000)):
            element = elements.GetElement(index)
            role = _ROLES.get(element.CachedControlType)
            if role is None or element.CachedIsOffscreen:
                continue
            area = element.CachedBoundingRectangle
            self._local.elements[index] = element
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

    def press(self, window: int, control: Control) -> None:
        element = getattr(self._local, "elements", {}).get(control.id)
        _, types = self._automation()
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
                    return
        # Some controls only react to a real click.
        self._front(window)
        x, y = control.center
        user32.SetCursorPos(x, y)
        _send(
            [
                _Input(0, _Union(mouse=_Mouse(0, 0, 0, 0x0002, 0, None))),
                _Input(0, _Union(mouse=_Mouse(0, 0, 0, 0x0004, 0, None))),
            ]
        )

    def write(self, window: int, text: str, control: Control | None) -> None:
        self._front(window)
        if control is not None:
            element = getattr(self._local, "elements", {}).get(control.id)
            if element:
                element.SetFocus()
                time.sleep(0.05)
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
            _send([_Input(0, _Union(mouse=_Mouse(0, 0, step & 0xFFFFFFFF, 0x0800, 0, None)))])
            time.sleep(0.015)

    def pointer(self) -> tuple[int, int]:
        point = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(point))
        return point.x, point.y

    def interrupted(self) -> bool:
        return bool(user32.GetAsyncKeyState(_VK["esc"]) & 0x8000)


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
