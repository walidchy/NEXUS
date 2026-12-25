# Gives the installed NEXUS the ten orders of an ordinary day, and looks at what really happened on this computer.
#
# The program must be installed, which check-install.ps1 does. Its own service is started with a key that is known
# here, the way the window starts it, and is asked through the door the window uses. Nothing is taken on its word:
# a program is open when its process is there, a folder when its window is.
$ErrorActionPreference = 'Stop'
$program = Join-Path $env:LOCALAPPDATA 'NEXUS'
$service = Join-Path $program 'service\nexus-service.exe'
if (-not (Test-Path $service)) { throw "NEXUS is not installed in $program" }
$key = 'c' * 40
$port = 47860
$headers = @{ Authorization = "Bearer $key" }
$temp = if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } else { $env:TEMP }
# A memory of its own, so nothing of an earlier check is in the way and nothing of a person is touched.
$env:NEXUS_HOME = Join-Path $temp "nexus-commands-$PID"
$results = [System.Collections.Generic.List[object]]::new()

function Ask([string]$Method, [string]$Path, $Body) {
  $options = @{ Uri = "http://127.0.0.1:$port/api$Path"; Method = $Method; Headers = $headers }
  if ($Body) { $options.Body = ($Body | ConvertTo-Json -Depth 9); $options.ContentType = 'application/json' }
  Invoke-RestMethod @options
}

# One order, followed to its end. An order that stops to ask for permission is a failure here: these ten are
# everyday ones, and none of them changes or removes anything.
function Order([string]$Text, [string]$Conversation) {
  $body = @{ text = $Text }
  if ($Conversation) { $body.conversation = $Conversation }
  $reply = Ask POST /orders $body
  $result = [ordered]@{ said = $Text; conversation = $reply.conversation; answer = $reply.message.text; state = 'answered'; reply = ''; steps = @() }
  if ($reply.plan) {
    $plan = $null
    foreach ($try in 1..240) {
      $plan = Ask GET "/plans/$($reply.plan.id)"
      if ($plan.state -in 'completed', 'failed', 'cancelled', 'interrupted') { break }
      $waiting = @($plan.steps | Where-Object { $_.state -eq 'waiting' })
      if ($waiting) { throw "it stopped to ask for permission: $($waiting[0].title)" }
      Start-Sleep -Milliseconds 250
    }
    # The last words are written just after the last step.
    foreach ($try in 1..20) {
      if ($plan.reply) { break }
      Start-Sleep -Milliseconds 250
      $plan = Ask GET "/plans/$($reply.plan.id)"
    }
    $result.state = $plan.state
    $result.reply = $plan.reply
    $result.steps = @($plan.steps | ForEach-Object {
        [pscustomobject]@{ title = $_.title; tool = $_.tool; state = $_.state; address = $_.params.address; app = $_.params.app; error = $_.error }
      })
  }
  [pscustomobject]$result
}

function Check([string]$Name, [scriptblock]$Work) {
  try {
    $detail = & $Work
    $results.Add([pscustomobject]@{ order = $Name; ok = $true; detail = "$detail" })
    Write-Host "ok    ${Name}: $detail"
  }
  catch {
    $results.Add([pscustomobject]@{ order = $Name; ok = $false; detail = "$_" })
    Write-Host "FAIL  ${Name}: $_"
  }
}

function Running([string[]]$Names) { @(Get-Process -Name $Names -ErrorAction SilentlyContinue) }

# Waits for a process that was not there before.
function Appears([string[]]$Names, [int[]]$Before) {
  foreach ($try in 1..80) {
    $new = @(Running $Names | Where-Object { $_.Id -notin $Before })
    if ($new) { return $new[0] }
    Start-Sleep -Milliseconds 250
  }
  $null
}

# The folders File Explorer shows, by their path.
function Folders {
  @((New-Object -ComObject Shell.Application).Windows() | ForEach-Object { try { $_.Document.Folder.Self.Path } catch { } })
}

