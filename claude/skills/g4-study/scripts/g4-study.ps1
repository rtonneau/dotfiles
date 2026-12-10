#requires -Version 7
# ~/dotfiles/claude/skills/g4-study/scripts/g4-study.ps1
#
# Simulation-study wrapper of the /g4-study skill. Every Study's data live under
#   ${STUDIES_ROOT}/<project>/<studyId>/
#     study.json  README.md
#     plan/r<N>.json          approved Run plan revisions (g4-study plan)
#     plan-report.md          Plan report, written by close when the Study has a plan
#     runs/<runSet>/<runId>/  stamp.json  stdout.log  input/  output/  git.diff  git-untracked/
#     bin/<key>/              Binary snapshots: exe + its folder's DLLs (deduplicated by
#                             hash); run launches the snapshot, never the build-folder exe.
#                             A Submitted run's snapshot also holds the Geant4 DLLs (ADR 0005)
#     analysis/<name>/        same layout as a run (kind "analysis")
#   ${STUDIES_ROOT}/orket/<name>.profile.json   the g4-study simulator's profile (orket-profile)
# and never in git. The project's committed Study index (studies.index in
# .claude/.claude-project.json) gets one row per Study.
#
# Commands (run from inside the project, or pass --project-root <dir>; run, analyze,
# submit-run and submit also find it above the executable, e.g. from a Study folder):
#   g4-study.ps1 new <slug> --question "<text>" [--session <gps id>] [--report <repo path>]
#   g4-study.ps1 plan <study> --file <plan.json> [--dry-run]
#                 validate a Run plan and print its table (--dry-run saves nothing);
#                 without --dry-run save it as the next revision: only after approval
#   g4-study.ps1 run <study> <runSet> [--id <runId>] [--target <file>] [--seed k=v]... [--param k=v]...
#                 [--input <file>]... [--allow-unmarked] [--rerun] [--quiet] -- <exe> <args...>
#   g4-study.ps1 orket-profile [--simulator <name>] [--dry-run]
#                 write the profile of the g4-study simulator, one per machine for every
#                 project (${STUDIES_ROOT}/orket/<name>.profile.json, name g4-study by
#                 default) and print the orketctl register/update command for the user
#   g4-study.ps1 submit-run <study> <runSet> [--id <runId>] [--target <file>] [--seed k=v]... [--param k=v]...
#                 [--input <file>]... [--allow-unmarked] [--rerun] [--simulator <name>]
#                 [--priority <n>] [--cpu-reservation <n>] [--launch-check-s <n>] [--dry-run] -- <exe> <args...>
#                 the asynchronous twin of run: one stamp (status submitted, orket.jobId)
#                 and one orket job, launched from the Binary snapshot (which also holds
#                 the Geant4 DLLs found at submission) with the run directory as its
#                 working directory and the input/ copies as its input files.
#                 At most 64 arguments; priority -1000..1000 (default 0); a submitted run
#                 is never rerun before g4-study sync has completed it. After the submit it
#                 waits up to --launch-check-s s (default 5, 0 = off) for the job to start,
#                 exiting 1 when it fails at launch
#   g4-study.ps1 submit <study> [--simulator <name>] [--case <name>]... [--target <file>] [--input <file>]...
#                 [--allow-unmarked] [--launch-check-s <n>] [--dry-run] -- <exe> <args...>
#                 submit-run for each missing run of each Plan case (priority from the
#                 plan order, cpu reservation from maxProcesses; only the first job is
#                 launch-checked, and its failure stops the rest). Arguments may use
#                 {case}, {runSet}, {rep} (the run id) and {param:<name>} (the case's params)
#   g4-study.ps1 sync <study> [--dry-run]
#                 complete the stamps of submitted runs whose orket job ended (state,
#                 exit code, times, stdout.log); running jobs stay submitted
#   g4-study.ps1 analyze <study> <name> [--from <runSet>]... [--input <file>]... [--rerun] [--quiet] -- <exe> <args...>
#   g4-study.ps1 status [<study>] [--json]      flags each INDEX MISMATCH with the Study index;
#                 for one Study with a plan, also the progress of each Plan case
#   g4-study.ps1 close <study> --status done|abandoned|running|planned [--report <repo path>]
#                 with a plan, also writes <study>/plan-report.md
#   g4-study.ps1 check                          exit 1 when the Study index and study.json disagree
#   g4-study.ps1 mark <installDir> [--version <X>] [--patch-set <name> --patch <file>...] [--source <dir>]
#                 [--build-type <t>] [--force]
#
# In run/analyze arguments, {output} is replaced by the run's output/ directory
# and {run} by the run directory. <study> is a full id or a unique slug.
# --target names the program a launcher runs (JobLauncher.exe -> history.exe): it is
# snapshotted too, the arguments naming it are rewritten to its snapshot, and the
# Geant4 and input lookups start from its folder.
# run and submit-run warn (and still run) when the Study has no approved Run plan or
# the run set is in no case of the current revision.
# run and analyze run the child in the caller's working directory. A Submitted run
# (submit-run, submit) is an orket job whose working dir is the run directory, and its
# arguments that name an input file name the copy in input/ instead (ADR 0006); a macro
# that includes another file by a relative path resolves against the run directory, so
# pass such files with --input or as arguments. The wrapper's exit code is
# the child's exit code (1 for a wrapper error, 2 for a usage error).

$ErrorActionPreference = 'Stop'
# Version 1 only: JSON read back as hashtables may lack optional keys (legacy stamps).
Set-StrictMode -Version 1

# Warnings go to stderr: under `pwsh -File` the warning stream lands on stdout,
# where it would corrupt `status --json` and mix with the child's teed output.
function Write-Warning([Parameter(Position = 0)][string]$Message) { [Console]::Error.WriteLine("WARNING: $Message") }

$SchemaVersion = 1
$PollSeconds = 2

class StudyError : System.Exception {
    [int]$Code
    StudyError([string]$m, [int]$c) : base($m) { $this.Code = $c }
}
function Fail([string]$m) { throw [StudyError]::new($m, 1) }
function Usage([string]$m) { throw [StudyError]::new("usage: $m", 2) }

