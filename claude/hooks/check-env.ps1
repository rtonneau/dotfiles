# ~/dotfiles/claude/hooks/check-env.ps1
#
# Single validator for the machine-level environment variables used by the
# Claude Code / Geant4 setup (plus a WARN when sh.exe is not on the PATH). This is the ONLY place that knows what a valid
# value looks like; bootstrap, `machine set` and
# the Claude Code SessionStart hook all call it instead of re-implementing it.
#
#   DEV_DIR  dev root (e.g. C:\DEV). Layout below it is identical everywhere:
#              vcpkg\, GEANT4\SIM\, GEANT4\geant4-v<X>-source\, ...
#   G4_ROOT  Geant4 install dir (e.g. C:\DEV\GEANT4\geant4-v11.4.1-install);
#            may live on another drive.
#   STUDIES_ROOT  optional: data root of the /g4-study skill (WARN, never FAIL).
#
# Usage:
#   check-env.ps1          human-readable report, exit 1 if any check FAILs
#   check-env.ps1 -Hook    for Claude Code hooks: silent when everything is
#                          fine, otherwise prints {"systemMessage": "..."};
#                          always exits 0
#
# Must stay compatible with Windows PowerShell 5.1 (the hook runs it through
# powershell.exe): no ?:, ??, or ConvertFrom-Json -AsHashtable here.

param([switch]$Hook)

$results = New-Object System.Collections.ArrayList

function Add-Result([string]$Level, [string]$Text) {
    [void]$results.Add([pscustomobject]@{ Level = $Level; Text = $Text })
}

