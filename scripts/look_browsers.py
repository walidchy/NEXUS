"""What really happens on Windows: whole orders, in the words somebody says them."""

import asyncio
import subprocess
import sys
import tempfile
import time
import winreg
from pathlib import Path

from PIL import ImageGrab

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from nexus.bootstrap import build
from nexus.infrastructure.hands import current_hands
from nexus.infrastructure.hosts import current_host
from nexus.infrastructure.hosts.windows import _installed

NO_WELCOME = {
    r"SOFTWARE\Policies\Google\Chrome": {"BrowserSignin": 0, "PromotionalTabsEnabled": 0, "DefaultBrowserSettingEnabled": 0, "PrivacySandboxPromptEnabled": 0, "PrivacySandboxAdTopicsEnabled": 0, "PrivacySandboxSiteEnabledAdsEnabled": 0, "PrivacySandboxAdMeasurementEnabled": 0},
    r"SOFTWARE\Policies\Microsoft\Edge": {"HideFirstRunExperience": 1, "BrowserSignin": 0, "StartupBoostEnabled": 0},
}


def windows() -> list[str]:
    return [f"{one.app}: {one.title}" for one in current_hands().windows() if "Compute" not in one.title]


async def until(what: str, app: str, seconds: float = 30) -> bool:
    began = time.monotonic()
    while time.monotonic() - began < seconds:
        if hit := [one for one in windows() if one.casefold().startswith(app) and what.casefold() in one.casefold()]:
            print(f"  SEEN after {time.monotonic() - began:.1f} s: {hit}")
            return True
        await asyncio.sleep(0.5)
    print(f"  NOT SEEN: {what!r} in {app}. Windows: {windows()}")
    return False


def shell(line: str) -> str:
    done = subprocess.run(["powershell", "-NoProfile", "-Command", line], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return (done.stdout or "") + (f"\nERROR {done.stderr[:800]}" if (done.stderr or "").strip() else "")


PLAYING = (
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8;Add-Type -AssemblyName System.Runtime.WindowsRuntime;"
    "$m=[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime];"
    "$as=([System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1"
    " -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0];"
    "function W($o,$t){$k=$as.MakeGenericMethod($t).Invoke($null,@($o));$k.Wait(5000)|Out-Null;$k.Result}"
    "$x=W ($m::RequestAsync()) $m; foreach($s in $x.GetSessions()){$p=$s.GetPlaybackInfo();"
    "$i=W ($s.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties,Windows.Media.Control,ContentType=WindowsRuntime]);"
    "\"$($s.SourceAppUserModelId) | $($p.PlaybackStatus) | $($i.Title) | $($i.Artist)\"}"
)


async def main() -> None:
    for place, values in NO_WELCOME.items():
        with winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, place) as key:
            for name, value in values.items():
                winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, value)
    first = Path.home() / "AppData/Local/Google/Chrome/User Data/First Run"
    first.parent.mkdir(parents=True, exist_ok=True)
    first.write_text("")
    for turn in ("cold", "warm"):
        began = time.monotonic()
        found = _installed()
        print(f"{len(found)} program files, {turn}: {time.monotonic() - began:.2f} s; Code.exe -> {found.get('code.exe')}")
    folder = Path.home() / "Desktop" / "Look at me"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "package.json").write_text('{"name": "look-at-me", "scripts": {"dev": "vite"}}')
    # Somebody opens a folder in VS Code by hand.
    code = current_host().editor()
    print("editor:", code)
    subprocess.Popen([code[0], str(folder)])
    await until("Look at me", "code", 60)
    nexus = build(Path(tempfile.mkdtemp()))
    await nexus.start()
    await asyncio.sleep(8)
    try:
        print("projects:", [(one.name, one.path) for one in nexus.projects.all()])
        for said, what, app in (
            ("open YouTube in Chrome, not Edge, and play the song Blinding Lights", "Blinding Lights", "chrome"),
            ("7el liya YouTube f Chrome machi f Edge w khdem Saad Lamjarred Lm3allem", "Lamjarred", "chrome"),
            ("فتح لي يوتيوب في كروم ماشي في ايدج وبلاي السونغ بلايندينغ لايتس", "YouTube - Google", "chrome"),
            ("play Imagine by John Lennon in Edge", "Imagine", "msedge"),
        ):
            print(">>", said)
            began = time.monotonic()
            reply = await nexus.operator.submit(said)
            await nexus.operator.wait()
            plan = nexus.plans.get(reply.plan["id"]) if reply.plan else None
            told = [m["text"] for m in nexus.conversations.messages(reply.conversation)][-1:]
            print(f"  {time.monotonic() - began:.1f} s |", told, "|", [(s.tool, str(s.state), s.title, s.error) for s in plan.steps] if plan else None)
            await until(what, app)
            await asyncio.sleep(10)
            print("  windows:", windows())
            print("  plays:", shell(PLAYING).strip() or "(nothing)")
            pictures = Path(__file__).resolve().parents[1] / "pictures"
            pictures.mkdir(exist_ok=True)
            ImageGrab.grab().save(pictures / f"{len(list(pictures.iterdir()))}.png")
    finally:
        await nexus.close()
    print("all windows:", windows())


asyncio.run(main())
