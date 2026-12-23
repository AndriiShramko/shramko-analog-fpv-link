# launcher.ps1 - Shramko Analog FPV Link one-click launcher for Windows (PowerShell 5.1, text only: you can read it).
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# What it does, in this order: shows the risk notice and asks you to accept it; makes sure three helper programs
# exist (adb from Google, Git Bash and Python, each downloaded from its official address and checked against a
# SHA-256 written in tools.json); refuses to go on while DJI Assistant 2 runs; finds the Shramko Goggles Link
# installer; walks you through the set-up; then runs the start script (_app\v0.4\analog_v04.sh) in a second window
# through oneclick_run.sh.
# Switches: -AcceptRisk, -Minutes N (1 to 60; 0 = 60), -Channel R1 (no channel search), -NoPause (never asks
# anything), -ToolsDir <folder>, -RunsDir <folder>, -GogglesLinkSetup <file>, -StopOnly; for testers: -Offline,
# -ProvisionOnly, -SkipUsbCheck, -PortableGit (do not use a Git for Windows that is already installed).
[CmdletBinding()]
param(
  [switch]$AcceptRisk,
  [int]$Minutes = 0,
  [string]$Channel = '',
  [string]$ToolsDir = '',
  [string]$RunsDir = '',
  [switch]$Offline,
  [switch]$ProvisionOnly,
  [switch]$NoPause,
  [switch]$SkipUsbCheck,
  [switch]$PortableGit,
  [switch]$StopOnly,
  [string]$GogglesLinkSetup = ''
)
$ErrorActionPreference = 'Stop'
$Host.UI.RawUI.WindowTitle = 'Shramko Analog FPV Link'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $Here
$Manifest = Get-Content -Raw -Path (Join-Path $Here 'tools.json') | ConvertFrom-Json
$Version = 'v0.4.2-alpha'

function Say([string]$t, [string]$color = '') {
  if ($color) { Write-Host $t -ForegroundColor $color } else { Write-Host $t }
}
function Rule { Say ('-' * 72) 'DarkGray' }
function Finish([int]$code) {
  if (-not $NoPause) { Say ''; [void](Read-Host 'Press Enter to close this window') }
  exit $code
}
function Fail([string]$t) {
  Say ''; Say ('STOPPED: ' + $t) 'Red'; Say ''
  Say 'Nothing was changed on your goggles. If you need help, say what this window showed in:'
  Say $Manifest.report_issue
  Finish 1
}
# Shramko Goggles Link closes DJI Assistant 2 by force, and that once cut off a firmware update. So nothing is started
# on the goggles while it runs. This launcher never closes it. (ANALOG_TEST_TASKLIST: for tests only.)
function Assert-NoAssistant {
  if ($env:ANALOG_TEST_TASKLIST) { $names = @(Get-Content -Path $env:ANALOG_TEST_TASKLIST) }
  else { $names = @(Get-Process | ForEach-Object { $_.ProcessName }) }
  if (@($names | Where-Object { $_ -match '^"?(DJI Assistant 2|DJIService|DJIBrowser)' }).Count -gt 0) {
    Fail 'Close DJI Assistant 2 first. If it is updating your goggles, let the update finish; do not start this during a firmware update.'
  }
}

# ---- 0. the machine and the switches -------------------------------------------------------------------------------
if (-not [Environment]::Is64BitOperatingSystem) { Fail 'This needs 64-bit Windows 10 or 11.' }
if ($PSVersionTable.PSVersion.Major -lt 5) { Fail 'This needs Windows PowerShell 5.1 (it comes with Windows 10 and 11).' }
if ($Minutes -lt 0 -or $Minutes -gt 60) { Fail '-Minutes must be 0 (that is 60) to 60.' }
$Seconds = 3600
if ($Minutes -gt 0) { $Seconds = $Minutes * 60 }

