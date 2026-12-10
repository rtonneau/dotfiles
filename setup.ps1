# setup.ps1: set up dotfiles on a new Windows machine (x64 or ARM64). Linux and macOS: use setup.sh.
# The steps are explained in SETUP.md. Works in Windows PowerShell 5.1 and PowerShell 7.
#
# It runs before the repo is cloned, so it is standalone. Download it, read it, then run it:
#   Invoke-WebRequest https://raw.githubusercontent.com/rtonneau/dotfiles/main/setup.ps1 -OutFile setup.ps1
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1 -DryRun
#
# Usage: setup.ps1 [-DryRun] [-Repo <url>] [-Overlay <url> | -GitName <name> -GitEmail <email>]
#                  [-NoVSCode] [-DevDir <path>] [-G4Root <path>] [-SkipPackages] [-SkipBootstrap]
#
#   1. Packages   installs what is missing with winget: Git, Python 3.12, Node.js LTS, VS Code
#                 (-NoVSCode to skip it). winget picks the x64 or ARM64 build.
#   2. Clone      clones -Repo (default: the original repo; use your fork) to ~\dotfiles, and adds the
#                 original as the `upstream` remote. An existing ~\dotfiles is left alone.
#   3. Overlay    the Private overlay (~\dotfiles-private, or $env:DOTFILES_PRIVATE): clones -Overlay,
#                 or creates it with git\.gitconfig.local holding -GitName and -GitEmail.
#                 An existing overlay is left alone (only a missing .gitconfig.local is added).
#   4. Bootstrap  checks Developer Mode (symlinks), then runs bootstrap.ps1 with -DevDir / -G4Root.
#
#   -DryRun         print what would happen; change nothing (bootstrap runs with -DryRun)
#   -SkipPackages   do not install packages (only check them)
#   -SkipBootstrap  stop after step 3
#
# Never deletes a file. Exit codes: 0 ok, 1 a step failed, 2 refused (bad arguments).

[CmdletBinding()]
param(
    [switch]$DryRun,
    [string]$Repo = "https://github.com/rtonneau/dotfiles",
    [string]$Overlay,
    [string]$GitName,
    [string]$GitEmail,
    [switch]$NoVSCode,
    [string]$DevDir,
    [string]$G4Root,
    [switch]$SkipPackages,
    [switch]$SkipBootstrap
)

$ErrorActionPreference = "Stop"
$Upstream = "https://github.com/rtonneau/dotfiles"
$script:Failed = 0

function Write-Tag([string]$Tag, [string]$Text) { Write-Host "  [$Tag] $Text" }
function Write-Fail([string]$Text) { Write-Tag "FAIL" $Text; $script:Failed++ }
function Write-Section([string]$Name) { Write-Host ""; Write-Host "[$Name]" }
function Stop-Refused([string]$Text) { Write-Host ""; Write-Host "[Refused] $Text"; exit 2 }

# Runs a native command, or prints it under -DryRun. Returns $true on exit code 0.
function Invoke-Step([string]$Exe, [string[]]$Arguments) {
    $line = "$Exe " + ($Arguments -join " ")
    if ($DryRun) { Write-Tag "WOULD" $line; return $true }
    Write-Tag "RUN" $line
    & $Exe @Arguments | Out-Host   # keep its output out of the return value
    return ($LASTEXITCODE -eq 0)
}

if ($Overlay -and ($GitName -or $GitEmail)) {
    Stop-Refused "-Overlay and -GitName/-GitEmail cannot be combined: the cloned overlay holds the identity."
}
if ([bool]$GitName -ne [bool]$GitEmail) { Stop-Refused "-GitName and -GitEmail go together." }

# --- Platform ---------------------------------------------------------------
Write-Section "Platform"
if ($env:OS -ne "Windows_NT") { Stop-Refused "this is not Windows: run setup.sh instead." }
$arch = $env:PROCESSOR_ARCHITECTURE
if ($env:PROCESSOR_ARCHITEW6432) { $arch = $env:PROCESSOR_ARCHITEW6432 }
Write-Tag "OK" "Windows $arch, PowerShell $($PSVersionTable.PSVersion)"

# --- Packages ---------------------------------------------------------------
Write-Section "Packages"

function Update-SessionPath {
    $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $user = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$machine;$user"
}

function Get-MajorMinor([string]$Exe, [string[]]$Arguments) {
    if (-not (Get-Command $Exe -ErrorAction SilentlyContinue)) { return $null }
    try { $out = & $Exe @Arguments 2>&1 | Out-String } catch { return $null }
    if ($out -match '(\d+)\.(\d+)') { return @([int]$Matches[1], [int]$Matches[2]) }
    return $null
}

