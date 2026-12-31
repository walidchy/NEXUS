import subprocess, sys, time, Quartz
def key(code, text=None):
    for down in (True, False):
        e = Quartz.CGEventCreateKeyboardEvent(None, code, down)
        if text: Quartz.CGEventKeyboardSetUnicodeString(e, len(text), text)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, e); time.sleep(0.02)
def box(): return next(({k: int(v) for k, v in o["kCGWindowBounds"].items()} for o in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, 0) if o["kCGWindowOwnerName"] == "SecurityAgent"), None)
until = time.monotonic() + 10
while box() is None and time.monotonic() < until: time.sleep(0.2)
b = box(); print("the question:", b)
if b:
    time.sleep(1); x, y = b["X"] + 290, b["Y"] + 101
    for kind in (Quartz.kCGEventMouseMoved, Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp): Quartz.CGEventPost(Quartz.kCGHIDEventTap, Quartz.CGEventCreateMouseEvent(None, kind, (x, y), 0)); time.sleep(0.1)
    for letter in "pass": key(0, letter)
    subprocess.run(["screencapture", "-x", f"out/{sys.argv[1]}.png"])
    where = {"always": (145, 142), "deny": (283, 142), "allow": (374, 142)}[sys.argv[2]]
    for kind in (Quartz.kCGEventMouseMoved, Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp): Quartz.CGEventPost(Quartz.kCGHIDEventTap, Quartz.CGEventCreateMouseEvent(None, kind, (b["X"] + where[0], b["Y"] + where[1]), 0)); time.sleep(0.1)
    time.sleep(2); print("still asked:", box())
