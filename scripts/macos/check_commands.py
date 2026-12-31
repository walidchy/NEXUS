"""Gives the installed NEXUS the ten orders of an ordinary day, and looks at what really happened on this Mac.

    python scripts/macos/check_commands.py

The program must be installed, which check_install.py does. Its own service is started with a key that is known here, the
way the window starts it, and is asked through the door the window uses. Nothing is taken on its word: a program is open
when its process is there, and a folder when the Finder shows it.
"""

import getpass
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psutil

SERVICE = Path("/Applications/NEXUS.app/Contents/Resources/service/nexus-service")
KEY, PORT = "c" * 40, 47860
ENDED = {"completed", "failed", "cancelled", "interrupted"}
BROWSERS = ("Safari", "Google Chrome", "Firefox", "Microsoft Edge")
results: list[dict[str, Any]] = []


class Wrong(Exception):
    """What did not go as it should, in a sentence."""


def ask(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    request = urllib.request.Request(
        f"http://127.0.0.1:{PORT}/api{path}",
        json.dumps(body).encode() if body is not None else None,
        {"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"},
        method=method,
    )
    with urllib.request.urlopen(request, timeout=30) as answer:  # noqa: S310 - the address is written above
        return json.loads(answer.read() or b"null")


def order(text: str, conversation: str = "") -> dict[str, Any]:
    """One order, followed to its end. One that stops to ask for permission is a failure here: these ten are everyday ones,
    and none of them changes or removes anything."""
    reply = ask("POST", "/orders", {"text": text, **({"conversation": conversation} if conversation else {})})
    said = {"conversation": reply["conversation"], "answer": reply["message"]["text"], "state": "answered"}
    if not reply.get("plan"):
        return {**said, "reply": "", "steps": []}
    plan: dict[str, Any] = {}
    for _ in range(240):
        plan = ask("GET", f"/plans/{reply['plan']['id']}")
        if plan["state"] in ENDED:
            break
        if waiting := [step for step in plan["steps"] if step["state"] == "waiting"]:
            raise Wrong(f"it stopped to ask for permission: {waiting[0]['title']}")
        time.sleep(0.25)
    # The last words are written just after the last step.
    for _ in range(20):
        if plan["reply"]:
            break
        time.sleep(0.25)
        plan = ask("GET", f"/plans/{reply['plan']['id']}")
    return {**said, "state": plan["state"], "reply": plan["reply"], "steps": plan["steps"]}


def done(text: str, conversation: str = "") -> dict[str, Any]:
    found = order(text, conversation)
    if found["state"] != "completed":
        raise Wrong(f"it ended {found['state']}: {found['reply']} {found['answer']}")
    return found


def check(name: str) -> Callable[[Callable[[], str]], None]:
    def run(work: Callable[[], str]) -> None:
        try:
            fine, detail = True, work()
        except (Wrong, OSError, KeyError) as error:
            fine, detail = False, str(error) or type(error).__name__
        results.append({"order": name, "ok": fine, "detail": detail})
        print(f"{'ok   ' if fine else 'FAIL '} {name}: {detail}", flush=True)

    return run


def running(names: tuple[str, ...]) -> dict[int, str]:
    return {one.pid: one.info["name"] for one in psutil.process_iter(["name"]) if one.info["name"] in names}


def folders() -> list[str]:
    """The folders the Finder shows, by their path."""
    script = """
    tell application "Finder"
        set found to {}
        repeat with one in (get every Finder window)
            set end of found to POSIX path of (target of one as alias)
        end repeat
    end tell
    set AppleScript's text item delimiters to linefeed
    return found as text"""
    said = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=30, check=False)
    if said.returncode:
        raise Wrong(f"the Finder did not say what it shows: {said.stderr.strip()}")
    return [line.rstrip("/") for line in said.stdout.splitlines() if line.strip()]


def shows(folder: Path) -> str:
    for _ in range(60):
        if str(folder) in folders():
            return f"the Finder shows {folder}"
        time.sleep(0.25)
    raise Wrong(f"NEXUS said that it is done, and the Finder shows: {' | '.join(folders()) or 'nothing'}")


def opens(text: str, *names: str) -> str:
    """A program that NEXUS says it opened is running. One that is not on this computer is said to be missing."""
    before, found = running(names), order(text)
    if found["state"] == "answered":
        if "is not installed on this computer" in found["answer"]:
            return f"not on this computer, and NEXUS said so: {found['answer']}"
        raise Wrong(f"no plan was made: {found['answer']}")
    if found["state"] != "completed":
        raise Wrong(f"it ended {found['state']}: {found['reply']}")
    for _ in range(80):
        if new := {pid: name for pid, name in running(names).items() if pid not in before}:
            return f"{next(iter(new.values()))} was started. NEXUS: {found['reply']}"
        time.sleep(0.25)
    raise Wrong(f"NEXUS said “{found['reply']}”, and none of {', '.join(names)} was started")


