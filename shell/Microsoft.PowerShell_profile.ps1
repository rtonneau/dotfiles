#region conda initialize (lazy)
# Hand-written: 'conda init' mis-encodes the 'é' in the OneDrive profile path.
# The conda hook costs ~1.5 s, so it is only loaded on the first 'conda' call.
function conda {
    $condaExe = @(
        (Join-Path $env:LOCALAPPDATA 'miniconda3\Scripts\conda.exe'),
        (Join-Path $env:USERPROFILE 'miniconda3\Scripts\conda.exe')
    ) | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $condaExe) {
        Write-Error 'Miniconda not found.'
        return
    }
    # Drop this stub, then load the real hook (defines the 'conda' alias).
    Remove-Item Function:\conda
    $env:CONDA_AUTO_ACTIVATE_BASE = 'false'
    (& $condaExe 'shell.powershell' 'hook') | Out-String | Where-Object { $_ } |
        ForEach-Object { . ([scriptblock]::Create($_)) }
    conda @args
}
#endregion

function Build-Android {
    param(
        [string]$Phone,
        [switch]$BuildOnly
    )

    if (-not $BuildOnly) {
        # Find connected devices (only those in the 'device' state are usable)
        $adbLines = @(& adb devices 2>$null | Select-Object -Skip 1 | Where-Object { $_.Trim() })
        $usable = @()
        $unusable = @()
        foreach ($line in $adbLines) {
            $serial, $state = $line -split '\s+', 2
            if ($state.Trim() -eq 'device') { $usable += $serial } else { $unusable += "$serial ($($state.Trim()))" }
        }

        if ($Phone) {
            if ($usable -notcontains $Phone) {
                Write-Error "Device '$Phone' is not connected and ready."
                return
            }
        } else {
            $phones = @($usable | Where-Object { $_ -notlike 'emulator-*' })
            if ($phones.Count -eq 0) {
                $msg = 'No physical Android device found (adb devices).'
                if ($unusable.Count -gt 0) { $msg += " Unusable: $($unusable -join ', ')." }
                Write-Error $msg
                return
            }
            $Phone = $phones[0]
            if ($phones.Count -gt 1) {
                Write-Warning "Several devices found ($($phones -join ', ')); using the first."
            }
        }
        Write-Host "Using device: $Phone" -ForegroundColor Cyan
    }

    # Build APK
    & .\android\gradlew.bat -p android assembleDebug

    if ($LASTEXITCODE -ne 0) {
        Write-Error "Android build failed."
        return
    }

    if ($BuildOnly) {
        Write-Host "Android build successful (install skipped)." -ForegroundColor Green
        return
    }

    # Install APK
    & adb -s $Phone install -r .\android\app\build\outputs\apk\debug\app-debug.apk

    if ($LASTEXITCODE -ne 0) {
        Write-Error "APK installation failed."
        return
    }

    Write-Host "Android build and installation successful." -ForegroundColor Green
}

Set-Alias ba Build-Android

# MCP servers per client (managed and unmanaged). See `ai mcp --help`.
function mcps {
    param(
        [ValidateSet('all', 'codex', 'claude')]
        [string]$Client = 'all'
    )
    ai mcp list --client $Client
}

# Projects by name, from anywhere. See `homerepo find --help`.
#   p                          cd to $env:DEV_DIR
#   p dotfiles                 cd to the project
#   inp dotfiles gitx clean     run a command in the project, then come back
#   homerepo find --refresh    rescan $env:DEV_DIR after adding a repo
# Runs `homerepo find` with UTF-8 output decoding (the managers write UTF-8).
function Invoke-HomerepoFind {
    $saved = [Console]::OutputEncoding
    try {
        [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
        homerepo find @args
    } finally { [Console]::OutputEncoding = $saved }
}

function p {
    if ($args.Count -eq 0) {
        if (-not $env:DEV_DIR) { Write-Error "p: DEV_DIR is not set; run 'machine set' (~/dotfiles/bin/machine.cmd) and restart the shell"; return }
        Set-Location -LiteralPath $env:DEV_DIR
        return
    }
    if ($args.Count -ne 1) { Write-Error "usage: p [project]"; return }
    $dir = Invoke-HomerepoFind $args[0]
    if ($LASTEXITCODE -eq 0 -and $dir) { Set-Location -LiteralPath $dir }
}

# No param block: every argument after the project, -switches included, goes to the command.
function inp {
    if ($args.Count -lt 2) { Write-Error "usage: inp <project> <command> [args...]"; return }
    $dir = Invoke-HomerepoFind $args[0]
    if ($LASTEXITCODE -ne 0 -or -not $dir) { return }
    $exe = $args[1]
    $rest = @(if ($args.Count -gt 2) { $args[2..($args.Count - 1)] })
    Push-Location -LiteralPath $dir
    try { & $exe @rest } finally { Pop-Location }
}

Set-Alias in inp

# Stage all, commit and push the current branch. See scripts/managers/gitx.py.
function gpq { gitx push @args }

Register-ArgumentCompleter -Native -CommandName p, inp, in -ScriptBlock {
    param($wordToComplete, $commandAst, $cursorPosition)
    # Complete the project name only (first argument).
    $words = @($commandAst.CommandElements | Where-Object { $_.Extent.EndOffset -lt $cursorPosition })
    if ($words.Count -gt 1) { return }
    Invoke-HomerepoFind --list 2>$null | ForEach-Object { ($_ -split "`t")[0] } |
        Sort-Object -Unique | Where-Object { $_ -like "$wordToComplete*" } |
        ForEach-Object { [System.Management.Automation.CompletionResult]::new($_) }
}

# claude-nightly: Claude Code with the gps nightly plugin build, on machines
# that have it in ${DEV_DIR}/AICODE/gps-nightly.
if ($env:DEV_DIR -and (Test-Path -LiteralPath (Join-Path $env:DEV_DIR "AICODE\gps-nightly"))) {
    function claude-nightly { claude --plugin-dir (Join-Path $env:DEV_DIR "AICODE\gps-nightly") @args }
}