function Test-Git { [bool](Get-Command git -ErrorAction SilentlyContinue) }
function Test-Python {
    # Same order as the bin\*.cmd launchers: the py launcher, then python. The Microsoft Store
    # "python" alias prints no version, so it does not count.
    foreach ($c in @(@("py", "-3", "--version"), @("python", "--version"))) {
        $v = Get-MajorMinor $c[0] @($c | Select-Object -Skip 1)
        if ($v -and (($v[0] -gt 3) -or ($v[0] -eq 3 -and $v[1] -ge 10))) { return $true }
    }
    return $false
}
function Test-Node {
    $v = Get-MajorMinor "node" @("--version")
    return [bool]$v -and $v[0] -ge 18
}
function Test-Code { [bool](Get-Command code -ErrorAction SilentlyContinue) }

$tools = @(
    @{ Name = "git";             Test = ${function:Test-Git};    Id = "Git.Git" },
    @{ Name = "Python >= 3.10";  Test = ${function:Test-Python}; Id = "Python.Python.3.12" },
    @{ Name = "Node.js >= 18";   Test = ${function:Test-Node};   Id = "OpenJS.NodeJS.LTS" }
)
if (-not $NoVSCode) { $tools += @{ Name = "VS Code"; Test = ${function:Test-Code}; Id = "Microsoft.VisualStudioCode" } }

$missing = @()
foreach ($t in $tools) {
    if (& $t.Test) { Write-Tag "OK" $t.Name } else { $missing += $t }
}

if ($missing.Count -eq 0) {
    Write-Tag "SKIP" "nothing to install"
} elseif ($SkipPackages) {
    Write-Tag "WARN" ("missing: " + (($missing | ForEach-Object { $_.Name }) -join ", ") + " (-SkipPackages: install them yourself)")
} elseif (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
    Write-Fail ("winget is missing: install 'App Installer' from the Microsoft Store, then rerun. Missing: " +
        (($missing | ForEach-Object { $_.Name }) -join ", "))
} else {
    foreach ($t in $missing) {
        $ok = Invoke-Step "winget" @("install", "--id", $t.Id, "--exact", "--source", "winget",
            "--accept-package-agreements", "--accept-source-agreements", "--silent")
        if (-not $ok) { Write-Fail "winget could not install $($t.Id)" }
    }
    if (-not $DryRun) {
        Update-SessionPath
        if (-not (Test-Git)) { Write-Fail "git is still not on PATH: open a new PowerShell and rerun setup.ps1" }
        if (-not (Test-Python)) { Write-Tag "WARN" "Python 3.10+ is still not found: the Managers (ai, machine, homerepo, ...) need it." }
        if (-not (Test-Node)) { Write-Tag "WARN" "Node.js 18+ is still not found: needed by the Claude Code plugins and the tests." }
    }
}

# --- Clone ------------------------------------------------------------------
Write-Section "Clone"
$dot = Join-Path $HOME "dotfiles"
if (Test-Path (Join-Path $dot ".git")) {
    Write-Tag "SKIP" "$dot already exists (not pulled)"
} elseif (Test-Path $dot) {
    Write-Fail "$dot exists but is not a git repo: move it away and rerun"
} elseif (-not (Test-Git) -and -not $DryRun) {
    Write-Fail "git is missing: cannot clone"
} else {
    if (-not (Invoke-Step "git" @("clone", $Repo, $dot))) { Write-Fail "git clone $Repo failed" }
    elseif ((($Repo.TrimEnd("/")) -replace '\.git$', '') -ne $Upstream) {
        if (-not (Invoke-Step "git" @("-C", $dot, "remote", "add", "upstream", $Upstream))) {
            Write-Fail "could not add the upstream remote"
        }
    }
}

# --- Overlay ----------------------------------------------------------------
Write-Section "Overlay"
$ovl = $env:DOTFILES_PRIVATE
if (-not $ovl) { $ovl = Join-Path $HOME "dotfiles-private" }
$identity = Join-Path $ovl "git\.gitconfig.local"
# git/.gitconfig sets core.editor to `code --wait`. Without VS Code, .gitconfig.local needs another
# editor, or `git commit` fails. In a dry run, a VS Code that would be installed counts as present.
$editorFallback = $null
if (-not (Test-Code) -and ($NoVSCode -or -not $DryRun)) { $editorFallback = "notepad" }
$editorWritten = $false

