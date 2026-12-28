"""Somebody works in Notepad and calls NEXUS, which comes with its whole window. Is it in front?"""
import os, subprocess, sys, time
sys.path.insert(0, "look")
from talk import WINDOW, clap, front, nexus, picture, prepare, say, seen, somebody_works_in_notepad, until, user, writes_on

prepare(shows="full")
for way in ("as it is", "focus", "top", "top, focus", "focus, top", "again"):
    say(f"==== {way}")
    window = subprocess.Popen([str(WINDOW)], env={**os.environ, "NEXUS_LOOK": way}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        until("the window", lambda: nexus().get("whole"), 60); time.sleep(9)
        user.PostMessageW(nexus()["whole"]["handle"], 0x0010, 0, 0)
        until("the window to go", lambda: "whole" not in nexus(), 15)
        somebody_works_in_notepad(); time.sleep(3)
        clap()
        for after in (0.3, 0.7, 1.0, 2.0):
            time.sleep(after); say("  ", seen(), "| the keyboard:", front())
        picture("front-" + way.replace(", ", "-").replace(" ", "-"))
        # Once more, while it is open behind another program.
        until("the greeting", lambda: False, 3)
        user.SetWindowPos(user.FindWindowW("Notepad", None), 0, 0, 0, 0, 0, 3)
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(window.pid)], capture_output=True)
        subprocess.run(["taskkill", "/F", "/IM", "notepad.exe"], capture_output=True)
        time.sleep(3)
