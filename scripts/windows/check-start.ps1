# Starts NEXUS from its source code the way a person does, with a double click, and stops it again.
$ErrorActionPreference = 'Stop'
$started = Start-Process cmd.exe -ArgumentList '/c', 'Start-NEXUS.bat' -PassThru

function Listening {
  $ids = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'nexus(\.exe)?"?\s+serve' } | ForEach-Object ProcessId
  if ($ids) { Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object OwningProcess -In $ids | Select-Object -First 1 }
}

$door = $null
foreach ($try in 1..720) {
  Start-Sleep -Seconds 1
  if ($started.HasExited) { throw "Start-NEXUS.bat ended with code $($started.ExitCode)" }
  if ($door = Listening) { break }
}
if (-not $door) { throw 'NEXUS never listened' }
if ($door.LocalAddress -ne '127.0.0.1') { throw "NEXUS listens on $($door.LocalAddress)" }
Write-Host "Ready on port $($door.LocalPort) after $try s, with everything prepared for the first time"

$page = Invoke-WebRequest "http://127.0.0.1:$($door.LocalPort)/" -UseBasicParsing
if ($page.StatusCode -ne 200 -or $page.Content -notmatch 'NEXUS') { throw 'The window was not served' }
try { Invoke-WebRequest "http://127.0.0.1:$($door.LocalPort)/api/state" -UseBasicParsing | Out-Null; throw 'open' }
catch { if ($_.Exception.Response.StatusCode.value__ -ne 401) { throw "Expected 401, got $($_.Exception.Message)" } }

& cmd.exe /c Stop-NEXUS.bat
Start-Sleep -Seconds 3
if (Listening) { throw 'NEXUS was still running after Stop-NEXUS.bat' }
Write-Host 'Stop-NEXUS.bat ended it'
