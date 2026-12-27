"""Windows itself: its colours, the picture behind the windows, brightness, radios and power.

Each goes through the door Windows has for it, and none of them needs an administrator. What can be read back is
read back, so that whoever asked is told what is and not what was sent.
"""

import ctypes
import subprocess
import sys
import winreg
from pathlib import Path

from nexus.infrastructure.hosts.base import HostError

assert sys.platform == "win32"

user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32")
_LOOKS = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
_EVERY_WINDOW, _SETTING_CHANGED, _NOT_IF_HUNG = 0xFFFF, 0x001A, 0x0002
_SET_WALLPAPER, _GET_WALLPAPER, _KEEP_AND_TELL = 0x0014, 0x0073, 0x0001 | 0x0002
# Without asking, without a window of its own, without a sound.
_QUIETLY = 0x1 | 0x2 | 0x4
_NOTHING_TO_STOP = 1116
# Windows gives its radios only to programs that speak WinRT. PowerShell does, by way of .NET.
_RADIO = """
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
  $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Await($work, $type) {
  $task = $asTask.MakeGenericMethod($type).Invoke($null, @($work)); $task.Wait(15000) | Out-Null; $task.Result }
$null = [Windows.Devices.Radios.Radio, Windows.System.Devices, ContentType = WindowsRuntime]
$status = [Windows.Devices.Radios.RadioAccessStatus, Windows.System.Devices, ContentType = WindowsRuntime]
$null = Await ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) $status
$radios = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) (
  [System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
$radio = $radios | Where-Object { $_.Kind -eq '%(kind)s' } | Select-Object -First 1
if (-not $radio) { 'none'; exit 0 }
$null = Await ($radio.SetStateAsync('%(state)s')) $status
"$($radio.State)"
"""
_BRIGHTNESS = """
$screens = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods -ErrorAction SilentlyContinue
if (-not $screens) { 'none'; exit 0 }
$screens | ForEach-Object {
  $null = Invoke-CimMethod -InputObject $_ -MethodName WmiSetBrightness -Arguments @{ Timeout = [uint32]1; Brightness = [byte]%d } }
Start-Sleep -Milliseconds 400
"$((Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness | Select-Object -First 1).CurrentBrightness)"
"""


def _powershell(script: str) -> str:
    try:
        done = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            timeout=40,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise HostError("Windows did not answer.") from error
    said = done.stdout.decode("utf-8", "replace").strip().splitlines()
    if done.returncode or not said:
        raise HostError("Windows refused it.")
    return said[-1].strip()


def set_shade(light: bool) -> bool:
    """The colours of Windows and of the programs that follow it. Says whether they are what was asked for."""
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _LOOKS, 0, winreg.KEY_SET_VALUE | winreg.KEY_READ) as key:
        for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, int(light))
        kept = winreg.QueryValueEx(key, "AppsUseLightTheme")[0]
    # The windows that are open change with it, instead of after the next start.
    user32.SendMessageTimeoutW(
        _EVERY_WINDOW, _SETTING_CHANGED, 0, ctypes.c_wchar_p("ImmersiveColorSet"), _NOT_IF_HUNG, 200, None
    )
    return bool(kept == int(light))


def set_wallpaper(picture: Path) -> bool:
    if not user32.SystemParametersInfoW(_SET_WALLPAPER, 0, ctypes.c_wchar_p(str(picture)), _KEEP_AND_TELL):
        raise HostError(f"Windows could not show {picture.name}.")
    shown = ctypes.create_unicode_buffer(1024)
    user32.SystemParametersInfoW(_GET_WALLPAPER, len(shown), shown, 0)
    return Path(shown.value) == picture


def set_brightness(percent: int) -> int:
    said = _powershell(_BRIGHTNESS % percent)
    if not said.isdigit():
        raise HostError("This screen does not let Windows change its brightness. It has buttons of its own.")
    return int(said)


def set_radio(kind: str, on: bool) -> bool:
    """`WiFi` or `Bluetooth`. Says whether it is as it was asked for."""
    state = "On" if on else "Off"
    said = _powershell(_RADIO % {"kind": kind, "state": state})
    if said == "none":
        raise HostError(f"This computer has no {'Wi-Fi' if kind == 'WiFi' else kind} that Windows can switch.")
    return said == state


def lock() -> None:
    if not user32.LockWorkStation():
        raise HostError("Windows could not lock the computer.")


def sleep() -> None:
    ctypes.WinDLL("powrprof").SetSuspendState(0, 0, 0)


def switch_off(seconds: int, restart: bool) -> None:
    _shutdown("/r" if restart else "/s", "/t", str(seconds))


def stay_on() -> bool:
    """Take back a shutdown that was set for later. Says whether there was one."""
    return _shutdown("/a") != _NOTHING_TO_STOP


def _shutdown(*words: str) -> int:
    done = subprocess.run(
        ["shutdown.exe", *words], capture_output=True, check=False, creationflags=subprocess.CREATE_NO_WINDOW
    )
    if done.returncode not in {0, _NOTHING_TO_STOP}:
        said = done.stderr.decode(errors="replace").strip()
        raise HostError(f"Windows could not do it: {said or done.returncode}.")
    return done.returncode


def empty_bin() -> None:
    # It also answers with an error when there is nothing in it, which is what was asked for.
    shell32.SHEmptyRecycleBinW(None, None, _QUIETLY)