if ($Overlay) {
    if (Test-Path $ovl) { Write-Tag "SKIP" "$ovl already exists (not cloned again)" }
    elseif (-not (Invoke-Step "git" @("clone", $Overlay, $ovl))) { Write-Fail "git clone $Overlay failed" }
} elseif ($GitName) {
    if (Test-Path $identity) {
        Write-Tag "SKIP" "$identity already exists (left as is)"
    } else {
        $ready = $true
        if (Test-Path (Join-Path $ovl ".git")) { Write-Tag "SKIP" "$ovl already exists" }
        elseif (Test-Path $ovl) { Write-Fail "$ovl exists but is not a git repo"; $ready = $false }
        elseif (-not (Invoke-Step "git" @("init", "-q", $ovl))) { Write-Fail "git init $ovl failed"; $ready = $false }
        if ($ready) {
            $what = "user.name, user.email"
            if ($editorFallback) { $what += ", core.editor = $editorFallback (no VS Code)" }
            $editorWritten = $true
            if ($DryRun) {
                Write-Tag "WOULD" "write $identity ($what)"
            } else {
                New-Item -ItemType Directory -Force (Split-Path $identity) | Out-Null
                $text = "[user]`n`tname = $GitName`n`temail = $GitEmail`n"
                if ($editorFallback) { $text += "[core]`n`teditor = $editorFallback`n" }
                [System.IO.File]::WriteAllText($identity, $text, (New-Object System.Text.UTF8Encoding($false)))
                Write-Tag "OK" "wrote $identity ($what)"
            }
            $ok = (Invoke-Step "git" @("-C", $ovl, "add", "git/.gitconfig.local")) -and
                  (Invoke-Step "git" @("-C", $ovl, "-c", "user.name=$GitName", "-c", "user.email=$GitEmail",
                                       "commit", "-q", "-m", "chore: git identity"))
            if (-not $ok) { Write-Fail "could not commit the identity in $ovl" }
        }
    }
} elseif (Test-Path $ovl) {
    Write-Tag "SKIP" "$ovl exists"
} else {
    Write-Tag "SKIP" "no overlay (pass -Overlay <url>, or -GitName and -GitEmail to create one; see SETUP.md)"
}
# A .gitconfig.local this run did not write (cloned, kept, or none): never edited, only checked.
function Get-ConfigEditor([string]$File) {
    if (-not (Test-Path $File) -or -not (Test-Git)) { return "" }
    try { return ((& git config --file $File core.editor 2>$null) | Out-String).Trim() } catch { return "" }
}
if ($editorFallback -and -not $editorWritten -and
    -not (Get-ConfigEditor $identity) -and -not (Get-ConfigEditor (Join-Path $HOME ".gitconfig.local"))) {
    Write-Tag "WARN" "no VS Code, and git's editor is 'code --wait': add '[core] editor = $editorFallback' to $identity (or ~\.gitconfig.local)"
}

# --- Bootstrap --------------------------------------------------------------
Write-Section "Bootstrap"

function Test-Symlinks {
    $key = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\AppModelUnlock"
    $dev = Get-ItemProperty -Path $key -Name AllowDevelopmentWithoutDevLicense -ErrorAction SilentlyContinue
    if ($dev -and $dev.AllowDevelopmentWithoutDevLicense -eq 1) { return $true }
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return (New-Object Security.Principal.WindowsPrincipal($id)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

$bootstrap = Join-Path $dot "bootstrap.ps1"
$bootArgs = @()
if ($DryRun) { $bootArgs += "-DryRun" }
if ($DevDir) { $bootArgs += @("-DevDir", $DevDir) }
if ($G4Root) { $bootArgs += @("-G4Root", $G4Root) }

if ($SkipBootstrap) {
    Write-Tag "SKIP" "bootstrap (-SkipBootstrap)"
} elseif ($script:Failed -ne 0) {
    Write-Tag "SKIP" "bootstrap: an earlier step failed; fix it and rerun setup.ps1"
} elseif (-not (Test-Path $bootstrap)) {
    Write-Tag "WOULD" "$bootstrap $($bootArgs -join ' ') (after the clone)"
} elseif (-not $DryRun -and -not (Test-Symlinks)) {
    Write-Fail ("symlinks are not allowed: turn on Developer Mode (Settings > System > For developers, " +
        "or run: start ms-settings:developers), open a new PowerShell and rerun setup.ps1")
} else {
    # A child process, so bootstrap's own exit does not end this script.
    $shell = (Get-Process -Id $PID).Path
    & $shell -NoProfile -ExecutionPolicy Bypass -File $bootstrap @bootArgs
    $code = $LASTEXITCODE
    if ($DryRun -and $code -eq 2 -and -not (Test-Symlinks)) {
        # bootstrap.ps1 -DryRun exits 2 when symlinks are not allowed, after its full report.
        Write-Tag "WARN" "the real run needs Developer Mode (Settings > System > For developers) or an admin shell"
    } elseif ($code -ne 0) { Write-Fail "bootstrap.ps1 exited with $code" }
}

# --- Summary ----------------------------------------------------------------
Write-Host ""
if ($script:Failed -eq 0) {
    if ($DryRun) { Write-Host "Dry run done: nothing was changed. Rerun without -DryRun to apply." }
    else { Write-Host "Setup done. Restart your terminal (and VS Code), then follow steps 6-8 of SETUP.md." }
    exit 0
}
Write-Host "Setup finished with $($script:Failed) failure(s): see the [FAIL] lines above."
exit 1
