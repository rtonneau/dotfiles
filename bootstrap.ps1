# ~/dotfiles/bootstrap.ps1
#
# Links this repo's config files into your user profile.
#
# Usage: bootstrap.ps1 [-DryRun | -Restore] [-Home <dir>] [-DevDir <path>] [-G4Root <path>]
#   (no flags)  apply: move existing files to ~/.dotfiles-backup/<timestamp>/, then link
#   -DryRun     show what apply would do; change nothing
#   -Restore    undo the latest run that backed something up
#   -Home       use another home folder (for tests); skips the PATH edit, the Geant4 doctor,
#               and the env-var, Claude Code and Codex setup
#   -DevDir, -G4Root
#               set the machine-level DEV_DIR / G4_ROOT non-interactively (see `machine set --help`)
#
# Creating symlinks needs Developer Mode (Settings > System > For developers) or an admin shell.
# Exit codes: 0 ok, 1 at least one target failed, 2 refused (preflight or bad arguments).

# PositionalBinding is off so a stray argument (say bootstrap.sh's --dry-run) can't be
# swallowed by -Home; it lands in $Unrecognized and is refused below.
[CmdletBinding(PositionalBinding = $false)]
param(
    [switch]$DryRun,
    [switch]$Restore,
    [Alias("Home")][string]$HomeDir,
    [string]$DevDir,
    [string]$G4Root,
    [Parameter(ValueFromRemainingArguments)][string[]]$Unrecognized
)

$ErrorActionPreference = "Stop"

# ─── Output ─────────────────────────────────────────────────────────
$script:Counts = @{ Linked = 0; Skipped = 0; BackedUp = 0; Restored = 0; Failed = 0 }
$script:ExitCode = 0

function Write-Tag($tag, $message) {
    $color = switch -Wildcard ($tag) {
        "FAIL"   { "Red" }
        "WARN"   { "Yellow" }
        "BACKUP" { "Yellow" }
        "SKIP"   { "DarkGray" }
        "WOULD*" { "Cyan" }
        default  { "Green" }
    }
    Write-Host ("  [{0}] {1}" -f $tag, $message) -ForegroundColor $color
}

function Stop-Refused($message) {
    Write-Host "`n[Refused] $message" -ForegroundColor Red
    exit 2
}

# ─── Paths ──────────────────────────────────────────────────────────
function Test-Exists($path) {
    # Unlike Test-Path, this also sees broken symlinks.
    [bool](Get-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue)
}

