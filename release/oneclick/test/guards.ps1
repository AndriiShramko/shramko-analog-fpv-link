# guards.ps1 - test helper only (run directly; usage at the bottom of this header): the tools-folder guards of
# launcher.ps1 (review #140 item 3). SPDX-License-Identifier: AGPL-3.0-or-later
# Under a -ToolsDir given by hand, a folder the package did not make (no marker file, not empty) is never deleted:
# git, git.tmp and adb are each tried. A folder with the package's marker, and the package's own default tools
# folder (ANALOG_HOME\tools), are still repaired. No network, no goggles: a copy of the launcher runs -Offline
# -ProvisionOnly with a tools.json whose Git and adb hashes are those of a fake Git unpacker and a fake adb zip.
# Prints one "ok   <what>" or "FAIL <what>" line per check; the exit code is the number of FAIL lines.
#   powershell -NoProfile -ExecutionPolicy Bypass -File guards.ps1 -Launcher <launcher.ps1> -Work <empty folder> -Python <python.exe>
param(
  [Parameter(Mandatory = $true)][string]$Launcher,
  [Parameter(Mandatory = $true)][string]$Work,
  [Parameter(Mandatory = $true)][string]$Python
)
$ErrorActionPreference = 'Stop'
$script:Fails = 0
function Check([string]$What, [bool]$Cond) {
  if ($Cond) { Write-Output ('ok   ' + $What) } else { Write-Output ('FAIL ' + $What); $script:Fails++ }
}
New-Item -ItemType Directory -Force -Path $Work | Out-Null

# the stand-ins: adb.exe and python.exe (forward.cs), a Git unpacker that writes usr\bin\bash.exe, an adb zip
$fwd = Join-Path $Work 'forward.exe'
Add-Type -TypeDefinition (Get-Content -Raw (Join-Path $PSScriptRoot 'forward.cs')) -OutputAssembly $fwd -OutputType ConsoleApplication
$sfx = Join-Path $Work 'fake-git.exe'
$sfxCode = @'
using System;
using System.IO;
public static class FakeGitSfx
{
    public static int Main(string[] args)
    {
        foreach (string a in args)
        {
            if (!a.StartsWith("-o")) continue;
            string d = a.Substring(2).Trim('"');
            Directory.CreateDirectory(Path.Combine(d, "usr\\bin"));
            File.WriteAllText(Path.Combine(d, "usr\\bin\\bash.exe"), "fake");
            return 0;
        }
        return 2;
    }
}
'@
Add-Type -TypeDefinition $sfxCode -OutputAssembly $sfx -OutputType ConsoleApplication
$zipSrc = Join-Path $Work 'adbzip\platform-tools'
New-Item -ItemType Directory -Force -Path $zipSrc | Out-Null
Copy-Item -LiteralPath $fwd -Destination (Join-Path $zipSrc 'adb.exe')
Set-Content -LiteralPath (Join-Path $zipSrc 'adb.exe.target') -Encoding Ascii -Value @('unused', 'unused')
$adbZip = Join-Path $Work 'fake-adb.zip'
Compress-Archive -Path $zipSrc -DestinationPath $adbZip -Force

# a copy of the launcher next to a tools.json that pins the fakes
$pkg = Join-Path $Work 'pkg\_oneclick'
New-Item -ItemType Directory -Force -Path $pkg | Out-Null
Copy-Item -LiteralPath $Launcher -Destination (Join-Path $pkg 'launcher.ps1')
$m = Get-Content -Raw (Join-Path (Split-Path -Parent $Launcher) 'tools.json') | ConvertFrom-Json
$m.git_win.sha256 = (Get-FileHash -LiteralPath $sfx -Algorithm SHA256).Hash.ToLower()
$m.adb_win.sha256 = (Get-FileHash -LiteralPath $adbZip -Algorithm SHA256).Hash.ToLower()
$m | ConvertTo-Json -Depth 20 | Set-Content -LiteralPath (Join-Path $pkg 'tools.json') -Encoding Ascii
$tl = Join-Path $Work 'tasklist.txt'
Set-Content -LiteralPath $tl -Encoding Ascii -Value 'explorer'

