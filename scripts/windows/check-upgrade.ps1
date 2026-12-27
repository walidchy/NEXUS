# Installs this build over an older NEXUS that has been used, as a person would, and compares what is left.
#
#   check-upgrade.ps1 [-From <older NEXUS-Setup.exe>]
#
# Without -From, the installed program is this same build, marked as older.
param([string]$From)
$ErrorActionPreference = 'Stop'
$installer = Get-ChildItem desktop\src-tauri\target\release\bundle\nsis\*-setup.exe | Select-Object -First 1
$program = Join-Path $env:LOCALAPPDATA 'NEXUS'
$data = Join-Path $env:LOCALAPPDATA 'com.walidchyboub.nexus'
$service = Join-Path $program 'service\nexus-service.exe'
$entry = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\NEXUS'
$key = 'k' * 40
$headers = @{ Authorization = "Bearer $key" }

function Ask([string]$Method, [string]$Path, $Body) {
  $options = @{ Uri = "http://127.0.0.1:47850/api$Path"; Method = $Method; Headers = $headers }
  if ($Body) { $options.Body = ($Body | ConvertTo-Json -Depth 9); $options.ContentType = 'application/json' }
  Invoke-RestMethod @options
}

function With-Service([scriptblock]$Work) {
  $env:NEXUS_TOKEN = $key
  $running = Start-Process $service -ArgumentList 'serve', '--port', '47850' -PassThru -WindowStyle Hidden
  $env:NEXUS_TOKEN = $null
  try {
    foreach ($try in 1..120) {
      Start-Sleep -Milliseconds 500
      if ($running.HasExited) { throw "The service ended with code $($running.ExitCode)" }
      try { Ask GET /state | Out-Null; break } catch { if ($try -eq 120) { throw } }
    }
    & $Work
  }
  finally { Stop-Process $running -Force -ErrorAction SilentlyContinue; Start-Sleep 2 }
}

function Kept {
  $settings = Ask GET /settings
  $settings = $settings.settings ?? $settings
  [ordered]@{
    # Over an older version, what was chosen has to stay. The newer one may know settings the older never had.
    settings = if ($From) {
      "$($settings.interface.name) | $($settings.interface.reply_in) | $($settings.voice.speed) | $($settings.voice.speaker)"
    } else { $settings | ConvertTo-Json -Depth 9 -Compress }
    memories = (Ask GET /memories | ForEach-Object content | Sort-Object) -join ' | '
    automations = (Ask GET /automations | ForEach-Object { "$($_.name) $($_.enabled) $(@($_.nodes).Count)" } | Sort-Object) -join ' | '
    model = (Get-FileHash (Join-Path $data 'models\kept\model.bin')).Hash
  }
}

function Same($Before, $After, [string]$When) {
  foreach ($name in $Before.Keys) {
    if ($Before[$name] -cne $After[$name]) { throw "$When, $name changed:`n$($Before[$name])`n$($After[$name])" }
  }
  Write-Host "$When, the settings, memory, automations and models are the same"
}

function Wait-ForWindow {
  foreach ($try in 1..120) {
    Start-Sleep -Milliseconds 500
    if ((Get-Process NEXUS -ErrorAction SilentlyContinue) -and (Get-Process nexus-service -ErrorAction SilentlyContinue)) { return }
  }
  throw 'NEXUS did not start'
}

if ($From) {
  Get-Process NEXUS, nexus-service -ErrorAction SilentlyContinue | Stop-Process -Force
  Start-Sleep 2
  $remover = Join-Path $program 'uninstall.exe'
  if (Test-Path $remover) {
    Start-Process $remover -ArgumentList '/S' -Wait
    Start-Sleep 5
  }
  # An older version cannot read what a newer one has written, so it starts as on the day it was installed.
  if (Test-Path $data) {
    if (-not $env:CI) { throw "Move $data away first. This check begins with an empty one, and yours is not empty." }
    Remove-Item $data -Recurse -Force
  }
  Start-Process $From -ArgumentList '/S' -Wait
  if (-not (Test-Path $service)) { throw "The older version was not installed from $From" }
}
$older = (Get-ItemProperty $entry).DisplayVersion
Write-Host "Installed before: $older"