function Shows([string]$Folder) {
  foreach ($try in 1..80) {
    if (Folders | Where-Object { $_ -and ($_.TrimEnd('\') -ieq $Folder.TrimEnd('\')) }) { return $true }
    Start-Sleep -Milliseconds 250
  }
  $false
}

# A program that NEXUS says it opened is running. One that is not on this computer is said to be missing.
function Opens([string]$Text, [string[]]$Processes) {
  $before = @(Running $Processes | ForEach-Object Id)
  $done = Order $Text
  if ($done.state -eq 'answered') {
    if ($done.answer -match 'is not installed on this computer') { return "not on this computer, and NEXUS said so: $($done.answer)" }
    throw "no plan was made: $($done.answer)"
  }
  if ($done.state -ne 'completed') { throw "it ended $($done.state): $($done.reply)" }
  $started = Appears $Processes $before
  if (-not $started) { throw "NEXUS said '$($done.reply)', and none of $($Processes -join ', ') was started" }
  "$($started.ProcessName).exe was started. NEXUS: $($done.reply)"
}

# -- a computer that has been used a little ---------------------------------------------------------
$projects = Join-Path $env:USERPROFILE 'Projects'
$sentinel = Join-Path $projects 'sentinel-ai'
$downloads = Join-Path $env:USERPROFILE 'Downloads'
New-Item -ItemType Directory -Force $sentinel, $downloads | Out-Null
Set-Content (Join-Path $sentinel 'README.md') '# Sentinel AI'
Set-Content (Join-Path $sentinel 'package.json') '{ "name": "sentinel-ai", "version": "1.0.0" }'
& $service scan $projects
if ($LASTEXITCODE -ne 0) { throw 'The projects could not be read' }

$env:NEXUS_TOKEN = $key
$running = Start-Process $service -ArgumentList 'serve', '--port', "$port" -PassThru -WindowStyle Hidden
$env:NEXUS_TOKEN = $null
$opened = 'chrome', 'msedge', 'firefox', 'Code', 'CalculatorApp', 'win32calc', 'calc'
$mine = @(Running $opened | ForEach-Object Id)
$shown = @(Folders)
try {
  foreach ($try in 1..120) {
    Start-Sleep -Milliseconds 500
    if ($running.HasExited) { throw "The service ended with code $($running.ExitCode)" }
    try { Ask GET /state | Out-Null; break } catch { if ($try -eq 120) { throw } }
  }
  # The list of applications is read just after the start. The orders wait for it, as a person would not ask
  # in the first second.
  $listed = @()
  foreach ($try in 1..120) {
    # The list comes back as one object. It is taken apart here, so that it can be counted.
    $listed = @(Ask GET /machine/applications | ForEach-Object { $_ })
    if ($listed | Where-Object { $_.program -eq 'settings' }) { break }
    Start-Sleep -Milliseconds 500
  }
  if (-not $listed) { throw 'NEXUS found no application on this computer' }
  Write-Host "NEXUS can open $($listed.Count) applications, $(@($listed | Where-Object { $_.program }).Count) of them well-known"

  Check 'Open Chrome' { Opens 'Open Chrome' 'chrome' }
  Check 'Open VS Code' { Opens 'Open VS Code' 'Code' }
  Check 'Open YouTube and search Python tutorials' {
    $before = @(Running 'chrome', 'msedge', 'firefox' | ForEach-Object Id)
    $done = Order 'Open YouTube and search Python tutorials'
    if ($done.state -ne 'completed') { throw "it ended $($done.state): $($done.reply) $($done.answer)" }
    $page = @($done.steps | Where-Object { $_.tool -eq 'web.open' })
    if ($page.Count -ne 1) { throw "expected one page, got: $($done.steps.title -join ' | ')" }
    if ($page[0].address -ne 'https://www.youtube.com/results?search_query=Python+tutorials') { throw "the wrong page: $($page[0].address)" }
    if (-not (Running 'chrome', 'msedge', 'firefox')) { throw 'NEXUS said the page is open, and no browser is running' }
    "the browser was given $($page[0].address)"
  }
  Check 'Open Calculator' { Opens 'Open Calculator' 'CalculatorApp', 'win32calc', 'calc' }
  Check 'Open my Downloads folder' {
    $done = Order 'Open my Downloads folder'
    if ($done.state -ne 'completed') { throw "it ended $($done.state): $($done.reply) $($done.answer)" }
    if (-not (Shows $downloads)) { throw "NEXUS said '$($done.reply)', and File Explorer shows: $((Folders) -join ' | ')" }
    "File Explorer shows $downloads"
  }
  Check 'Find my Sentinel AI project' {
    $done = Order 'Find my Sentinel AI project'
    if ($done.state -ne 'completed') { throw "it ended $($done.state): $($done.reply) $($done.answer)" }
    if (-not (Shows $sentinel)) { throw "NEXUS said '$($done.reply)', and File Explorer shows: $((Folders) -join ' | ')" }
    "File Explorer shows $sentinel"
  }
  Check 'Prepare my dev workspace' {
    $done = Order 'Prepare my dev workspace'
    if ($done.state -ne 'completed') { throw "it ended $($done.state): $($done.reply) $($done.answer)" }
    if (-not $done.steps) { throw 'nothing was done' }
    "$($done.steps.title -join ', '). NEXUS: $($done.reply)"
  }
  Check 'What is consuming my RAM' {
    $done = Order 'What is consuming my RAM'
    if ($done.state -ne 'completed') { throw "it ended $($done.state): $($done.reply) $($done.answer)" }
    if ($done.reply -notmatch '\d+\s?%' -or $done.reply -notmatch '\d(\.\d+)?\s?(GB|MB)') { throw "no figures in: $($done.reply)" }
    $done.reply
  }
  Check 'Increase the volume' {
    $done = Order 'Increase the volume'
    if ($done.state -eq 'completed') { return "NEXUS: $($done.reply)" }
    # A computer without a loudspeaker is allowed to say so. It is not allowed to say that it is done.
    if ($done.state -eq 'failed' -and $done.reply -match 'volume') { return "no volume here, and NEXUS said so: $($done.reply)" }
    throw "it ended $($done.state): $($done.reply) $($done.answer)"
  }
  Check 'Open my portfolio' {
    $first = Order 'Open my portfolio'
    if ($first.state -ne 'answered' -or $first.answer -notmatch 'portfolio') { throw "it did not ask what the portfolio is: $($first.state) $($first.answer)" }
    $told = Order 'walidchyboub.com' $first.conversation
    if ($told.state -ne 'completed') { throw "being told ended $($told.state): $($told.reply) $($told.answer)" }
    $again = Order 'Open my portfolio'
    if ($again.state -ne 'completed') { throw "the second time ended $($again.state): $($again.reply) $($again.answer)" }
    $page = @($again.steps | Where-Object { $_.tool -eq 'web.open' })
    if ($page.Count -ne 1 -or $page[0].address -ne 'https://walidchyboub.com') { throw "it opened: $($again.steps.address -join ' | ')" }
    'asked once what it is, was told, and now opens https://walidchyboub.com'
  }

  # What NEXUS says about itself, and a report that names nobody.
  Check 'Diagnostics' {
    $found = Ask GET /diagnostics
    $broken = @($found.parts | Where-Object { $_.state -eq 'bad' })
    if ($broken) { throw ($broken | ForEach-Object { "$($_.name): $($_.detail)" }) -join '; ' }
    if ($found.last.request -ne 'Open my portfolio') { throw "the last order is '$($found.last.request)'" }
    $report = Ask POST /diagnostics/export
    $text = Get-Content $report.path -Raw
    foreach ($name in $env:USERNAME, $env:COMPUTERNAME, $env:USERPROFILE) {
      if ($name -and $name.Length -ge 4 -and $text -match [regex]::Escape($name)) { throw "the report names $name" }
    }
    Remove-Item $report.path
    "$(@($found.parts | Where-Object { $_.state -eq 'ok' }).Count) parts work, $(@($found.parts | Where-Object { $_.state -eq 'off' }).Count) are off, the report names nobody"
  }
}
finally {
  # A picture of what the user would see now.
  try {
    Add-Type -AssemblyName System.Drawing, System.Windows.Forms
    $screen = [Windows.Forms.Screen]::PrimaryScreen.Bounds
    $picture = [Drawing.Bitmap]::new($screen.Width, $screen.Height)
    [Drawing.Graphics]::FromImage($picture).CopyFromScreen($screen.Location, [Drawing.Point]::Empty, $screen.Size)
    $picture.Save((Join-Path $PWD 'check-commands.png'))
  }
  catch { Write-Host "No picture: $_" }
  [ordered]@{ passed = @($results | Where-Object { $_.ok }).Count; of = $results.Count; orders = $results } | ConvertTo-Json -Depth 6 | Set-Content check-commands.json
  # Leave the desktop as it was: only what was opened here is closed.
  Running $opened | Where-Object { $_.Id -notin $mine } | Stop-Process -Force -ErrorAction SilentlyContinue
  try { (New-Object -ComObject Shell.Application).Windows() | Where-Object { try { $_.Document.Folder.Self.Path -notin $shown } catch { $false } } | ForEach-Object { $_.Quit() } } catch { }
  Stop-Process $running -Force -ErrorAction SilentlyContinue
  Start-Sleep 2
  Remove-Item $env:NEXUS_HOME -Recurse -Force -ErrorAction SilentlyContinue
  $env:NEXUS_HOME = $null
}

Get-Content check-commands.json
$failed = @($results | Where-Object { -not $_.ok })
if ($results.Count -lt 11) { throw "Only $($results.Count) of 11 checks ran" }
if ($failed) { throw "$($failed.Count) of $($results.Count) did not work: $(($failed | ForEach-Object { $_.order }) -join ', ')" }
Write-Host "All $($results.Count) worked in the installed program"
