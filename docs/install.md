[← Back to the README](../README.md)

# Install, undo and try

## Platforms

| Platform | Installer | Needs |
|---|---|---|
| **Windows** | `setup.ps1`, `bootstrap.ps1` | Windows PowerShell 5.1 or PowerShell 7, Developer Mode (or an admin shell) |
| **Linux, Raspberry Pi, Git Bash** | `setup.sh`, `bootstrap.sh` | bash 3.2 or newer, `git` |
| **macOS** | `setup.sh`, `bootstrap.sh` | has a macOS branch that has **never been run on macOS**: treat it as untested |

## What the installers link

Both installers create the symlinks below. On Linux and macOS, `bootstrap.sh`
keeps your `~/.bashrc` and appends one line that sources `shell/.bashrc` instead of
linking it. Because they are links, not copies, editing a config in your profile
edits the file in this repo, and a `git pull` updates your profile.

| Repo file | Linked to | Notes |
|---|---|---|
| `.vscode/settings.json` | VS Code user `settings.json` | Windows: `%APPDATA%\Code\User`; Linux: `~/.config/Code/User`; macOS: `~/Library/Application Support/Code/User`. `bootstrap.sh` skips it when VS Code isn't installed |
| `shell/.bashrc` | `~/.bashrc` | Windows (both installers): replaces the whole file. Linux, macOS: sourced from your existing `~/.bashrc` |
| `git/.gitconfig` | `~/.gitconfig` | Holds the public identity of the author; includes `~/.gitconfig.windows` and `~/.gitconfig.local` when present |
| `git/.gitconfig.windows` | `~/.gitconfig.windows` | Windows only: `sshCommand` (put `safe.directory` entries in `~/.gitconfig.local`) |
| `git/.gitignore_global` | `~/.gitignore_global` | Global ignore patterns |
| `ssh/config` | `~/.ssh/config` | Only key names, no key material; `bootstrap.sh` sets mode 600 |
| `shell/Microsoft.PowerShell_profile.ps1` | `<Documents>\PowerShell\Microsoft.PowerShell_profile.ps1` | Windows only (`bootstrap.ps1`); `<Documents>` is your Documents folder |
| `<overlay>/git/.gitconfig.local` | `~/.gitconfig.local` | Only when the [private overlay](../SETUP.md#3-the-private-overlay) has one |

## What else the installers do

Beyond the links above:

- **`bootstrap.ps1`** adds `~/dotfiles/bin` (the Manager launchers `ai`, `homerepo`, `machine`, `g4`, `gitx`, `ocr`) to your user `PATH`, then runs
  the Geant4 doctor in report-only mode. On Linux and macOS, `shell/.bashrc` puts `~/dotfiles/bin` on `PATH` (not in Git Bash on Windows, where `bin/` comes from the Windows `PATH`).
- **Dev env file (Linux, macOS):** `DEV_DIR` lives in `~/.config/dotfiles/dev-env.sh`, which `shell/.bashrc` sources. Set it once per machine with `machine set --dev-dir <path>` (or run `machine set` to be prompted). It handles only `DEV_DIR` (ADR 0004).
- **Per-machine git settings** go in `~/.gitconfig.local`, read last so it
  overrides the shared file (identity included). It is a link to
  `<overlay>/git/.gitconfig.local` when the private overlay has one, else a file
  you create by hand. On a machine without VS Code, set
  `core.editor` there (for example `nano`).
- **Per-machine SSH settings**, such as a key only one machine has, go in an
  untracked `~/.ssh/config.local`. `ssh/config` includes it first when present.

Nothing else in your profile is touched.

## Before you install

1. **Clone to `~/dotfiles`.** The installers refuse to run from anywhere else,
   because the VS Code settings reference `~/dotfiles/...` paths directly.
2. **Windows: allow symlinks.** Turn on **Developer Mode** (Settings → System →
   For developers), or run the installer from an admin shell. Without either,
   `bootstrap.ps1` stops before changing anything.
3. **Make the configs yours.** If you're not the author, edit these first:
   - `git/.gitconfig`: override `user.name` and `user.email` in
     `~/.gitconfig.local` (see [`SETUP.md`](../SETUP.md) for why not here).
   - `ssh/config`: the `IdentityFile` names.
   - `.vscode/settings.json`: `templates.Author`, and the Geant4/CMake/vcpkg
     block if you don't build Geant4 projects.
4. **Preview first.** Run a dry run and read what would happen (next section).

Prerequisites: `git` and VS Code. `bootstrap.sh` refuses to run without `git`.
Nothing else is installed or downloaded.

## Install

On a new machine, `setup.sh` (Linux, macOS, Raspberry Pi) and `setup.ps1`
(Windows) install the prerequisites, clone, create the private overlay and run
the installer below for you: see [`SETUP.md`](../SETUP.md#quick-path-the-setup-scripts).
The steps below run the installer by hand.

### Windows (PowerShell)

```powershell
git clone https://github.com/rtonneau/dotfiles "$HOME\dotfiles"
& "$HOME\dotfiles\bootstrap.ps1" -DryRun      # preview; changes nothing
& "$HOME\dotfiles\bootstrap.ps1"              # apply
```

If your execution policy blocks local scripts, run it as
`powershell -ExecutionPolicy Bypass -File "$HOME\dotfiles\bootstrap.ps1"`.

### Linux, macOS, Git Bash

```bash
git clone https://github.com/rtonneau/dotfiles ~/dotfiles
bash ~/dotfiles/bootstrap.sh --dry-run        # preview; changes nothing
bash ~/dotfiles/bootstrap.sh                  # apply
```

Use one installer per machine. On Windows, `bootstrap.ps1` is the main one;
`bootstrap.sh` under Git Bash links the same files.

### Example: a dry run on a machine that is already set up

```text
>> dotfiles bootstrap (dry run)

[Links]
  [SKIP] C:\Users\you\AppData\Roaming\Code\User\settings.json (already linked)
  [SKIP] C:\Users\you\.bashrc (already linked)
  [SKIP] C:\Users\you\.gitconfig (already linked)
  [SKIP] C:\Users\you\.gitignore_global (already linked)
  [SKIP] C:\Users\you\.ssh\config (already linked)

[PATH]
  [SKIP] C:\Users\you\dotfiles\scripts already in PATH

Summary: 0 would be linked, 5 skipped, 0 would be backed up, 0 restored, 0 failed
```

### Example: applying on a machine with existing configs

```text
>> dotfiles bootstrap (apply)

[Links]
  [BACKUP] C:\Users\you\AppData\Roaming\Code\User\settings.json -> C:\Users\you\.dotfiles-backup\20260923-091500\AppData\Roaming\Code\User\settings.json
  [LINK] C:\Users\you\AppData\Roaming\Code\User\settings.json -> C:\Users\you\dotfiles\.vscode\settings.json
  [LINK] C:\Users\you\.bashrc -> C:\Users\you\dotfiles\shell\.bashrc
  [BACKUP] C:\Users\you\.gitconfig -> C:\Users\you\.dotfiles-backup\20260923-091500\.gitconfig
  [LINK] C:\Users\you\.gitconfig -> C:\Users\you\dotfiles\git\.gitconfig
  ...

Summary: 5 linked, 0 skipped, 2 backed up, 0 restored, 0 failed
Backups: C:\Users\you\.dotfiles-backup\20260923-091500 (undo with: bootstrap.ps1 -Restore)
```

Restart your terminal and VS Code afterwards.

## Bootstrap reference

```text
bootstrap.ps1 [-DryRun | -Restore] [-Home <dir>] [-DevDir <path>] [-G4Root <path>]
bootstrap.sh  [--dry-run | --restore] [--home <dir>]
```

PowerShell options take one dash (`-DryRun`), the bash script two (`--dry-run`).
`bootstrap.ps1` refuses anything it doesn't recognise, `--dry-run` included.

| Option | What it does |
|---|---|
| *(none)* | **Apply.** Back up anything in the way, then create the links. |
| `-DryRun` / `--dry-run` | Print exactly what apply would do. Changes nothing, including PATH and git config. Works without symlink permission, and warns if it's missing. |
| `-Restore` / `--restore` | Undo the latest run that backed something up (see [Undo an install](#undo-an-install)). On Linux and macOS it also removes the `.bashrc` hook line. Needs no symlink permission. |
| `-Home <dir>` / `--home <dir>` | Use `<dir>` as the home folder, for testing. The repo must be at `<dir>/dotfiles`. Skips the PATH edit, the Geant4 doctor, the env-var and Claude Code setup, and `git config --global`, so your real profile is never touched. |
| `-DevDir <path>` | *(`bootstrap.ps1` only)* Set the machine-level `DEV_DIR` (dev root, e.g. `C:\DEV`) without a prompt. Passed to `machine set --dev-dir`. |
| `-G4Root <path>` | *(`bootstrap.ps1` only)* Set the machine-level `G4_ROOT` (Geant4 install dir) without a prompt. Passed to `machine set --g4-root`. |

`-DryRun` and `-Restore` can't be combined.

On a real apply, `bootstrap.ps1` also runs `machine set` (defines
`DEV_DIR` and `G4_ROOT` for your user, prompting for any that aren't set and
weren't passed), `ai claude setup` (links `~/.claude/hooks`,
imports the shared `CLAUDE.md`, and asks before changing `settings.json`) and
`ai codex setup` (the shared conventions block in `~/.codex/AGENTS.md`); each is
skipped with a WARN when Python 3.10+ is missing. `bootstrap.sh` runs `ai claude setup`
and `ai codex setup` the same way. Dry run and restore skip them.

### Checks before anything changes

Every run starts with these checks. If one fails, the script prints why and
exits with code 2, **before changing anything**:

- The script is in `<home>/dotfiles` (compared as real paths, so a junction
  or a different letter case still counts).
- The OS is recognised (`bootstrap.sh`: Linux, macOS or Git Bash).
- `git` is installed (`bootstrap.sh`, apply and dry run).
- Symlinks can be created (apply only). On Git Bash the script sets
  `MSYS=winsymlinks:nativestrict`, so a refused link is reported rather than
  silently replaced by a copy.

### What happens to each target

| Target is… | Apply | Dry run |
|---|---|---|
| Already a link to the repo file | `[SKIP]` | `[SKIP]` |
| Missing | Create parent folders, link → `[LINK]` | `[WOULD LINK]` |
| A file, or a link pointing elsewhere (including a broken link) | Move it to the backup folder, then link → `[BACKUP]` + `[LINK]` | `[WOULD BACKUP]` + `[WOULD LINK]` |
| A directory | Left alone → `[FAIL]` | `[FAIL]` |

If creating a link fails after a backup, the original is moved straight back
and the target reports `[FAIL]`.

### Backups

- They live in `~/.dotfiles-backup/<yyyyMMdd-HHmmss>/`, mirroring each file's
  place under your home, e.g. `.ssh/config`. If a folder with that timestamp
  already exists, the new one gets a `-2`, `-3` suffix.
- A run that backs nothing up creates no folder.
- Each folder has a `manifest.txt`. Its first line names the script that wrote
  it; after that, each line is an original path and its backup path,
  separated by a tab:

  ```text
  # dotfiles backup manifest v1 (bootstrap.ps1)
  C:\Users\you\.gitconfig	C:\Users\you\.dotfiles-backup\20260923-091500\.gitconfig
  ```

### Exit codes

| Code | Meaning |
|---|---|
| 0 | Success |
| 1 | At least one target failed (see the `[FAIL]` lines) |
| 2 | Refused: bad arguments or a failed check. For a dry run, symlinks aren't available here. |

## Undo an install

```powershell
& "$HOME\dotfiles\bootstrap.ps1" -Restore
```

```bash
bash ~/dotfiles/bootstrap.sh --restore
```

Restore picks the newest backup folder that was written by the same script
and still lists files. For each file it:

1. Removes the target, but **only if it is a link into this repo**. If you
   have since replaced a link with your own file, restore reports `[FAIL]`,
   leaves both files alone, and exits 1.
2. Moves the original back → `[RESTORE]`.

When every file came back, the folder is renamed `<stamp>.restored`, so
running restore again moves on to the next older backup, or reports
`Nothing to restore`. Links that had nothing to back up (the target didn't
exist before) are left in place; delete them by hand if you want them gone.
Restore never changes `PATH`.

## Try it without touching your profile

`-Home` / `--home` runs the installer against a throwaway folder. The repo has
to appear at `<folder>/dotfiles`; a directory junction (Windows, no admin
needed) or a symlink (Linux, macOS) does that without copying:

```powershell
$h = "$env:TEMP\dotfiles-try"
New-Item -ItemType Directory $h | Out-Null
New-Item -ItemType Junction "$h\dotfiles" -Value "$HOME\dotfiles" | Out-Null
& "$HOME\dotfiles\bootstrap.ps1" -Home $h -DryRun
& "$h\dotfiles\bootstrap.ps1" -Home $h            # apply into $h

# Clean up: delete the junction on its own FIRST. A recursive delete through
# it (Remove-Item -Recurse in Windows PowerShell 5.1) would empty the repo.
[System.IO.Directory]::Delete("$h\dotfiles", $false)
Remove-Item $h -Recurse -Force
```

```bash
h="$(mktemp -d)"
ln -s ~/dotfiles "$h/dotfiles"
bash "$h/dotfiles/bootstrap.sh" --home "$h" --dry-run
bash "$h/dotfiles/bootstrap.sh" --home "$h"
rm "$h/dotfiles" && rm -rf "$h"                    # remove the link first
```
