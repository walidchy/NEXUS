"""What really happens on Windows: a page in Chrome and in Edge, a folder in VS Code, and a song on YouTube."""

import asyncio
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from nexus.domain.language.known import program_of
from nexus.infrastructure.hands import current_hands
from nexus.infrastructure.hosts import current_host
from nexus.infrastructure.recent import _listed, _settings_of_programs, _workspaces, opened_lately
from nexus.infrastructure.web import Web, WebError


def titles(word: str) -> list[str]:
    found = [f"{one.app}: {one.title}" for one in current_hands().windows()]
    return [title for title in found if word.casefold() in title.casefold()]


async def until(what: str, word: str, seconds: float = 30) -> bool:
    began = time.monotonic()
    while time.monotonic() - began < seconds:
        if any(what.casefold() in title.casefold() for title in titles(word)):
            print(f"  seen after {time.monotonic() - began:.1f} s: {titles(word)}")
            return True
        await asyncio.sleep(0.5)
    print(f"  NOT SEEN: {what!r}. Windows: {[(one.app, one.title) for one in current_hands().windows()]}")
    return False


def shell(line: str) -> str:
    done = subprocess.run(["powershell", "-NoProfile", "-Command", line], capture_output=True, text=True)
    return done.stdout + (f"\nERROR {done.stderr[:800]}" if done.stderr.strip() else "")


PLAYING = (
    "Add-Type -AssemblyName System.Runtime.WindowsRuntime;"
    "$m=[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime];"
    "$as=([System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1"
    " -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0];"
    "function W($o,$t){$k=$as.MakeGenericMethod($t).Invoke($null,@($o));$k.Wait(5000)|Out-Null;$k.Result}"
    "$x=W ($m::RequestAsync()) $m; foreach($s in $x.GetSessions()){$p=$s.GetPlaybackInfo();"
    "$i=W ($s.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties,Windows.Media.Control,ContentType=WindowsRuntime]);"
    "\"$($s.SourceAppUserModelId) | $($p.PlaybackStatus) | $($i.Title) | $($i.Artist)\"}"
)


async def main() -> None:
    host = current_host()
    began = time.monotonic()
    apps = host.applications()
    print(f"{len(apps)} programs in {time.monotonic() - began:.1f} s")
    known = {k.id: app for app in apps if (k := program_of(app.file, app.package, app.name))}
    print({id: (app.name, app.path[-70:], app.file) for id, app in known.items() if id in {"chrome", "edge", "firefox", "code"}})
    for files in (("chrome.exe",), ("msedge.exe",), ("firefox.exe",), ("code.exe",), ("nothing-here.exe",)):
        began = time.monotonic()
        print(files, "->", host._program(files), f"{time.monotonic() - began:.2f} s")
    print("editor:", host.editor())
    for id, file in (("chrome", "chrome.exe"), ("edge", "msedge.exe")):
        print(id)
        await host.open_address(f"https://example.org/?for={id}", known[id])
        await until("Example Domain", "chrome" if id == "chrome" else "edge")
        lines = shell(f"Get-CimInstance Win32_Process -Filter \"name='{file}'\" | Select-Object -Expand CommandLine").splitlines()
        print("  the page is in:", [line[:200] for line in lines if "example.org" in line][:3])
    folder = Path.home() / "Desktop" / "Look at me"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "package.json").write_text("{}")
    print("VS Code:", await host.open_in_editor(folder))
    await until("Look at me", "code", 60)
    user = _settings_of_programs() / "Code" / "User"
    for _ in range(40):
        if any(path == folder.resolve() for path, _ in opened_lately()):
            break
        await asyncio.sleep(1)
    print("  opened lately:", opened_lately())
    print("  from its places:", list(_workspaces(user / "workspaceStorage")))
    print("  from its list:", list(_listed(user / "globalStorage" / "state.vscdb")))
    web, found = Web(), []
    try:
        for wanted in ("blinding lights the weeknd", "saad lamjarred lm3allem", "lofi hip hop"):
            began = time.monotonic()
            found = await web.videos(wanted)
            print(wanted, "->", len(found), [(one.id, one.title, one.by) for one in found[:3]], f"{time.monotonic() - began:.1f} s")
    except WebError as error:
        print("YouTube:", error)
    if found:
        await host.open_address(f"https://www.youtube.com/watch?v={found[0].id}", known["chrome"])
        await until("YouTube", "chrome", 30)
        await asyncio.sleep(10)
        print("  ", titles("chrome"))
    await web.close()
    began = time.monotonic()
    print("what plays:", shell(PLAYING).strip() or "(nothing)", f"{time.monotonic() - began:.1f} s")


asyncio.run(main())