function New-Tools([string]$Dir) {
  # adb and python present (stand-ins), the fakes in the download cache, no git
  New-Item -ItemType Directory -Force -Path (Join-Path $Dir 'adb\platform-tools'), (Join-Path $Dir 'python'), (Join-Path $Dir '_downloads') | Out-Null
  Copy-Item -LiteralPath $fwd -Destination (Join-Path $Dir 'adb\platform-tools\adb.exe')
  Set-Content -LiteralPath (Join-Path $Dir 'adb\platform-tools\adb.exe.target') -Encoding Ascii -Value @('unused', 'unused')
  Copy-Item -LiteralPath $fwd -Destination (Join-Path $Dir 'python\python.exe')
  Set-Content -LiteralPath (Join-Path $Dir 'python\python.exe.target') -Encoding Ascii -Value $Python
  Copy-Item -LiteralPath $sfx -Destination (Join-Path $Dir '_downloads\PortableGit-2.56.1.2-64-bit.7z.exe')
  Copy-Item -LiteralPath $adbZip -Destination (Join-Path $Dir '_downloads\platform-tools-r37.0.3-win.zip')
}
function Invoke-Launcher([string]$Name, [string[]]$Extra) {
  $log = Join-Path $Work ($Name + '.log')
  $old = $env:ANALOG_TEST_TASKLIST; $env:ANALOG_TEST_TASKLIST = $tl
  try {
    & powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File (Join-Path $pkg 'launcher.ps1') `
      -Offline -NoPause -ProvisionOnly -PortableGit -RunsDir (Join-Path $Work ($Name + '-runs')) @Extra *> $log
    $rc = $LASTEXITCODE
  } finally { $env:ANALOG_TEST_TASKLIST = $old }
  return @{ rc = $rc; text = (Get-Content -Raw -LiteralPath $log) }
}
$mark = '.shramko-analog-tools'

# 1. a git folder under a hand-given -ToolsDir that the package did not make
$t = Join-Path $Work 't-git'; New-Tools $t
New-Item -ItemType Directory -Force -Path (Join-Path $t 'git') | Out-Null
Set-Content -LiteralPath (Join-Path $t 'git\keep.txt') -Value 'mine'
$r = Invoke-Launcher 't-git' @('-ToolsDir', $t)
Check '-ToolsDir with a foreign git folder: stops (exit 1)' ($r.rc -eq 1)
Check '-ToolsDir with a foreign git folder: says it is never deleted' ($r.text -match 'never deleted' -and $r.text -match '"git"')
Check '-ToolsDir with a foreign git folder: the folder and its file are still there' (Test-Path -LiteralPath (Join-Path $t 'git\keep.txt'))
Check '-ToolsDir with a foreign git folder: nothing unpacked into it' (-not (Test-Path -LiteralPath (Join-Path $t 'git\usr')))

# 2. a git.tmp folder there that the package did not make
$t = Join-Path $Work 't-gittmp'; New-Tools $t
New-Item -ItemType Directory -Force -Path (Join-Path $t 'git.tmp') | Out-Null
Set-Content -LiteralPath (Join-Path $t 'git.tmp\keep.txt') -Value 'mine'
$r = Invoke-Launcher 't-gittmp' @('-ToolsDir', $t)
Check '-ToolsDir with a foreign git.tmp folder: stops (exit 1), the folder is still there' ($r.rc -eq 1 -and (Test-Path -LiteralPath (Join-Path $t 'git.tmp\keep.txt')))

# 3. an adb folder there that the package did not make (adb.exe missing, so the launcher wants to unpack adb)
$t = Join-Path $Work 't-adb'; New-Tools $t
Remove-Item -LiteralPath (Join-Path $t 'adb\platform-tools\adb.exe')
Set-Content -LiteralPath (Join-Path $t 'adb\keep.txt') -Value 'mine'
$r = Invoke-Launcher 't-adb' @('-ToolsDir', $t)
Check '-ToolsDir with a foreign adb folder: stops (exit 1), the folder is still there' ($r.rc -eq 1 -and $r.text -match '"adb"' -and (Test-Path -LiteralPath (Join-Path $t 'adb\keep.txt')))
Check '-ToolsDir with a foreign adb folder: no adb.tmp left behind' (-not (Test-Path -LiteralPath (Join-Path $t 'adb.tmp')))

# 4. a damaged git folder the package made (its marker is there): repaired
$t = Join-Path $Work 't-own'; New-Tools $t
New-Item -ItemType Directory -Force -Path (Join-Path $t 'git') | Out-Null
Set-Content -LiteralPath (Join-Path $t ('git\' + $mark)) -Value 'x'
Set-Content -LiteralPath (Join-Path $t 'git\old.txt') -Value 'x'
$r = Invoke-Launcher 't-own' @('-ToolsDir', $t)
Check '-ToolsDir, the package''s own damaged git folder: repaired (exit 0, bash.exe, marker)' ($r.rc -eq 0 -and (Test-Path -LiteralPath (Join-Path $t 'git\usr\bin\bash.exe')) -and (Test-Path -LiteralPath (Join-Path $t ('git\' + $mark))) -and -not (Test-Path -LiteralPath (Join-Path $t 'git\old.txt')))

# 5. the package's own default tools folder (ANALOG_HOME\tools), a damaged git folder with no marker: repaired as before
$h = Join-Path $Work 'home5'; $t = Join-Path $h 'tools'; New-Tools $t
New-Item -ItemType Directory -Force -Path (Join-Path $t 'git') | Out-Null
Set-Content -LiteralPath (Join-Path $t 'git\old.txt') -Value 'x'
$oldHome = $env:ANALOG_HOME; $env:ANALOG_HOME = $h
try { $r = Invoke-Launcher 't-default' @() } finally { $env:ANALOG_HOME = $oldHome }
Check 'default tools folder: a damaged git folder is repaired in place (exit 0, bash.exe)' ($r.rc -eq 0 -and (Test-Path -LiteralPath (Join-Path $t 'git\usr\bin\bash.exe')) -and -not (Test-Path -LiteralPath (Join-Path $t 'git\old.txt')))

exit $script:Fails