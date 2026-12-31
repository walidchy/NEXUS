# Installs the freshly built NEXUS as a user would, starts it, and measures what it costs at rest.
$ErrorActionPreference = 'Stop'
$installer = Get-ChildItem desktop\src-tauri\target\release\bundle\nsis\*-setup.exe | Select-Object -First 1
Write-Host "Installer: $($installer.Name), $([math]::Round($installer.Length / 1MB, 1)) MB"
Start-Process $installer.FullName -ArgumentList '/S' -Wait

$folder = Join-Path $env:LOCALAPPDATA 'NEXUS'
$program = Get-ChildItem $folder -Filter '*.exe' | Where-Object Name -NotLike 'uninstall*' | Select-Object -First 1
if (-not $program) { throw "Nothing was installed in $folder" }
$started = Get-Date
$window = Start-Process $program.FullName -PassThru

$service = $null
foreach ($try in 1..120) {
  Start-Sleep -Milliseconds 500
  if ($window.HasExited) { throw "The window closed by itself with code $($window.ExitCode)" }
  $service = Get-Process nexus-service -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($service) {
    $port = Get-NetTCPConnection -OwningProcess $service.Id -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($port) { break }
  }
}
if (-not $port) { throw 'The service never listened' }
if ($port.LocalAddress -ne '127.0.0.1') { throw "The service listens on $($port.LocalAddress)" }
$ready = [math]::Round(((Get-Date) - $started).TotalSeconds, 1)
Write-Host "Listening on $($port.LocalAddress):$($port.LocalPort) after $ready s"

# The data has its own folder, so replacing the program cannot touch it.
if (-not (Test-Path (Join-Path $env:LOCALAPPDATA 'com.walidchyboub.nexus\nexus.sqlite3'))) { throw 'The data is not where it should be' }
if (Get-ChildItem $folder -Recurse -Include '*.sqlite3', '*.log') { throw 'Data was written into the folder of the program' }

# The door is closed without the key.
try { Invoke-WebRequest "http://127.0.0.1:$($port.LocalPort)/api/state" -UseBasicParsing | Out-Null; throw 'open' }
catch { if ($_.Exception.Response.StatusCode.value__ -ne 401) { throw "Expected 401, got $($_.Exception.Message)" } }

# A minute later it is at rest. Every process it started counts.
Start-Sleep -Seconds 45
function Family([int]$id) { $id; Get-CimInstance Win32_Process -Filter "ParentProcessId=$id" | ForEach-Object { Family $_.ProcessId } }
$ids = Family $window.Id
$before = (Get-Process -Id $ids -ErrorAction SilentlyContinue | Measure-Object CPU -Sum).Sum
Start-Sleep -Seconds 20
$processes = Get-Process -Id $ids -ErrorAction SilentlyContinue
$after = ($processes | Measure-Object CPU -Sum).Sum
# A picture of what the user sees.
Add-Type -AssemblyName System.Drawing, System.Windows.Forms
$screen = [Windows.Forms.Screen]::PrimaryScreen.Bounds
$picture = [Drawing.Bitmap]::new($screen.Width, $screen.Height)
[Drawing.Graphics]::FromImage($picture).CopyFromScreen($screen.Location, [Drawing.Point]::Empty, $screen.Size)
$picture.Save((Join-Path $PWD 'check-install.png'))

$measured = [ordered]@{
  installer_mb = [math]::Round($installer.Length / 1MB, 1)
  installed_mb = [math]::Round((Get-ChildItem $folder -Recurse -File | Measure-Object Length -Sum).Sum / 1MB, 1)
  ready_seconds = $ready
  service_mb = [math]::Round((Get-Process nexus-service | Measure-Object PrivateMemorySize64 -Sum).Sum / 1MB, 1)
  all_processes_mb = [math]::Round(($processes | Measure-Object PrivateMemorySize64 -Sum).Sum / 1MB, 1)
  processor_percent_at_rest = [math]::Round(100 * ($after - $before) / 20 / [Environment]::ProcessorCount, 2)
  processors = [Environment]::ProcessorCount
}
$measured | ConvertTo-Json | Tee-Object check-install.json

# Ending the window ends the service.
Stop-Process -Id $window.Id -Force
Start-Sleep -Seconds 12
if (Get-Process nexus-service -ErrorAction SilentlyContinue) { throw 'The service outlived its window' }
Write-Host 'The service ended with its window'