# -Channel (band letter and number, the table of the radio's channel search) -> MHz. Empty = search for it.
$Bands = @{
  A = @(5865, 5845, 5825, 5805, 5785, 5765, 5745, 5725); B = @(5733, 5752, 5771, 5790, 5809, 5828, 5847, 5866)
  E = @(5705, 5685, 5665, 5645, 5885, 5905, 5925, 5945); F = @(5740, 5760, 5780, 5800, 5820, 5840, 5860, 5880)
  R = @(5658, 5695, 5732, 5769, 5806, 5843, 5880, 5917); L = @(5333, 5373, 5413, 5453, 5493, 5533, 5573, 5613)
  D = @(5362, 5399, 5436, 5473, 5510, 5547, 5584, 5621); U = @(5325, 5348, 5371, 5394, 5417, 5440, 5463, 5486)
  O = @(5474, 5492, 5510, 5528, 5546, 5564, 5582, 5600); H = @(5653, 5703, 5753, 5803, 5853, 5903, 5953, 6003)
  X = @(4990, 5020, 5050, 5080, 5110, 5140, 5170, 5200)
}
$Freq = 0
if ($Channel -ne '') {
  if ($Channel -notmatch '^[ABEFRLDUOHXabefrlduohx][1-8]$') { Fail '-Channel must look like R1 (band letter and number).' }
  $Freq = $Bands[$Channel.Substring(0, 1).ToUpper()][[int]$Channel.Substring(1, 1) - 1]
  if ($Freq -lt 5472 -or $Freq -gt 5967) { Fail ('Channel ' + $Channel.ToUpper() + ' (' + $Freq + ' MHz) is outside what the goggles'' radio is used for here (5472 to 5967 MHz).') }
}
try { Get-ChildItem -Path $Root -Recurse -File -ErrorAction SilentlyContinue | Unblock-File -ErrorAction SilentlyContinue } catch { }

$Tools = $ToolsDir
if (-not $Tools) { if ($env:ANALOG_HOME) { $Tools = Join-Path $env:ANALOG_HOME 'tools' } else { $Tools = Join-Path $env:LOCALAPPDATA 'ShramkoAnalogFPV\tools' } }
$Runs = $RunsDir
if (-not $Runs) { $Runs = Join-Path $env:USERPROFILE 'shramko-analog-runs' }
New-Item -ItemType Directory -Force -Path $Tools, $Runs | Out-Null
$Cache = Join-Path $Tools '_downloads'
New-Item -ItemType Directory -Force -Path $Cache | Out-Null

Rule
Say ('SHRAMKO ANALOG FPV LINK ' + $Version + ' - one-click start') 'Cyan'
Say 'The colour picture of an analog 5.8 GHz FPV camera, inside your DJI Goggles 3 (firmware 01.00.1400 only).'
Say 'For the bench, not for flying. Temporary mode: nothing stays in the goggles after you switch them off.'
Rule

# ---- 1. the risk notice ------------------------------------------------------------------------------------------
if (-not $StopOnly -and -not $ProvisionOnly) {
  Say ''
  Say 'RISK NOTICE (short; the full texts are SAFETY.md and DISCLAIMER.md in this folder)' 'Yellow'
  Say ' - This is an unofficial experiment, not made or supported by DJI.'
  Say ' - While it runs it copies programs to the goggles, restarts their radio with changed code in its memory'
  Say '   and replaces DJI''s screen. DJI''s radio firmware and screen are put back when it stops.'
  Say ' - I designed it so that switching the goggles off and on brings them back. I cannot promise it for yours.'
  Say ' - No warranty. You use it at your own risk. As far as the law allows I am not liable for damage or loss.'
  Say ' - It may affect your DJI warranty. Bench use only, never to fly.'
  Say ' - Your transmitter and your local radio and drone rules are your responsibility.'
  Say ''
  if ($AcceptRisk) { Say 'Risk accepted with -AcceptRisk.' 'Yellow' }
  elseif ($NoPause) { Fail 'The risk was not accepted (-NoPause asks nothing: pass -AcceptRisk).' }
  else {
    while ($true) {
      $a = Read-Host 'Type R to read the full texts, YES to accept the risk and go on, anything else to quit'
      if ($null -eq $a) { $a = '' } else { $a = $a.Trim() }
      if ($a -ieq 'R') {
        foreach ($f in 'SAFETY.md', 'DISCLAIMER.md') { $p = Join-Path $Root $f; if (Test-Path $p) { Start-Process notepad.exe -ArgumentList ('"' + $p + '"') } }
        continue
      }
      if ($a -ceq 'YES') { break }
      Say 'You did not accept. Nothing was done. Closing.'
      Finish 0
    }
  }
}

