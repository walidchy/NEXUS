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