# Started the way Windows starts it at sign-in: near the clock, without a window.
function Listens {
  foreach ($try in 1..120) {
    Start-Sleep -Milliseconds 500
    $found = Get-Process nexus-service -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($found -and (Get-NetTCPConnection -OwningProcess $found.Id -State Listen -ErrorAction SilentlyContinue)) { return $true }
  }
  $false
}
# Every program of this kind keeps one window of no size that Windows calls visible, so the windows are
# counted the way a person would: on the screen, and larger than a button.
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class OnScreen {
  delegate bool Each(IntPtr window, IntPtr extra);
  [DllImport("user32.dll")] static extern bool EnumWindows(Each each, IntPtr extra);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint process);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr window);
  [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr window, out Rect rect);
  [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(Point point);
  [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr window, uint which);
  struct Rect { public int Left, Top, Right, Bottom; }
  struct Point { public int X, Y; }
  static Rect last;
  public static int Windows(int process) {
    int count = 0;
    EnumWindows(delegate(IntPtr window, IntPtr extra) {
      uint owner;
      Rect rect;
      GetWindowThreadProcessId(window, out owner);
      if (owner == (uint)process && IsWindowVisible(window) && GetWindowRect(window, out rect)
          && rect.Right - rect.Left > 200 && rect.Bottom - rect.Top > 200) { count++; last = rect; }
      return true;
    }, IntPtr.Zero);
    return count;
  }
  // Whether a click in the middle of the one window that is shown, so far down from its upper edge, is for NEXUS.
  public static bool Takes(int process, double down) {
    if (Windows(process) != 1) { return false; }
    Point point;
    point.X = (last.Left + last.Right) / 2;
    point.Y = last.Top + (int)((last.Bottom - last.Top) * down);
    uint owner;
    GetWindowThreadProcessId(GetAncestor(WindowFromPoint(point), 2), out owner);
    return owner == (uint)process;
  }
}
'@
$hidden = Start-Process $program.FullName -ArgumentList '--hidden' -PassThru
if (-not (Listens)) { throw 'Started hidden, the service never listened' }
Start-Sleep -Seconds 4
if ($hidden.HasExited) { throw "Started hidden, NEXUS closed by itself with code $($hidden.ExitCode)" }
if ([OnScreen]::Windows($hidden.Id) -ne 0) { throw 'Started hidden, NEXUS opened a window' }
Write-Host 'Started hidden, the service listens and no window is shown'

# The emergency stop is a key that works over any application, with no window of NEXUS on the screen.
# What it did is read from the sealed log, which the service writes and nobody else.
$packaged = Join-Path $folder 'service\nexus-service.exe'
$log = Join-Path $(if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } else { $env:TEMP }) 'nexus-audit.jsonl'
function Stops {
  & $packaged audit export $log | Out-Null
  @(Get-Content $log -Encoding UTF8 | Where-Object { $_ -match '"kind":\s*"emergency\.stop"' }).Count
}
Add-Type -Namespace Native -Name Keyboard -MemberDefinition '[DllImport("user32.dll")] public static extern void keybd_event(byte key, byte scan, uint flags, UIntPtr extra);'
$stops = Stops
foreach ($key in 0x11, 0x12, 0x08) { [Native.Keyboard]::keybd_event($key, 0, 0, [UIntPtr]::Zero) }  # Ctrl, Alt, Backspace
Start-Sleep -Milliseconds 150
foreach ($key in 0x08, 0x12, 0x11) { [Native.Keyboard]::keybd_event($key, 0, 2, [UIntPtr]::Zero) }
$stopped = $false
foreach ($try in 1..15) {
  Start-Sleep -Seconds 1
  if ((Stops) -gt $stops) { $stopped = $true; break }
}
if (-not $stopped) { throw 'Ctrl+Alt+Backspace did not reach the emergency stop' }
Write-Host 'Ctrl+Alt+Backspace, with no window of NEXUS on the screen, reached the emergency stop'

# The small window over any application is mostly empty. What is empty of it lets the click through to what is below.
function Press-Shortcut {
  foreach ($key in 0x11, 0x12, 0x20) { [Native.Keyboard]::keybd_event($key, 0, 0, [UIntPtr]::Zero) }  # Ctrl, Alt, Space
  Start-Sleep -Milliseconds 150
  foreach ($key in 0x20, 0x12, 0x11) { [Native.Keyboard]::keybd_event($key, 0, 2, [UIntPtr]::Zero) }
}
Press-Shortcut
$fits = $false
foreach ($try in 1..40) {
  Start-Sleep -Milliseconds 500
  if ([OnScreen]::Takes($hidden.Id, 0.95) -and -not [OnScreen]::Takes($hidden.Id, 0.1)) { $fits = $true; break }
}
if (-not $fits) { throw 'The small window did not come, or its empty part keeps clicks from the program below' }
Press-Shortcut
Start-Sleep -Seconds 2
if ([OnScreen]::Windows($hidden.Id) -ne 0) { throw 'The shortcut did not take the small window away again' }
Write-Host 'The small window comes and goes with Ctrl+Alt+Space, and clicks beside what is seen of it pass through'

# A second start does not make a second NEXUS: it brings the window of the first one.
$services = @(Get-Process nexus-service -ErrorAction SilentlyContinue).Count
$second = Start-Process $program.FullName -PassThru
$shown = $false
foreach ($try in 1..40) {
  Start-Sleep -Milliseconds 500
  if ([OnScreen]::Windows($hidden.Id) -gt 0) { $shown = $true; break }
}
if (-not $shown) { throw 'A second start did not bring the window of the first NEXUS' }
$second.WaitForExit(15000) | Out-Null
if (-not $second.HasExited) { throw 'A second NEXUS stayed open beside the first' }
if (@(Get-Process nexus-service -ErrorAction SilentlyContinue).Count -ne $services) { throw 'A second start made a second service' }
Write-Host 'A second start brought the window of the first one, and nothing ran twice'

Stop-Process -Id $hidden.Id -Force
Start-Sleep -Seconds 12
if (Get-Process nexus-service -ErrorAction SilentlyContinue) { throw 'The service outlived NEXUS' }