function Resolve-RealPath($path) {
    # Follows symlinks and junctions in every segment, so a link reached through
    # a junction or a different spelling compares equal to the real file.
    $full = [System.IO.Path]::GetFullPath($path)
    $root = [System.IO.Path]::GetPathRoot($full)
    if ($full.TrimEnd('\', '/') -eq $root.TrimEnd('\', '/')) { return $root }
    $full = $full.TrimEnd('\', '/')
    $item = Get-Item -LiteralPath $full -Force -ErrorAction SilentlyContinue
    if ($item -and $item.LinkType -and $item.Target) {
        $target = @($item.Target)[0]
        if (-not [System.IO.Path]::IsPathRooted($target)) {
            $target = Join-Path ([System.IO.Path]::GetDirectoryName($full)) $target
        }
        return Resolve-RealPath $target
    }
    return Join-Path (Resolve-RealPath ([System.IO.Path]::GetDirectoryName($full))) ([System.IO.Path]::GetFileName($full))
}

function New-Symlink($path, $value) {
    # Windows PowerShell 5.1's New-Item needs admin rights even with Developer
    # Mode on; mklink honours Developer Mode, so fall back to it.
    try {
        New-Item -ItemType SymbolicLink -Path $path -Value $value | Out-Null
    } catch {
        $ErrorActionPreference = "Continue"
        $output = cmd /c mklink "$path" "$value" 2>&1
        if ($LASTEXITCODE -ne 0) { throw "cannot create a symlink ($((@($output) | ForEach-Object { "$_" }) -join ' '))" }
    }
}

function Test-SymlinkSupport {
    $dir = Join-Path ([System.IO.Path]::GetTempPath()) ("dotfiles-probe-" + [guid]::NewGuid())
    New-Item -ItemType Directory -Path $dir | Out-Null
    try {
        $src = Join-Path $dir "src"
        Set-Content -LiteralPath $src -Value "probe"
        New-Symlink (Join-Path $dir "link") $src
        return $true
    } catch {
        return $false
    } finally {
        Remove-Item -LiteralPath $dir -Recurse -Force -ErrorAction SilentlyContinue
    }
}

# ─── Backups ────────────────────────────────────────────────────────
$ManifestHeader = "# dotfiles backup manifest v1 (bootstrap.ps1)"
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$script:BackupDir = $null

function Get-BackupDir {
    # Created on the first backup of a run, so runs that back nothing up leave no folder.
    if (-not $script:BackupDir) {
        $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
        $dir = Join-Path $BackupRoot $stamp
        $n = 2
        while (Test-Exists $dir) { $dir = Join-Path $BackupRoot "$stamp-$n"; $n++ }
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
        [System.IO.File]::WriteAllText((Join-Path $dir "manifest.txt"), "$ManifestHeader`n", $Utf8NoBom)
        $script:BackupDir = $dir
    }
    return $script:BackupDir
}

function Get-BackupPath($target) {
    # Mirror the target's place under home; anything outside home goes under _abs\.
    $homePrefix = $UserHome.TrimEnd('\') + '\'
    if ($target.StartsWith($homePrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        $relative = $target.Substring($homePrefix.Length)
    } else {
        $relative = "_abs\" + ($target -replace ':', '')
    }
    return Join-Path (Get-BackupDir) $relative
}

function Add-ManifestLine($target, $backup) {
    [System.IO.File]::AppendAllText((Join-Path $script:BackupDir "manifest.txt"), "$target`t$backup`n", $Utf8NoBom)
}

function Remove-ManifestLine($target, $backup) {
    $manifest = Join-Path $script:BackupDir "manifest.txt"
    $kept = [System.IO.File]::ReadAllLines($manifest, $Utf8NoBom) | Where-Object { $_ -ne "$target`t$backup" }
    [System.IO.File]::WriteAllText($manifest, (($kept -join "`n") + "`n"), $Utf8NoBom)
}

function Read-Manifest($manifest) {
    foreach ($line in [System.IO.File]::ReadAllLines($manifest, $Utf8NoBom)) {
        if (-not $line -or $line.StartsWith("#")) { continue }
        $parts = $line -split "`t", 2
        [pscustomobject]@{ Target = $parts[0]; Backup = $parts[1] }
    }
}

# ─── Link ───────────────────────────────────────────────────────────
function Get-TargetState($target, $source) {
    $item = Get-Item -LiteralPath $target -Force -ErrorAction SilentlyContinue
    if (-not $item) { return "missing" }
    if ($item.LinkType) {
        if ((Resolve-RealPath $target) -eq (Resolve-RealPath $source)) { return "linked" }
        return "other-link"
    }
    if ($item.PSIsContainer) { return "directory" }
    return "file"
}

function Invoke-Link($source, $target) {
    $state = Get-TargetState $target $source
    if ($state -eq "linked") {
        Write-Tag "SKIP" "$target (already linked)"
        $script:Counts.Skipped++
        return
    }
    if ($state -eq "directory") {
        Write-Tag "FAIL" "$target is a directory; move it away and rerun"
        $script:Counts.Failed++
        return
    }
    if ($DryRun) {
        if ($state -ne "missing") { Write-Tag "WOULD BACKUP" $target; $script:Counts.BackedUp++ }
        Write-Tag "WOULD LINK" "$target -> $source"
        $script:Counts.Linked++
        return
    }

    $backup = $null
    try {
        if ($state -ne "missing") {
            $backup = Get-BackupPath $target
            New-Item -ItemType Directory -Path (Split-Path $backup -Parent) -Force | Out-Null
            Move-Item -LiteralPath $target -Destination $backup
            Add-ManifestLine $target $backup
            Write-Tag "BACKUP" "$target -> $backup"
            $script:Counts.BackedUp++
        }
        New-Item -ItemType Directory -Path (Split-Path $target -Parent) -Force | Out-Null
        New-Symlink $target $source
        Write-Tag "LINK" "$target -> $source"
        $script:Counts.Linked++
    } catch {
        $message = $_.Exception.Message
        if ($backup -and (Test-Exists $backup) -and -not (Test-Exists $target)) {
            Move-Item -LiteralPath $backup -Destination $target
            Remove-ManifestLine $target $backup
            $message += " (original moved back)"
        }
        Write-Tag "FAIL" "${target}: $message"
        $script:Counts.Failed++
    }
}

# ─── Restore ────────────────────────────────────────────────────────
function Invoke-Restore {
    $chosen = Get-ChildItem -LiteralPath $BackupRoot -Directory -Force -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -notlike "*.restored" } |
        Sort-Object Name -Descending |
        Where-Object {
            $manifest = Join-Path $_.FullName "manifest.txt"
            (Test-Path -LiteralPath $manifest) -and
            ([System.IO.File]::ReadAllLines($manifest, $Utf8NoBom) | Select-Object -First 1) -eq $ManifestHeader -and
            @(Read-Manifest $manifest).Count -gt 0
        } |
        Select-Object -First 1
    if (-not $chosen) {
        Write-Host "  Nothing to restore in $BackupRoot"
        return
    }

    Write-Host "  Restoring from $($chosen.FullName)"
    $repoReal = Resolve-RealPath $RepoDir
    $allRestored = $true
    foreach ($entry in @(Read-Manifest (Join-Path $chosen.FullName "manifest.txt"))) {
        $target = $entry.Target
        try {
            if (-not (Test-Exists $entry.Backup)) { throw "backup copy $($entry.Backup) is missing" }
            $item = Get-Item -LiteralPath $target -Force -ErrorAction SilentlyContinue
            if ($item) {
                $pointsIntoRepo = $item.LinkType -and
                    (Resolve-RealPath $target).StartsWith($repoReal + '\', [System.StringComparison]::OrdinalIgnoreCase)
                if (-not $pointsIntoRepo) { throw "it is not a link into this repo; left both in place" }
                Remove-Item -LiteralPath $target -Force
            }
            New-Item -ItemType Directory -Path (Split-Path $target -Parent) -Force | Out-Null
            Move-Item -LiteralPath $entry.Backup -Destination $target
            Write-Tag "RESTORE" $target
            $script:Counts.Restored++
        } catch {
            Write-Tag "FAIL" "${target}: $($_.Exception.Message)"
            $script:Counts.Failed++
            $allRestored = $false
        }
    }
    if ($allRestored) {
        Rename-Item -LiteralPath $chosen.FullName -NewName ($chosen.Name + ".restored")
    }
}

# ─── PATH ───────────────────────────────────────────────────────────
function Remove-FromPath($dir) {
    $current = [Environment]::GetEnvironmentVariable("PATH", "User")
    $wanted = $dir.TrimEnd('\', '/')
    $entries = @($current -split ";")
    $kept = @($entries | Where-Object { $_.Trim().TrimEnd('\', '/') -ine $wanted })

    if ($kept.Count -eq $entries.Count) { return }
    if ($DryRun) {
        Write-Tag "WOULD REMOVE" "$dir from PATH"
        return
    }

    $clean = ($kept | Where-Object { $_.Trim() -ne "" }) -join ";"
    [Environment]::SetEnvironmentVariable("PATH", $clean, "User")
    Write-Tag "REMOVED" "$dir from PATH"
}

function Add-ToPath($dir) {
    $current = [Environment]::GetEnvironmentVariable("PATH", "User")
    $entries = $current -split ";" | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne "" } | Select-Object -Unique

    if ($entries -contains $dir) {
        Write-Tag "SKIP" "$dir already in PATH"
        return
    }
    if ($DryRun) {
        Write-Tag "WOULD ADD" "$dir to PATH"
        return
    }

    $entries += $dir
    $clean = $entries -join ";"
    [Environment]::SetEnvironmentVariable("PATH", $clean, "User")
    Write-Tag "OK" "Added $dir to PATH"
}

# ─── Python (the managers in bin\ need 3.10+) ───────────────────────
function Test-Python {
    foreach ($candidate in @(@("py", "-3"), @("python"))) {
        $exe = Get-Command $candidate[0] -ErrorAction SilentlyContinue
        if (-not $exe) { continue }
        $extra = @($candidate | Select-Object -Skip 1)
        & $exe.Source @extra -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) { return $true }
    }
    return $false
}

# ─── Preflight ──────────────────────────────────────────────────────
if ($Unrecognized) { Stop-Refused "unknown argument: $($Unrecognized -join ' ') (usage: bootstrap.ps1 [-DryRun | -Restore] [-Home <dir>]; PowerShell flags take one dash)" }
if ($DryRun -and $Restore) { Stop-Refused "-DryRun and -Restore cannot be combined." }

$UsingTestHome = [bool]$HomeDir
$UserHome = if ($UsingTestHome) { [System.IO.Path]::GetFullPath($HomeDir) } else { $HOME }
$RepoDir = Join-Path $UserHome "dotfiles"
$BackupRoot = Join-Path $UserHome ".dotfiles-backup"
$Mode = if ($Restore) { "restore" } elseif ($DryRun) { "dry run" } else { "apply" }

Write-Host ">> dotfiles bootstrap ($Mode)" -ForegroundColor Cyan

if ((Resolve-RealPath $PSScriptRoot) -ne (Resolve-RealPath $RepoDir)) {
    Stop-Refused "this repo is at '$PSScriptRoot' but must be cloned to '$RepoDir' (the VS Code settings and scripts expect that path)."
}

if (-not $Restore -and -not (Test-SymlinkSupport)) {
    $help = "cannot create symlinks. Turn on Developer Mode (Settings > System > For developers) or run from an admin shell, then rerun."
    if (-not $DryRun) { Stop-Refused "$help Nothing was changed." }
    Write-Tag "WARN" $help
    $script:ExitCode = 2
}

# ─── Main ───────────────────────────────────────────────────────────
if ($Restore) {
    Write-Host "`n[Restore]" -ForegroundColor Yellow
    Invoke-Restore
} else {
    $VSCodeUserDir = if ($UsingTestHome) { Join-Path $UserHome "AppData\Roaming\Code\User" } else { Join-Path $env:APPDATA "Code\User" }
    $MyDocumentsDir = if ($UsingTestHome) { Join-Path $UserHome "Documents" } else { [Environment]::GetFolderPath('MyDocuments') }
    $Links = @(
        @{ Source = ".vscode\settings.json"; Target = (Join-Path $VSCodeUserDir "settings.json") },
        @{ Source = "shell\.bashrc"; Target = (Join-Path $UserHome ".bashrc") },
        @{ Source = "git\.gitconfig"; Target = (Join-Path $UserHome ".gitconfig") },
        @{ Source = "git\.gitconfig.windows"; Target = (Join-Path $UserHome ".gitconfig.windows") },
        @{ Source = "git\.gitignore_global"; Target = (Join-Path $UserHome ".gitignore_global") },
        @{ Source = "ssh\config"; Target = (Join-Path $UserHome ".ssh\config") },
        @{ Source = "shell\Microsoft.PowerShell_profile.ps1"; Target = (Join-Path $MyDocumentsDir "PowerShell\Microsoft.PowerShell_profile.ps1") }
    )

    Write-Host "`n[Links]" -ForegroundColor Yellow
    foreach ($link in $Links) {
        Invoke-Link (Join-Path $RepoDir $link.Source) $link.Target
    }
    # Private overlay (ADR 0008): per-machine git settings, linked only when present.
    $OverlayDir = if ($env:DOTFILES_PRIVATE) { $env:DOTFILES_PRIVATE } else { Join-Path $UserHome "dotfiles-private" }
    $OverlayGitLocal = Join-Path $OverlayDir "git\.gitconfig.local"
    if (Test-Path -LiteralPath $OverlayGitLocal -PathType Leaf) {
        Invoke-Link $OverlayGitLocal (Join-Path $UserHome ".gitconfig.local")
    } else {
        Write-Tag "SKIP" "$(Join-Path $UserHome '.gitconfig.local') (no $OverlayGitLocal)"
        $script:Counts.Skipped++
    }

    Write-Host "`n[PATH]" -ForegroundColor Yellow
    if ($UsingTestHome) {
        Write-Tag "SKIP" "PATH (test home)"
    } else {
        Remove-FromPath (Join-Path $RepoDir "scripts")
        Remove-FromPath (Join-Path $RepoDir "scripts\windows")
        Add-ToPath (Join-Path $RepoDir "bin")
    }
}

# ─── Summary ────────────────────────────────────────────────────────
$c = $script:Counts
$verb = if ($DryRun) { "would be " } else { "" }
Write-Host ("`nSummary: {0} {5}linked, {1} skipped, {2} {5}backed up, {3} restored, {4} failed" -f `
    $c.Linked, $c.Skipped, $c.BackedUp, $c.Restored, $c.Failed, $verb) -ForegroundColor $(if ($c.Failed) { "Red" } else { "Cyan" })
if ($c.Failed -and $script:ExitCode -eq 0) { $script:ExitCode = 1 }
if ($script:BackupDir) { Write-Host "Backups: $script:BackupDir (undo with: bootstrap.ps1 -Restore)" -ForegroundColor Cyan }

if ($Mode -eq "apply") {
    # Python 3.10+ runs the managers in bin\; steps that call a manager are skipped without it.
    Write-Host "`n[Python]" -ForegroundColor Yellow
    $PythonOk = $true
    if ($UsingTestHome) {
        Write-Tag "SKIP" "Python check (test home)"
    } elseif (Test-Python) {
        Write-Tag "OK" "Python 3.10+ found"
    } else {
        $PythonOk = $false
        Write-Tag "WARN" "Python 3.10+ not found; manager steps skipped. Install it with: winget install Python.Python.3.12"
    }

    # Geant4 toolchain health check (report only; run "g4 doctor --fix" to repair)
    Write-Host "`n[Geant4 doctor]" -ForegroundColor Yellow
    if ($UsingTestHome) {
        Write-Tag "SKIP" "Geant4 doctor (test home)"
    } elseif (-not $PythonOk) {
        Write-Tag "WARN" "g4 doctor skipped (no Python 3.10+): run it later with: g4 doctor"
    } else {
        try {
            & (Join-Path $RepoDir "bin\g4.cmd") doctor
            if ($LASTEXITCODE -ne 0) { Write-Tag "WARN" "g4 doctor reported problems (exit code $LASTEXITCODE): see above; repair with: g4 doctor --fix" }
        } catch { Write-Tag "WARN" "g4 doctor stopped: $($_.Exception.Message)" }
    }

    # Machine-level env vars used by the Claude Code / Geant4 setup (DEV_DIR, G4_ROOT)
    Write-Host "`n[Env]" -ForegroundColor Yellow
    if ($UsingTestHome) {
        Write-Tag "SKIP" "DEV_DIR / G4_ROOT (test home)"
    } else {
        if (-not $PythonOk) {
            Write-Tag "WARN" "machine set skipped (no Python 3.10+): set DEV_DIR / G4_ROOT later with: machine set"
        } else {
            $envArgs = @("set")
            if ($DevDir) { $envArgs += @("--dev-dir", $DevDir) }
            if ($G4Root) { $envArgs += @("--g4-root", $G4Root) }
            try {
                & (Join-Path $RepoDir "bin\machine.cmd") @envArgs
                if ($LASTEXITCODE -ne 0) { Write-Tag "WARN" "machine set failed (exit code $LASTEXITCODE): see above" }
            } catch { Write-Tag "WARN" "machine set stopped: $($_.Exception.Message)" }
        }
    }

    # Claude Code: hooks junction, CLAUDE.md import, settings.json sync (asks before changing it)
    Write-Host "`n[Claude]" -ForegroundColor Yellow
    if ($UsingTestHome) {
        Write-Tag "SKIP" "Claude Code setup (test home)"
    } elseif (-not $PythonOk) {
        Write-Tag "WARN" "ai claude setup skipped (no Python 3.10+): run it later with: ai claude setup"
    } else {
        try {
            & (Join-Path $RepoDir "bin\ai.cmd") claude setup
            if ($LASTEXITCODE -ne 0) { Write-Tag "WARN" "ai claude setup failed (exit code $LASTEXITCODE): see above" }
        } catch { Write-Tag "WARN" "ai claude setup stopped: $($_.Exception.Message)" }
    }

    # Codex: shared conventions block in ~/.codex/AGENTS.md (skipped when Codex is not installed)
    Write-Host "`n[Codex]" -ForegroundColor Yellow
    if ($UsingTestHome) {
        Write-Tag "SKIP" "Codex setup (test home)"
    } elseif (-not $PythonOk) {
        Write-Tag "WARN" "ai codex setup skipped (no Python 3.10+): run it later with: ai codex setup"
    } else {
        try {
            & (Join-Path $RepoDir "bin\ai.cmd") codex setup
            if ($LASTEXITCODE -ne 0) { Write-Tag "WARN" "ai codex setup failed (exit code $LASTEXITCODE): see above" }
        } catch { Write-Tag "WARN" "ai codex setup stopped: $($_.Exception.Message)" }
    }

    # Conda: print a message if conda is available
    Write-Host "`n[Conda]" -ForegroundColor Yellow
    if ($UsingTestHome) {
        Write-Tag "SKIP" "Conda (test home)"
    } else {
        if (Get-Command conda -ErrorAction SilentlyContinue) {
            Write-Tag "INFO" "Rebuild tracked envs with: machine conda restore"
        } else {
            Write-Tag "SKIP" "conda not on PATH"
        }
    }

    Write-Host "`n[Done] Restart your terminal and VSCode" -ForegroundColor Cyan
}

exit $script:ExitCode
