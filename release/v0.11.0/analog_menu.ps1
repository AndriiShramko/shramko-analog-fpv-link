# analog_menu.ps1 - Shramko Analog FPV Link v0.11.0-alpha for Windows without Git Bash or Python (PowerShell 5.1).
# SPDX-License-Identifier: AGPL-3.0-or-later
#
#   powershell -ExecutionPolicy Bypass -File analog_menu.ps1 status
#   powershell -ExecutionPolicy Bypass -File analog_menu.ps1 try -AcceptRisk
#   ... end | install | remove | boot-off | boot-on | usb-off | usb-on | pause | resume, each with -AcceptRisk
#
# What it does: makes sure adb (from Google) and an embeddable Python (from python.org) are there, each downloaded once
# from its official address into -ToolsDir and checked against the SHA-256 in tools.json; then runs analog_cli.py
# with the same command. It never closes DJI Assistant 2: close it yourself first. Read README.md first.
# Switches: -AcceptRisk, -Json, -ToolsDir <folder> (default %LOCALAPPDATA%\ShramkoAnalogFPVLink\tools),
# -GogglesLinkSetup <installer>, -Offline (use only tools already there), -ExpectDevice <adb serial>,
# -ExpectIncremental <firmware build>, -Label <run label>, -NoServiceMode (passed to analog_cli.py as
# --expect-device and so on). Two goggles on one PC: set the variable SHRAMKO_GOGGLES to the name on USB.
[CmdletBinding()]
param(
  [Parameter(Position = 0)][string]$Verb = '',
  [switch]$AcceptRisk,
  [switch]$Json,
  [string]$ToolsDir = '',
  [string]$GogglesLinkSetup = '',
  [string]$ExpectDevice = '',
  [string]$ExpectIncremental = '',
  [string]$Label = '',
  [switch]$NoServiceMode,
  [switch]$Offline
)
$ErrorActionPreference = 'Stop'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Manifest = Get-Content -Raw -LiteralPath (Join-Path $Here 'tools.json') | ConvertFrom-Json
$Verbs = @('status', 'try', 'end', 'install', 'remove', 'boot-off', 'boot-on', 'usb-off', 'usb-on', 'pause', 'resume')

function Say([string]$t) { if ($Json) { [Console]::Error.WriteLine($t) } else { Write-Host $t } }
function Fail([string]$t, [int]$code = 3) {
  if ($Json) {
    $o = [ordered]@{ contract = 1; protocol = 'menu-cli/1'; version = 'v0.11.0-alpha'; verb = $Verb; ok = $false;
                     code = 'refused'; text = $t; state = $null; run_dir = $null; result = $null;
                     tinkerglass_usb = $null; stock_now = $null; needs_power_cycle = $null; firmware = $null;
                     pinned_bundle = '0.5.0-dev-0274146'; label = $null; ours = $null; ours_reason = $null;
                     session = $null; was_running = $null; mode_kept = $null;
                     features = @('ours', 'session', 'pause', 'resume') }
    Write-Output ($o | ConvertTo-Json -Compress)
  } else { Write-Host ('STOPPED: ' + $t) -ForegroundColor Red; Write-Host ('Nothing was changed on your goggles. Help, your own AI agent first: ' + $Manifest.agent_help + ' (or report it: ' + $Manifest.report_issue + ')') }
  exit $code
}

if ($Verbs -notcontains $Verb) {
  Write-Host ('Usage: analog_menu.ps1 <' + ($Verbs -join '|') + '> [-AcceptRisk] [-Json]. Read README.md first.')
  exit 64
}
# Windows PowerShell 5.1 passes embedded quotes to python as they are: a value with a quote could add arguments of its
# own (an adb serial shown by a crafted USB device, say). So every value is checked here, before it reaches python.
if ($ExpectDevice -and $ExpectDevice -notmatch '^[A-Za-z0-9._:][A-Za-z0-9._:-]{0,63}$') { Fail '-ExpectDevice: 1 to 64 of A-Z a-z 0-9 . _ : -, not starting with -' 64 }
if ($ExpectIncremental -and $ExpectIncremental -notmatch '^[0-9]{1,12}$') { Fail '-ExpectIncremental: 1 to 12 digits' 64 }
if ($Label -and $Label -notmatch '^[A-Za-z0-9._-]{1,40}$') { Fail '-Label: 1 to 40 of A-Z a-z 0-9 . _ -' 64 }
if ($GogglesLinkSetup -and ($GogglesLinkSetup.Contains('"') -or -not (Test-Path -LiteralPath $GogglesLinkSetup -PathType Leaf))) { Fail '-GogglesLinkSetup: the path of an existing installer file' 64 }
if (-not [Environment]::Is64BitOperatingSystem) { Fail 'This needs 64-bit Windows 10 or 11.' }
if (-not $ToolsDir) { $ToolsDir = Join-Path $env:LOCALAPPDATA 'ShramkoAnalogFPVLink\tools' }
$Cache = Join-Path $ToolsDir 'downloads'
New-Item -ItemType Directory -Force -Path $Cache | Out-Null

