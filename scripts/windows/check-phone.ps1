# Plays a phone against the installed NEXUS, with what Windows itself brings: its TLS, its certificate checks, its keys.
#
# The program must be installed, which check-install.ps1 does. Its own service is started with a key that is known
# here, the way the window starts it. Phone Link is turned on through the door the window uses, and then everything
# a phone does is done here over the network card of this machine: the certificate is fetched and compared, the
# connection is checked by Windows against that certificate and nothing else, a key is made, the phone is paired,
# it reads the state with signed messages, it gives an order that only reads once it may, it is removed, and the door
# is closed again.
#
# It is not a phone. What iOS does with the certificate, and what the firewall of Windows does with another
# device, is not tried here.
param([string]$Service = (Join-Path $env:LOCALAPPDATA 'NEXUS\service\nexus-service.exe'))
$ErrorActionPreference = 'Stop'
if (-not (Test-Path $Service)) { throw "NEXUS is not installed: $Service" }
$key = 'd' * 40
$port = 47862
$headers = @{ Authorization = "Bearer $key" }
$temp = if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } elseif ($env:TEMP) { $env:TEMP } else { [IO.Path]::GetTempPath() }
# A memory of its own, so nothing of an earlier check is in the way and nothing of a person is touched.
$env:NEXUS_HOME = Join-Path $temp "nexus-phone-$PID"
$results = [System.Collections.Generic.List[object]]::new()
$utf8 = [Text.Encoding]::UTF8

function Ask([string]$Method, [string]$Path, $Body) {
  $options = @{ Uri = "http://127.0.0.1:$port/api$Path"; Method = $Method; Headers = $headers; NoProxy = $true }
  if ($Body) { $options.Body = ($Body | ConvertTo-Json -Depth 9); $options.ContentType = 'application/json' }
  Invoke-RestMethod @options
}

function Check([string]$Name, [scriptblock]$Work) {
  try {
    $detail = & $Work
    $results.Add([pscustomobject]@{ check = $Name; ok = $true; detail = "$detail" })
    Write-Host "ok    ${Name}: $detail"
  }
  catch {
    $results.Add([pscustomobject]@{ check = $Name; ok = $false; detail = "$_" })
    Write-Host "FAIL  ${Name}: $_"
  }
}

function Listens([string]$Address, [int]$Port) {
  $line = [Net.Sockets.TcpClient]::new()
  try { $line.ConnectAsync($Address, $Port).Wait(1500) -and $line.Connected } catch { $false } finally { $line.Dispose() }
}

function Until([scriptblock]$Is, [int]$Seconds = 30) {
  foreach ($try in 1..($Seconds * 4)) {
    if (& $Is) { return $true }
    Start-Sleep -Milliseconds 250
  }
  $false
}