function Get-ValidatedDir([string]$Name) {
    $proc = [Environment]::GetEnvironmentVariable($Name, 'Process')
    $user = [Environment]::GetEnvironmentVariable($Name, 'User')

    if ([string]::IsNullOrWhiteSpace($proc)) {
        if (-not [string]::IsNullOrWhiteSpace($user)) {
            Add-Result 'FAIL' "$Name is set at User scope ('$user') but is not visible in this process - restart your shell / IDE / Claude Code."
        } else {
            Add-Result 'FAIL' "$Name is not set - run 'machine set' (~/dotfiles/bin/machine.cmd from PowerShell, or bootstrap.ps1), then restart your shell."
        }
        return $null
    }

    if (-not (Test-Path -LiteralPath $proc -PathType Container)) {
        Add-Result 'FAIL' "$Name='$proc' is not an existing directory."
        return $null
    }

    if (-not [string]::IsNullOrWhiteSpace($user) -and ($user.TrimEnd('\', '/') -ne $proc.TrimEnd('\', '/'))) {
        Add-Result 'WARN' "$Name differs between this process ('$proc') and User scope ('$user') - restart your shell to pick up the User value."
    }
    return $proc
}

function Test-Marker([string]$Name, [string]$Root, [string]$Relative, [string]$Kind) {
    $path = Join-Path $Root $Relative
    if (Test-Path -LiteralPath $path -PathType $Kind) { return $true }
    Add-Result 'FAIL' "$Name='$Root' does not look right: '$Relative' not found."
    return $false
}

# --- DEV_DIR ---------------------------------------------------------------
$devDir = Get-ValidatedDir 'DEV_DIR'
$devOk = $false
if ($devDir) {
    $a = Test-Marker 'DEV_DIR' $devDir 'vcpkg\scripts\buildsystems\vcpkg.cmake' 'Leaf'
    $b = Test-Marker 'DEV_DIR' $devDir 'GEANT4\SIM' 'Container'
    $devOk = $a -and $b
    if ($devOk) { Add-Result 'OK' "DEV_DIR = $devDir" }
}

# --- G4_ROOT ---------------------------------------------------------------
$g4Root = Get-ValidatedDir 'G4_ROOT'
if ($g4Root) {
    $g4Ok = Test-Marker 'G4_ROOT' $g4Root 'lib\cmake\Geant4\Geant4Config.cmake' 'Leaf'
    if ($g4Ok) { Add-Result 'OK' "G4_ROOT = $g4Root" }

    # Version coupling: an install upgraded on one machine must have a matching
    # source tree (source paths in project configs embed the version).
    $leaf = Split-Path -Leaf ($g4Root.TrimEnd('\', '/'))
    if ($leaf -match '^geant4-v(\d+(?:\.\d+)+)-install$') {
        if ($devOk) {
            $ver = $Matches[1]
            $src = Join-Path $devDir "GEANT4\geant4-v$ver-source"
            if (Test-Path -LiteralPath $src -PathType Container) {
                Add-Result 'OK' "Geant4 ${ver}: install and source tree match"
            } else {
                Add-Result 'FAIL' "G4_ROOT is Geant4 $ver but '$src' does not exist (install upgraded without its source tree?)."
            }
        }
    } else {
        Add-Result 'WARN' "G4_ROOT leaf '$leaf' does not match 'geant4-v<X>-install': cannot check install/source version coupling."
    }
}

# --- STUDIES_ROOT (optional) -------------------------------------------------
# Data root of the /g4-study skill (simulation studies, never in git). Optional:
# only /g4-study needs it, so problems are WARN, never FAIL.
$studiesProc = [Environment]::GetEnvironmentVariable('STUDIES_ROOT', 'Process')
$studiesUser = [Environment]::GetEnvironmentVariable('STUDIES_ROOT', 'User')
if ([string]::IsNullOrWhiteSpace($studiesProc)) {
    if (-not [string]::IsNullOrWhiteSpace($studiesUser)) {
        Add-Result 'WARN' "STUDIES_ROOT is set at User scope ('$studiesUser') but is not visible in this process - restart your shell / IDE / Claude Code."
    } else {
        Add-Result 'WARN' "STUDIES_ROOT is not set: /g4-study (simulation studies) is unavailable - run 'machine set --studies-root <path>' to set it."
    }
} elseif (-not (Test-Path -LiteralPath $studiesProc -PathType Container)) {
    Add-Result 'WARN' "STUDIES_ROOT='$studiesProc' is not an existing directory: /g4-study is unavailable until it exists."
} else {
    Add-Result 'OK' "STUDIES_ROOT = $studiesProc"
}

# --- sh.exe on the Windows PATH ----------------------------------------------
# Plugin hooks in exec form ("command": "sh") are spawned without a shell, so
# sh.exe must be on the Windows PATH itself. Hooks run under Git Bash, whose
# PATH always has sh: read the registry PATH (what a new Claude Code sees).
$shDir = $null
foreach ($scope in 'Machine', 'User') {
    foreach ($d in ([string][Environment]::GetEnvironmentVariable('Path', $scope)) -split ';') {
        $d = [Environment]::ExpandEnvironmentVariables($d.Trim())
        if (-not $d -or $shDir) { continue }
        try { if (Test-Path -LiteralPath (Join-Path $d 'sh.exe') -PathType Leaf) { $shDir = $d } } catch { }
    }
}
if ($shDir) { Add-Result 'OK' "sh.exe on PATH: $shDir" }
else { Add-Result 'WARN' "sh.exe is not on the Windows PATH: plugin hooks that run 'sh' fail at startup - run 'ai claude setup' (~/dotfiles/bin/ai.cmd from PowerShell), then restart Claude Code." }

# --- report ----------------------------------------------------------------
$failed = @($results | Where-Object { $_.Level -eq 'FAIL' }).Count
$problems = @($results | Where-Object { $_.Level -ne 'OK' })

if ($Hook) {
    if ($problems.Count -gt 0) {
        $msg = 'Environment check: ' + (($problems | ForEach-Object { $_.Text }) -join ' | ')
        @{ systemMessage = $msg } | ConvertTo-Json -Compress
    }
    exit 0
}

foreach ($r in $results) {
    $color = switch ($r.Level) { 'OK' { 'Green' } 'WARN' { 'Yellow' } default { 'Red' } }
    Write-Host ("  [{0}] {1}" -f $r.Level, $r.Text) -ForegroundColor $color
}
if ($failed -gt 0) { exit 1 }
exit 0