# A NEXUS that has been used.
With-Service {
  $interface = @{ name = 'Walid'; reply_in = 'ary' }
  # A knob that is gone since 0.6. An older version saved it, and the update has to read past it.
  if ($From) { $interface.preset = 'eco' }
  Ask PATCH /settings @{ interface = $interface; voice = @{ speed = 1.3; speaker = 'vega' } } | Out-Null
  Ask POST /memories @{ content = 'PostgreSQL runs on port 5433' } | Out-Null
  Ask POST /memories @{ content = 'The demo is on Friday' } | Out-Null
  Ask POST /automations @{
    name = 'Morning'
    nodes = @(
      @{ key = 'start'; kind = 'trigger'; config = @{ starts = @{ kind = 'manual' } }; after = @() },
      @{ key = 'look'; kind = 'command'; config = @{ command = 'why is my computer slow?' }; after = @('start') }
    )
  } | Out-Null
  New-Item -ItemType Directory -Force (Join-Path $data 'models\kept') | Out-Null
  $bytes = [byte[]]::new(20MB); [Random]::new(7).NextBytes($bytes)
  [IO.File]::WriteAllBytes((Join-Path $data 'models\kept\model.bin'), $bytes)
  $script:before = Kept
}

# 1. In silence, while the window is open. This is how NEXUS updates itself.
Start-Process (Join-Path $program 'NEXUS.exe')
Wait-ForWindow
Set-Content (Join-Path $program 'service\left-behind.txt') 'from the older version'
$run = Start-Process $installer.FullName -ArgumentList '/P', '/UPDATE', '/R' -PassThru
if (-not $run.WaitForExit(240000)) { throw 'The installer did not end' }
if ($run.ExitCode -ne 0) { throw "The installer ended with code $($run.ExitCode)" }
Wait-ForWindow
Write-Host "Installed now: $((Get-ItemProperty $entry).DisplayVersion). It started again by itself"
if (Test-Path (Join-Path $program 'service\left-behind.txt')) { throw 'A file of the older version stayed behind' }
Get-Process NEXUS | Stop-Process -Force
Start-Sleep 12
With-Service { Same $before (Kept) 'After an update from inside NEXUS' }

# 2. With a double click on the new installer. One question, one answer, nothing to uninstall.
Set-ItemProperty $entry DisplayVersion '0.0.9'
Start-Process (Join-Path $program 'NEXUS.exe')
Wait-ForWindow
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$run = Start-Process $installer.FullName -PassThru
$question = $null
foreach ($try in 1..60) {
  Start-Sleep -Milliseconds 500
  $mine = [Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::ProcessIdProperty, $run.Id)
  foreach ($window in [Windows.Automation.AutomationElement]::RootElement.FindAll('Children', $mine)) {
    $texts = $window.FindAll('Descendants', [Windows.Automation.Condition]::TrueCondition)
    $question = $texts | Where-Object { $_.Current.Name -match '0\.0\.9' } | Select-Object -First 1
    if ($question) {
      Write-Host "It asks: $($question.Current.Name -replace '\s+', ' ')"
      # The answer has the focus, as it does for a person who presses Enter.
      $shell = New-Object -ComObject WScript.Shell
      foreach ($press in 1..5) {
        $shell.AppActivate($run.Id) | Out-Null
        Start-Sleep -Milliseconds 400
        $shell.SendKeys('{ENTER}')
        Start-Sleep 2
        $still = [Windows.Automation.AutomationElement]::RootElement.FindAll('Descendants', $mine) | Where-Object { $_.Current.Name -match '0\.0\.9' }
        if (-not $still) { break }
      }
      break
    }
  }
  if ($question) { break }
}
if (-not $question) { throw 'The installer did not offer to update' }
if (-not $run.WaitForExit(240000)) { throw 'The installer did not end' }
Wait-ForWindow
$now = (Get-ItemProperty $entry).DisplayVersion
if ($now -eq '0.0.9') { throw 'The version did not change' }
Get-Process NEXUS | Stop-Process -Force
Start-Sleep 12
With-Service { Same $before (Kept) 'After a double click on the new installer' }

# 3. Uninstalling leaves the data, so installing again finds it.
Start-Process (Join-Path $program 'uninstall.exe') -ArgumentList '/S' -Wait
Start-Sleep 8
if (Test-Path $service) { throw 'The program was not removed' }
if (-not (Test-Path (Join-Path $data 'nexus.sqlite3'))) { throw 'Uninstalling removed the data without asking' }
Write-Host 'Uninstalling removed the program and kept the data'