function Get-Verified([string]$Key, [string]$Dest) {
  $spec = $Manifest.$Key
  if (Test-Path $Dest) {
    if ((Get-FileHash -Path $Dest -Algorithm SHA256).Hash -ieq $spec.sha256) { return }
    Remove-Item -Force $Dest
  }
  if ($Offline) { Fail ('A helper program is missing and -Offline is set: ' + $spec.what) }
  Say ('Downloading once: ' + $spec.what + ' from ' + $spec.url)
  [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
  $part = $Dest + '.part'
  if (Test-Path $part) { Remove-Item -Force $part }
  $old = $ProgressPreference; $ProgressPreference = 'SilentlyContinue'
  try { Invoke-WebRequest -Uri $spec.url -OutFile $part -UseBasicParsing }
  catch { if (Test-Path $part) { Remove-Item -Force $part }; Fail ('The download failed: ' + $_.Exception.Message) }
  finally { $ProgressPreference = $old }
  $h = (Get-FileHash -Path $part -Algorithm SHA256).Hash
  if ($h -ine $spec.sha256) {
    Remove-Item -Force $part
    Fail ('The downloaded file does not match the pinned SHA-256 (got ' + $h.Substring(0, 12) + '); it was thrown away and not used.')
  }
  Move-Item -Force $part $Dest
}
function Expand-Tool([string]$Zip, [string]$Name) {
  $dst = Join-Path $ToolsDir $Name; $tmp = $dst + '.tmp'
  if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
  Expand-Archive -Path $Zip -DestinationPath $tmp -Force
  if (Test-Path $dst) { Remove-Item -Recurse -Force $dst }
  Move-Item $tmp $dst
}

$adbExe = Join-Path $ToolsDir 'adb\platform-tools\adb.exe'
if (-not (Test-Path $adbExe)) { $z = Join-Path $Cache 'platform-tools-r37.0.3-win.zip'; Get-Verified 'adb_win' $z; Expand-Tool $z 'adb' }
if (-not (Test-Path $adbExe)) { Fail 'adb was not found after unpacking.' }
$pyExe = Join-Path $ToolsDir 'python\python.exe'
if (-not (Test-Path $pyExe)) {
  $z = Join-Path $Cache 'python-3.12.10-embed-amd64.zip'; Get-Verified 'python_win' $z; Expand-Tool $z 'python'
  Get-ChildItem -Path (Join-Path $ToolsDir 'python') -Filter 'python*._pth' | Remove-Item -Force   # normal search path
}
if (-not (Test-Path $pyExe)) { Fail 'Python was not found after unpacking.' }

$cliArgs = @('-X', 'utf8', '-I', (Join-Path $Here 'analog_cli.py'), $Verb, '--adb', $adbExe)
if ($AcceptRisk) { $cliArgs += '--accept-risk' }
if ($Json) { $cliArgs += '--json' }
if ($GogglesLinkSetup) { $cliArgs += @('--ggl-setup', $GogglesLinkSetup) }
if ($ExpectDevice) { $cliArgs += @('--expect-device', $ExpectDevice) }
if ($ExpectIncremental) { $cliArgs += @('--expect-incremental', $ExpectIncremental) }
if ($Label) { $cliArgs += @('--label', $Label) }
if ($NoServiceMode) { $cliArgs += '--no-service-mode' }
& $pyExe @cliArgs
exit $LASTEXITCODE
