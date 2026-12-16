# Phone mail setup for PLAN VIEWER.
#
# Lets your phone open the "mail" tab using THIS PC's Outlook, with nothing going through any outside server.
# It exposes the local helper (127.0.0.1) to your own private Tailscale network only, over HTTPS, and prints a one-time
# connection code / link to open on the phone. The helper still binds to 127.0.0.1 - only Tailscale (your own devices) can reach it,
# and every request still needs the secret token. No port is opened to the LAN or the public internet.
#
# Run (on this PC, after opening the viewer at least once so the helper is running):
#     powershell -ExecutionPolicy Bypass -File mail-phone-setup.ps1
# Turn it off again:
#     powershell -ExecutionPolicy Bypass -File mail-phone-setup.ps1 -Off
#
# Needs Tailscale installed and signed in (same tailnet on PC and phone), with HTTPS/MagicDNS enabled for the tailnet.
# Keep this file ASCII only (Windows PowerShell 5.1).
param([switch]$Off, [string]$PageUrl = 'https://junjaem.github.io/asc-viewer/')
$ErrorActionPreference = 'Stop'

function Find-Tailscale {
    $c = Get-Command tailscale -ErrorAction SilentlyContinue
    if ($c) { return $c.Source }
    foreach ($p in @("$env:ProgramFiles\Tailscale\tailscale.exe", "${env:ProgramFiles(x86)}\Tailscale\tailscale.exe")) { if (Test-Path $p) { return $p } }
    return $null
}
$ts = Find-Tailscale
if (-not $ts) { Write-Host 'Tailscale is not installed. Install it from https://tailscale.com/download and sign in with the company account, then run this again.' -ForegroundColor Yellow; exit 1 }

if ($Off) {
    try { & $ts serve reset } catch { }
    Write-Host 'Phone mail access turned off (tailscale serve reset). The phone will stop seeing mail; the PC viewer is unaffected.'
    exit 0
}

# tailnet host name (DNSName like myhost.tailXXXX.ts.net.)
$dns = ''
try { $st = (& $ts status --json | ConvertFrom-Json); $dns = [string]$st.Self.DNSName } catch { }
$dns = $dns.TrimEnd('.')
if (-not $dns) { Write-Host 'Could not read the Tailscale name. Make sure Tailscale is signed in (run: tailscale status).' -ForegroundColor Yellow; exit 1 }

# the helper writes its port + token here when the viewer is open
$js = Join-Path $env:TEMP 'asc-viewer\mailsrv.js'
if (-not (Test-Path $js)) {
    # start the helper if it is not running yet
    $srv = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) 'mail-server.ps1'
    if (Test-Path $srv) { Start-Process -WindowStyle Hidden powershell -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $srv) | Out-Null }
    for ($i = 0; $i -lt 20 -and -not (Test-Path $js); $i++) { Start-Sleep -Milliseconds 400 }
}
if (-not (Test-Path $js)) { Write-Host 'The mail helper is not running. Open a plan in the viewer once (so the mail helper starts), then run this again.' -ForegroundColor Yellow; exit 1 }
$txt = Get-Content -LiteralPath $js -Raw
$port = [regex]::Match($txt, 'port:(\d+)').Groups[1].Value
$token = [regex]::Match($txt, "token:\s*'([0-9a-fA-F]+)'").Groups[1].Value
if (-not $port -or -not $token) { Write-Host 'Could not read the helper port/token. Open a plan in the viewer once and run this again.' -ForegroundColor Yellow; exit 1 }

# expose 127.0.0.1:port on the tailnet over HTTPS (private to your own devices).
# Needs "HTTPS Certificates" enabled in the admin console (login.tailscale.com/admin/dns). If serve hangs, that toggle is off.
$cert = (& $ts cert $dns 2>&1 | Out-String)
if ($cert -match 'does not support|HTTPS') { Write-Host 'HTTPS certificates are not enabled for your tailnet.' -ForegroundColor Yellow; Write-Host 'Open https://login.tailscale.com/admin/dns and turn on MagicDNS + HTTPS Certificates, then run this again.' -ForegroundColor Yellow; exit 1 }
$job = Start-Job { param($ts, $port) & $ts serve --bg $port 2>&1 | Out-String } -ArgumentList $ts, $port
$served = $false
if (Wait-Job $job -Timeout 90) { Receive-Job $job | Out-Null; $served = ((& $ts serve status 2>&1 | Out-String) -match '127\.0\.0\.1:' + $port) } else { Stop-Job $job }
Remove-Job $job -Force -ErrorAction SilentlyContinue
if (-not $served) { Write-Host 'tailscale serve did not finish. Run this once by hand and tell me what it says:' -ForegroundColor Yellow; Write-Host "    `"$ts`" serve --bg $port" -ForegroundColor Yellow }

$base = "https://$dns"
$jsonBytes = [Text.Encoding]::UTF8.GetBytes((@{ b = $base; t = $token } | ConvertTo-Json -Compress))
$b64 = [Convert]::ToBase64String($jsonBytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
$code = 'ascmail.' + $b64
$link = $PageUrl.TrimEnd('/') + '/#mail=' + $code

Write-Host ''
Write-Host '====================  PHONE MAIL SETUP  ====================' -ForegroundColor Cyan
Write-Host 'On your phone, open this link once (it saves the connection):'
Write-Host ''
Write-Host "  $link" -ForegroundColor Green
Write-Host ''
Write-Host 'Or open the viewer on the phone, go to Settings, and paste this code:'
Write-Host ''
Write-Host "  $code" -ForegroundColor Green
Write-Host ''
Write-Host 'Mail comes straight from this PC over your private Tailscale network - no outside server.'
Write-Host 'Keep the code to yourself: anyone with it (and on your tailnet) can read this PC''s mail list.'
Write-Host 'Leave this PC on and signed in to Outlook and Tailscale while you use it from the phone.'
Write-Host '============================================================' -ForegroundColor Cyan