def orders(sentinel: Path, downloads: Path) -> None:
    @check("Open Chrome")
    def _() -> str:
        return opens("Open Chrome", "Google Chrome")

    @check("Open VS Code")
    def _() -> str:
        return opens("Open VS Code", "Code", "Electron")

    @check("Open YouTube and search Python tutorials")
    def _() -> str:
        found = done("Open YouTube and search Python tutorials")
        pages = [step["params"].get("address") for step in found["steps"] if step["tool"] == "web.open"]
        if pages != ["https://www.youtube.com/results?search_query=Python+tutorials"]:
            raise Wrong(f"the wrong page: {pages}")
        for _ in range(60):
            if running(BROWSERS):
                return f"the browser was given {pages[0]}"
            time.sleep(0.25)
        raise Wrong("NEXUS said the page is open, and no browser is running")

    @check("Open Calculator")
    def _() -> str:
        return opens("Open Calculator", "Calculator")

    @check("Open my Downloads folder")
    def _() -> str:
        done("Open my Downloads folder")
        return shows(downloads)

    @check("Find my Sentinel AI project")
    def _() -> str:
        done("Find my Sentinel AI project")
        return shows(sentinel)

    @check("Prepare my dev workspace")
    def _() -> str:
        found = done("Prepare my dev workspace")
        if not found["steps"]:
            raise Wrong("nothing was done")
        return f"{', '.join(step['title'] for step in found['steps'])}. NEXUS: {found['reply']}"

    @check("What is consuming my RAM")
    def _() -> str:
        reply = str(done("What is consuming my RAM")["reply"])
        if not re.search(r"\d+\s?%", reply) or not re.search(r"\d(\.\d+)?\s?(GB|MB)", reply):
            raise Wrong(f"no figures in: {reply}")
        return reply

    @check("Increase the volume")
    def _() -> str:
        found = order("Increase the volume")
        if found["state"] == "completed":
            return f"NEXUS: {found['reply']}"
        # A computer without a loudspeaker is allowed to say so. It is not allowed to say that it is done.
        if found["state"] == "failed" and "volume" in found["reply"]:
            return f"no volume here, and NEXUS said so: {found['reply']}"
        raise Wrong(f"it ended {found['state']}: {found['reply']} {found['answer']}")

    @check("Open my portfolio")
    def _() -> str:
        first = order("Open my portfolio")
        if first["state"] != "answered" or "portfolio" not in first["answer"]:
            raise Wrong(f"it did not ask what the portfolio is: {first['state']} {first['answer']}")
        done("walidchyboub.com", first["conversation"])
        found = done("Open my portfolio")
        pages = [step["params"].get("address") for step in found["steps"] if step["tool"] == "web.open"]
        if pages != ["https://walidchyboub.com"]:
            raise Wrong(f"it opened: {pages}")
        return "asked once what it is, was told, and now opens https://walidchyboub.com"

    # What NEXUS says about itself, and a report that names nobody.
    @check("Diagnostics")
    def _() -> str:
        found = ask("GET", "/diagnostics")
        if broken := [f"{part['name']}: {part['detail']}" for part in found["parts"] if part["state"] == "bad"]:
            raise Wrong("; ".join(broken))
        if found["last"]["request"] != "Open my portfolio":
            raise Wrong(f"the last order is “{found['last']['request']}”")
        report = Path(ask("POST", "/diagnostics/export")["path"])
        text = report.read_text(encoding="utf-8")
        for name in (getpass.getuser(), socket.gethostname(), str(Path.home())):
            if len(name) >= 4 and re.search(rf"\b{re.escape(name)}\b", text):
                raise Wrong(f"the report names {name}")
        report.unlink()
        works = sum(part["state"] == "ok" for part in found["parts"])
        return f"{works} parts work, {found['system']}, and the report names nobody"


def main() -> int:
    if not SERVICE.is_file():
        raise SystemExit("NEXUS is not installed")
    projects, downloads = Path.home() / "Projects", Path.home() / "Downloads"
    sentinel = projects / "sentinel-ai"
    sentinel.mkdir(parents=True, exist_ok=True)
    downloads.mkdir(exist_ok=True)
    (sentinel / "README.md").write_text("# Sentinel AI\n", encoding="utf-8")
    (sentinel / "package.json").write_text('{ "name": "sentinel-ai", "version": "1.0.0" }\n', encoding="utf-8")
    # A memory of its own, so nothing of an earlier check is in the way and nothing of a person is touched.
    home = {**os.environ, "NEXUS_HOME": tempfile.mkdtemp(prefix="nexus-commands-")}
    subprocess.run([str(SERVICE), "scan", str(projects)], env=home, check=True, stdout=subprocess.DEVNULL)
    service = subprocess.Popen(
        [str(SERVICE), "serve", "--port", str(PORT)],
        env={**home, "NEXUS_TOKEN": KEY},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
    )
    try:
        listed: list[Any] = []
        for _ in range(240):
            time.sleep(0.5)
            if service.poll() is not None:
                raise SystemExit(f"The service ended with code {service.returncode}")
            try:
                listed = ask("GET", "/machine/applications")
            except (OSError, urllib.error.URLError):
                continue
            # The list is read just after the start. The orders wait for it, as a person would not ask in the first second.
            if any(app["program"] == "settings" for app in listed):
                break
        if not listed:
            raise SystemExit("NEXUS found no application on this computer")
        known = sum(bool(app["program"]) for app in listed)
        print(f"NEXUS can open {len(listed)} applications, {known} of them well-known", flush=True)
        orders(sentinel, downloads)
    finally:
        subprocess.run(["/usr/sbin/screencapture", "-x", "check-commands.png"], check=False)
        report = {"passed": sum(one["ok"] for one in results), "of": len(results), "orders": results}
        Path("check-commands.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        service.terminate()
        service.wait(15)
    return 0 if results and all(one["ok"] for one in results) else 1


if __name__ == "__main__":
    sys.exit(main())