# ------------------------------------------------------------------ helpers
function Get-UtcNow { [DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ') }
# A time read back from JSON (ConvertFrom-Json makes ISO strings DateTime) in Get-UtcNow's format.
function ConvertTo-UtcText($v) {
    if ($v -is [DateTime]) { return $v.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ') }
    if ($v -is [DateTimeOffset]) { return $v.UtcDateTime.ToString('yyyy-MM-ddTHH:mm:ssZ') }
    return $v
}

function Get-FileSha256([string]$Path) { (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant() }

function ConvertTo-Fwd([string]$p) { $p -replace '\\', '/' }

# Write a path with a ${STUDIES_ROOT} / ${DEV_DIR} / ${G4_ROOT} token when it lies under one.
function ConvertTo-TokenPath([string]$Path) {
    if ([string]::IsNullOrEmpty($Path)) { return $Path }
    $full = ConvertTo-Fwd ([IO.Path]::GetFullPath($Path))
    foreach ($name in 'STUDIES_ROOT', 'G4_ROOT', 'DEV_DIR') {
        $root = [Environment]::GetEnvironmentVariable($name)
        if ([string]::IsNullOrWhiteSpace($root)) { continue }
        $r = (ConvertTo-Fwd ([IO.Path]::GetFullPath($root))).TrimEnd('/')
        if ($full.Equals($r, [StringComparison]::OrdinalIgnoreCase)) { return "`${$name}" }
        if ($full.StartsWith("$r/", [StringComparison]::OrdinalIgnoreCase)) { return "`${$name}/" + $full.Substring($r.Length + 1) }
    }
    return $full
}

# Replace every occurrence of a root directory inside free text (e.g. --dir=C:\...).
function ConvertTo-TokenText([string]$Text) {
    if ([string]::IsNullOrEmpty($Text)) { return $Text }
    foreach ($name in 'STUDIES_ROOT', 'G4_ROOT', 'DEV_DIR') {
        $root = [Environment]::GetEnvironmentVariable($name)
        if ([string]::IsNullOrWhiteSpace($root)) { continue }
        $r = ([IO.Path]::GetFullPath($root)).TrimEnd('\', '/')
        foreach ($form in @($r, (ConvertTo-Fwd $r))) {
            $Text = [regex]::Replace($Text, [regex]::Escape($form) + '(?=$|[\\/"''\s;,])', ('$${' + $name + '}'), 'IgnoreCase')
        }
    }
    return (ConvertTo-Fwd $Text)
}

function Write-JsonFile([string]$Path, $Object) {
    $tmp = "$Path.tmp"
    ($Object | ConvertTo-Json -Depth 20) | Set-Content -LiteralPath $tmp -Encoding utf8NoBOM
    Move-Item -LiteralPath $tmp -Destination $Path -Force
}

function Read-JsonFile([string]$Path) {
    Get-Content -LiteralPath $Path -Raw -Encoding utf8 | ConvertFrom-Json -AsHashtable
}

# An exclusive OS file lock (FileShare.None): released by Dispose() or when the
# process dies, so a leftover lock file means nothing. Two locks exist:
#   <study>/.lock                         run/analyze start-up (reservation .. running stamp)
#   ${STUDIES_ROOT}/<project>/.index.lock study.json and Study index writes
# Order: a holder of a Study lock may take the project lock, never the reverse.
$LockTimeoutSeconds = 120
function Lock-File([string]$Path) {
    $sw = [Diagnostics.Stopwatch]::StartNew()
    while ($true) {
        try { return [IO.File]::Open($Path, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None) }
        catch [IO.IOException], [UnauthorizedAccessException] {
            if ($sw.Elapsed.TotalSeconds -ge $LockTimeoutSeconds) {
                Fail "could not lock $(ConvertTo-TokenPath $Path) within $LockTimeoutSeconds s (another g4-study start?)"
            }
            Start-Sleep -Milliseconds (Get-Random -Minimum 20 -Maximum 120)
        }
    }
}

function Get-StudiesRoot {
    $root = $env:STUDIES_ROOT
    if ([string]::IsNullOrWhiteSpace($root)) {
        Fail 'STUDIES_ROOT is not set: run machine set --studies-root <path> (~/dotfiles/bin/machine.cmd), then restart the shell.'
    }
    if (-not (Test-Path -LiteralPath $root -PathType Container)) {
        Fail "STUDIES_ROOT='$root' is not an existing directory: create it or fix the variable."
    }
    return [IO.Path]::GetFullPath($root)
}

# Project = nearest ancestor (inclusive) holding .claude/.claude-project.json with a "studies" block.
# With -NoFail, returns $null instead of failing when no project is above $Start.
function Get-Project([string]$Start, [switch]$NoFail) {
    $dir = [IO.Path]::GetFullPath($Start)
    while ($dir) {
        $cfg = Join-Path $dir '.claude/.claude-project.json'
        if (Test-Path -LiteralPath $cfg -PathType Leaf) {
            $json = Read-JsonFile $cfg
            if (-not $json.ContainsKey('studies') -or -not $json.studies.project) {
                Fail "$cfg has no ""studies"": {""project"": ""<name>"", ""index"": ""<repo path>""} block: add it to use /g4-study in this project."
            }
            return @{
                Root  = $dir
                Name  = [string]$json.studies.project
                Index = if ($json.studies.index) { Join-Path $dir ([string]$json.studies.index) } else { $null }
            }
        }
        $parent = Split-Path -Parent $dir
        if ($parent -eq $dir) { break }
        $dir = $parent
    }
    if ($NoFail) { return $null }
    Fail "no .claude/.claude-project.json above '$Start': run from inside a project or pass --project-root <dir>."
}

function Get-ProjectDir($Project) {
    $d = Join-Path (Get-StudiesRoot) $Project.Name
    if (-not (Test-Path -LiteralPath $d)) { New-Item -ItemType Directory -Path $d | Out-Null }
    return $d
}

function Resolve-Study($Project, [string]$Ref) {
    $projDir = Get-ProjectDir $Project
    $exact = Join-Path $projDir $Ref
    if (Test-Path -LiteralPath (Join-Path $exact 'study.json')) { return $exact }
    $hits = @(Get-ChildItem -LiteralPath $projDir -Directory | Where-Object {
            ($_.Name -like "*__$Ref") -and (Test-Path -LiteralPath (Join-Path $_.FullName 'study.json')) })
    if ($hits.Count -eq 1) { return $hits[0].FullName }
    if ($hits.Count -gt 1) { Fail "study '$Ref' is ambiguous: $($hits.Name -join ', '); give the full id." }
    Fail "no study '$Ref' under $(ConvertTo-TokenPath $projDir): create it with 'g4-study.ps1 new <slug> --question ...'."
}

$NamePattern = '^[A-Za-z0-9][A-Za-z0-9._-]*$'
function Test-Name([string]$Name, [string]$What) {
    if ($Name -notmatch $NamePattern) { Usage "$What '$Name' must use letters, digits, '.', '_' or '-'" }
}

# ------------------------------------------------------------------ git
function Invoke-Git([string]$Root, [string[]]$GitArgs) {
    $out = & git -C $Root @GitArgs 2>$null
    if ($LASTEXITCODE -ne 0) { return $null }
    return $out
}

function Get-GitInfo([string]$Root, [string]$RunDir) {
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        Write-Warning 'git is not on PATH: git provenance not recorded.'
        return $null
    }
    $commit = Invoke-Git $Root @('rev-parse', 'HEAD')
    if (-not $commit) { return $null }
    $branch = Invoke-Git $Root @('rev-parse', '--abbrev-ref', 'HEAD')
    $tracked = @(Invoke-Git $Root @('status', '--porcelain', '--untracked-files=no'))
    $untracked = @(Invoke-Git $Root @('ls-files', '--others', '--exclude-standard'))
    $untracked = @($untracked | Where-Object { $_ })
    $dirty = @($tracked | Where-Object { $_ }).Count -gt 0
    $diffFile = $null
    if ($dirty) {
        $diffFile = 'git.diff'
        & git -C $Root -c core.quotepath=off diff HEAD --binary "--output=$(Join-Path $RunDir $diffFile)" 2>$null
    }
    # Untracked (not ignored) files are not in the diff: copy them when small.
    $copied = $false
    if ($untracked.Count -gt 0) {
        $bytes = 0
        foreach ($f in $untracked) { $p = Join-Path $Root $f; if (Test-Path -LiteralPath $p -PathType Leaf) { $bytes += (Get-Item -LiteralPath $p).Length } }
        if ($bytes -le 5MB) {
            foreach ($f in $untracked) {
                $src = Join-Path $Root $f
                if (-not (Test-Path -LiteralPath $src -PathType Leaf)) { continue }
                $dst = Join-Path (Join-Path $RunDir 'git-untracked') $f
                New-Item -ItemType Directory -Path (Split-Path -Parent $dst) -Force | Out-Null
                Copy-Item -LiteralPath $src -Destination $dst
            }
            $copied = $true
        } else {
            Write-Warning "untracked files total $([math]::Round($bytes / 1MB, 1)) MB: listed in the stamp, not copied."
        }
    }
    return [ordered]@{
        repo             = ConvertTo-TokenPath $Root
        commit           = [string]$commit
        branch           = [string]$branch
        dirty            = $dirty
        diffFile         = $diffFile
        untracked        = $untracked
        untrackedCopied  = $copied
        headCommitTime   = [string](Invoke-Git $Root @('log', '-1', '--format=%cI'))
    }
}

# ------------------------------------------------------------------ machine
# Registry + .NET only: CIM costs seconds per call on a cold shell.
function Get-MachineInfo {
    $cpu = $null; $os = [Environment]::OSVersion.VersionString
    try { $cpu = ([string](Get-ItemPropertyValue 'HKLM:\HARDWARE\DESCRIPTION\System\CentralProcessor\0' 'ProcessorNameString')).Trim() } catch { }
    try {
        $nt = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
        $build = [int]$nt.CurrentBuildNumber
        # ProductName still says "Windows 10" on Windows 11 (build 22000+).
        $product = [string]$nt.ProductName
        if ($build -ge 22000) { $product = $product -replace '^Windows 10', 'Windows 11' }
        $os = "$product $($nt.DisplayVersion) (build $build.$($nt.UBR))"
    } catch { }
    $ramGB = $null
    try { $ramGB = [math]::Round([GC]::GetGCMemoryInfo().TotalAvailableMemoryBytes / 1GB, 1) } catch { }
    return [ordered]@{
        name         = [Environment]::MachineName
        user         = [Environment]::UserName
        cpu          = $cpu
        logicalCores = [Environment]::ProcessorCount
        ramGB        = $ramGB
        os           = $os
        pwsh         = $PSVersionTable.PSVersion.ToString()
    }
}

# ------------------------------------------------------------------ Geant4
# Identity of a Geant4 install = its g4-build-info.json marker (written by
# `g4 build` (bin/g4.cmd) or `g4-study.ps1 mark`, schema in references/g4-build-info.md)
# plus the hashes of two DLLs, which tell a rebuilt or swapped install apart.
$G4MarkerName = 'g4-build-info.json'
$G4HashedDlls = @('G4global.dll', 'G4processes_core.dll')

function Get-G4CMakeVersion([string]$InstallDir) {
    $f = Join-Path $InstallDir 'lib/cmake/Geant4/Geant4ConfigVersion.cmake'
    if (-not (Test-Path -LiteralPath $f)) { return $null }
    $m = Select-String -LiteralPath $f -Pattern 'set\(PACKAGE_VERSION "([^"]+)"\)' | Select-Object -First 1
    if ($m) { return $m.Matches[0].Groups[1].Value }
    return $null
}

function Get-G4DllHashes([string]$BinDir) {
    $h = [ordered]@{}
    foreach ($d in $G4HashedDlls) {
        $p = Join-Path $BinDir $d
        $h[$d] = if (Test-Path -LiteralPath $p -PathType Leaf) { Get-FileSha256 $p } else { $null }
    }
    return $h
}

# The DLL directory the child will load Geant4 from: the exe directory first,
# then PATH in order (the Windows DLL search order for these two places).
function Find-G4BinDir([string]$ExePath) {
    $dirs = @(Split-Path -Parent $ExePath) + @(([string]$env:PATH) -split ';' | Where-Object { $_ })
    foreach ($d in $dirs) {
        try { if (Test-Path -LiteralPath (Join-Path $d 'G4global.dll') -PathType Leaf) { return [IO.Path]::GetFullPath($d) } } catch { }
    }
    return $null
}

# The Geant4 install the child will load, or $null. Problems are not reported here:
# see Test-Geant4Policy.
function Get-Geant4Info([string]$ExePath) {
    $bin = Find-G4BinDir $ExePath
    if (-not $bin) { return $null }
    $install = if ((Split-Path -Leaf $bin) -ieq 'bin') { Split-Path -Parent $bin } else { $bin }
    $markerPath = Join-Path $install $G4MarkerName
    $marker = $null
    if (Test-Path -LiteralPath $markerPath -PathType Leaf) {
        try { $marker = Read-JsonFile $markerPath } catch { Write-Warning "unreadable $(ConvertTo-TokenPath $markerPath): $($_.Exception.Message)" }
    }
    $dlls = Get-G4DllHashes $bin
    $same = $null
    if ($marker -and $marker.dlls) {
        $same = $true
        foreach ($k in $dlls.Keys) { if ($marker.dlls[$k] -and $marker.dlls[$k] -ne $dlls[$k]) { $same = $false } }
    }
    return [ordered]@{
        installDir         = ConvertTo-TokenPath $install
        binDir             = ConvertTo-TokenPath $bin
        version            = Get-G4CMakeVersion $install
        marker             = $marker
        dlls               = $dlls
        dllsMatchMarker    = $same
    }
}

# The Geant4 policy. For run, an Unmarked install, a Stale marker or no Geant4 at all
# is refused (exit 1) unless $Allow (--allow-unmarked), which makes it a warning.
# analyze only warns about Unmarked and Stale installs.
function Test-Geant4Policy($G4, [string]$Kind, [bool]$Allow, [string]$LookupExe) {
    $msg = $null
    if (-not $G4) {
        if ($Kind -ne 'run') { return }
        $msg = "no G4global.dll beside $(ConvertTo-TokenPath (Split-Path -Parent $LookupExe)) or on PATH: Geant4 install not found. For a non-Geant4 tool use 'g4-study analyze'; behind a launcher name the Geant4 program with --target."
    } elseif (-not $G4.marker) {
        $msg = "Geant4 install $($G4.installDir) has no $G4MarkerName (Unmarked, patch set unknown): mark it with 'g4-study.ps1 mark <installDir> --version <X> [--patch-set <name> --patch <file>...]'."
    } elseif ($G4.dllsMatchMarker -eq $false) {
        $msg = "Geant4 DLLs in $($G4.binDir) differ from the hashes in its $G4MarkerName (Stale: rebuilt after marking): rebuild the marked sources, or re-mark it with 'g4-study.ps1 mark <installDir> --force ...'."
    }
    if (-not $msg) { return }
    if ($Kind -ne 'run' -or $Allow) { Write-Warning $msg; return }
    Fail "$msg Or pass --allow-unmarked (recorded in the stamp)."
}

# A warning for each (tokenized) path with a .scratch segment: scratch builds are
# not for results.
function Test-ScratchPaths([string[]]$Paths) {
    foreach ($pth in $Paths) {
        if ($pth -and ((ConvertTo-Fwd $pth) -split '/' -contains '.scratch')) {
            Write-Warning "$pth is under .scratch/: build or install it outside .scratch before the result is used."
        }
    }
}

function Resolve-Exe([string]$Exe) {
    if (Test-Path -LiteralPath $Exe -PathType Leaf) { return [IO.Path]::GetFullPath($Exe) }
    $cmd = Get-Command $Exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cmd) { return $cmd.Source }
    Fail "executable '$Exe' not found (neither a file nor on PATH)."
}

function Test-Under([string]$Path, [string]$Root) {
    $p = ConvertTo-Fwd ([IO.Path]::GetFullPath($Path)); $r = (ConvertTo-Fwd ([IO.Path]::GetFullPath($Root))).TrimEnd('/')
    return $p.StartsWith("$r/", [StringComparison]::OrdinalIgnoreCase)
}

# True when the directory is searched for DLLs anyway: on PATH, or the Windows system dir.
function Test-DirOnPath([string]$Dir) {
    $d = ([IO.Path]::GetFullPath($Dir)).TrimEnd('\', '/')
    $dirs = @([Environment]::SystemDirectory) + @(($env:PATH -split ';') | Where-Object { $_ })
    foreach ($e in $dirs) {
        try { if (([IO.Path]::GetFullPath($e)).TrimEnd('\', '/') -ieq $d) { return $true } } catch { }
    }
    return $false
}

# Snapshot exe + top-level DLLs of its directory into <study>/bin/<key>/ (key = hash of
# all hashes): the Binary snapshot. $Always (run, --target) snapshots wherever the
# exe lives; otherwise (analyze) only executables inside the project, and system
# tools (python, cmd, ...) are recorded by path and hash only. The DLLs of a folder
# on PATH (or System32) are not copied: the DLL search finds them there anyway.
# $G4BinDir (Submitted runs, ADR 0005): the Geant4 bin dir found at submission. Its
# DLLs are copied beside the exe too, since orket starts the job with the daemon's
# PATH, not the caller's; they enter the key, so a run snapshot of the same exe stays
# apart. A name the exe's folder already supplies is not copied (it is found first).
function Get-ExeInfo([string]$ExePath, $Project, [string]$StudyDir, [bool]$Always = $false, [string]$G4BinDir = $null) {
    $exeSha = Get-FileSha256 $ExePath
    $exeDir = Split-Path -Parent $ExePath
    $snap = $Always -or (Test-Under $ExePath $Project.Root)
    $dirOnPath = $snap -and (Test-DirOnPath $exeDir)
    $dlls = @()
    if ($snap -and -not $dirOnPath) {
        $dlls = @(Get-ChildItem -LiteralPath $exeDir -Filter '*.dll' -File | Sort-Object Name | ForEach-Object {
                [ordered]@{ name = $_.Name; sha256 = Get-FileSha256 $_.FullName } })
    }
    $info = [ordered]@{
        path     = ConvertTo-TokenPath $ExePath
        name     = Split-Path -Leaf $ExePath
        sha256   = $exeSha
        mtime    = (Get-Item -LiteralPath $ExePath).LastWriteTimeUtc.ToString('yyyy-MM-ddTHH:mm:ssZ')
        dlls     = $dlls
        snapshot = $null
    }
    if (-not $snap) {
        $info.snapshotSkipped = 'executable outside the project root'
        return $info
    }
    if ($dirOnPath) { $info.dllsSkipped = 'folder on PATH: its DLLs are found there' }
    $keySrc = $exeSha + '|' + (($dlls | ForEach-Object { "$($_.name)=$($_.sha256)" }) -join '|')
    $g4Dlls = @()
    if ($G4BinDir) {
        $have = @($dlls | ForEach-Object { $_.name })
        $g4Dlls = @(Get-ChildItem -LiteralPath $G4BinDir -Filter '*.dll' -File | Sort-Object Name | Where-Object { $have -notcontains $_.Name } | ForEach-Object {
                [ordered]@{ name = $_.Name; sha256 = Get-FileSha256 $_.FullName } })
        $info.geant4Dlls = [ordered]@{ binDir = ConvertTo-TokenPath $G4BinDir; dlls = $g4Dlls }
        $keySrc += '|geant4|' + (($g4Dlls | ForEach-Object { "$($_.name)=$($_.sha256)" }) -join '|')
    }
    $key = [BitConverter]::ToString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($keySrc))).Replace('-', '').Substring(0, 16).ToLowerInvariant()
    $bin = Join-Path (Join-Path $StudyDir 'bin') $key
    # Callers hold the Study lock; the per-process tmp name is extra safety.
    if (-not (Test-Path -LiteralPath $bin)) {
        $tmp = "$bin.tmp-$PID"
        if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force }
        New-Item -ItemType Directory -Path $tmp -Force | Out-Null
        Copy-Item -LiteralPath $ExePath -Destination $tmp
        foreach ($d in $dlls) { Copy-Item -LiteralPath (Join-Path $exeDir $d.name) -Destination $tmp }
        foreach ($d in $g4Dlls) { Copy-Item -LiteralPath (Join-Path $G4BinDir $d.name) -Destination $tmp }
        Move-Item -LiteralPath $tmp -Destination $bin
    }
    $info.snapshot = "bin/$key"
    return $info
}

# The child arguments with each mention of the target file (the whole argument, or
# the value of a key=value / --opt=value form) replaced by its snapshot path.
function Convert-TargetArgs([string[]]$ChildArgs, [string]$Target, [string]$Snapshot) {
    $hits = 0
    $out = foreach ($a in $ChildArgs) {
        $new = $a
        foreach ($cut in @(-1, $a.IndexOf('=')) | Select-Object -Unique) {
            $v = if ($cut -lt 0) { $a } else { $a.Substring($cut + 1) }
            if ([string]::IsNullOrWhiteSpace($v)) { continue }
            $full = $null
            try { $full = [IO.Path]::GetFullPath($v) } catch { continue }
            if ($full -ieq $Target) {
                $new = if ($cut -lt 0) { $Snapshot } else { $a.Substring(0, $cut + 1) + $Snapshot }
                $hits++
                break
            }
        }
        $new
    }
    return @{ Args = [string[]]@($out); Hits = $hits }
}

# Every argument that names an existing file (relative to the cwd, the exe dir or
# <exeDir>/macro, the lookup order of dnachem-min's sim) is copied to input/. The value
# of a key=value / --opt=value argument counts too. $Copies receives each matched
# string (the argument, or the value after its first '=') -> the absolute path of its
# copy, for Convert-InputArgs.
function Copy-Inputs([string[]]$ChildArgs, [string[]]$Extra, [string]$ExePath, [string]$RunDir, [hashtable]$Copies = @{}) {
    $exeDir = Split-Path -Parent $ExePath
    $inputs = [Collections.Generic.List[object]]::new()
    $seen = @{}
    $candidates = @()
    foreach ($a in $ChildArgs) {
        $candidates += , @($a, $false, $a)
        $eq = $a.IndexOf('=')
        if ($eq -ge 1 -and $eq -lt $a.Length - 1) { $candidates += , @($a.Substring($eq + 1), $false, $a) }
    }
    foreach ($a in $Extra) { $candidates += , @($a, $true, $a) }
    foreach ($c in $candidates) {
        $arg = $c[0]; $explicit = $c[1]; $whole = $c[2]
        if ([string]::IsNullOrWhiteSpace($arg) -or $arg.StartsWith('-') -or $arg.Contains('{')) { continue }
        $found = $null
        foreach ($base in @((Get-Location).Path, $exeDir, (Join-Path $exeDir 'macro'))) {
            $p = if ([IO.Path]::IsPathRooted($arg)) { $arg } else { Join-Path $base $arg }
            try { if (Test-Path -LiteralPath $p -PathType Leaf) { $found = [IO.Path]::GetFullPath($p); break } } catch { }
        }
        if (-not $found) {
            if ($explicit) { Fail "--input '$arg' not found." }
            continue
        }
        if ($found -eq $ExePath) { continue }
        if ($seen.ContainsKey($found)) { $Copies[$arg] = $seen[$found]; continue }
        $inDir = Join-Path $RunDir 'input'
        New-Item -ItemType Directory -Path $inDir -Force | Out-Null
        $leaf = Split-Path -Leaf $found
        $dst = Join-Path $inDir $leaf
        $n = 1
        while (Test-Path -LiteralPath $dst) { $n++; $dst = Join-Path $inDir ("{0}.{1}{2}" -f [IO.Path]::GetFileNameWithoutExtension($leaf), $n, [IO.Path]::GetExtension($leaf)) }
        Copy-Item -LiteralPath $found -Destination $dst
        $seen[$found] = $Copies[$arg] = [IO.Path]::GetFullPath($dst)
        $inputs.Add([ordered]@{ arg = $whole; path = ConvertTo-TokenPath $found; sha256 = Get-FileSha256 $found; copy = 'input/' + (Split-Path -Leaf $dst) })
    }
    return , $inputs.ToArray()
}

# The child arguments with each input that Copy-Inputs copied (the whole argument, or
# the value of a key=value / --opt=value form) replaced by the absolute path of its copy.
function Convert-InputArgs([string[]]$ChildArgs, [hashtable]$Copies) {
    $out = foreach ($a in $ChildArgs) {
        $new = $a
        if ($Copies.ContainsKey($a)) { $new = $Copies[$a] }
        else {
            $eq = $a.IndexOf('=')
            if ($eq -ge 1 -and $Copies.ContainsKey($a.Substring($eq + 1))) { $new = $a.Substring(0, $eq + 1) + $Copies[$a.Substring($eq + 1)] }
        }
        $new
    }
    return [string[]]@($out)
}

function ConvertTo-Map([string[]]$Pairs, [string]$Flag) {
    $m = [ordered]@{}
    foreach ($p in $Pairs) {
        $i = $p.IndexOf('=')
        if ($i -lt 1) { Usage "$Flag expects key=value, got '$p'" }
        $m[$p.Substring(0, $i)] = $p.Substring($i + 1)
    }
    return $m
}

# ------------------------------------------------------------------ process
$TeeSource = @'
using System;
using System.Diagnostics;
using System.IO;
using System.Text;
public sealed class StudyTee : IDisposable {
    private readonly StreamWriter writer;
    private readonly bool quiet;
    private readonly object gate = new object();
    private bool closed;
    public StudyTee(string path, bool quiet) {
        writer = new StreamWriter(path, false, new UTF8Encoding(false));
        writer.AutoFlush = true;
        this.quiet = quiet;
    }
    public void Attach(Process p) {
        p.OutputDataReceived += (s, e) => Write(e.Data);
        p.ErrorDataReceived += (s, e) => Write(e.Data);
    }
    private void Write(string line) {
        if (line == null) return;
        lock (gate) {
            if (closed) return;
            writer.WriteLine(line);
            if (!quiet) Console.Out.WriteLine(line);
        }
    }
    public void Dispose() { lock (gate) { closed = true; writer.Dispose(); } }
}
'@

# Runs the child, tees stdout+stderr to stdout.log (and to the console unless
# --quiet), samples the peak working set of the process and its direct children.
function Invoke-Child([string]$ExePath, [string[]]$ChildArgs, [string]$LogPath, [bool]$Quiet) {
    if (-not ('StudyTee' -as [type])) { Add-Type -TypeDefinition $TeeSource -Language CSharp }
    $psi = [Diagnostics.ProcessStartInfo]::new($ExePath)
    foreach ($a in $ChildArgs) { $psi.ArgumentList.Add($a) }
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.WorkingDirectory = (Get-Location).Path
    $proc = [Diagnostics.Process]::new()
    $proc.StartInfo = $psi
    $tee = [StudyTee]::new($LogPath, $Quiet)
    $tee.Attach($proc)
    $start = Get-UtcNow
    $sw = [Diagnostics.Stopwatch]::StartNew()
    try {
        [void]$proc.Start()
    } catch {
        $tee.Dispose()
        return @{ launchError = $_.Exception.Message; start = $start; end = (Get-UtcNow); wall = 0.0; peakMB = $null; exitCode = $null }
    }
    $proc.BeginOutputReadLine()
    $proc.BeginErrorReadLine()
    $peak = 0L
    while (-not $proc.WaitForExit($PollSeconds * 1000)) {
        try {
            $proc.Refresh()
            $sum = [int64]$proc.WorkingSet64
            foreach ($c in @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$($proc.Id)" -ErrorAction SilentlyContinue)) { $sum += [int64]$c.WorkingSetSize }
            if ($sum -gt $peak) { $peak = $sum }
            if ($proc.PeakWorkingSet64 -gt $peak) { $peak = $proc.PeakWorkingSet64 }
        } catch { }
    }
    # The parameterless overload also waits for the redirected streams to reach EOF.
    $proc.WaitForExit()
    $sw.Stop()
    $tee.Dispose()
    return @{
        exitCode = $proc.ExitCode; start = $start; end = (Get-UtcNow)
        wall = [math]::Round($sw.Elapsed.TotalSeconds, 3)
        peakMB = if ($peak -gt 0) { [math]::Round($peak / 1MB, 1) } else { $null }
    }
}

# ------------------------------------------------------------------ study.json / index
function Update-Index($Project, $Study) {
    if (-not $Project.Index) { return }
    $path = $Project.Index
    if (-not (Test-Path -LiteralPath $path)) {
        New-Item -ItemType Directory -Path (Split-Path -Parent $path) -Force | Out-Null
        @(
            '# Study index', '',
            'Simulation studies of this project (`/g4-study` skill). Data live under the machine-local',
            '`STUDIES_ROOT` and never in git; paths resolve only on the machine named.', '',
            '| Study | Question | Status | Machine | Data | Report |',
            '|---|---|---|---|---|---|'
        ) | Set-Content -LiteralPath $path -Encoding utf8NoBOM
    }
    $q = ([string]$Study.question) -replace '\|', '\|' -replace '\r?\n', ' '
    $report = if ($Study.report) { "[$($Study.report)]($(Get-RelativeLink $path $Project.Root $Study.report))" } else { '' }
    $row = "| $($Study.id) | $q | $($Study.status) | $($Study.machine) | ``$($Study.dataPath)`` | $report |"
    $lines = [Collections.Generic.List[string]]::new()
    foreach ($l in (Get-Content -LiteralPath $path -Encoding utf8)) { $lines.Add($l) }
    $idx = -1
    for ($i = 0; $i -lt $lines.Count; $i++) { if ($lines[$i].StartsWith("| $($Study.id) |")) { $idx = $i; break } }
    if ($idx -ge 0) { $lines[$idx] = $row } else {
        $last = -1
        for ($i = 0; $i -lt $lines.Count; $i++) { if ($lines[$i].StartsWith('|')) { $last = $i } }
        if ($last -lt 0) { $lines.Add(''); $lines.Add('| Study | Question | Status | Machine | Data | Report |'); $lines.Add('|---|---|---|---|---|---|'); $lines.Add($row) }
        else { $lines.Insert($last + 1, $row) }
    }
    $lines | Set-Content -LiteralPath $path -Encoding utf8NoBOM
}

function Get-RelativeLink([string]$IndexPath, [string]$Root, [string]$Target) {
    $abs = [IO.Path]::GetFullPath((Join-Path $Root $Target))
    return ConvertTo-Fwd ([IO.Path]::GetRelativePath((Split-Path -Parent $IndexPath), $abs))
}

# The Study index rows, keyed by Study id: id, status, machine, report (the [path]
# text of the Report cell, or $null). $null when the index file does not exist.
# Columns come from the header row; cells split on unescaped | (Question escapes its own).
# Read without the project lock: a row being rewritten is at worst reported once.
function Read-StudyIndex($Project) {
    if (-not $Project.Index -or -not (Test-Path -LiteralPath $Project.Index)) { return $null }
    $rows = [ordered]@{}
    $cols = $null
    foreach ($l in (Get-Content -LiteralPath $Project.Index -Encoding utf8)) {
        $t = $l.Trim()
        if (-not $t.StartsWith('|')) { $cols = $null; continue }
        $cells = @(($t.Trim('|') -split '(?<!\\)\|') | ForEach-Object { $_.Trim() })
        if (-not $cols) {
            $cols = @{}
            for ($i = 0; $i -lt $cells.Count; $i++) { $cols[$cells[$i]] = $i }
            if (-not $cols.ContainsKey('Study')) { $cols = $null }
            continue
        }
        if ($cells[0] -match '^:?-+:?$') { continue }
        $get = { param($name) if ($cols.ContainsKey($name) -and $cols[$name] -lt $cells.Count) { $cells[$cols[$name]] } else { '' } }
        $rep = & $get 'Report'
        $id = & $get 'Study'
        if (-not $id) { continue }
        $rows[$id] = [ordered]@{
            id      = $id
            status  = & $get 'Status'
            machine = & $get 'Machine'
            report  = if ($rep -match '^\[([^\]]*)\]') { $Matches[1] } elseif ($rep) { $rep } else { $null }
        }
    }
    return $rows
}

# Index/study.json disagreements: @{ ById = id -> [messages]; Extra = [messages] }.
# Extra: rows of this machine with no study.json. Rows of other machines are skipped
# (their study.json lives on that machine). Both empty without a studies.index.
function Get-IndexMismatches($Project, [object[]]$Studies) {
    $byId = @{}; $extra = [Collections.Generic.List[string]]::new()
    if (-not $Project.Index) { return @{ ById = $byId; Extra = @() } }
    $rows = Read-StudyIndex $Project
    if ($null -eq $rows) { $rows = [ordered]@{} }
    $indexName = ConvertTo-Fwd ([IO.Path]::GetRelativePath($Project.Root, $Project.Index))
    $ids = @{}
    foreach ($s in $Studies) {
        $id = [string]$s.id
        $ids[$id] = $true
        $m = @()
        $row = $rows[$id]
        if (-not $row) { $m += "no row in $indexName" }
        else {
            if ($row.status -ne [string]$s.status) { $m += "status is '$($row.status)' in $indexName, '$($s.status)' in study.json" }
            $want = if ($s.report) { [string]$s.report } else { $null }
            if ($row.report -ne $want) { $m += "report is '$($row.report)' in $indexName, '$want' in study.json" }
        }
        if ($m.Count) { $byId[$id] = $m }
    }
    foreach ($row in $rows.Values) {
        if ($ids.ContainsKey($row.id) -or $row.machine -ine [Environment]::MachineName) { continue }
        $extra.Add("$($row.id): row in $indexName has no study.json under $(ConvertTo-TokenPath (Get-ProjectDir $Project))")
    }
    return @{ ById = $byId; Extra = [string[]]$extra.ToArray() }
}

# Every Study of the project: @{ Dir; Study }, sorted by id.
function Get-ProjectStudies($Project) {
    $out = @()
    foreach ($d in Get-ChildItem -LiteralPath (Get-ProjectDir $Project) -Directory | Sort-Object Name) {
        $sj = Join-Path $d.FullName 'study.json'
        if (Test-Path -LiteralPath $sj) { $out += , @{ Dir = $d.FullName; Study = (Read-JsonFile $sj) } }
    }
    return $out
}

function Save-Study([string]$StudyDir, $Study, $Project) {
    Write-JsonFile (Join-Path $StudyDir 'study.json') $Study
    Update-Index $Project $Study
}

function Lock-Project($Project) { Lock-File (Join-Path (Get-ProjectDir $Project) '.index.lock') }

# Read-modify-write of study.json + its index row under the project lock.
# $Mutate gets the fresh study hashtable and returns $false to skip the write.
function Update-Study([string]$StudyDir, $Project, [scriptblock]$Mutate) {
    $lock = Lock-Project $Project
    try {
        $study = Read-JsonFile (Join-Path $StudyDir 'study.json')
        if ((& $Mutate $study) -ne $false) { Save-Study $StudyDir $study $Project }
        return $study
    } finally { $lock.Dispose() }
}

# ------------------------------------------------------------------ arg parsing
# Splits "<opts> -- <exe> <args>" and parses --flag value / repeated flags / switches.
function Split-Args([object[]]$Raw, [string[]]$Switches, [string[]]$Multi, [bool]$NeedChild) {
    $opts = @{}; $pos = [Collections.Generic.List[string]]::new(); $child = @()
    $i = 0
    while ($i -lt $Raw.Count) {
        $a = [string]$Raw[$i]
        if ($a -eq '--') {
            if ($i + 1 -lt $Raw.Count) { $child = @($Raw[($i + 1)..($Raw.Count - 1)] | ForEach-Object { [string]$_ }) }
            break
        }
        if ($a.StartsWith('--')) {
            $name = $a.Substring(2)
            if ($Switches -contains $name) { $opts[$name] = $true; $i++; continue }
            if ($i + 1 -ge $Raw.Count) { Usage "$a needs a value" }
            $v = [string]$Raw[$i + 1]
            if ($Multi -contains $name) { if (-not $opts.ContainsKey($name)) { $opts[$name] = [Collections.Generic.List[string]]::new() }; $opts[$name].Add($v) }
            else { $opts[$name] = $v }
            $i += 2; continue
        }
        $pos.Add($a); $i++
    }
    if ($NeedChild -and $child.Count -eq 0) { Usage 'give the command after --, e.g. -- sim.exe beam.in --dir {output}' }
    return @{ Opts = $opts; Pos = $pos; Child = $child }
}

function Get-Opt($Opts, [string]$Name, $Default = $null) { if ($Opts.ContainsKey($Name)) { return $Opts[$Name] } else { return $Default } }
function Get-Multi($Opts, [string]$Name) { if ($Opts.ContainsKey($Name)) { return [string[]]$Opts[$Name].ToArray() } else { return [string[]]@() } }

# --project-root, else the cwd's project. For the commands that launch an executable,
# a cwd outside every project (a Study folder, the usual orket working dir) falls back
# to the project above the executable ($Exe, when it names a file).
function Get-ProjectFromOpts($Opts, [string]$Exe = $null) {
    $root = Get-Opt $Opts 'project-root'
    if ($root) { return Get-Project $root }
    $cwd = (Get-Location).Path
    $project = Get-Project $cwd -NoFail
    if ($project) { return $project }
    if ($Exe -and (Test-Path -LiteralPath $Exe -PathType Leaf)) {
        $project = Get-Project (Split-Path -Parent ([IO.Path]::GetFullPath($Exe))) -NoFail
        if ($project) { return $project }
    }
    return Get-Project $cwd
}

# ------------------------------------------------------------------ run plan
# A Run plan is JSON: { order, maxProcesses, cases: [ { case, purpose, runSet, params,
# kernel, mode, reps, estimate } ] }. Approved revisions are <study>/plan/r<N>.json and
# study.json "plan" = { current, revisions: [ { revision, approvedAt, file, cases, runs, changes } ] }.
$PlanCaseKeys = @('case', 'purpose', 'runSet', 'params', 'kernel', 'mode', 'reps', 'estimate')
$PlanKeys = @('schemaVersion', 'order', 'maxProcesses', 'cases')

function Test-WholeNumber($v) {
    if ($v -is [int] -or $v -is [long]) { return $true }
    if ($v -is [double] -or $v -is [decimal]) { return ([math]::Floor($v) -eq $v) }
    return $false
}

# 'sequential' -> 1, 'parallel xN' -> N, anything else -> $null.
function Get-PlanModeWidth($Mode) {
    if ($Mode -isnot [string]) { return $null }
    if ($Mode -ceq 'sequential') { return 1 }
    if ($Mode -cmatch '^parallel x([1-9]\d*)$') { return [int]$Matches[1] }
    return $null
}

# params as one cell: an object -> 'k=v, k=v', a string as is, none -> '-'.
function ConvertTo-PlanParamText($Params) {
    if ($null -eq $Params) { return '-' }
    if ($Params -is [string]) { if ([string]::IsNullOrWhiteSpace($Params)) { return '-' } else { return $Params } }
    if ($Params -is [Collections.IDictionary]) {
        if ($Params.Count -eq 0) { return '-' }
        return (@($Params.Keys | ForEach-Object {
                    $v = $Params[$_]
                    $t = if ($v -is [Collections.IDictionary]) { $v | ConvertTo-Json -Compress -Depth 10 }
                    elseif ($v -is [array]) { @($v) -join ',' } else { [string]$v }
                    "$_=$t"
                }) -join ', ')
    }
    return [string]$Params
}

# Validates a parsed plan. Returns @{ Plan (normalized, ordered); Problems; Warnings }.
function Test-Plan($Raw) {
    $problems = [Collections.Generic.List[string]]::new()
    $warnings = [Collections.Generic.List[string]]::new()
    if ($Raw -isnot [Collections.IDictionary]) { $problems.Add('the plan must be a JSON object { order, maxProcesses, cases }'); return @{ Plan = $null; Problems = $problems; Warnings = $warnings } }
    foreach ($k in $Raw.Keys) { if ($PlanKeys -cnotcontains $k) { $problems.Add("unknown key '$k' (allowed: $($PlanKeys -join ', '))") } }
    $order = $Raw['order']
    if (@('sequential', 'together') -cnotcontains $order) { $problems.Add("order must be 'sequential' or 'together' (got '$order')") }
    $max = $Raw['maxProcesses']
    $maxOk = (Test-WholeNumber $max) -and $max -ge 1
    if (-not $maxOk) { $problems.Add("maxProcesses must be a whole number >= 1 (got '$max')") }
    $cases = @()
    if ($Raw['cases'] -is [array]) { $cases = @($Raw['cases']) }
    elseif ($null -ne $Raw['cases']) { $problems.Add('cases must be an array') }
    if ($cases.Count -eq 0) { $problems.Add('the plan has no cases') }
    $norm = [Collections.Generic.List[object]]::new()
    $seenCase = @{}; $seenSet = @{}
    for ($i = 0; $i -lt $cases.Count; $i++) {
        $c = $cases[$i]
        if ($c -isnot [Collections.IDictionary]) { $problems.Add("case #$($i + 1) must be an object"); continue }
        $label = if ($c['case'] -is [string] -and $c['case']) { "case '$($c['case'])'" } else { "case #$($i + 1)" }
        foreach ($k in $c.Keys) { if ($PlanCaseKeys -cnotcontains $k) { $problems.Add("${label}: unknown key '$k' (allowed: $($PlanCaseKeys -join ', '))") } }
        foreach ($k in 'case', 'purpose', 'runSet', 'kernel', 'estimate') {
            if ($c[$k] -isnot [string] -or [string]::IsNullOrWhiteSpace($c[$k])) { $problems.Add("${label}: $k is required (non-empty text)") }
        }
        foreach ($k in 'case', 'runSet') {
            if ($c[$k] -is [string] -and $c[$k] -and $c[$k] -notmatch $NamePattern) { $problems.Add("${label}: $k '$($c[$k])' must use letters, digits, '.', '_' or '-'") }
        }
        if ($c['case'] -is [string] -and $c['case']) {
            if ($seenCase.ContainsKey($c['case'])) { $problems.Add("${label}: duplicate case name") } else { $seenCase[$c['case']] = $true }
        }
        if ($c['runSet'] -is [string] -and $c['runSet']) {
            if ($seenSet.ContainsKey($c['runSet'])) { $problems.Add("${label}: run set '$($c['runSet'])' is already used by case '$($seenSet[$c['runSet']])' (one run set per case)") }
            else { $seenSet[$c['runSet']] = $c['case'] }
        }
        $width = Get-PlanModeWidth $c['mode']
        if ($null -eq $width) { $problems.Add("${label}: mode must be 'sequential' or 'parallel xN' with N >= 1 (got '$($c['mode'])')") }
        elseif ($maxOk -and $width -gt $max) { $problems.Add("${label}: mode '$($c['mode'])' exceeds maxProcesses $max") }
        if (-not ((Test-WholeNumber $c['reps']) -and $c['reps'] -ge 1)) { $problems.Add("${label}: reps must be a whole number >= 1 (got '$($c['reps'])')") }
        $p = $c['params']
        if ($null -ne $p -and $p -isnot [string] -and $p -isnot [Collections.IDictionary]) { $problems.Add("${label}: params must be an object (name: value) or text") }
        if ($c['purpose'] -is [string]) {
            $words = @($c['purpose'].Trim() -split '\s+' | Where-Object { $_ }).Count
            if ($words -gt 8) { $warnings.Add("${label}: purpose has $words words; a few words are enough") }
        }
        $norm.Add([ordered]@{
                case     = $c['case']
                purpose  = $c['purpose']
                runSet   = $c['runSet']
                params   = $p
                kernel   = $c['kernel']
                mode     = $c['mode']
                reps     = if (Test-WholeNumber $c['reps']) { [long]$c['reps'] } else { $c['reps'] }
                estimate = $c['estimate']
            })
    }
    $plan = [ordered]@{
        schemaVersion = $SchemaVersion
        order         = $order
        maxProcesses  = if ($maxOk) { [long]$max } else { $max }
        cases         = @($norm.ToArray())
    }
    return @{ Plan = $plan; Problems = $problems; Warnings = $warnings }
}

function Get-PlanRunCount($Plan) { $n = 0; foreach ($c in @($Plan.cases)) { $n += [long]$c.reps }; return $n }

# Cell text for a Markdown table: no line breaks, '|' escaped.
function ConvertTo-MdCell($v) { ([string]$v -replace '\r?\n', ' ').Replace('|', '\|') }

# The plan as Markdown: Order and Max processes lines, the case table, the total.
function Format-PlanTable($Plan) {
    $lines = [Collections.Generic.List[string]]::new()
    $lines.Add("Order: $($Plan.order)")
    $lines.Add("Max processes: $($Plan.maxProcesses)")
    $lines.Add('')
    $lines.Add('| # | Case | Purpose | Run set | Params | Kernel | Mode | Reps | Est. |')
    $lines.Add('|---|---|---|---|---|---|---|---|---|')
    $i = 0
    foreach ($c in @($Plan.cases)) {
        $i++
        $cells = @($i, $c.case, $c.purpose, $c.runSet, (ConvertTo-PlanParamText $c.params), $c.kernel, $c.mode, $c.reps, $c.estimate) | ForEach-Object { ConvertTo-MdCell $_ }
        $lines.Add('| ' + ($cells -join ' | ') + ' |')
    }
    $lines.Add('')
    $lines.Add("Total: $(Get-PlanRunCount $Plan) runs in $(@($Plan.cases).Count) cases")
    return $lines.ToArray()
}

# What changed from revision $Old to plan $New, one line each.
function Get-PlanChanges($Old, $New) {
    $out = [Collections.Generic.List[string]]::new()
    if ($Old.order -ne $New.order) { $out.Add("order: $($Old.order) -> $($New.order)") }
    if ([long]$Old.maxProcesses -ne [long]$New.maxProcesses) { $out.Add("max processes: $($Old.maxProcesses) -> $($New.maxProcesses)") }
    $oldBy = [ordered]@{}; foreach ($c in @($Old.cases)) { $oldBy[[string]$c.case] = $c }
    $newBy = [ordered]@{}; foreach ($c in @($New.cases)) { $newBy[[string]$c.case] = $c }
    foreach ($k in $oldBy.Keys) { if (-not $newBy.Contains($k)) { $out.Add("case $k removed") } }
    foreach ($k in $newBy.Keys) {
        $n = $newBy[$k]
        if (-not $oldBy.Contains($k)) { $out.Add("case $k added ($($n.reps) reps, run set $($n.runSet))"); continue }
        $o = $oldBy[$k]
        foreach ($f in 'purpose', 'runSet', 'kernel', 'mode', 'reps', 'estimate') {
            if ([string]$o[$f] -cne [string]$n[$f]) { $out.Add("case ${k}: $f $($o[$f]) -> $($n[$f])") }
        }
        $op = ConvertTo-PlanParamText $o.params; $np = ConvertTo-PlanParamText $n.params
        if ($op -cne $np) { $out.Add("case ${k}: params $op -> $np") }
    }
    if ($out.Count -eq 0) {
        $oNames = @($oldBy.Keys) -join ','; $nNames = @($newBy.Keys) -join ','
        if ($oNames -cne $nNames) { $out.Add('case order changed') }
    }
    return $out.ToArray()
}

function ConvertTo-PlanJson($Plan) { $Plan | ConvertTo-Json -Depth 20 -Compress }

# The current approved revision of a Study: @{ Revision; Record; Plan } or $null.
function Get-CurrentPlan([string]$StudyDir, $Study) {
    if (-not $Study.plan -or -not $Study.plan.current) { return $null }
    $n = [int]$Study.plan.current
    $rec = @($Study.plan.revisions | Where-Object { [int]$_.revision -eq $n }) | Select-Object -First 1
    $file = Join-Path $StudyDir ("plan/r$n.json")
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { Fail "study.json names plan r$n but $(ConvertTo-TokenPath $file) is missing." }
    return @{ Revision = $n; Record = $rec; Plan = (Read-JsonFile $file) }
}

# ------------------------------------------------------------------ commands
function Invoke-New([object[]]$Raw) {
    $p = Split-Args $Raw @() @() $false
    if ($p.Pos.Count -ne 1) { Usage 'g4-study.ps1 new <slug> --question "<text>" [--session <id>] [--report <path>]' }
    $slug = $p.Pos[0]
    Test-Name $slug 'slug'
    $question = Get-Opt $p.Opts 'question'
    if ([string]::IsNullOrWhiteSpace($question)) { Usage '--question "<the scientific question>" is required' }
    $project = Get-ProjectFromOpts $p.Opts
    $id = if ($slug -match '^\d{4}-\d{2}-\d{2}__') { $slug } else { (Get-Date -Format 'yyyy-MM-dd') + "__$slug" }
    $dir = Join-Path (Get-ProjectDir $project) $id
    $lock = Lock-Project $project
    try {
        if (Test-Path -LiteralPath $dir) { Fail "study $id already exists: $(ConvertTo-TokenPath $dir)" }
        New-Item -ItemType Directory -Path (Join-Path $dir 'runs') -Force | Out-Null
        $study = [ordered]@{
            schemaVersion = $SchemaVersion
            id            = $id
            project       = $project.Name
            question      = $question
            status        = 'planned'
            created       = Get-UtcNow
            machine       = [Environment]::MachineName
            dataPath      = ConvertTo-TokenPath $dir
            gpsSession    = Get-Opt $p.Opts 'session'
            report        = Get-Opt $p.Opts 'report'
            legacy        = $false
            history       = @([ordered]@{ at = Get-UtcNow; status = 'planned' })
        }
        @(
            "# $id", '',
            "**Question:** $question", '',
            "Project: $($project.Name). Created $($study.created) on $($study.machine).",
            'Runs are in `runs/<runSet>/<runId>/` (each with `stamp.json`), analyses in `analysis/<name>/`.',
            'Machine-written by g4-study.ps1; add free notes below.', '',
            '## Notes', ''
        ) | Set-Content -LiteralPath (Join-Path $dir 'README.md') -Encoding utf8NoBOM
        Save-Study $dir $study $project
    } finally { $lock.Dispose() }
    Write-Output "Study created: $id"
    Write-Output "Data: $(ConvertTo-TokenPath $dir)"
    if ($project.Index) { Write-Output "Index: $(ConvertTo-Fwd ([IO.Path]::GetRelativePath($project.Root, $project.Index))) (commit it)" }
    return 0
}

# Prepares one run or analysis under the Study lock: run id, --rerun set-aside, inputs,
# Binary snapshot and the first stamp (status $Status). Returns
# @{ Stamp; StampPath; LaunchPath; ChildArgs; RunDir; RunId }. $Child is the command
# (exe + argument template); $RunId forces the id; $CwdIsRunDir records the run
# directory as the working directory (orket launches the job there) and rewrites the
# arguments that name an input file to its copy in input/.
function New-RunRecord($p, $project, [string]$studyDir, $studyJson, [string]$Kind, [string]$group, [string[]]$Child, [string]$RunId, [string]$Status, [bool]$CwdIsRunDir) {
    $studyId = $studyJson.id
    $exePath = Resolve-Exe $Child[0]
    $targetPath = $null
    $targetOpt = Get-Opt $p.Opts 'target'
    if ($targetOpt) {
        if ($Kind -ne 'run') { Usage '--target is only for run' }
        if (-not (Test-Path -LiteralPath $targetOpt -PathType Leaf)) { Fail "target '$targetOpt' not found (give the file path)." }
        $targetPath = [IO.Path]::GetFullPath($targetOpt)
    }
    # The Geant4 and input lookups start from the target's folder when there is one.
    $lookupExe = if ($targetPath) { $targetPath } else { $exePath }
    # The Geant4 policy is checked before anything is written, so a refusal leaves nothing.
    $allowUnmarked = [bool](Get-Opt $p.Opts 'allow-unmarked' $false)
    if ($allowUnmarked -and $Kind -ne 'run') { Usage '--allow-unmarked is only for run' }
    $g4 = Get-Geant4Info $lookupExe
    Test-Geant4Policy $g4 $Kind $allowUnmarked $lookupExe
    Test-ScratchPaths @((ConvertTo-TokenPath $exePath), (ConvertTo-TokenPath $targetPath), $(if ($g4) { $g4.installDir }))
    $templateArgs = @($Child | Select-Object -Skip 1)
    $usesOutput = ($templateArgs -join ' ').Contains('{output}')
    if (-not $usesOutput) { Write-Warning 'no {output} in the arguments: the output may not land in the run directory.' }

    # Start-up under the Study lock: run-id allocation, --rerun set-aside, the
    # bin/ snapshot and the running stamp, so concurrent starts never collide.
    $lock = Lock-File (Join-Path $studyDir '.lock')
    try {
        if ($Kind -eq 'run') {
            $setDir = Join-Path (Join-Path $studyDir 'runs') $group
            $runId = if ($RunId) { $RunId } else { Get-Opt $p.Opts 'id' }
            if (-not $runId) { $runId = Get-NextRunId $setDir }
            Test-Name $runId 'run id'
            $runDir = Join-Path $setDir $runId
        } else {
            $runId = $group
            $runDir = Join-Path (Join-Path $studyDir 'analysis') $group
        }

        if (Test-Path -LiteralPath $runDir) {
            $prevStatus = 'incomplete'
            $prevStamp = Join-Path $runDir 'stamp.json'
            if (Test-Path -LiteralPath $prevStamp) { try { $prevStatus = (Read-JsonFile $prevStamp).status } catch { } }
            if ($prevStatus -eq 'succeeded' -and $Kind -eq 'run') { Fail "run $group/$runId already succeeded: $(ConvertTo-TokenPath $runDir). Pick another --id." }
            if ($prevStatus -eq 'submitted') { Fail "run $group/$runId is submitted to orket and may still be running: complete it with g4-study sync (or cancel its orket job, then sync) before --rerun." }
            if (-not (Get-Opt $p.Opts 'rerun' $false)) { Fail "$(ConvertTo-TokenPath $runDir) exists (status $prevStatus): pass --rerun to keep it as a previous attempt and run again." }
            $aside = "$runDir.prev-" + [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssZ')
            Move-Item -LiteralPath $runDir -Destination $aside
            Write-Warning "previous attempt kept as $(ConvertTo-TokenPath $aside)"
        }
        New-Item -ItemType Directory -Path (Join-Path $runDir 'output') -Force | Out-Null
        $outDir = Join-Path $runDir 'output'
        $childArgs = @($templateArgs | ForEach-Object { $_.Replace('{output}', $outDir).Replace('{run}', $runDir).Replace('{rep}', $runId) })

        # Inputs are looked up per run: {run} and {rep} are filled in ({output} is not an input).
        $inputArgs = [string[]]@($templateArgs | ForEach-Object { $_.Replace('{run}', $runDir).Replace('{rep}', $runId) })
        $copies = @{}
        $inputs = Copy-Inputs $inputArgs (Get-Multi $p.Opts 'input') $lookupExe $runDir $copies
        # The run dir is the job's working directory, where the contained job reads its
        # input/ copies (ADR 0006): the arguments name those copies. argsTemplate keeps
        # what was given.
        if ($CwdIsRunDir) { $childArgs = Convert-InputArgs $childArgs $copies }
        # A Submitted run carries the Geant4 DLLs in the snapshot the Geant4 program runs
        # from: the target's when there is one (ADR 0005).
        $g4Bin = if ($Status -eq 'submitted' -and $g4) { Find-G4BinDir $lookupExe } else { $null }
        # run launches the Binary snapshot (ADR 0003); analyze runs the tool in place.
        $exeInfo = Get-ExeInfo $exePath $project $studyDir ($Kind -eq 'run') $(if (-not $targetPath) { $g4Bin })
        $launchPath = $exePath
        $exeInfo.ranFrom = 'path'
        if ($Kind -eq 'run') {
            $launchPath = Join-Path (Join-Path $studyDir $exeInfo.snapshot) $exeInfo.name
            $exeInfo.ranFrom = 'snapshot'
        }
        $targetInfo = $null
        if ($targetPath) {
            $targetInfo = Get-ExeInfo $targetPath $project $studyDir $true $g4Bin
            $targetInfo.ranFrom = 'snapshot'
            $targetSnap = Join-Path (Join-Path $studyDir $targetInfo.snapshot) $targetInfo.name
            $conv = Convert-TargetArgs $childArgs $targetPath $targetSnap
            $childArgs = $conv.Args
            if ($conv.Hits -eq 0) { Write-Warning "--target $targetOpt is not named in any argument: the launcher may run the original, not the snapshot." }
        }
        $stamp = [ordered]@{
            schemaVersion = $SchemaVersion
            kind          = $Kind
            study         = $studyId
            project       = $project.Name
            runSet        = if ($Kind -eq 'run') { $group } else { $null }
            runId         = $runId
            analysis      = if ($Kind -eq 'analysis') { [ordered]@{ name = $group; fromRunSets = @(Get-Multi $p.Opts 'from') } } else { $null }
            status        = $Status
            reconstructed = $false
            runDir        = ConvertTo-TokenPath $runDir
            cwd           = ConvertTo-TokenPath $(if ($CwdIsRunDir) { $runDir } else { (Get-Location).Path })
            commandLine   = @(@(ConvertTo-TokenPath $launchPath) +@($childArgs | ForEach-Object { ConvertTo-TokenText $_ }))
            argsTemplate  = $templateArgs
            seeds         = ConvertTo-Map (Get-Multi $p.Opts 'seed') '--seed'
            params        = ConvertTo-Map (Get-Multi $p.Opts 'param') '--param'
            inputs        = $inputs
            executable    = $exeInfo
            target        = $targetInfo
            git           = Get-GitInfo $project.Root $runDir
            geant4        = $g4
            allowUnmarked = $allowUnmarked
            machine       = Get-MachineInfo
            start         = $null
            end           = $null
            exitCode      = $null
            wallTime_s    = $null
            peakWorkingSet_MB = $null
            launchError   = $null
            wrapper       = [ordered]@{ script = ConvertTo-TokenPath $PSCommandPath; sha256 = Get-FileSha256 $PSCommandPath }
        }
        $stampPath = Join-Path $runDir 'stamp.json'
        $stamp.start = Get-UtcNow
        Write-JsonFile $stampPath $stamp

        if ($Kind -eq 'run') {
            [void](Update-Study $studyDir $project {
                    param($s)
                    if ($s.status -ne 'planned') { return $false }
                    $s.status = 'running'
                    $s.history = @($s.history) + @([ordered]@{ at = Get-UtcNow; status = 'running' })
                })
        }
    } finally { $lock.Dispose() }
    return @{ Stamp = $stamp; StampPath = $stampPath; LaunchPath = $launchPath; ChildArgs = $childArgs; RunDir = $runDir; RunId = $runId }
}

# A Study run should follow the approved Run plan; outside it the run only warns.
function Test-RunSetInPlan([string]$StudyDir, $StudyJson, [string]$RunSet) {
    $curPlan = Get-CurrentPlan $StudyDir $StudyJson
    if (-not $curPlan) { Write-Warning "Study $($StudyJson.id) has no approved Run plan (g4-study plan)" }
    elseif (@($curPlan.Plan.cases | ForEach-Object { [string]$_.runSet }) -cnotcontains $RunSet) {
        Write-Warning "run set $RunSet is in no case of plan r$($curPlan.Revision)"
    }
}

function Invoke-Run([object[]]$Raw, [string]$Kind) {
    $p = Split-Args $Raw @('rerun', 'quiet', 'allow-unmarked') @('seed', 'param', 'input', 'from') $true
    if ($Kind -eq 'run' -and $p.Pos.Count -ne 2) { Usage 'g4-study.ps1 run <study> <runSet> [--id <runId>] [--target <file>] [--allow-unmarked] [--seed k=v]... -- <exe> <args...>' }
    if ($Kind -eq 'analysis' -and $p.Pos.Count -ne 2) { Usage 'g4-study.ps1 analyze <study> <name> [--from <runSet>]... -- <exe> <args...>' }
    $project = Get-ProjectFromOpts $p.Opts $(if ($p.Child.Count) { $p.Child[0] })
    $studyDir = Resolve-Study $project $p.Pos[0]
    $studyJson = Read-JsonFile (Join-Path $studyDir 'study.json')
    $studyId = $studyJson.id
    $group = $p.Pos[1]
    Test-Name $group $(if ($Kind -eq 'run') { 'run set' } else { 'analysis name' })
    if ($Kind -eq 'run') { Test-RunSetInPlan $studyDir $studyJson $group }
    $rec = New-RunRecord $p $project $studyDir $studyJson $Kind $group $p.Child $null 'running' $false
    $stamp = $rec.Stamp; $stampPath = $rec.StampPath; $runDir = $rec.RunDir; $runId = $rec.RunId
    $launchPath = $rec.LaunchPath; $childArgs = $rec.ChildArgs

    $quiet = [bool](Get-Opt $p.Opts 'quiet' $false)
    $r = Invoke-Child $launchPath $childArgs (Join-Path $runDir 'stdout.log') $quiet
    $stamp.start = $r.start
    $stamp.end = $r.end
    $stamp.exitCode = $r.exitCode
    $stamp.wallTime_s = $r.wall
    $stamp.peakWorkingSet_MB = $r.peakMB
    if ($r.ContainsKey('launchError') -and $r.launchError) { $stamp.launchError = $r.launchError; $stamp.status = 'failed' }
    else { $stamp.status = if ($r.exitCode -eq 0) { 'succeeded' } else { 'failed' } }
    Write-JsonFile $stampPath $stamp
    [Console]::Error.WriteLine("g4-study: $Kind $group/$runId $($stamp.status) (exit $($stamp.exitCode), $($stamp.wallTime_s) s, peak $(if ($null -ne $stamp.peakWorkingSet_MB) { "$($stamp.peakWorkingSet_MB) MB" } else { 'n/a' })) -> $(ConvertTo-TokenPath $runDir)")
    if ($stamp.launchError) { [Console]::Error.WriteLine("g4-study: launch error: $($stamp.launchError)"); return 1 }
    return [int]$r.exitCode
}

function Get-RunSummary([string]$StudyDir) {
    $sets = [ordered]@{}
    $runsDir = Join-Path $StudyDir 'runs'
    if (Test-Path -LiteralPath $runsDir) {
        foreach ($set in Get-ChildItem -LiteralPath $runsDir -Directory | Sort-Object Name) {
            $c = [ordered]@{ succeeded = 0; failed = 0; running = 0; incomplete = 0; reconstructed = 0 }
            foreach ($run in Get-ChildItem -LiteralPath $set.FullName -Directory | Where-Object { $_.Name -notmatch '\.prev-' -and $_.Name -notmatch '\.tmp$' }) {
                $sp = Join-Path $run.FullName 'stamp.json'
                $st = 'incomplete'
                if (Test-Path -LiteralPath $sp) { try { $s = Read-JsonFile $sp; $st = $s.status; if ($s.reconstructed) { $c['reconstructed']++ } } catch { } }
                if (-not $c.Contains($st)) { $c[$st] = 0 }
                $c[$st]++
            }
            # A run set recorded only as a reconstructed stamp at its root (legacy studies).
            $setStamp = Join-Path $set.FullName 'stamp.json'
            if (Test-Path -LiteralPath $setStamp) { try { $s = Read-JsonFile $setStamp; if ($s.reconstructed) { $c['reconstructed']++ } } catch { } }
            $sets[$set.Name] = $c
        }
    }
    return $sets
}

# Case state of one Plan case (derived, never stored): ran when every repetition
# succeeded (analyzed once an analysis read its run set), submitted while runs wait in
# orket or still run, failed when a run failed and none is pending, else planned.
function Get-CaseState($C, [bool]$IsAnalyzed) {
    if ($C.succeeded -ge $C.reps) { if ($IsAnalyzed) { return 'analyzed' } else { return 'ran' } }
    if ($C.submitted + $C.running -gt 0) { return 'submitted' }
    if ($C.failed + $C.incomplete -gt 0) { return 'failed' }
    return 'planned'
}

# Run sets named in --from by a succeeded analysis of the Study: @{ runSet = $true }.
function Get-AnalyzedSets([string]$StudyDir) {
    $out = @{}
    $aDir = Join-Path $StudyDir 'analysis'
    if (-not (Test-Path -LiteralPath $aDir)) { return $out }
    foreach ($a in Get-ChildItem -LiteralPath $aDir -Directory | Where-Object { $_.Name -notmatch '\.prev-' }) {
        $sp = Join-Path $a.FullName 'stamp.json'
        if (-not (Test-Path -LiteralPath $sp)) { continue }
        try { $s = Read-JsonFile $sp } catch { continue }
        if ($s.status -ne 'succeeded' -or -not $s.analysis) { continue }
        foreach ($f in @($s.analysis.fromRunSets)) { if ($f) { $out[[string]$f] = $true } }
    }
    return $out
}

# Number of stamps still in status submitted (waiting for g4-study sync).
function Get-WaitingForSync($Sets) {
    $n = 0
    foreach ($c in $Sets.Values) { if ($c.Contains('submitted')) { $n += [long]$c['submitted'] } }
    return $n
}

# Rewrites the Case state block of the Study README (between its markers, placed
# before '## Notes'); free notes are kept.
function Update-ReadmeCases([string]$StudyDir, $Study) {
    $readme = Join-Path $StudyDir 'README.md'
    $cur = Get-CurrentPlan $StudyDir $Study
    if (-not $cur -or -not (Test-Path -LiteralPath $readme)) { return }
    $sets = Get-RunSummary $StudyDir
    $prog = Get-PlanProgress $cur.Plan $sets (Get-AnalyzedSets $StudyDir)
    $begin = '<!-- g4-study:cases -->'; $end = '<!-- /g4-study:cases -->'
    $block = [Collections.Generic.List[string]]::new()
    $block.Add($begin)
    $block.Add("## Cases (plan r$($cur.Revision))"); $block.Add('')
    $block.Add("Updated $(Get-UtcNow) by g4-study.ps1; $(Get-WaitingForSync $sets) run(s) waiting for sync.")
    $block.Add('')
    $block.Add('| Case | Run set | State | Succeeded | Submitted | Failed | Reps |')
    $block.Add('|---|---|---|---|---|---|---|')
    foreach ($c in $prog.Cases) {
        $cells = @($c.case, $c.runSet, $c.state, $c.succeeded, ($c.submitted + $c.running), $c.failed, $c.reps) | ForEach-Object { ConvertTo-MdCell $_ }
        $block.Add('| ' + ($cells -join ' | ') + ' |')
    }
    $block.Add($end)
    $text = @(Get-Content -LiteralPath $readme -Encoding utf8)
    $b = [array]::IndexOf($text, $begin); $e = [array]::IndexOf($text, $end)
    if ($b -ge 0 -and $e -gt $b) {
        $before = if ($b -gt 0) { @($text[0..($b - 1)]) } else { @() }
        $after = if ($e -lt $text.Count - 1) { @($text[($e + 1)..($text.Count - 1)]) } else { @() }
        $new = $before + @($block) + $after
    } else {
        $at = [array]::IndexOf($text, '## Notes')
        $new = if ($at -gt 0) { @($text[0..($at - 1)]) + @($block) + @('') + @($text[$at..($text.Count - 1)]) } else { @($text) + @('') + @($block) }
    }
    $new | Set-Content -LiteralPath $readme -Encoding utf8NoBOM
}

# Progress of each Plan case from the run-set counts of Get-RunSummary:
# @{ Cases = [ { case, runSet, reps, succeeded, failed, running, incomplete, submitted, state } ];
# Unplanned = [ run sets in no case ] }. $Analyzed (from Get-AnalyzedSets) marks the run
# sets an analysis read.
function Get-PlanProgress($Plan, $Sets, $Analyzed = @{}) {
    $cases = [Collections.Generic.List[object]]::new()
    $planned = @{}
    foreach ($c in @($Plan.cases)) {
        $set = [string]$c.runSet
        $planned[$set] = $true
        $n = if ($Sets.Contains($set)) { $Sets[$set] } else { $null }
        $count = { param($k) if ($n -and $n.Contains($k)) { [long]$n[$k] } else { [long]0 } }
        $cases.Add([ordered]@{
                case       = [string]$c.case
                runSet     = $set
                reps       = [long]$c.reps
                succeeded  = & $count 'succeeded'
                failed     = & $count 'failed'
                running    = & $count 'running'
                incomplete = & $count 'incomplete'
                submitted  = & $count 'submitted'
                state      = $null
            })
        $x = $cases[$cases.Count - 1]
        $x.failed += & $count 'submit-failed'
        $x.state = Get-CaseState $x ($Analyzed.ContainsKey($set))
    }
    $unplanned = @($Sets.Keys | Where-Object { -not $planned.ContainsKey([string]$_) } | ForEach-Object { [string]$_ })
    return @{ Cases = $cases.ToArray(); Unplanned = $unplanned }
}

function Invoke-Status([object[]]$Raw) {
    $p = Split-Args $Raw @('json') @() $false
    $project = Get-ProjectFromOpts $p.Opts
    $projDir = Get-ProjectDir $project
    $json = [bool](Get-Opt $p.Opts 'json' $false)
    if ($p.Pos.Count -ge 1) {
        $dir = Resolve-Study $project $p.Pos[0]
        $study = Read-JsonFile (Join-Path $dir 'study.json')
        $mism = Get-IndexMismatches $project @(, $study)
        $mm = if ($mism.ById.ContainsKey([string]$study.id)) { @($mism.ById[[string]$study.id]) } else { @() }
        $sets = Get-RunSummary $dir
        $analyses = @()
        $aDir = Join-Path $dir 'analysis'
        if (Test-Path -LiteralPath $aDir) { $analyses = @(Get-ChildItem -LiteralPath $aDir -Directory | Where-Object { $_.Name -notmatch '\.prev-' } | ForEach-Object { $_.Name }) }
        $cur = Get-CurrentPlan $dir $study
        $prog = if ($cur) { Get-PlanProgress $cur.Plan $sets (Get-AnalyzedSets $dir) } else { $null }
        $waiting = Get-WaitingForSync $sets
        if ($json) {
            $planJson = $null
            if ($cur) {
                $planJson = [ordered]@{
                    revision     = $cur.Revision
                    approvedAt   = if ($cur.Record) { ConvertTo-UtcText $cur.Record.approvedAt } else { $null }
                    order        = $cur.Plan.order
                    maxProcesses = $cur.Plan.maxProcesses
                    cases        = @($prog.Cases)
                    unplanned    = @($prog.Unplanned)
                }
            }
            [ordered]@{ study = $study; runSets = $sets; analyses = $analyses; indexMismatch = @($mm); plan = $planJson; waitingForSync = $waiting } | ConvertTo-Json -Depth 20
            return 0
        }
        Write-Output "$($study.id)  [$($study.status)]$(if ($study.legacy) { '  legacy' })$(if ($mm.Count) { '  INDEX MISMATCH: ' + ($mm -join '; ') })"
        Write-Output "  question: $($study.question)"
        Write-Output "  data:     $($study.dataPath)"
        if ($study.report) { Write-Output "  report:   $($study.report)" }
        if ($study.gpsSession) { Write-Output "  session:  $($study.gpsSession)" }
        if ($cur) {
            $approved = if ($cur.Record) { ConvertTo-UtcText $cur.Record.approvedAt } else { 'unknown' }
            Write-Output "  plan r$($cur.Revision) (approved $approved): $($cur.Plan.order), max $($cur.Plan.maxProcesses) processes"
            foreach ($c in $prog.Cases) {
                $parts = @("$($c.succeeded)/$($c.reps) ok")
                foreach ($k in 'submitted', 'running', 'failed', 'incomplete') { if ($c[$k] -gt 0) { $parts += "$($c[$k]) $k" } }
                Write-Output "  $($c.case) [$($c.runSet)] $($c.state): $($parts -join ', ')"
            }
            foreach ($u in $prog.Unplanned) { Write-Output "  unplanned: runs/$u" }
        }
        foreach ($k in $sets.Keys) {
            $c = $sets[$k]
            $parts = @($c.Keys | Where-Object { $c[$_] -gt 0 } | ForEach-Object { "$_ $($c[$_])" })
            Write-Output ("  runs/{0}: {1}" -f $k, $(if ($parts) { $parts -join ', ' } else { 'empty' }))
        }
        foreach ($a in $analyses) { Write-Output "  analysis/$a" }
        if ($waiting -gt 0) { Write-Output "  $waiting run(s) waiting for sync (g4-study sync $($study.id), when the user asks)" }
        return 0
    }
    $all = @(Get-ProjectStudies $project)
    $mism = Get-IndexMismatches $project @($all | ForEach-Object { $_.Study })
    $rows = @()
    foreach ($e in $all) {
        $s = $e.Study
        $sets = Get-RunSummary $e.Dir
        $ok = 0; $bad = 0
        foreach ($c in $sets.Values) { $ok += $c.succeeded; $bad += $c.failed + $c.incomplete }
        $mm = if ($mism.ById.ContainsKey([string]$s.id)) { @($mism.ById[[string]$s.id]) } else { @() }
        $rows += [ordered]@{ id = $s.id; status = $s.status; legacy = [bool]$s.legacy; runSets = $sets.Count; succeeded = $ok; failed = $bad; question = $s.question; indexMismatch = @($mm) }
    }
    # An index row of this machine with no study.json: an entry with indexOnly = true.
    foreach ($x in $mism.Extra) { $rows += [ordered]@{ id = ($x -split ':', 2)[0]; indexOnly = $true; indexMismatch = @($x) } }
    if ($json) { ConvertTo-Json -InputObject @($rows) -Depth 10; return 0 }
    if ($rows.Count -eq 0) { Write-Output "No studies for $($project.Name) under $(ConvertTo-TokenPath $projDir)."; return 0 }
    foreach ($r in $rows) {
        if ($r.indexOnly) { Write-Output "INDEX MISMATCH: $($r.indexMismatch[0])"; continue }
        $line = "{0}  [{1}]{2}  sets {3}, runs ok {4}, failed {5}  - {6}" -f $r.id, $r.status, $(if ($r.legacy) { ' legacy' } else { '' }), $r.runSets, $r.succeeded, $r.failed, $r.question
        if ($r.indexMismatch.Count) { $line += '  INDEX MISMATCH: ' + ($r.indexMismatch -join '; ') }
        Write-Output $line
    }
    return 0
}

# Exit 1 when the Study index and the study.json files disagree (for example an index
# edited by hand instead of through close), 0 when they agree or there is no index.
function Invoke-Check([object[]]$Raw) {
    $p = Split-Args $Raw @() @() $false
    $project = Get-ProjectFromOpts $p.Opts
    if (-not $project.Index) { Write-Output "No studies.index in .claude/.claude-project.json: nothing to check."; return 0 }
    $all = @(Get-ProjectStudies $project)
    $mism = Get-IndexMismatches $project @($all | ForEach-Object { $_.Study })
    $lines = @()
    foreach ($e in $all) {
        $id = [string]$e.Study.id
        if ($mism.ById.ContainsKey($id)) { foreach ($m in $mism.ById[$id]) { $lines += "${id}: $m" } }
    }
    $lines += @($mism.Extra)
    if ($lines.Count -eq 0) { Write-Output "index consistent ($($all.Count) studies)"; return 0 }
    foreach ($l in $lines) { Write-Output "INDEX MISMATCH: $l" }
    [Console]::Error.WriteLine("g4-study: $($lines.Count) index mismatch(es). Repair with 'g4-study.ps1 close <study> --status <status> [--report <path>]', not by hand; remove a stale row by hand.")
    return 1
}

# Seconds as short text: '42.0 s', '3.5 min', '1.25 h'.
function Format-Seconds([double]$s) {
    $c = [Globalization.CultureInfo]::InvariantCulture
    if ($s -lt 60) { return $s.ToString('0.0', $c) + ' s' }
    if ($s -lt 3600) { return ($s / 60).ToString('0.0', $c) + ' min' }
    return ($s / 3600).ToString('0.00', $c) + ' h'
}

# The stamps of the succeeded runs of one run set (previous attempts left out).
function Get-SucceededStamps([string]$StudyDir, [string]$Set) {
    $setDir = Join-Path (Join-Path $StudyDir 'runs') $Set
    if (-not (Test-Path -LiteralPath $setDir)) { return }
    foreach ($run in Get-ChildItem -LiteralPath $setDir -Directory | Where-Object { $_.Name -notmatch '\.prev-' -and $_.Name -notmatch '\.tmp$' } | Sort-Object Name) {
        $sp = Join-Path $run.FullName 'stamp.json'
        if (-not (Test-Path -LiteralPath $sp)) { continue }
        try { $s = Read-JsonFile $sp } catch { continue }
        if ($s.status -eq 'succeeded') { $s }
    }
}

# The Plan report of a Study (Markdown lines): plan table, outcome per case, revision
# history and unplanned runs.
function Get-PlanReport([string]$StudyDir, $Study, $Cur) {
    $sets = Get-RunSummary $StudyDir
    $prog = Get-PlanProgress $Cur.Plan $sets (Get-AnalyzedSets $StudyDir)
    $byCase = @{}; foreach ($c in @($Cur.Plan.cases)) { $byCase[[string]$c.case] = $c }
    $md = [Collections.Generic.List[string]]::new()
    $md.Add("# Plan report: $($Study.id)"); $md.Add('')
    $md.Add("**Question:** $($Study.question)"); $md.Add('')
    $md.Add("Status: $($Study.status). Written $(Get-UtcNow) by g4-study.ps1 close; written again by each close.")
    $md.Add('')
    $md.Add("## Plan (r$($Cur.Revision))"); $md.Add('')
    foreach ($line in @(Format-PlanTable $Cur.Plan)) { $md.Add($line) }
    $md.Add('')
    $md.Add('## Outcome'); $md.Add('')
    $md.Add('| Case | Reps | Succeeded | Failed | Missing | Wall total | Wall mean | Est. | Patch set |')
    $md.Add('|---|---|---|---|---|---|---|---|---|')
    foreach ($c in $prog.Cases) {
        $stamps = @(Get-SucceededStamps $StudyDir $c.runSet)
        $walls = @($stamps | Where-Object { $null -ne $_.wallTime_s } | ForEach-Object { [double]$_.wallTime_s })
        $total = 0.0; foreach ($w in $walls) { $total += $w }
        $wTotal = if ($walls.Count) { Format-Seconds $total } else { '-' }
        $wMean = if ($walls.Count) { Format-Seconds ($total / $walls.Count) } else { '-' }
        $patch = @($stamps | ForEach-Object {
                if (-not $_.geant4) { 'no Geant4' }
                elseif (-not $_.geant4.marker) { 'unmarked' }
                elseif ($_.geant4.marker.patchSet) { [string]$_.geant4.marker.patchSet }
                else { 'pristine' }
            } | Select-Object -Unique)
        $patchText = if ($patch.Count) { $patch -join ', ' } else { '-' }
        $missing = [math]::Max(0, $c.reps - $c.succeeded)
        $cells = @($c.case, $c.reps, $c.succeeded, $c.failed, $missing, $wTotal, $wMean, $byCase[$c.case].estimate, $patchText) | ForEach-Object { ConvertTo-MdCell $_ }
        $md.Add('| ' + ($cells -join ' | ') + ' |')
    }
    $md.Add('')
    $md.Add('## Revision history'); $md.Add('')
    $md.Add('| Rev | Approved | Cases | Runs | Changes |')
    $md.Add('|---|---|---|---|---|')
    foreach ($r in @($Study.plan.revisions)) {
        $ch = @($r.changes)
        $chText = if ($ch.Count) { $ch -join '; ' } elseif ([int]$r.revision -eq 1) { 'first revision' } else { '-' }
        $cells = @("r$($r.revision)", (ConvertTo-UtcText $r.approvedAt), $r.cases, $r.runs, $chText) | ForEach-Object { ConvertTo-MdCell $_ }
        $md.Add('| ' + ($cells -join ' | ') + ' |')
    }
    $md.Add('')
    $md.Add('## Unplanned runs'); $md.Add('')
    if (@($prog.Unplanned).Count -eq 0) { $md.Add('none') }
    foreach ($u in $prog.Unplanned) {
        $n = $sets[$u]
        $parts = @($n.Keys | Where-Object { $n[$_] -gt 0 } | ForEach-Object { "$_ $($n[$_])" })
        $md.Add("- runs/${u}: $(if ($parts) { $parts -join ', ' } else { 'empty' })")
    }
    return $md.ToArray()
}

# Writes <study>/plan-report.md (an old one is moved to .bak.<time>) and links it once
# from the Study README. Returns the report path.
function Write-PlanReport([string]$StudyDir, $Study, $Cur) {
    $path = Join-Path $StudyDir 'plan-report.md'
    $lines = Get-PlanReport $StudyDir $Study $Cur
    if (Test-Path -LiteralPath $path) {
        $bak = "$path.bak." + [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssZ')
        $n = 1; $base = $bak
        while (Test-Path -LiteralPath $bak) { $n++; $bak = "$base-$n" }
        Move-Item -LiteralPath $path -Destination $bak
        Write-Output "Previous plan report kept as $(ConvertTo-TokenPath $bak)"
    }
    $lines | Set-Content -LiteralPath $path -Encoding utf8NoBOM
    $readme = Join-Path $StudyDir 'README.md'
    $link = 'Plan report: [plan-report.md](plan-report.md)'
    if (Test-Path -LiteralPath $readme) {
        $text = @(Get-Content -LiteralPath $readme -Encoding utf8)
        if (-not ($text -contains $link)) {
            # Before the free notes when the README has them, else at the end.
            $at = [array]::IndexOf($text, '## Notes')
            $new = if ($at -gt 0) { @($text[0..($at - 1)]) + @($link, '') + @($text[$at..($text.Count - 1)]) } else { @($text) + @('', $link) }
            $new | Set-Content -LiteralPath $readme -Encoding utf8NoBOM
        }
    }
    Write-Output "Plan report: $(ConvertTo-TokenPath $path)"
}

function Invoke-Close([object[]]$Raw) {
    $p = Split-Args $Raw @() @() $false
    if ($p.Pos.Count -ne 1) { Usage 'g4-study.ps1 close <study> --status done|abandoned' }
    $status = Get-Opt $p.Opts 'status' 'done'
    if (@('done', 'abandoned', 'running', 'planned') -notcontains $status) { Usage "--status must be done, abandoned, running or planned (got '$status')" }
    $project = Get-ProjectFromOpts $p.Opts
    $dir = Resolve-Study $project $p.Pos[0]
    $report = Get-Opt $p.Opts 'report'
    $study = Update-Study $dir $project {
        param($s)
        $s.status = $status
        $s.history = @($s.history) + @([ordered]@{ at = Get-UtcNow; status = $status })
        if ($report) { $s.report = $report }
    }
    Write-Output "Study $($study.id): $status"
    $cur = Get-CurrentPlan $dir $study
    if ($cur) { Write-PlanReport $dir $study $cur }
    return 0
}

# Validate a Run plan, show it as a table and, without --dry-run, save it as the next
# revision. Save only a plan the user approved.
function Invoke-Plan([object[]]$Raw) {
    $p = Split-Args $Raw @('dry-run') @() $false
    $file = Get-Opt $p.Opts 'file'
    if ($p.Pos.Count -ne 1 -or -not $file) { Usage 'g4-study.ps1 plan <study> --file <plan.json> [--dry-run]' }
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { Fail "plan file '$file' not found." }
    $project = Get-ProjectFromOpts $p.Opts
    $dir = Resolve-Study $project $p.Pos[0]
    # Not $raw: PowerShell names ignore case, so it would be the [object[]] parameter $Raw.
    try { $parsed = Read-JsonFile $file } catch { throw [StudyError]::new("plan file '$file' is not valid JSON: $($_.Exception.Message)", 2) }
    $t = Test-Plan $parsed
    foreach ($w in $t.Warnings) { Write-Warning $w }
    if ($t.Problems.Count) {
        throw [StudyError]::new("invalid plan '$file' ($($t.Problems.Count) problem(s)):`n  - " + ($t.Problems -join "`n  - "), 2)
    }
    $plan = $t.Plan
    $dry = [bool](Get-Opt $p.Opts 'dry-run' $false)
    if ($dry) {
        $study = Read-JsonFile (Join-Path $dir 'study.json')
        $cur = Get-CurrentPlan $dir $study
        foreach ($l in @(Format-PlanTable $plan)) { Write-Output $l }
        if ($cur) {
            if ((ConvertTo-PlanJson $cur.Plan) -ceq (ConvertTo-PlanJson $plan)) { Fail "the plan is the same as r$($cur.Revision): nothing to approve." }
            Write-Output ''
            Write-Output "Changes vs r$($cur.Revision):"
            foreach ($c in @(Get-PlanChanges $cur.Plan $plan)) { Write-Output "  - $c" }
        }
        Write-Output ''
        Write-Output "Dry run: nothing saved. After approval: g4-study.ps1 plan $($p.Pos[0]) --file $file"
        return 0
    }
    $box = @{}
    [void](Update-Study $dir $project {
            param($s)
            $cur = Get-CurrentPlan $dir $s
            if ($cur -and (ConvertTo-PlanJson $cur.Plan) -ceq (ConvertTo-PlanJson $plan)) { Fail "the plan is the same as r$($cur.Revision): nothing to save." }
            $n = if ($cur) { $cur.Revision + 1 } else { 1 }
            $planDir = Join-Path $dir 'plan'
            New-Item -ItemType Directory -Path $planDir -Force | Out-Null
            $target = Join-Path $planDir "r$n.json"
            if (Test-Path -LiteralPath $target) { Fail "$(ConvertTo-TokenPath $target) already exists but study.json does not name it: repair study.json first." }
            Write-JsonFile $target $plan
            $changes = if ($cur) { @(Get-PlanChanges $cur.Plan $plan) } else { @() }
            $rec = [ordered]@{
                revision   = $n
                approvedAt = Get-UtcNow
                file       = "plan/r$n.json"
                cases      = @($plan.cases).Count
                runs       = Get-PlanRunCount $plan
                changes    = @($changes)
            }
            # @() outside the if: an if-expression unrolls a one-element array into its element.
            $old = @(if ($s.plan -and $s.plan.revisions) { $s.plan.revisions })
            $s.plan = [ordered]@{ current = $n; revisions = @($old + @($rec)) }
            $box.N = $n; $box.Changes = $changes; $box.Prev = if ($cur) { $cur.Revision } else { $null }
        })
    if ($box.Prev) {
        Write-Output "Changes vs r$($box.Prev):"
        foreach ($c in $box.Changes) { Write-Output "  - $c" }
    }
    Write-Output "Plan r$($box.N) saved: $(@($plan.cases).Count) cases, $(Get-PlanRunCount $plan) runs -> $(ConvertTo-TokenPath (Join-Path $dir "plan/r$($box.N).json"))"
    return 0
}

# ------------------------------------------------------------------ orket
# Submitted runs (ADR 0004): orket launches the Binary snapshot; submit writes the
# stamp first (status submitted, orket.jobId) and sync completes it later.

# orketctl: $env:G4STUDY_ORKETCTL (tests), then %LOCALAPPDATA%\orket\bin\orketctl.exe, then PATH.
function Get-Orketctl {
    if ($env:G4STUDY_ORKETCTL) { return $env:G4STUDY_ORKETCTL }
    if ($env:LOCALAPPDATA) {
        $p = Join-Path $env:LOCALAPPDATA 'orket\bin\orketctl.exe'
        if (Test-Path -LiteralPath $p -PathType Leaf) { return $p }
    }
    $c = Get-Command orketctl -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($c) { return $c.Source }
    Fail 'orketctl not found: install orket (it puts orketctl.exe in %LOCALAPPDATA%\orket\bin) or set G4STUDY_ORKETCTL.'
}

# Runs orketctl; returns @{ Code; Out; Err } with stdout and stderr as exact text
# (job logs pages are joined byte for byte).
function Invoke-Orketctl([string[]]$A) {
    $psi = [Diagnostics.ProcessStartInfo]::new((Get-Orketctl))
    foreach ($x in $A) { $psi.ArgumentList.Add($x) }
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = [Text.Encoding]::UTF8
    $psi.StandardErrorEncoding = [Text.Encoding]::UTF8
    try { $proc = [Diagnostics.Process]::Start($psi) } catch { Fail "cannot start orketctl: $($_.Exception.Message)" }
    $errTask = $proc.StandardError.ReadToEndAsync()
    $out = $proc.StandardOutput.ReadToEnd()
    $proc.WaitForExit()
    return @{ Code = $proc.ExitCode; Out = $out; Err = $errTask.Result }
}

# Fills {case}, {runSet} and {param:<name>} in an argument template ({rep}, {run} and
# {output} are filled by New-RunRecord once the run id is known).
function Expand-CaseArgs([string[]]$Template, $Case) {
    $params = $Case.params
    return @($Template | ForEach-Object {
            $a = $_.Replace('{case}', [string]$Case.case).Replace('{runSet}', [string]$Case.runSet)
            foreach ($m in [regex]::Matches($a, '\{param:([^}]+)\}')) {
                $n = $m.Groups[1].Value
                if ($params -isnot [Collections.IDictionary] -or -not $params.Contains($n)) { Fail "case $($Case.case) has no param '$n' (used as {param:$n})" }
                $v = $params[$n]
                $t = if ($v -is [array]) { @($v) -join ',' } else { [string]$v }
                $a = $a.Replace($m.Value, $t)
            }
            $a
        })
}

# The g4-study simulator: one orket simulator per machine for every project's Submitted
# runs. Its profile trusts executables under STUDIES_ROOT (Binary snapshots) and working
# directories under DEV_DIR and STUDIES_ROOT (a Submitted run's is its run dir), and takes up to 64 optional string
# arguments, so any command line fits without a new registration.
$DefaultSimulator = 'g4-study'
# Seconds submit-run (and submit, for its first job) waits for a new job to start.
$DefaultLaunchCheckS = 5
$OrketMaxArgs = 64

function Get-DevDir {
    $d = $env:DEV_DIR
    if ([string]::IsNullOrWhiteSpace($d)) { Fail 'DEV_DIR is not set: run machine set (~/dotfiles/bin/machine.cmd), then restart the shell.' }
    if (-not (Test-Path -LiteralPath $d -PathType Container)) { Fail "DEV_DIR='$d' is not an existing directory: fix the variable." }
    return [IO.Path]::GetFullPath($d)
}

function Get-SimulatorName($Opts) {
    $sim = Get-Opt $Opts 'simulator' $DefaultSimulator
    Test-Name $sim 'simulator name'
    return $sim
}

# orket runs a geant4-kind job inside an AppContainer once a kind profile is approved
# (orket docs/safety.md 9.4b). A Submitted run's working dir is its run dir, so the studies
# root as a [[write]] runs root of that profile is the one grant they need. Printed for
# the user: approving a profile is an admin step.
function Write-ContainmentHint([string]$Root) {
    Write-Output 'If the geant4 kind profile has contain = true (AppContainer), add the studies root to it as a runs root'
    Write-Output '(each Submitted run then writes in its run dir with no per-run grant):'
    Write-Output '  [[write]]'
    Write-Output "  path = '$Root'"
    Write-Output 'Then approve the file once, in your own terminal (orket asks for a typed yes):'
    Write-Output '  orketctl contain approve <your geant4 kind profile, for example geant4.contain.toml>'
}

function Invoke-OrketProfile([object[]]$Raw) {
    $p = Split-Args $Raw @('dry-run') @() $false
    if ($p.Pos.Count -ne 0 -or $p.Child.Count -ne 0) { Usage 'g4-study.ps1 orket-profile [--simulator <name>] [--dry-run]  (one profile per machine: no command)' }
    $sim = Get-SimulatorName $p.Opts
    $root = Get-StudiesRoot
    $dev = Get-DevDir
    $positional = @(for ($i = 1; $i -le $OrketMaxArgs; $i++) {
            [ordered]@{ name = "a$i"; description = "argument $i of the command line"; kind = [ordered]@{ type = 'string'; max_len = 32768; allow_leading_dash = $true }; required = $false }
        })
    $profile = [ordered]@{
        trust   = [ordered]@{
            executable_roots         = @($root)
            working_dir_roots        = @($dev, $root)
            auto_approve_executables = $true
        }
        command = [ordered]@{ positional = $positional; options = @(); layout = 'positional_first' }
    }
    $file = Join-Path (Join-Path $root 'orket') "$sim.profile.json"
    if (Get-Opt $p.Opts 'dry-run' $false) {
        Write-Output ($profile | ConvertTo-Json -Depth 10)
        Write-Output "dry run: would write $(ConvertTo-TokenPath $file)"
        Write-ContainmentHint $root
        return 0
    }
    if (Test-Path -LiteralPath $file) {
        $aside = "$file.bak." + [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssZ')
        Move-Item -LiteralPath $file -Destination $aside
        Write-Output "kept the previous profile as $(ConvertTo-TokenPath $aside)"
    }
    New-Item -ItemType Directory -Path (Split-Path $file) -Force | Out-Null
    Write-JsonFile $file $profile
    Write-Output "Profile written: $(ConvertTo-TokenPath $file) (simulator $sim, up to $OrketMaxArgs arguments)"
    $shown = Invoke-Orketctl @('simulator', 'show', $sim, '--json')
    Write-Output 'Register it yourself, once per machine (orket asks for confirmation):'
    if ($shown.Code -eq 0) { Write-Output "  orketctl simulator update --profile `"$file`" $sim" }
    else { Write-Output "  orketctl simulator register --name $sim --kind geant4 --profile `"$file`"" }
    Write-ContainmentHint $root
    return 0
}

# orket accepts at most 64 positional arguments (the g4-study simulator's profile).
function Test-OrketArgCount([string[]]$Child) {
    $n = @($Child).Count - 1
    if ($n -gt $OrketMaxArgs) { Fail "orket accepts at most $OrketMaxArgs arguments ($n given)." }
}

# The id the next run of a run set gets: r### after the existing ones, skipping taken ids.
function Get-NextRunId([string]$SetDir) {
    $n = 1
    if (Test-Path -LiteralPath $SetDir) { $n = @(Get-ChildItem -LiteralPath $SetDir -Directory | Where-Object { $_.Name -match '^r\d+$' }).Count + 1 }
    do { $runId = 'r{0:D3}' -f $n; $n++ } while (Test-Path -LiteralPath (Join-Path $SetDir $runId))
    return $runId
}

# A dry run's check by orket itself: `orketctl job submit --dry-run --strict --json` on
# the job a submit would hand over, so the dry run reports what orket would warn about
# (a missing containment grant, ...). The job file goes to a temp dir and is removed:
# nothing is written to the Study. The real submit launches the Binary snapshot; the
# check names the executable as given (same hash), with the same working dir and
# arguments, {output}, {run} and {rep} filled for the run's would-be directory. Prints
# orket's warnings and fails when orket finds the job invalid or warns.
function Test-OrketJob([string]$Label, [string]$Sim, [string]$Exe, [string]$Cwd, [string[]]$ChildArgs, [int]$Priority, $CpuReservation) {
    $resources = [ordered]@{ allow_concurrent = $true; share_working_dir = $true }
    if ($null -ne $CpuReservation) { $resources.cpu_reservation = $CpuReservation }
    $submission = [ordered]@{
        simulator       = $Sim
        executable_path = $Exe
        working_dir     = $Cwd
        args            = [ordered]@{ positional = @($ChildArgs); options = @{} }
        resources       = $resources
        priority        = $Priority
    }
    $tmpDir = Join-Path ([IO.Path]::GetTempPath()) ('g4-study-dry-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $tmpDir | Out-Null
    try {
        $jobFile = Join-Path $tmpDir 'orket-job.json'
        Write-JsonFile $jobFile $submission
        $r = Invoke-Orketctl @('job', 'submit', '--file', $jobFile, '--dry-run', '--strict', '--json')
    } finally { Remove-Item -LiteralPath $tmpDir -Recurse -Force -ErrorAction SilentlyContinue }
    $report = $null
    try { $report = $r.Out | ConvertFrom-Json -AsHashtable } catch { }
    if ($report -isnot [Collections.IDictionary]) { Fail "orketctl job submit --dry-run failed for ${Label} (exit $($r.Code)): $(($r.Err + ' ' + $r.Out).Trim())" }
    $warnings = @($report['warnings'] | Where-Object { $_ })
    foreach ($w in $warnings) { Write-Warning "orket: $w" }
    if (-not $report['valid']) {
        $errs = @($report['errors'] | ForEach-Object { "[$($_.code)] $($_.field): $($_.message)" }) -join '; '
        Fail "orket would refuse ${Label}: $errs"
    }
    if ($warnings.Count -or $r.Code -ne 0) { Fail "orket would warn about ${Label} ($($warnings.Count) warning(s), see above): fix them before submitting." }
    Write-Output "  orket: ${Label} is valid, no warnings"
}

# The arguments a run would get: {output}, {run} and {rep} filled for its directory.
function Expand-RunArgs([string[]]$Template, [string]$RunDir, [string]$RunId) {
    $outDir = Join-Path $RunDir 'output'
    return [string[]]@($Template | ForEach-Object { $_.Replace('{output}', $outDir).Replace('{run}', $RunDir).Replace('{rep}', $RunId) })
}

# Watches a just-submitted job for up to $WaitS seconds. Returns @{ State; Reason }:
# State 'started' (running or already ended well), 'failed' (Reason from the last
# attempt's outcome), 'queued' (still waiting at the deadline) or 'unknown' (job show
# failed or was unreadable).
function Get-OrketLaunchState([string]$JobId, [double]$WaitS) {
    $deadline = [DateTime]::UtcNow.AddSeconds($WaitS)
    while ($true) {
        $r = Invoke-Orketctl @('job', 'show', $JobId, '--json')
        if ($r.Code -ne 0) { return @{ State = 'unknown'; Reason = ($r.Err + ' ' + $r.Out).Trim() } }
        $j = $null
        try { $j = $r.Out | ConvertFrom-Json -AsHashtable } catch { }
        if ($j -isnot [Collections.IDictionary]) { return @{ State = 'unknown'; Reason = 'unreadable job show output' } }
        $state = [string]$j['state']
        if (@('failed', 'cancelled', 'interrupted') -contains $state) {
            $reason = $state
            $att = @($j['attempts']) | Where-Object { $_ -is [Collections.IDictionary] } | Select-Object -Last 1
            if ($att -and $att['outcome'] -is [Collections.IDictionary]) {
                $o = $att['outcome']
                $reason = (@($o['kind'], $o['reason']) | Where-Object { $_ }) -join ': '
                if (-not $reason) { $reason = $state }
            }
            return @{ State = 'failed'; Reason = $reason }
        }
        if (@('queued', 'held', 'starting', 'blocked') -notcontains $state) { return @{ State = 'started'; Reason = $state } }
        if ([DateTime]::UtcNow -ge $deadline) { return @{ State = 'queued'; Reason = $state } }
        Start-Sleep -Milliseconds 300
    }
}

function Get-IntOpt($Opts, [string]$Name, [long]$Min, [long]$Max) {
    $v = Get-Opt $Opts $Name
    if ($null -eq $v) { return $null }
    $n = 0L
    if (-not [long]::TryParse([string]$v, [ref]$n) -or $n -lt $Min -or $n -gt $Max) { Usage "--$Name expects a whole number from $Min to $Max, got '$v'" }
    return [int]$n
}

# Hands one run record (New-RunRecord, status submitted) to orket: the stamp's orket
# block, orket-job.json in the run dir (the job's working_dir is the run dir), and one
# `orketctl job submit`; the warnings of its answer go to the stamp and stderr. $Job holds
# simulator, priority, cpuReservation ($null: orket's default) and, for a plan submit,
# case and planRevision. A failed submit leaves the stamp submit-failed and exits 1.
function Submit-OrketRun($Rec, $Project, [string]$StudyId, [string]$RunSet, $Job) {
    $stamp = $Rec.Stamp
    $runId = $Rec.RunId
    $key = "$StudyId/$RunSet/$runId"
    # A rerun (--rerun kept earlier attempts as <runId>.prev-<time>) needs its own key:
    # with the first attempt's key orket deduplicates and hands back the old failed job.
    $prev = @(Get-ChildItem -LiteralPath (Split-Path -Parent $Rec.RunDir) -Directory -Filter "$runId.prev-*" -ErrorAction SilentlyContinue).Count
    if ($prev -gt 0) { $key += "#a$($prev + 1)" }
    if ($key.Length -gt 128) {
        $stamp.status = 'submit-failed'
        $stamp.launchError = "orket idempotency key '$key' is longer than 128 characters: use a shorter run set or run id."
        Write-JsonFile $Rec.StampPath $stamp
        Fail $stamp.launchError
    }
    $orket = [ordered]@{ simulator = $Job.simulator; jobId = $null; submittedAt = Get-UtcNow; idempotencyKey = $key; priority = $Job.priority; cpuReservation = $Job.cpuReservation }
    $meta = [ordered]@{ study = $StudyId; runSet = $RunSet; runId = $runId; project = $Project.Name }
    if ($Job.Contains('case')) { $orket.planRevision = $Job.planRevision; $orket.case = $Job.case; $meta.case = $Job.case }
    $stamp['orket'] = $orket
    $resources = [ordered]@{ allow_concurrent = $true; share_working_dir = $true }
    if ($null -ne $Job.cpuReservation) { $resources.cpu_reservation = $Job.cpuReservation }
    $submission = [ordered]@{
        simulator       = $Job.simulator
        executable_path = $Rec.LaunchPath
        working_dir     = $Rec.RunDir
        args            = [ordered]@{ positional = @($Rec.ChildArgs); options = @{} }
        resources       = $resources
        priority        = $Job.priority
        label           = $key
        metadata        = $meta
        idempotency_key = $key
    }
    $jobFile = Join-Path $Rec.RunDir 'orket-job.json'
    Write-JsonFile $jobFile $submission
    $r = Invoke-Orketctl @('job', 'submit', '--file', $jobFile, '--json')
    $jobId = $null
    $warnings = @()
    if ($r.Code -eq 0) {
        try {
            $answer = $r.Out | ConvertFrom-Json -AsHashtable
            $jobId = $answer['job_id']
            $warnings = @($answer['warnings'] | Where-Object { $_ } | ForEach-Object { [string]$_ })
        } catch { }
    }
    if (-not $jobId) {
        $stamp.status = 'submit-failed'
        $stamp.launchError = "orketctl job submit failed (exit $($r.Code)): $(($r.Err + ' ' + $r.Out).Trim())"
        Write-JsonFile $Rec.StampPath $stamp
        Fail "$($stamp.launchError) -> $(ConvertTo-TokenPath $Rec.RunDir)"
    }
    $stamp.orket.jobId = [string]$jobId
    $stamp.orket['warnings'] = $warnings
    Write-JsonFile $Rec.StampPath $stamp
    foreach ($w in $warnings) { Write-Warning "orket: $w" }
    Write-Output "submitted $RunSet/$runId as orket job $jobId"
    # Launch check: a job that fails to start (containment, missing DLL, refused path)
    # does so within a second; stop here instead of queueing more doomed runs.
    $waitS = if ($Job.Contains('launchCheckS')) { [double]$Job.launchCheckS } else { 0 }
    if ($waitS -gt 0) {
        $ls = Get-OrketLaunchState ([string]$jobId) $waitS
        switch ($ls.State) {
            'started' { Write-Output "  launch check: orket job $jobId started ($($ls.Reason))" }
            'queued' { Write-Output "  launch check: orket job $jobId still $($ls.Reason) after $waitS s (not started yet: g4-study sync --dry-run shows job states)" }
            'unknown' { Write-Warning "launch check of orket job $jobId not possible: $($ls.Reason)" }
            'failed' {
                Fail ("orket job $jobId ($RunSet/$runId) failed at launch: $($ls.Reason). Its stamp stays submitted: " +
                    "fix the cause, run g4-study sync (it marks the run failed), then submit again with --rerun.")
            }
        }
    }
}

# submit-run: the asynchronous twin of run. One Study run, one submitted stamp, one
# orket job whose working directory is the run dir, with the inputs read from its input/
# copies (ADR 0006); g4-study sync completes it.
function Invoke-SubmitRun([object[]]$Raw) {
    $p = Split-Args $Raw @('rerun', 'allow-unmarked', 'dry-run') @('seed', 'param', 'input') $true
    if ($p.Pos.Count -ne 2) { Usage 'g4-study.ps1 submit-run <study> <runSet> [--id <runId>] [--seed k=v]... [--param k=v]... [--input <file>]... [--target <file>] [--allow-unmarked] [--rerun] [--simulator <name>] [--priority <n>] [--cpu-reservation <n>] [--launch-check-s <n>] [--dry-run] -- <exe> <args...>' }
    $sim = Get-SimulatorName $p.Opts
    $priority = Get-IntOpt $p.Opts 'priority' -1000 1000
    if ($null -eq $priority) { $priority = 0 }
    $cpuRes = Get-IntOpt $p.Opts 'cpu-reservation' 1 4096
    $launchS = Get-IntOpt $p.Opts 'launch-check-s' 0 600
    if ($null -eq $launchS) { $launchS = $DefaultLaunchCheckS }
    $project = Get-ProjectFromOpts $p.Opts $(if ($p.Child.Count) { $p.Child[0] })
    $studyDir = Resolve-Study $project $p.Pos[0]
    $studyJson = Read-JsonFile (Join-Path $studyDir 'study.json')
    $set = $p.Pos[1]
    Test-Name $set 'run set'
    $runIdOpt = Get-Opt $p.Opts 'id'
    if ($runIdOpt) { Test-Name $runIdOpt 'run id' }
    Test-RunSetInPlan $studyDir $studyJson $set
    $exe = Resolve-Exe $p.Child[0]
    Test-OrketArgCount $p.Child
    if (Get-Opt $p.Opts 'dry-run' $false) {
        # The Geant4 policy as the submit would apply it, then the job; nothing is written.
        $target = Get-Opt $p.Opts 'target'
        $lookup = $exe
        if ($target) {
            if (-not (Test-Path -LiteralPath $target -PathType Leaf)) { Fail "target '$target' not found (give the file path)." }
            $lookup = [IO.Path]::GetFullPath($target)
        }
        Test-Geant4Policy (Get-Geant4Info $lookup) 'run' ([bool](Get-Opt $p.Opts 'allow-unmarked' $false)) $lookup
        $id = if ($runIdOpt) { $runIdOpt } else { '<next r###>' }
        $res = if ($null -ne $cpuRes) { ", cpu reservation $cpuRes" } else { '' }
        Write-Output "dry run: would submit $set/$id to orket (simulator $sim, priority $priority$res)"
        Write-Output "  $(@(@(ConvertTo-TokenPath $exe) + @($p.Child | Select-Object -Skip 1 | ForEach-Object { ConvertTo-TokenText $_ })) -join ' ')"
        $setDir = Join-Path (Join-Path $studyDir 'runs') $set
        $runId = if ($runIdOpt) { $runIdOpt } else { Get-NextRunId $setDir }
        $childArgs = Expand-RunArgs @($p.Child | Select-Object -Skip 1) (Join-Path $setDir $runId) $runId
        Write-Output "  working dir $(ConvertTo-TokenPath (Join-Path $setDir $id)); input files are read from its input/ copies; nothing written"
        Test-OrketJob "$set/$runId" $sim $exe (Join-Path $setDir $runId) $childArgs $priority $cpuRes
        return 0
    }
    $rec = New-RunRecord $p $project $studyDir $studyJson 'run' $set $p.Child $null 'submitted' $true
    Submit-OrketRun $rec $project $studyJson.id $set ([ordered]@{ simulator = $sim; priority = $priority; cpuReservation = $cpuRes; launchCheckS = $launchS })
    Update-ReadmeCases $studyDir (Read-JsonFile (Join-Path $studyDir 'study.json'))
    Write-Output "Check it with g4-study status $($studyJson.id); complete its stamp with g4-study sync once it finishes."
    return 0
}

# submit: every missing run of the approved Run plan, each through Submit-OrketRun.
function Invoke-Submit([object[]]$Raw) {
    $p = Split-Args $Raw @('dry-run', 'allow-unmarked') @('case', 'input', 'seed') $true
    if ($p.Pos.Count -ne 1) { Usage 'g4-study.ps1 submit <study> [--simulator <name>] [--case <name>]... [--target <file>] [--input <file>]... [--allow-unmarked] [--launch-check-s <n>] [--dry-run] -- <exe> <args...>' }
    $sim = Get-SimulatorName $p.Opts
    $project = Get-ProjectFromOpts $p.Opts $(if ($p.Child.Count) { $p.Child[0] })
    $studyDir = Resolve-Study $project $p.Pos[0]
    $studyJson = Read-JsonFile (Join-Path $studyDir 'study.json')
    $studyId = $studyJson.id
    $cur = Get-CurrentPlan $studyDir $studyJson
    if (-not $cur) { Fail "Study $studyId has no approved Run plan: save one with g4-study plan before submitting." }
    $cases = @($cur.Plan.cases)
    $only = Get-Multi $p.Opts 'case'
    foreach ($n in $only) { if (@($cases | ForEach-Object { [string]$_.case }) -cnotcontains $n) { Fail "case '$n' is not in plan r$($cur.Revision)" } }
    $exe = Resolve-Exe $p.Child[0]
    Test-OrketArgCount $p.Child
    $launchS = Get-IntOpt $p.Opts 'launch-check-s' 0 600
    if ($null -eq $launchS) { $launchS = $DefaultLaunchCheckS }
    $template = @($p.Child | Select-Object -Skip 1)
    $cpus = [Environment]::ProcessorCount
    $cpuRes = [int][math]::Max(1, [math]::Ceiling($cpus / [double]$cur.Plan.maxProcesses))
    $sets = Get-RunSummary $studyDir
    $dry = [bool](Get-Opt $p.Opts 'dry-run' $false)
    $count = 0
    for ($ci = 0; $ci -lt $cases.Count; $ci++) {
        $c = $cases[$ci]
        if ($only.Count -and $only -cnotcontains [string]$c.case) { continue }
        $set = [string]$c.runSet
        $have = 0
        if ($sets.Contains($set)) { foreach ($k in 'succeeded', 'submitted', 'running') { if ($sets[$set].Contains($k)) { $have += [long]$sets[$set][$k] } } }
        $missing = [long]$c.reps - $have
        if ($missing -le 0) { Write-Output "case $($c.case): $have of $($c.reps) runs already submitted or done, nothing to submit"; continue }
        # Earlier cases get a higher priority when the plan runs them in order.
        $priority = if ($cur.Plan.order -eq 'sequential') { $cases.Count - $ci } else { 0 }
        $child = @($p.Child[0]) + @(Expand-CaseArgs $template $c)
        if ($dry) {
            Write-Output "case $($c.case): would submit $missing run(s) to run set $set (simulator $sim, priority $priority, cpu reservation $cpuRes)"
            # orket checks the case's first missing run; the others differ only in {rep}.
            $setDir = Join-Path (Join-Path $studyDir 'runs') $set
            $runId = Get-NextRunId $setDir
            Test-OrketJob "case $($c.case) ($set/$runId)" $sim $exe (Join-Path $setDir $runId) (Expand-RunArgs @($child | Select-Object -Skip 1) (Join-Path $setDir $runId) $runId) $priority $cpuRes
            $count += $missing
            continue
        }
        for ($k = 0; $k -lt $missing; $k++) {
            $rec = New-RunRecord $p $project $studyDir $studyJson 'run' $set $child $null 'submitted' $true
            if ($c.params -is [Collections.IDictionary]) { $rec.Stamp.params = $c.params }
            # Only the first job is launch-checked: one failure stops the rest from being queued.
            $check = if ($count -eq 0) { $launchS } else { 0 }
            Submit-OrketRun $rec $project $studyId $set ([ordered]@{ simulator = $sim; priority = $priority; cpuReservation = $cpuRes; case = [string]$c.case; planRevision = $cur.Revision; launchCheckS = $check })
            $count++
        }
    }
    if ($dry) { Write-Output "dry run: $count run(s) would be submitted; nothing written" }
    else {
        Update-ReadmeCases $studyDir (Read-JsonFile (Join-Path $studyDir 'study.json'))
        Write-Output "$count run(s) submitted. Check them with g4-study status $studyId; complete their stamps with g4-study sync once they finish."
    }
    return 0
}

# A job's whole output from `orketctl job logs`, page by page (orket hints the next
# offset on stderr while more output remains).
function Get-OrketLog([string]$JobId, [int]$Attempt, [bool]$Stderr) {
    $sb = [Text.StringBuilder]::new()
    $offset = 0
    for ($page = 0; $page -lt 100000; $page++) {
        $a = @('job', 'logs', $JobId, '--attempt', [string]$Attempt, '--offset', [string]$offset, '--max-bytes', '65536')
        if ($Stderr) { $a += '--stderr' }
        $r = Invoke-Orketctl $a
        if ($r.Code -ne 0) { Fail "orketctl job logs $JobId failed (exit $($r.Code)): $($r.Err.Trim())" }
        [void]$sb.Append($r.Out)
        if ($r.Err -match 'continue with --offset (\d+)') { $next = [long]$Matches[1]; if ($next -le $offset) { break }; $offset = $next } else { break }
    }
    return $sb.ToString()
}

# An orket time (RFC 3339, read back as text or DateTime) in Get-UtcNow's format, or $null.
function ConvertTo-StampTime($v) {
    if ($null -eq $v -or '' -eq $v) { return $null }
    if ($v -is [DateTime] -or $v -is [DateTimeOffset]) { return ConvertTo-UtcText $v }
    return [DateTimeOffset]::Parse([string]$v, [Globalization.CultureInfo]::InvariantCulture).UtcDateTime.ToString('yyyy-MM-ddTHH:mm:ssZ')
}

# Seconds between two ISO times, or $null.
function Get-Seconds($From, $To) {
    if (-not $From -or -not $To) { return $null }
    $c = [Globalization.CultureInfo]::InvariantCulture
    $at = { param($v) if ($v -is [DateTimeOffset]) { $v } elseif ($v -is [DateTime]) { [DateTimeOffset]$v.ToUniversalTime() } else { [DateTimeOffset]::Parse([string]$v, $c) } }
    $a = & $at $From; $b = & $at $To
    return [math]::Round(($b - $a).TotalSeconds, 1)
}

# Stamp sync: completes the stamps of the Study's Submitted runs whose orket job ended.
function Invoke-Sync([object[]]$Raw) {
    $p = Split-Args $Raw @('dry-run') @() $false
    if ($p.Pos.Count -ne 1) { Usage 'g4-study.ps1 sync <study> [--dry-run]' }
    $project = Get-ProjectFromOpts $p.Opts
    $studyDir = Resolve-Study $project $p.Pos[0]
    $study = Read-JsonFile (Join-Path $studyDir 'study.json')
    $dry = [bool](Get-Opt $p.Opts 'dry-run' $false)
    $runsDir = Join-Path $studyDir 'runs'
    $done = 0; $pending = 0
    $stamps = @()
    if (Test-Path -LiteralPath $runsDir) {
        $stamps = @(Get-ChildItem -LiteralPath $runsDir -Directory | Sort-Object Name | ForEach-Object {
                Get-ChildItem -LiteralPath $_.FullName -Directory | Where-Object { $_.Name -notmatch '\.prev-' } | Sort-Object Name | ForEach-Object { Join-Path $_.FullName 'stamp.json' }
            } | Where-Object { Test-Path -LiteralPath $_ })
    }
    foreach ($sp in $stamps) {
        try { $stamp = Read-JsonFile $sp } catch { continue }
        if ($stamp.status -ne 'submitted') { continue }
        $name = "runs/$($stamp.runSet)/$($stamp.runId)"
        $jobId = if ($stamp.orket) { [string]$stamp.orket.jobId } else { '' }
        if (-not $jobId) { Write-Warning "$name is submitted but has no orket job id: left as is"; continue }
        $r = Invoke-Orketctl @('job', 'show', $jobId, '--json')
        if ($r.Code -ne 0) { Write-Warning "${name}: orketctl job show $jobId failed (exit $($r.Code)): $($r.Err.Trim())"; $pending++; continue }
        $job = $r.Out | ConvertFrom-Json -AsHashtable
        $state = [string]$job.state
        if (@('succeeded', 'failed', 'cancelled', 'interrupted') -notcontains $state) {
            Write-Output "${name}: job $jobId $state, left as submitted"
            $pending++; continue
        }
        $attempt = @($job.attempts) | Sort-Object { [int]$_.number } | Select-Object -Last 1
        $newStatus = if ($state -eq 'succeeded' -and $attempt -and $attempt.exit_code -eq 0) { 'succeeded' } else { 'failed' }
        if ($dry) { Write-Output "${name}: job $jobId $state, would be synced as $newStatus"; $done++; continue }
        if ($attempt) {
            $stamp.start = ConvertTo-StampTime $attempt.started_at
            $stamp.end = ConvertTo-StampTime $attempt.ended_at
            $stamp.exitCode = $attempt.exit_code
            $stamp.wallTime_s = Get-Seconds $attempt.started_at $attempt.ended_at
            $stamp.peakWorkingSet_MB = if ($null -ne $attempt.peak_memory_bytes) { [math]::Round([double]$attempt.peak_memory_bytes / 1MB, 1) } else { $null }
            $runDir = Split-Path $sp
            $log = Join-Path $runDir 'stdout.log'
            if (Test-Path -LiteralPath $log) { Move-Item -LiteralPath $log -Destination ("$log.bak." + [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssZ')) }
            $text = (Get-OrketLog $jobId ([int]$attempt.number) $false) + (Get-OrketLog $jobId ([int]$attempt.number) $true)
            [IO.File]::WriteAllText($log, $text)
        } else {
            $stamp.launchError = "orket job $state before any attempt started"
        }
        $stamp.status = $newStatus
        $stamp.orket['state'] = $state
        $stamp.orket['attempt'] = if ($attempt) { $attempt.number } else { $null }
        $stamp.orket['cpuTime_ms'] = if ($attempt) { $attempt.cpu_time_ms } else { $null }
        $stamp.orket['syncedAt'] = Get-UtcNow
        Write-JsonFile $sp $stamp
        Write-Output "${name}: job $jobId $state, stamp $newStatus (exit $($stamp.exitCode), $($stamp.wallTime_s) s)"
        $done++
    }
    if ($dry) { Write-Output "dry run: $done run(s) would be synced, $pending still pending; nothing written"; return 0 }
    Update-ReadmeCases $studyDir $study
    Write-Output "$done run(s) synced, $pending still pending."
    return 0
}

# ------------------------------------------------------------------ main
function Invoke-Main([object[]]$All) {
    if ($All.Count -eq 0 -or @('-h', '--help', 'help') -contains [string]$All[0]) {
        # The header comment, from its third line to the first blank line after it.
        $head = Get-Content -LiteralPath $PSCommandPath | Select-Object -Skip 2
        foreach ($l in $head) { if (-not $l.StartsWith('#')) { break }; $l -replace '^# ?', '' }
        return 0
    }
    $cmd = [string]$All[0]
    $rest = @($All | Select-Object -Skip 1)
    switch ($cmd) {
        'new' { return Invoke-New $rest }
        'run' { return Invoke-Run $rest 'run' }
        'analyze' { return Invoke-Run $rest 'analysis' }
        'status' { return Invoke-Status $rest }
        'close' { return Invoke-Close $rest }
        'check' { return Invoke-Check $rest }
        'mark' { return Invoke-G4Mark $rest }
        'plan' { return Invoke-Plan $rest }
        'submit' { return Invoke-Submit $rest }
        'submit-run' { return Invoke-SubmitRun $rest }
        'sync' { return Invoke-Sync $rest }
        'orket-profile' { return Invoke-OrketProfile $rest }
        default { Usage "unknown command '$cmd' (new, plan, run, submit, sync, orket-profile, analyze, status, close, check, mark)" }
    }
}

# Write g4-build-info.json into an existing install (one built before markers existed).
function Invoke-G4Mark([object[]]$Raw) {
    $p = Split-Args $Raw @('force') @('patch') $false
    if ($p.Pos.Count -ne 1) { Usage 'g4-study.ps1 mark <installDir> [--version <X>] [--patch-set <name> --patch <file>...] [--source <dir>] [--build-type <t>] [--force]' }
    $install = [IO.Path]::GetFullPath($p.Pos[0])
    $bin = Join-Path $install 'bin'
    if (-not (Test-Path -LiteralPath (Join-Path $bin 'G4global.dll') -PathType Leaf)) { Fail "$install is not a Geant4 install (no bin/G4global.dll)." }
    $markerPath = Join-Path $install $G4MarkerName
    if ((Test-Path -LiteralPath $markerPath) -and -not (Get-Opt $p.Opts 'force' $false)) {
        Fail "$(ConvertTo-TokenPath $markerPath) already exists: pass --force to replace it."
    }
    $cmakeVersion = Get-G4CMakeVersion $install
    $version = Get-Opt $p.Opts 'version' $cmakeVersion
    if (-not $version) { Usage '--version <X> is required (no lib/cmake/Geant4/Geant4ConfigVersion.cmake to read it from)' }
    $version = $version.TrimStart('v', 'V')
    if ($cmakeVersion -and $cmakeVersion -ne $version) { Fail "--version $version does not match the install's Geant4ConfigVersion.cmake ($cmakeVersion)." }
    $patchFiles = Get-Multi $p.Opts 'patch'
    $patchSet = Get-Opt $p.Opts 'patch-set'
    if ($patchFiles.Count -gt 0 -and -not $patchSet) { Usage '--patch needs --patch-set <name>' }
    if ($patchSet -and $patchFiles.Count -eq 0) { Usage '--patch-set needs at least one --patch <file>' }
    if ($patchSet) { Test-Name $patchSet 'patch set' }
    $patches = @(foreach ($f in $patchFiles) {
            if (-not (Test-Path -LiteralPath $f -PathType Leaf)) { Fail "patch '$f' not found." }
            $full = [IO.Path]::GetFullPath($f)
            [ordered]@{ file = ConvertTo-TokenPath $full; sha256 = Get-FileSha256 $full }
        })
    $source = Get-Opt $p.Opts 'source'
    $marker = [ordered]@{
        schemaVersion = $SchemaVersion
        geant4Version = $version
        sourceDir     = if ($source) { ConvertTo-TokenPath $source } else { $null }
        patchSet      = $patchSet
        patches       = $patches
        buildType     = Get-Opt $p.Opts 'build-type' 'Release'
        builtAt       = (Get-Item -LiteralPath (Join-Path $bin 'G4global.dll')).LastWriteTimeUtc.ToString('yyyy-MM-ddTHH:mm:ssZ')
        markedAt      = Get-UtcNow
        markedBy      = 'g4-study mark'
        dlls          = Get-G4DllHashes $bin
    }
    Write-JsonFile $markerPath $marker
    Write-Output "Marked $(ConvertTo-TokenPath $install): Geant4 $version, patch set $(if ($patchSet) { "$patchSet ($($patches.Count) patch(es))" } else { 'none' })"
    return 0
}

try {
    # Commands write their text to the pipeline and return their exit code last.
    $out = @(Invoke-Main $args)
    $code = 0
    if ($out.Count -gt 0 -and $out[-1] -is [int]) {
        $code = $out[-1]
        $out = if ($out.Count -gt 1) { $out[0..($out.Count - 2)] } else { @() }
    }
    foreach ($line in $out) { Write-Output $line }
    exit $code
} catch [StudyError] {
    [Console]::Error.WriteLine("g4-study: $($_.Exception.Message)")
    exit $_.Exception.Code
} catch {
    [Console]::Error.WriteLine("g4-study: $($_.Exception.Message)")
    exit 1
}
