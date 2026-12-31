import subprocess, sys, time, Quartz
def key(code, text=None):
    for down in (True, False):
        e = Quartz.CGEventCreateKeyboardEvent(None, code, down)
        if text: Quartz.CGEventKeyboardSetUnicodeString(e, len(text), text)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, e); time.sleep(0.02)
def box(): return next(({k: int(v) for k, v in o["kCGWindowBounds"].items()} for o in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, 0) if o["kCGWindowOwnerName"] == "SecurityAgent"), None)
def answer(name, yes):
    until = time.monotonic() + 10
    while box() is None and time.monotonic() < until: time.sleep(0.2)
    b = box(); print("   the question:", b, flush=True)
    if not b: return
    time.sleep(1); x, y = b["X"] + 290, b["Y"] + 101
    for kind in (Quartz.kCGEventMouseMoved, Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp): Quartz.CGEventPost(Quartz.kCGHIDEventTap, Quartz.CGEventCreateMouseEvent(None, kind, (x, y), 0)); time.sleep(0.1)
    if yes:
        for letter in "pass": key(0, letter)
    subprocess.run(["screencapture", "-x", f"out/{name}.png"]); key(36 if yes else 53); time.sleep(1.5); print("   still asked:", box(), flush=True)