function Base64Url([byte[]]$Bytes) { [Convert]::ToBase64String($Bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_') }

# What a phone does before it believes a computer: the certificate must be for this address, and must lead to the
# one certificate the phone was told to trust. The store of Windows is not asked: only that one certificate counts.
Add-Type -TypeDefinition @'
using System;
using System.Linq;
using System.Net.Security;
using System.Security.Cryptography.X509Certificates;

public static class NexusTrust
{
    public static X509Certificate2 Root;
    public static string Problem = "";

    public static bool Check(object sender, X509Certificate certificate, X509Chain chain, SslPolicyErrors errors)
    {
        Problem = "";
        if (certificate == null) { Problem = "The computer showed no certificate"; return false; }
        if ((errors & SslPolicyErrors.RemoteCertificateNameMismatch) != 0) { Problem = "The certificate is not for this address"; return false; }
        if (Root == null) { Problem = "This phone trusts nobody yet"; return false; }
        using (var own = new X509Chain())
        {
            own.ChainPolicy.RevocationMode = X509RevocationMode.NoCheck;
            own.ChainPolicy.TrustMode = X509ChainTrustMode.CustomRootTrust;
            own.ChainPolicy.CustomTrustStore.Add(Root);
            if (chain != null) foreach (var element in chain.ChainElements) own.ChainPolicy.ExtraStore.Add(element.Certificate);
            bool fine = own.Build(new X509Certificate2(certificate));
            if (!fine) Problem = string.Join("; ", own.ChainStatus.Select(status => status.Status + ": " + status.StatusInformation.Trim()));
            return fine;
        }
    }
}
'@

function Browser([bool]$Trusting) {
  $handler = [Net.Http.SocketsHttpHandler]::new()
  $handler.UseProxy = $false
  if ($Trusting) {
    $handler.SslOptions.RemoteCertificateValidationCallback = [Delegate]::CreateDelegate([Net.Security.RemoteCertificateValidationCallback], [NexusTrust].GetMethod('Check'))
  }
  $client = [Net.Http.HttpClient]::new($handler)
  $client.Timeout = [TimeSpan]::FromSeconds(15)
  $client
}

# One message to the door of Phone Link, as a browser on a phone sends it.
function Door([Net.Http.HttpClient]$Client, [string]$Method, [string]$Path, [string]$Body, [string]$Signed) {
  $request = [Net.Http.HttpRequestMessage]::new([Net.Http.HttpMethod]::new($Method), "$script:door$Path")
  if ($Body) { $request.Content = [Net.Http.StringContent]::new($Body, $utf8, 'application/json') }
  if ($Signed) { [void]$request.Headers.TryAddWithoutValidation('Authorization', $Signed) }
  $answer = $Client.SendAsync($request).GetAwaiter().GetResult()
  $text = $answer.Content.ReadAsStringAsync().GetAwaiter().GetResult()
  $said = $null
  if ("$($answer.Content.Headers.ContentType)" -like 'application/json*') { $said = $text | ConvertFrom-Json }
  [pscustomobject]@{ status = [int]$answer.StatusCode; text = $text; said = $said; server = "$($answer.Headers.Server)" }
}

# The header of a signed message: what is asked, the moment, a number that only goes up, and the signature over them.
function Signed([string]$Method, [string]$Path, [string]$Body) {
  $at = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
  $script:number = [Math]::Max($at, $script:number + 1)
  $digest = Base64Url ([Security.Cryptography.SHA256]::HashData($utf8.GetBytes($Body)))
  $lines = @('NEXUS-PHONE-1', $script:doorName, $script:phone, $Method, $Path, $at, $script:number, $digest) -join "`n"
  $signature = $script:mine.SignData($utf8.GetBytes($lines), [Security.Cryptography.HashAlgorithmName]::SHA256)
  "NEXUS-PHONE $($script:phone).$at.$($script:number).$(Base64Url $signature)"
}

$env:NEXUS_TOKEN = $key
$start = @{ FilePath = $Service; ArgumentList = 'serve', '--port', "$port"; PassThru = $true }
if ($IsWindows) { $start.WindowStyle = 'Hidden' }
$running = Start-Process @start
$env:NEXUS_TOKEN = $null
$changed = @()
$number = [long]0
try {
  $up = Until { if ($running.HasExited) { throw "The service ended with code $($running.ExitCode)" }; try { (Invoke-RestMethod "http://127.0.0.1:$port/health" -NoProxy).status -eq 'ok' } catch { $false } } 60
  if (-not $up) { throw 'The service did not start within a minute' }

  Check 'Off until somebody turns it on' {
    $view = Ask GET /phone
    if ($view.enabled -or $view.state -ne 'off' -or $view.address) { throw "it is $($view.state) at $($view.address)" }
    'nothing of NEXUS listens on the network'
  }

  Check 'Closed on a network that Windows calls public, open on one that is private' {
    if (-not $IsWindows) { $null = Ask POST /phone/on; return 'only Windows has this notion: turned on' }
    $public = @(Get-NetConnectionProfile | Where-Object { $_.NetworkCategory -eq 'Public' })
    try { $view = Ask POST /phone/on } catch { throw "it could not be turned on: $_" }
    if (-not $public) {
      if ($view.state -ne 'on') { throw "Windows calls this network private, and it is $($view.state): $($view.problem)" }
      return 'Windows calls this network private: open'
    }
    if ($view.state -ne 'public' -or $view.address) { throw "Windows calls this network public, and it is $($view.state) at $($view.address)" }
    # The user tells Windows that the network is their own. NEXUS notices by itself.
    $script:changed = $public
    $public | Set-NetConnectionProfile -NetworkCategory Private
    if (-not (Until { (Ask GET /phone).state -eq 'on' } 60)) { throw "a minute after the network became private it is still $((Ask GET /phone).state)" }
    'closed while Windows called the network public, open once it was private'
  }

  $view = Ask GET /phone
  $script:door = "https://$($view.address):$($view.port)"

  Check 'It listens on the network card, and only there' {
    if ($view.state -ne 'on') { throw "it is $($view.state): $($view.problem)" }
    if (-not (Listens $view.address $view.port)) { throw "nothing answers at $($view.address):$($view.port)" }
    if (Listens '127.0.0.1' $view.port) { throw 'it also listens on 127.0.0.1' }
    "open at $($view.address):$($view.port) on $($view.card), a network known $(if ($view.exact) { 'by its router' } else { 'by its addresses only' })"
  }

  Check 'A phone fetches the certificate, and it is the one whose fingerprint is on the screen' {
    $welcome = (Ask POST /phone/welcome).welcome.page
    $page = Invoke-WebRequest $welcome -NoProxy
    if ("$($page.Content)" -notmatch 'href="([^"]+\.crt)"') { throw 'the page offers no certificate' }
    $file = Invoke-WebRequest ([Uri]::new([Uri]$welcome, $Matches[1])) -NoProxy
    [byte[]]$bytes = $file.Content
    $print = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes))
    if ($print -ne $view.fingerprint) { throw "the page gave $print, and the screen shows $($view.fingerprint)" }
    [NexusTrust]::Root = [Security.Cryptography.X509Certificates.X509Certificate2]::new($bytes)
    $null = Ask DELETE /phone/welcome
    if (Listens $view.address ($view.port + 1)) { throw 'the page with the certificate is still there after it was closed' }
    "$($bytes.Length) bytes, SHA-256 $($print.Substring(0, 8))…$($print.Substring(56)), and the page is gone again"
  }

  Check 'Windows accepts this computer at its address once it trusts that certificate, and not before' {
    $stranger = Browser $false
    try { $null = Door $stranger GET '/' ''; throw 'a phone that trusts nobody was let in' }
    catch { if ("$_" -match 'was let in') { throw } }
    $phone = Browser $true
    try { $page = Door $phone GET '/' '' } catch { throw "refused: $([NexusTrust]::Problem) $_" }
    if ($page.status -ne 200 -or $page.text -notmatch '<title>NEXUS</title>') { throw "the page answered $($page.status)" }
    if ($page.server) { throw "the door names its server: $($page.server)" }
    'the chain leads to the fetched certificate, for this address, and a phone that trusts nobody is refused'
  }

  $phoneBrowser = Browser $true
  Check 'A phone is paired by the code and a yes at the desk, with the same six digits on both sides' {
    $code = (Ask POST /phone/pairing).pairing.code
    $script:mine = [Security.Cryptography.ECDsa]::Create([Security.Cryptography.ECCurve+NamedCurves]::nistP256)
    $point = $script:mine.ExportParameters($false).Q
    [byte[]]$raw = @(4) + $point.X + $point.Y
    $asked = Door $phoneBrowser POST /pair (@{ code = $code; name = 'A phone played by Windows'; key = (Base64Url $raw) } | ConvertTo-Json)
    if ($asked.status -ne 200) { throw "the door answered $($asked.status) $($asked.text)" }
    $script:doorName = $asked.said.door
    # The digits a phone works out by itself, from the code and its own key.
    [byte[]]$message = $utf8.GetBytes("NEXUS pairing`n$($asked.said.door)`n") + $raw
    $mark = [Security.Cryptography.HMACSHA256]::new($utf8.GetBytes($code.Replace('-', ''))).ComputeHash($message)
    $digits = '{0:d6}' -f ((([uint64]$mark[0] -shl 24) + ([uint64]$mark[1] -shl 16) + ([uint64]$mark[2] -shl 8) + [uint64]$mark[3]) % 1000000)
    $desk = (Ask GET /phone).pairing.request
    if ($desk.digits -ne $digits) { throw "the desk shows $($desk.digits), and the phone $digits" }
    if ((Ask GET /phone).phones.Count) { throw 'it was paired before the desk said yes' }
    $null = Ask POST /phone/pairing/answer @{ yes = $true }
    $answer = Door $phoneBrowser POST /pair/wait (@{ waiting = $asked.said.waiting } | ConvertTo-Json)
    if ($answer.said.state -ne 'paired') { throw "the phone heard $($answer.text)" }
    $script:phone = $answer.said.phone
    $null = Ask DELETE /phone/pairing
    "both showed $digits, and the desk said yes to '$($desk.name)' from $($desk.address)"
  }

  Check 'It reads the state of the computer with a signed message' {
    $state = Door $phoneBrowser GET /state '' (Signed GET /state '')
    if ($state.status -ne 200) { throw "the door answered $($state.status) $($state.text)" }
    if (-not $state.said.computer -or $null -eq $state.said.vitals.cpu) { throw "the picture is not whole: $($state.text)" }
    "processor $($state.said.vitals.cpu)%, memory $($state.said.vitals.memory)%, voice $($state.said.voice)"
  }

  Check 'A copy of a message, a message of another moment and a message without a signature do not count' {
    $once = Signed GET /state ''
    $first = Door $phoneBrowser GET /state '' $once
    $copy = Door $phoneBrowser GET /state '' $once
    if ($first.status -ne 200 -or $copy.status -ne 409 -or $copy.said.error -ne 'number') { throw "the copy was answered $($copy.status) $($copy.text)" }
    $unsigned = Door $phoneBrowser GET /state '' ''
    if ($unsigned.status -ne 401) { throw "without a signature the door answered $($unsigned.status)" }
    $elsewhere = Door $phoneBrowser GET /state '' (Signed GET /stream '')
    if ($elsewhere.status -ne 401) { throw "a signature for another message was answered $($elsewhere.status)" }
    $nothing = Door $phoneBrowser GET /api/state '' (Signed GET /api/state '')
    if ($nothing.status -ne 404) { throw "a route of the window was answered $($nothing.status) through the door of the phone" }
    'refused: 409 for the copy, 401 without a signature and for another message, 404 for a route of the window'
  }

  Check 'A phone that may only watch gives no order, and one that may gives it once and reads the answer' {
    $body = @{ order = 'windows-played-this-1'; text = 'what time is it?' } | ConvertTo-Json -Compress
    $refused = Door $phoneBrowser POST /order $body (Signed POST /order $body)
    if ($refused.status -ne 403 -or $refused.said.error -ne 'permission') { throw "a phone that may only watch was answered $($refused.status) $($refused.text)" }
    $null = Ask PATCH "/phone/phones/$($script:phone)" @{ orders = $true }
    # The answer to the first one is lost on its way, so the phone sends the same order again.
    foreach ($try in 1..2) {
      $given = Door $phoneBrowser POST /order $body (Signed POST /order $body)
      if ($given.status -ne 200) { throw "the order was answered $($given.status) $($given.text)" }
    }
    $lines = { @((Door $phoneBrowser GET /state '' (Signed GET /state '')).said.said) }
    if (-not (Until { @((& $lines) | Where-Object { $_.by -eq 'nexus' -and $_.text -match '\d\d?[:h.]\d\d' }).Count } 20)) { throw "no time came back: $((& $lines) | ConvertTo-Json -Compress)" }
    $asked = @((& $lines) | Where-Object { $_.by -eq 'user' })
    if ($asked.Count -ne 1) { throw "the order is in the conversation $($asked.Count) times" }
    $orders = @((Ask GET '/audit?kind=phone') | Where-Object { $_.kind -eq 'phone.order' })
    if ($orders.Count -ne 1) { throw "the log has $($orders.Count) orders" }
    "403 while it may only watch, then: $(@((& $lines) | Where-Object { $_.by -eq 'nexus' })[-1].text)"
  }

  Check 'Removed at the desk, it is a stranger at once' {
    $null = Ask DELETE "/phone/phones/$($script:phone)"
    $after = Door $phoneBrowser GET /state '' (Signed GET /state '')
    if ($after.status -ne 401) { throw "after it was removed the door answered $($after.status)" }
    'its key is worth nothing'
  }

  Check 'Turned off, nothing listens, and everything is in the sealed log' {
    $null = Ask POST /phone/off
    if (Listens $view.address $view.port) { throw "something still answers at $($view.address):$($view.port)" }
    $written = @((Ask GET '/audit?kind=phone') | ForEach-Object kind)
    foreach ($kind in 'phone.certificate', 'phone.on', 'phone.paired', 'phone.removed', 'phone.off') {
      if ($kind -notin $written) { throw "the log has no $kind" }
    }
    $sealed = Ask GET /audit/verify
    if (-not $sealed.intact) { throw 'the sealed log is broken' }
    "closed, and $($written.Count) entries about Phone Link are in a log of $($sealed.entries) that is intact"
  }
}
finally {
  [ordered]@{ passed = @($results | Where-Object { $_.ok }).Count; of = $results.Count; checks = $results } | ConvertTo-Json -Depth 6 | Set-Content check-phone.json
  # The network is given back to Windows as it was.
  if ($changed) { $changed | ForEach-Object { Set-NetConnectionProfile -InterfaceIndex $_.InterfaceIndex -NetworkCategory Public -ErrorAction SilentlyContinue } }
  Stop-Process $running -Force -ErrorAction SilentlyContinue
  Start-Sleep 2
  Remove-Item $env:NEXUS_HOME -Recurse -Force -ErrorAction SilentlyContinue
  $env:NEXUS_HOME = $null
}

Get-Content check-phone.json
$failed = @($results | Where-Object { -not $_.ok })
if ($results.Count -lt 11) { throw "Only $($results.Count) of 11 checks ran" }
if ($failed) { throw "$($failed.Count) of $($results.Count) did not work: $(($failed | ForEach-Object { $_.check }) -join ', ')" }
Write-Host "All $($results.Count) worked in the installed program"
