"""Somebody works in Notepad. Which way brings a window of another program in front of it?"""
import ctypes, subprocess, time
from ctypes import wintypes
user = ctypes.windll.user32; user.SetProcessDPIAware()
class Mouse(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG), ("data", wintypes.DWORD), ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("more", ctypes.c_size_t)]
class Key(ctypes.Structure):
    _fields_ = [("code", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("more", ctypes.c_size_t)]
class Either(ctypes.Union): _fields_ = [("key", Key), ("mouse", Mouse)]
class Input(ctypes.Structure): _fields_ = [("kind", wintypes.DWORD), ("one", Either)]
def send(one): user.SendInput(1, ctypes.byref(one), ctypes.sizeof(Input)); time.sleep(0.03)
def notepad(): return user.FindWindowW("Notepad", None)
def works():
    """A click into Notepad and a few letters."""
    user.SetWindowPos(notepad(), None, 20, 20, 900, 640, 0x0004 | 0x0010)
    user.SetCursorPos(840, 300); time.sleep(0.1)
    for flags in (2, 4): one = Input(0); one.one.mouse = Mouse(0, 0, 0, flags, 0, 0); send(one)
    for sign in "abc":
        for flags in (4, 6): one = Input(1); one.one.key = Key(0, ord(sign), flags, 0, 0); send(one)
    time.sleep(0.6)
def title(handle):
    text = ctypes.create_unicode_buffer(200); user.GetWindowTextW(handle, text, 200); return text.value or "nobody"
def look():
    order = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(handle, _):
        if user.IsWindowVisible(handle) and not user.IsIconic(handle) and (title(handle) == "NEXUS" or handle == notepad()): order.append(title(handle))
        return True
    user.EnumWindows(each, 0)
    return f"front to back: {order}, the keyboard is in {title(user.GetForegroundWindow())!r}"
probe = subprocess.Popen(["target/release/probe.exe"], stdin=subprocess.PIPE, text=True)
def tell(*what, wait=1.0):
    for one in what: probe.stdin.write(one + "\n"); probe.stdin.flush(); time.sleep(wait if one in {"new", "close"} else 0.3)
    time.sleep(0.5)
lock = wintypes.DWORD(); user.SystemParametersInfoW(0x2000, 0, ctypes.byref(lock), 0); print("the lock on the foreground:", lock.value, "ms", flush=True)
tell("new", "close")
subprocess.Popen(["notepad.exe"]); time.sleep(3)
for round in range(2):
    print("round", round + 1, flush=True)
    for name, before, act in (
        ("a new window", ("close",), ("new",)),
        ("a new window, then focus", ("close",), ("new", "focus")),
        ("a new window, then on top and no longer", ("close",), ("new", "top")),
        ("a new window, on top, then focus", ("close",), ("new", "top", "focus")),
        ("it is behind: show and focus", (), ("show", "focus")),
        ("it is behind: on top and no longer", (), ("top",)),
        ("it is minimised: back and focus", ("minimise",), ("restore", "show", "focus")),
        ("it is minimised: back, on top, focus", ("minimise",), ("restore", "show", "top", "focus")),
    ):
        tell(*before); works(); was = look(); tell(*act)
        print(f"  {name:44} {look()}", flush=True)
probe.stdin.close(); subprocess.run(["taskkill", "/F", "/IM", "notepad.exe"], capture_output=True)