# ---- 2. helper programs (adb, Git Bash, Python) -----------------------------------------------------------------
function Get-Verified([string]$Key, [string]$Dest) {
  $spec = $Manifest.$Key
  if (Test-Path $Dest) {
    if ((Get-FileHash -Path $Dest -Algorithm SHA256).Hash -ieq $spec.sha256) { return }
    Remove-Item -Force $Dest
  }
  if ($Offline) { Fail ('A helper program is missing and -Offline is set: ' + $spec.what) }
  Say ('  Downloading: ' + $spec.what)
  Say ('  From: ' + $spec.url + ('  ({0:N0} MB, once; please wait)' -f ($spec.bytes / 1MB)))
  [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
  $part = $Dest + '.part'
  if (Test-Path $part) { Remove-Item -Force $part }
  $old = $ProgressPreference; $ProgressPreference = 'SilentlyContinue'
  try { Invoke-WebRequest -Uri $spec.url -OutFile $part -UseBasicParsing }
  catch { if (Test-Path $part) { Remove-Item -Force $part }; Fail ('The download failed (' + $_.Exception.Message + '). Check your internet connection and try again.') }
  finally { $ProgressPreference = $old }
  $h = (Get-FileHash -Path $part -Algorithm SHA256).Hash
  if ($h -ine $spec.sha256) {
    Remove-Item -Force $part
    Fail ('The downloaded file does not match the checksum this package expects (got ' + $h.Substring(0, 12) + ', want ' + $spec.sha256.Substring(0, 12) + '). It was thrown away and not used. Try again; if it repeats, a network filter may be changing the file.')
  }
  Move-Item -Force $part $Dest
  Say '  Checksum OK.'
}
# Review #140 item 3: a -ToolsDir given by hand may point at a folder that already holds an adb, python or git
# subfolder (or a *.tmp one) that is not this package's. Every folder this launcher unpacks into carries the marker
# file below. Under a hand-given -ToolsDir only a folder with that marker, or an empty one, is ever deleted; any
# other is left alone and the run stops with a plain message. The package's own tools folder (the default, or
# ANALOG_HOME\tools) is still repaired in place, as before.
$OwnMark = '.shramko-analog-tools'
function Test-OwnDir([string]$Path) {
  if (-not (Test-Path -LiteralPath $Path)) { return $true }
  if (-not $ToolsDir) { return $true }
  if (Test-Path -LiteralPath (Join-Path $Path $OwnMark) -PathType Leaf) { return $true }
  try { return (@(Get-ChildItem -LiteralPath $Path -Force -ErrorAction Stop).Count -eq 0) } catch { return $false }
}
function Assert-OwnDir([string]$Path) {
  if (-not (Test-OwnDir $Path)) {
    Fail ('The tools folder already has a non-empty "' + (Split-Path -Leaf $Path) + '" that this package did not ' +
          'make, and it is never deleted. Point -ToolsDir at an empty folder, or remove "' + $Path + '" yourself, ' +
          'and run again.')
  }
}
function Remove-OwnDir([string]$Path) {
  if (-not (Test-Path -LiteralPath $Path)) { return }
  Assert-OwnDir $Path
  Remove-Item -LiteralPath $Path -Recurse -Force
}
function New-OwnDir([string]$Path) {
  New-Item -ItemType Directory -Force -Path $Path | Out-Null
  Set-Content -LiteralPath (Join-Path $Path $OwnMark) -Encoding Ascii -Value ('Made by the Shramko Analog FPV ' +
    'Link one-click launcher, which may delete and unpack this folder again.')
}
function Expand-Tool([string]$Zip, [string]$Name) {
  $dst = Join-Path $Tools $Name; $tmp = $dst + '.tmp'
  Remove-OwnDir $tmp
  Assert-OwnDir $dst          # before unpacking: a folder that is not ours stops the run here, untouched
  New-OwnDir $tmp
  Expand-Archive -Path $Zip -DestinationPath $tmp -Force
  Remove-OwnDir $dst
  Move-Item $tmp $dst
}

Say ''
Say 'Step 1 of 4: helper programs'
$adbExe = Join-Path $Tools 'adb\platform-tools\adb.exe'
if (-not (Test-Path $adbExe)) { $z = Join-Path $Cache 'platform-tools-r37.0.3-win.zip'; Get-Verified 'adb_win' $z; Expand-Tool $z 'adb' }
if (-not (Test-Path $adbExe)) { Fail 'adb was not found after unpacking.' }
Say ('  adb: ' + (& $adbExe version | Select-Object -First 1))

$pyExe = Join-Path $Tools 'python\python.exe'
if (-not (Test-Path $pyExe)) {
  $z = Join-Path $Cache 'python-3.12.10-embed-amd64.zip'; Get-Verified 'python_win' $z; Expand-Tool $z 'python'
  Get-ChildItem -Path (Join-Path $Tools 'python') -Filter 'python*._pth' | Remove-Item -Force   # a normal search path, as the scripts expect
}
if (-not (Test-Path $pyExe)) { Fail 'Python was not found after unpacking.' }
Say ('  python: ' + (& $pyExe --version))

$bashExe = ''
if (-not $PortableGit) {
  foreach ($c in @((Join-Path $env:ProgramFiles 'Git\usr\bin\bash.exe'), (Join-Path ${env:ProgramFiles(x86)} 'Git\usr\bin\bash.exe'), (Join-Path $env:LOCALAPPDATA 'Programs\Git\usr\bin\bash.exe'))) {
    if ($c -and (Test-Path $c)) { $bashExe = $c; break }
  }
}
if (-not $bashExe) {
  $bashExe = Join-Path $Tools 'git\usr\bin\bash.exe'
  if (-not (Test-Path $bashExe)) {
    $sfx = Join-Path $Cache 'PortableGit-2.56.1.2-64-bit.7z.exe'; Get-Verified 'git_win' $sfx
    $dst = Join-Path $Tools 'git'; $tmp = $dst + '.tmp'
    Remove-OwnDir $tmp
    Assert-OwnDir $dst        # the same guard as adb and python: a git folder that is not ours is never deleted
    New-OwnDir $tmp
    Say '  Unpacking Git Bash (a minute or two)...'
    $p = Start-Process -FilePath $sfx -ArgumentList @('-y', ('-o"' + $tmp + '"')) -Wait -PassThru -WindowStyle Hidden
    if (-not (Test-Path (Join-Path $tmp 'usr\bin\bash.exe'))) { Fail ('Git Bash did not unpack (exit code ' + $p.ExitCode + ').') }
    Remove-OwnDir $dst
    Move-Item $tmp $dst
  }
}
if (-not (Test-Path $bashExe)) { Fail 'Git Bash was not found after unpacking.' }
Say ('  bash: ' + $bashExe)
if ($ProvisionOnly) { Say ''; Say 'Helper programs are ready.' 'Green'; Finish 0 }

# ---- env for the supervisor --------------------------------------------------------------------------------------
$env:MSYSTEM = 'MINGW64'; $env:CHERE_INVOKING = '1'
$env:ANALOG_ADB = $adbExe -replace '\\', '/'
$env:ANALOG_PYTHON = $pyExe -replace '\\', '/'
$env:ANALOG_RUNS = $Runs -replace '\\', '/'
$env:ANALOG_SUP = ($Here -replace '\\', '/') + '/oneclick_run.sh'
$env:ANALOG_ONECLICK_CONSENT = 'yes'
function Invoke-Supervisor([string]$Verb, [string]$Extra) {
  $a = '--login -c "exec bash \"$ANALOG_SUP\" ' + $Verb + $Extra + '"'
  $p = Start-Process -FilePath $bashExe -ArgumentList $a -PassThru
  $null = $p.Handle       # without this ExitCode stays empty
  $p.WaitForExit()        # the window itself only: -Wait would also wait for the adb server it leaves behind
  return $p.ExitCode
}

Assert-NoAssistant

if ($StopOnly) {
  Say ''; Say 'Putting the goggles back to normal in a second window...'
  $rc = Invoke-Supervisor 'stop' ''
  Say ('Done (exit code ' + $rc + '). Switching the goggles off and on also undoes everything.')
  Finish 0
}

# ---- a run that did not end cleanly last time ---------------------------------------------------------------------
$prev = Join-Path $Runs 'last_run.state'
if ((Test-Path $prev) -and ((Get-Content -Raw $prev).Trim() -like 'started *')) {
  Say ''
  Say 'The last run did not end cleanly (its window was closed?). Putting the goggles back to normal first...' 'Yellow'
  [void](Invoke-Supervisor 'stop' '')
}

# ---- 3. Shramko Goggles Link (it turns the goggles' service mode on) ---------------------------------------------
Say ''
Say 'Step 2 of 4: Shramko Goggles Link'
function Test-SetupVerified([string]$Path) {
  # True when the installer's SHA-256 is one this package pins in tools.json (goggles_link). Only such a file is
  # ever run (the start script checks the same list again).
  $h = (Get-FileHash -Path $Path -Algorithm SHA256).Hash.ToLowerInvariant()
  foreach ($prop in $Manifest.goggles_link.PSObject.Properties) {
    if ([string]$prop.Value -and ([string]$prop.Value).ToLowerInvariant() -eq $h) { return $true }
  }
  return $false
}
function Find-Setup {
  if ($GogglesLinkSetup -and (Test-Path $GogglesLinkSetup)) {
    $p = (Resolve-Path $GogglesLinkSetup).Path
    if (Test-SetupVerified $p) { return $p }
    Say ('  Note: ' + (Split-Path -Leaf $p) + ' is not one this package knows (its SHA-256 is not in tools.json): it is not run.') 'Yellow'
  }
  if ($env:ANALOG_GGL_SETUP -and (Test-Path $env:ANALOG_GGL_SETUP)) {
    $p = (Resolve-Path $env:ANALOG_GGL_SETUP).Path
    if (Test-SetupVerified $p) { return $p }
  }
  $dirs = @((Join-Path $env:USERPROFILE 'Downloads'), $Root)
  try { $d = (New-Object -ComObject Shell.Application).NameSpace('shell:Downloads').Self.Path; if ($d) { $dirs += $d } } catch { }
  if ($env:ANALOG_DOWNLOADS) { $dirs = @($env:ANALOG_DOWNLOADS, $Root) }   # look only here (for testers)
  $found = @()
  foreach ($d in $dirs) { if (Test-Path $d) { $found += Get-ChildItem -Path $d -Filter 'ShramkoGogglesLink-Setup-*.exe' -File -ErrorAction SilentlyContinue } }
  if (-not $found) { return '' }
  $verified = @()
  foreach ($f in $found) {
    if (Test-SetupVerified $f.FullName) { $verified += $f }
    else { Say ('  Ignoring ' + $f.Name + ': its SHA-256 is not in this package, so it is not run. Download a current Goggles Link installer from the page (an older or damaged file is not used).') 'Yellow' }
  }
  if (-not $verified) { return '' }
  $want = $verified | Where-Object { $_.Name -like ('*' + $Manifest.tested_goggles_link + '*') } | Select-Object -First 1
  if ($want) { return $want.FullName }
  return ($verified | Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName
}
$setup = ''
$unknownGiven = $GogglesLinkSetup -and (Test-Path $GogglesLinkSetup)
for ($i = 0; $i -lt 5; $i++) {
  $setup = Find-Setup
  if ($setup -or $unknownGiven) { break }
  Say '  The installer of Shramko Goggles Link is needed once: it switches the goggles to service mode.'
  Say '  (It is free. The page asks for an e-mail address before the download; that is that project''s rule.)'
  if ($NoPause) { Fail 'The Shramko Goggles Link installer was not found in Downloads.' }
  Say ('  I open the download page now. Save ShramkoGogglesLink-Setup-<version>.exe in your Downloads folder.')
  Say '  You do NOT have to install it: this package only runs it in a quiet check mode.'
  try { Start-Process $Manifest.goggles_link_page } catch { Say ('  Page: ' + $Manifest.goggles_link_page) }
  $r = Read-Host '  When the file is in Downloads press Enter (or type Q to quit)'
  if ($r -ieq 'Q') { Say 'Closing.'; Finish 0 }
}
if ($setup) {
  # Review #140 item 3: an installer found in Downloads can be swapped by the same user between the SHA-256
  # check above and the start further down. Run this package's own copy, made now right after the check, from
  # its cache folder, rather than the file still sitting in Downloads.
  $setupRun = Join-Path $Cache (Split-Path -Leaf $setup)
  if ($setup -ne $setupRun) { Copy-Item -LiteralPath $setup -Destination $setupRun -Force }   # not onto itself
  $env:ANALOG_GGL_SETUP = $setupRun -replace '\\', '/'
  $leaf = Split-Path -Leaf $setup
  Say ('  Using: ' + $leaf)
  if ($leaf -notlike ('*' + $Manifest.tested_goggles_link + '*')) {
    Say ('  Note: this package was tested with Goggles Link ' + $Manifest.tested_goggles_link + '. A newer one should work; if the start is refused, tell us in the report.') 'Yellow'
  }
} elseif ($unknownGiven) {
  Say '  Going on without an installer: that works only if the goggles are in service mode already.' 'Yellow'
} else { Fail 'The Shramko Goggles Link installer was not found in Downloads.' }

# ---- 4. the goggles and the camera -------------------------------------------------------------------------------
Say ''
Say 'Step 3 of 4: set-up (a minute)'
if (-not $SkipUsbCheck) {
  while ($true) {
    $seen = $null
    if ($env:ANALOG_TEST_USB -eq 'none') { $seen = $false } elseif ($env:ANALOG_TEST_USB -eq 'present') { $seen = $true }
    else { try { $seen = [bool](Get-PnpDevice -PresentOnly -ErrorAction Stop | Where-Object { $_.InstanceId -match 'VID_2CA3' }) } catch { $seen = $null } }
    if ($seen -ne $false) { if ($seen) { Say '  DJI goggles seen on USB.' }; break }
    Say '  I cannot see DJI goggles on USB.' 'Yellow'
    Say '  Switch the goggles on, wait for the DJI picture, plug the USB-C cable into a USB port on the PC itself (not a hub).'
    if ($NoPause) { Fail 'No DJI goggles were seen on USB.' }
    $r = Read-Host '  Press Enter to look again, S to go on anyway, Q to quit'
    if ($r -ieq 'Q') { Say 'Closing.'; Finish 0 }
    if ($r -ieq 'S') { break }
  }
}
Say '  Before you go on:'
Say '    1. DJI Goggles 3 (firmware 01.00.1400) are on, show the normal DJI picture, and are on this PC by USB-C.'
Say '    2. Your drone and its analog video transmitter are ON BEFORE the start, camera set to NTSC, lowest power,'
Say '       one to three metres from the goggles. Bench only: the drone stays on the table.'
Say '    3. Do not double-tap the goggles while analog runs.'
Say ''
Say '  A second window ("status") opens. The picture status appears there, and that is where you press'
Say '  ENTER to stop. This window waits and will tell you what happened.'
if (-not $NoPause) { [void](Read-Host '  Press Enter to start') }

# ---- 5. run ------------------------------------------------------------------------------------------------------
Say ''
Say 'Step 4 of 4: running (second window)'
$extra = ' --seconds ' + $Seconds
if ($Freq) { $extra += ' --freq ' + $Freq; Say ('  Channel ' + $Channel.ToUpper() + ' = ' + $Freq + ' MHz, no search.') }
else { Say '  The channel is searched for.' }
if ($env:ANALOG_TEST_NO_RUN -eq '1') { Say 'TEST: everything is ready; stopping before the start.' 'Yellow'; Finish 0 }
Assert-NoAssistant      # it may have been opened while this window waited
$rc = Invoke-Supervisor 'start' $extra
Say ''
Say ('The status window has closed (exit code ' + $rc + ').')

# if that window was closed hard, nothing restored the goggles: do it now
$statePath = Join-Path $Runs 'last_run.state'
$state = ''
if (Test-Path $statePath) { $state = (Get-Content -Raw $statePath).Trim() }
if ($state -like 'started *') {
  Say 'The status window was closed before the restore. Putting the goggles back to normal now (about a minute)...' 'Yellow'
  [void](Invoke-Supervisor 'stop' '')
}

# say it again in plain words: the status window is gone, and this window is the one that stays
Rule
Say 'HOW IT ENDED' 'Cyan'
$state = ''
if (Test-Path $statePath) { $state = (Get-Content -Raw $statePath).Trim() }
$resultFile = ''
if ($state -match '^finished\s+\S+\s+(.+)$') { $resultFile = Join-Path $Matches[1] 'RESULT.txt' }
if ($resultFile -and (Test-Path $resultFile)) {
  foreach ($line in (Get-Content $resultFile)) {
    if ($line -like '!!!*') { Say ('  ' + $line) 'Red' } else { Say ('  ' + $line) }
  }
} elseif ($rc -eq 2) {
  Say '  No video: is the drone on, with an analog camera set to NTSC?'
} elseif ($rc -eq 0) {
  Say '  The run finished.'
} else {
  Say ('  The run ended with exit code ' + $rc + '. The report zip below has the logs.')
}

$zip = Get-ChildItem -Path $Runs -Filter 'analog-report-*.zip' -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
Rule
if ($zip) {
  Say ('Report for the testers: ' + $zip.FullName) 'Green'
  Say ('Attach it to issue #57 and tell us your camera, transmitter and what you saw: ' + $Manifest.report_issue)
  if (-not $NoPause) { try { Start-Process explorer.exe -ArgumentList ('/select,"' + $zip.FullName + '"') } catch { } }
}
Say 'Switch the goggles off and on before you use them with a DJI drone.'
Rule
Finish 0
