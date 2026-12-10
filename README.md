# dotfiles

My personal setup, shared as is. It holds configuration for Git, SSH, Bash,
VS Code, Python (Ruff), a Windows Geant4/C++ toolchain, Claude Code and Codex,
plus a set of small command-line tools (the [Managers](#managers)). One command
links the configs into your profile. Existing files are never deleted: they are
moved to a timestamped backup folder, and one more command puts them back.

**No support is promised.** Issues and pull requests may go unanswered. Read the
scripts before you run them, and expect to adapt the configs to your own
machines.

- **Windows:** `bootstrap.ps1` (Windows PowerShell 5.1 or PowerShell 7)
- **Linux, Raspberry Pi, Git Bash:** `bootstrap.sh` (bash 3.2 or newer)
- **macOS:** `bootstrap.sh` has a macOS branch, but it has never been run on
  macOS. Treat it as untested.

**Optional private overlay.** What must not be public (per-device HOMEREPO
stores and machine notes, per-machine git settings) lives in a separate private
Git repo, the *private overlay*: `~/dotfiles-private`, or the folder named by
`DOTFILES_PRIVATE`. Everything works without it. When it exists, `bootstrap`
links `<overlay>/git/.gitconfig.local` to `~/.gitconfig.local`, and `homerepo`
keeps its stores in `<overlay>/homerepo/`. To use your own, create a repo of
that name (`git init ~/dotfiles-private`). See
[`homerepo/README.md`](homerepo/README.md) and
[ADR 0008](docs/adr/0008-public-repo-with-private-overlay.md).

> **New here? Follow [`SETUP.md`](SETUP.md):** a step-by-step procedure plus a
> guide that explains each step. The scripts assume the repo lives at
> `~/dotfiles`, and a few files carry the author's identity and Windows paths.

---

## Contents

- [What gets installed](#what-gets-installed)
- [Managers](#managers)
- [Before you install](#before-you-install)
- [Install](#install)
- [Bootstrap reference](#bootstrap-reference)
- [Undo an install](#undo-an-install)
- [Try it without touching your profile](#try-it-without-touching-your-profile)
- [Geant4 toolchain doctor (Windows)](#geant4-toolchain-doctor-windows)
- [Conda environments](#conda-environments)
- [Audio transcription](#audio-transcription)
- [Repository layout](#repository-layout)
- [Day-to-day use](#day-to-day-use)
- [Known limitations](#known-limitations)
- [Troubleshooting](#troubleshooting)
- [License](#license)

---

## What gets installed

Both installers create the symlinks below. On Linux and macOS, `bootstrap.sh`
keeps your `~/.bashrc` and appends one line that sources `shell/.bashrc`
instead of linking it. Because they are links, not
copies, editing a config in your profile edits the file in this repo, and a
`git pull` updates your profile.

| Repo file | Linked to | Notes |
|---|---|---|
| `.vscode/settings.json` | VS Code user `settings.json` | Windows: `%APPDATA%\Code\User`; Linux: `~/.config/Code/User`; macOS: `~/Library/Application Support/Code/User`. `bootstrap.sh` skips it when VS Code isn't installed |
| `shell/.bashrc` | `~/.bashrc` | Windows (both installers): replaces the whole file. Linux, macOS: sourced from your existing `~/.bashrc` |
| `git/.gitconfig` | `~/.gitconfig` | Holds the public identity of the author; includes `~/.gitconfig.windows` and `~/.gitconfig.local` when present |
| `git/.gitconfig.windows` | `~/.gitconfig.windows` | Windows only: `sshCommand` (put `safe.directory` entries in `~/.gitconfig.local`) |
| `git/.gitignore_global` | `~/.gitignore_global` | Global ignore patterns |
| `ssh/config` | `~/.ssh/config` | Only key names, no key material; `bootstrap.sh` sets mode 600 |
| `shell/Microsoft.PowerShell_profile.ps1` | `<Documents>\PowerShell\Microsoft.PowerShell_profile.ps1` | Windows only (`bootstrap.ps1`); `<Documents>` is your Documents folder |

In addition:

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

---

## Managers

The command-line tools of this repo. Each one is started by `bin/<manager>`
(bash) or `bin/<manager>.cmd` (Windows), and `<manager> --help` lists its
subcommands. Every command that changes files has `--dry-run`. The full
description of a manager, with all its subcommands and options, is the
docstring at the top of its module.

| Manager | What it does | Details |
|---|---|---|
| `ai` | Wires Claude Code and Codex: settings, skills, hooks, HUD, plugins and MCP servers (`ai bootstrap`, `ai claude ...`, `ai plugins install`, `ai mcp`, `ai codex setup`) | [`ai/__init__.py`](scripts/managers/ai/__init__.py), [`claude.py`](scripts/managers/ai/claude.py), [`plugins.py`](scripts/managers/ai/plugins.py), [`mcp.py`](scripts/managers/ai/mcp.py), [`codex.py`](scripts/managers/ai/codex.py); [Claude Code on a new machine](#claude-code-on-a-new-machine) |
| `homerepo` | HOMEREPO, the per-device router of all projects: set up a device, link its store, register projects, find a project by name | [`homerepo.py`](scripts/managers/homerepo.py), [`homerepo/README.md`](homerepo/README.md); [Projects by name](#projects-by-name) |
| `machine` | Machine setup: the dev environment variables (`DEV_DIR`, `G4_ROOT`, `STUDIES_ROOT`), the PowerShell profile and conda environments | [`machine.py`](scripts/managers/machine.py); [Conda environments](#conda-environments) |
| `g4` | Geant4 on Windows: build it with MSVC, Ninja and vcpkg (`g4 build`) and check the toolchain (`g4 doctor`) | [`g4.py`](scripts/managers/g4.py); [Geant4 toolchain doctor](#geant4-toolchain-doctor-windows) |
| `gitx` | Git helpers: make local branches and tags match the remote after merges (`gitx clean`), quick commit and push (`gitx push`, alias `gpq`) | [`gitx.py`](scripts/managers/gitx.py) |
| `ocr` | PDF to markdown with Mistral OCR, plus audio transcription and a lighter markdown copy (`ocr transcribe`, `ocr trim`) | [`ocr.py`](scripts/managers/ocr.py); [PDF to markdown](#pdf-to-markdown-mistral-ocr), [Audio transcription](#audio-transcription) |

The rules every manager follows are in [Manager rules](#manager-rules).

---

## Audio transcription

Install the Mistral SDK into your Python environment:

```powershell
py -m pip install --upgrade mistralai
```

Create a key in [Mistral Studio](https://console.mistral.ai/) and set
`MISTRAL_API_KEY` in your local environment. Keep the key out of this repository.

Better, store it once per machine in the OS keyring (Windows Credential Manager,
macOS Keychain, Secret Service on Linux) with a hidden prompt; the scripts read it
from there when `MISTRAL_API_KEY` is unset, so it never sits in your shell
environment or history:

```powershell
py -m pip install keyring
py -m keyring set mistral api_key
```

`MISTRAL_API_KEY` still wins when set (CI, a one-off run). A headless machine with
no keyring service keeps the variable in a `chmod 600` file outside the repo,
sourced by the shell profile. Never pass the key as a command argument.
With the managers on `PATH` (any folder, any OS):

```powershell
ocr transcribe "path/to/conversation.wav" --dry-run
ocr transcribe "path/to/conversation.wav"
```

On Linux use `python` or `python3` instead of `py`; the same script and options
apply. The real command uploads the audio to Mistral. It saves the complete API
response as `conversation.json` and a UTF-8 transcript as `conversation.txt`
beside the audio, and prints the transcript:

```text
[0.0s–3.2s] speaker_1: Hello, how are you?
```

Existing outputs move to `<name>.bak.<timestamp>` before replacement; the audio
is untouched. `--dry-run` previews uploads, backups and writes without needing
the SDK or API key and without making changes. Missing files, credentials,
dependencies, failed requests and unusable segments report an error with a
nonzero exit code. API failures report elapsed time, exception type and HTTP
status when available, distinguishing timeouts from rejected requests without
printing credentials or response bodies. A write failure can leave partial new outputs; previous
outputs remain available in their backups.

The command uses `voxtral-mini-transcribe-3` with diarization and segment
timestamps, following the [official guide](https://docs.mistral.ai/studio/audio/speech-to-text/diarize-speakers).
Speaker labels distinguish voices within that recording; review them before
replacing labels with names. Audio conversion is manual. If Mistral rejects an
M4A recording, try converting it with FFmpeg and submit the WAV file:

```powershell
ffmpeg -i conversation.m4a -vn -c:a pcm_s16le conversation.wav
```

Run the offline mocked tests with
`python -m unittest discover -s scripts/shared/tests -p "test_mistral_transcribe.py" -v`.
They do not upload audio or incur API charges.

## PDF to markdown (Mistral OCR)

`ocr` converts scientific PDFs (figures, tables, equations, references)
into folders of markdown and assets with the Mistral OCR API. It is the `ocr`
Manager (`bin/ocr`, `bin/ocr.cmd`), which runs `scripts/shared/mistral-ocr.py`
with the same options (`ocr --help`).

```powershell
py -m pip install --upgrade mistralai rich   # rich is optional: plain output without it
ocr paper.pdf --dry-run                      # preview: no upload, no writes
ocr paper.pdf                                # convert (markdown + lighter markdown)
ocr a.pdf b.pdf "papers/*.pdf" inbox/ -o notes   # a batch, outputs in notes/<name>/
```

It needs `MISTRAL_API_KEY` (see above). The PDF is uploaded to Mistral, processed with
`mistral-ocr-latest` (billed per page) and the upload is deleted afterwards. Output,
next to the PDF, or in `DIR/<name>/` with `-o DIR`.

Several PDFs can be given at once: files, wildcard patterns (the script expands them,
so `"papers/*.pdf"` works in PowerShell too) and folders (the `*.pdf` files directly
inside). A PDF named twice is converted once. Each PDF's output comes under an
`[i/n] <name>.pdf` header. A failed PDF is reported and the batch goes on. A final
table lists what was converted, already done or failed, and the exit code is 1 when
any PDF failed. The API key is checked once; Ctrl-C stops the batch.

After the conversion the PDF is moved into the output folder's `not_to_use/`, so
the folder you converted from is left with only the output folders. The full markdown
goes there too: the lite one is the text to read. Nothing in `not_to_use/` is ever
replaced; if the PDF cannot be moved it stays where it was, with a warning.

The PDF is also renamed `<year>_<Author>_<keywords>.pdf`, for
example `2026_Dupont_Monte_Carlo_simulation_impact_free.pdf`, and the output folder
and markdown take the same name (`paper` below). The title, year and first author
come from Crossref when the first page prints the paper's own DOI, otherwise from
the first heading, the line of names under it and the first year on that page.
`<Author>` is the first author's family name (left out if not found); `<keywords>`
are the first 5 title words (`--keywords N`) without filler words such as *of*,
*the*, *on*. Accents become plain ASCII, only letters, digits and `-` are kept, and
the name is capped at 60 characters. If the title or year is not found, or the new
name is already taken, everything keeps its original name and a warning says so.
The chosen name is printed (`Name: <stem>`) before anything is written.

Running it again on the same PDF (`paper/not_to_use/paper.pdf`, or its old path)
converts nothing: the output folder already holds `assets/ocr.json`, so it prints
`Already converted` and exits 0 with no check and no API call. `--force` redoes the
OCR; `--from-json --force` rebuilds for free. On a folder converted before
`not_to_use/` existed, that run tidies it, still for free: the PDF next to the folder
and the root `paper.md` (when `paper.lite.md` exists) move into `not_to_use/`, and
the markdown's `assets/` links become `../assets/`. `--dry-run` shows the moves first;
a folder argument only lists the PDFs directly inside it, so re-run a folder of
converted papers with a pattern: `ocr "Literature/*/not_to_use/*.pdf" --dry-run`.

Nothing is billed until every check passes: the file is a real PDF under Mistral's
50 MiB limit, the output folder accepts a test write as deep as the deepest output
path (Windows long paths, permissions, OneDrive), and Mistral accepts the API key
(a free call). The paid OCR response is saved next to the PDF as
`<pdf-stem>.ocr-<timestamp>.json` the moment it arrives. If a later step fails, the
error names that file and the `--from-json` command that rebuilds without paying
again; after a successful run it is removed (the same response is in
`assets/ocr.json`).


```text
paper/
├── paper.lite.md        the text to read: no page furniture or back matter
├── not_to_use/
│   ├── paper.pdf        the original PDF
│   └── paper.md         full text: LaTeX equations, inline tables, figures,
│                        numeric citations [12] linked to the reference list
│                        (--no-lite: no lite file, paper.md at the root)
└── assets/
    ├── img-0.jpeg ...   figures
    ├── references.md    full reference list, one anchor (#ref-N) per entry
    ├── references.bib   BibTeX from Crossref; unresolved entries kept as @misc
    └── ocr.json         raw OCR response
```

| Option | Effect |
| --- | --- |
| `-o DIR` | Parent of the output folders: each PDF goes to `DIR/<name>/`, which follows the rename (default `<name>/` beside the PDF). `DIR` is created when missing. |
| `--no-lite` | Do not write `<stem>.lite.md` (written by default; `--lite` is still accepted); the full `<stem>.md` then stays at the folder's root. The lite file drops running headers, page counters, acknowledgements, funding, declarations and the references pointer; keeps appendices. |
| `--pages 0-5` | Only OCR these 0-based pages (`0,2-4` works too). |
| `--from-json [PATH]` | Rebuild from a saved `ocr.json` (default `DIR/assets/ocr.json`) without calling Mistral or paying again. An explicit `PATH` needs a single PDF. |
| `--no-resolve` | Skip the Crossref lookup of the references; no `references.bib`. The paper's own title lookup still runs. |
| `--no-rename` | Keep the PDF name; the output folder and markdown use it too. |
| `--keywords N` | Title keywords in the new name, 1 to 12 (default 5). |
| `--force` | Replace an existing output folder (the original or the renamed one); the old one moves to `DIR.bak.<timestamp>`. Without it an existing folder is refused, or the rename is skipped. |
| `--dry-run` | Show every action; no network, no writes. |
| `--model NAME`, `--no-color` | Other OCR model; plain output. |

Notes:

- Crossref lookups send each reference's text to `api.crossref.org` (free, no key).
  A match is only accepted when the title and at least two of year, volume, first
  page and first author agree, so some real references stay unresolved rather
  than resolve to the wrong record; the run warns with their numbers.
- Only numeric citations are linked; author-year citations are left as they are.
- Tables are inline markdown, so merged cells are flattened.
- To trim a markdown file you already have: `ocr trim file.md`
  writes `file_lite.md` (same trimming as `<stem>.lite.md`).

Run the offline mocked tests (no Mistral or Crossref calls) with
`python -m unittest discover -s scripts/shared/tests -v`.

## Before you install

1. **Clone to `~/dotfiles`.** The installers refuse to run from anywhere else,
   because the VS Code settings reference `~/dotfiles/...` paths directly.
2. **Windows: allow symlinks.** Turn on **Developer Mode** (Settings → System →
   For developers), or run the installer from an admin shell. Without either,
   `bootstrap.ps1` stops before changing anything.
3. **Make the configs yours.** If you're not the author, edit these first:
   - `git/.gitconfig`: override `user.name` and `user.email` in
     `~/.gitconfig.local` (see [`SETUP.md`](SETUP.md) for why not here).
   - `ssh/config`: the `IdentityFile` names.
   - `.vscode/settings.json`: `templates.Author`, and the Geant4/CMake/vcpkg
     block if you don't build Geant4 projects.
4. **Preview first.** Run a dry run and read what would happen (next section).

Prerequisites: `git` and VS Code. `bootstrap.sh` refuses to run without `git`.
Nothing else is installed or downloaded.

---

## Install

On a new machine, `setup.sh` (Linux, macOS, Raspberry Pi) and `setup.ps1`
(Windows) install the prerequisites, clone, create the private overlay and run
the installer below for you: see [`SETUP.md`](SETUP.md#quick-path-the-setup-scripts).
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

---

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

---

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

---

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

---

## Geant4 toolchain doctor (Windows)

`g4 doctor` (`bin/g4.cmd`, Windows only) checks that the machine can configure, build and run
Geant4 applications with the shared VS Code settings. It checks:

- MSVC, Ninja, PowerShell 7 and CMake
- a standalone vcpkg with `hdf5`
- `G4_ROOT` and `GEANT4_DATA_DIR`, including every dataset
- `PATH` entries for the Geant4 and vcpkg DLLs
- the canonical `$env:DEV_DIR\GEANT4` paths
- stale CMake Tools kits, and whether VS Code `settings.json` is still linked

```powershell
g4 doctor                                    # report only (also run by bootstrap.ps1)
g4 doctor --fix                              # apply safe, reversible fixes
g4 doctor --fix --dry-run                    # show the fixes, apply none
g4 doctor --canonical-root D:\GEANT4         # override the default $env:DEV_DIR\GEANT4
g4 doctor --search-roots D:\GEANT4,E:\GEANT4 # where to look if G4_ROOT is wrong
```

What `--fix` changes:

- It sets user-scope environment variables, appends to the user `PATH` (the raw
  registry value, so `%VARS%` entries stay unexpanded) and creates directory
  junctions.
- It prunes stale CMake kits, keeping a copy of the kits file as
  `cmake-tools-kits.json.bak.<stamp>`.
- It re-links `settings.json` only when the file is identical to the repo
  version, and keeps the old file as `settings.json.bak.<stamp>`.

Each line of the report is `[OK]`, `[FIXED]`, `[WARN]`, `[FAIL]` or
`[INFO]` (`[WOULD]` with `--dry-run`), and `g4 doctor` exits 1 if anything is still failing. After fixes,
fully quit VS Code, reopen your terminals, and run **CMake: Delete Cache and
Reconfigure**.

---

## Conda environments

An **Env spec** is a hand-curated `conda/envs/<name>.yml` that lists only an
environment's direct dependencies (conda-forge, with pip as fallback). It is
the source of truth used to rebuild that environment on another machine.

A **Tracked env** is a conda environment that has an Env spec committed in this
repo. Environments without a spec are local-only and not tracked.

### Workflow

**On your development machine:**

1. Create a new conda environment or modify an existing one.
2. Draft a spec from it: `machine conda draft --name <name>` (an existing spec
   is never overwritten unless you add `--force`; it is then moved to
   `<name>.yml.bak.<timestamp>`)
3. Review and trim the spec file (`conda/envs/<name>.yml`). Remove anything
   unnecessary; check the channels column with `conda env create --dry-run -f conda/envs/<name>.yml`.
4. Commit the spec.

**On another machine:**

1. Pull the updated repo.
2. Restore all tracked environments: `machine conda restore`
3. To sync changes to an existing environment: `machine conda restore --update`
   (adds missing packages, never removes any). Limit either command to some
   envs with `--name GEANT4,mpa3kit`; preview with `--dry-run`.
4. To Reinstall an environment from scratch:
   `machine conda restore --name <name> --reinstall` (requires `--name`, can't be
   combined with `--update`). The old environment is kept as `<name>__old` until
   the new one is created; if creation fails, the half-built one is removed and
   the old environment is restored.

On a fresh Anaconda install, restore stops with `[FAIL] the 'defaults' channel
is configured`. Run it once as `machine conda restore --fix-channels`: it
removes `defaults` from every `.condarc` that lists it, adds `conda-forge` and
sets `channel_priority strict`, then restores. This changes conda's config for
the whole machine, so plain `conda install` goes conda-forge-only too.

### On Linux and macOS

Use the raw conda commands instead of PowerShell scripts:

```bash
# Create a new environment from a spec
conda env create -f conda/envs/<name>.yml

# Update an existing environment
conda env update -n <name> -f conda/envs/<name>.yml

# Rebuild an environment from scratch
conda env remove -n <name> -y
conda env create -f conda/envs/<name>.yml
```

### Channels and pip fallback

Specs use conda-forge as the primary channel with `nodefaults` to keep solves
predictable. If a package isn't on conda-forge, it falls back to pip. To
verify, inspect the channel column in `conda env create --dry-run -f <spec>`.

`nodefaults` in a spec is not enough on its own: when a `.condarc` lists
`defaults`, conda still checks Anaconda's channels and fails with
`CondaToSNonInteractiveError`. On Linux and macOS, remove it by hand:
`conda config --remove channels defaults` (add `--file <path>` if
`conda config --show-sources` shows it in another file), then
`conda config --add channels conda-forge` and
`conda config --set channel_priority strict`.

Some packages in the specs are local editable installs, listed as trailing
comments in the `.yml` files. After creating the environment, install them
manually:

```bash
pip install -e <path-to-package>
```

---

## Claude Code on a new machine

`ai bootstrap` gives another machine the same Claude Code setup in one command: the plugin-version line at session start, the shared hooks, skills, `CLAUDE.md` and settings, and the plugins. It checks that the repo is at `~/dotfiles` and that `git`, `node` and `claude` are on the PATH, then runs `ai claude setup` and `ai plugins install --client claude`, and finally checks that `~/.claude/hooks` links to the repo and that `settings.json` has the shared hook events. It does not touch git, SSH, VS Code or the PowerShell profile; run `bootstrap.ps1` or `bootstrap.sh` for those. `ai` is `bin\ai.cmd` from PowerShell and `bin/ai` from Git Bash, Linux and macOS (code: `scripts/managers/ai/claude.py`).

```powershell
git clone https://github.com/rtonneau/dotfiles "$HOME\dotfiles"
& "$HOME\dotfiles\bin\ai.cmd" bootstrap --dry-run        # preview; changes nothing
& "$HOME\dotfiles\bin\ai.cmd" bootstrap                  # interactive
& "$HOME\dotfiles\bin\ai.cmd" bootstrap --yes            # non-interactive
& "$HOME\dotfiles\bin\ai.cmd" bootstrap --skip-plugins   # hooks, skills, settings only
```

The steps also run on their own: `ai claude setup` (hooks link, skills, `CLAUDE.md` import, settings, and on Windows Git's `sh.exe` on the User PATH), `ai claude sync-skills`, `ai claude sync-settings` (`--check` reports only) and `ai codex setup`. Each takes `--dry-run` and `--help`. Links are junctions on Windows (no Developer Mode needed) and symlinks elsewhere; a file that is changed is first copied to a `backups` folder, and nothing is deleted. On Linux and macOS, `ai claude sync-settings` leaves out the Windows-only `powershell.exe` hook.

Restart Claude Code afterwards. Exits 1 if a check or step failed, otherwise 0.

---

## Claude Code and Codex plugins and skills

`ai plugins install` installs the Claude Code and Codex plugins listed in `scripts/shared/plugins.json`, then the unslop skill. `ai` is `bin\ai.cmd` from PowerShell and `bin/ai` from Git Bash, Linux and macOS (code: `scripts/managers/ai/plugins.py`); it works the same on every OS. It is not run by `bootstrap.ps1`; you can run it at any time.

It runs three steps, and a failing step does not stop the others:
1. `claude`: adds the marketplaces and installs each plugin with `claude plugin install`. It also removes the old `mattpocock-skills@claude-plugins-official` copy if present.
2. `codex`: adds the marketplaces with `codex plugin marketplace add` and installs each plugin with `codex plugin add`.
3. `skills`: the unslop skill, installed with `npx -y skills add theclaymethod/unslop -g -y`.

A manifest entry with a `clients` list (`["claude"]`, `["codex"]`) goes to those clients only.

Installs:
- 8 plugins from `scripts/shared/plugins.json`: grill-plan-ship, superpowers, mattpocock-skills, planning-with-files, deep-review, clangd-lsp, rust-analyzer-lsp, bumps
- 1 skill: unslop

With `--client all` (the default), a client whose CLI is not on the PATH is skipped. `--client claude` or `--client codex` runs one client only, and a missing CLI is a failure. A missing `npx` only affects the unslop step. Exits 1 if any step failed, otherwise 0.

```bash
ai plugins install                   # all clients, interactive: asks [s]kip/[u]pdate for installed items
ai plugins install --client codex    # one client only (all|claude|codex)
ai plugins install --yes             # non-interactive: skip already-installed items
ai plugins install --update          # update every installed plugin and the unslop skill
ai plugins install --dry-run         # show what would run; installed items are skipped (unless --update)
```

On Codex, `--update` only upgrades the marketplaces. Installed Codex plugins are not re-added, so run `codex plugin add <plugin@marketplace>` by hand if one must be refreshed.

### claude-hud status line

`ai claude hud` installs [claude-hud](https://github.com/jarrodwatts/claude-hud), the Claude Code status line, and configures it. It is separate from `ai plugins install` because the HUD also needs a `statusLine` entry and a config file. It runs four steps, and a failing step does not stop the others:
1. adds the `jarrodwatts/claude-hud` marketplace;
2. installs `claude-hud@claude-hud`;
3. runs the plugin's own installer, which copies the launcher into `~/.claude/plugins/claude-hud/`, backs up `settings.json` and sets `statusLine` (Windows: `scripts/setup.mjs --shell gitbash`, which also writes the `statusline.cmd` shim; Linux and macOS: `hud.mjs --shell posix`);
4. copies `claude/claude-hud-config.json` to `~/.claude/plugins/claude-hud/config.json`.

Needs `claude` and `node` on the PATH. A foreign `statusLine` or a differing `config.json` is only replaced after a confirmation, or with `--overwrite` (the old `config.json` is kept as `config.json.bak`).

```bash
ai claude hud               # interactive
ai claude hud --yes         # non-interactive: installs what is missing, replaces nothing
ai claude hud --overwrite   # also replace a foreign statusLine and a differing config.json
ai claude hud --update      # update the plugin if installed
ai claude hud --dry-run     # show what would run
```

To change the HUD, edit `claude/claude-hud-config.json` and rerun with `--overwrite`.

### MCP servers

`ai mcp` (code: `scripts/managers/ai/mcp.py`) manages the MCP servers listed in `scripts/shared/mcp-servers.json` (the MCP manifest) in Claude Code (user scope, through `claude mcp`) and Codex (`~/.codex/config.toml`, edited in place with a `config.toml.bak` backup). It is not run by `bootstrap.ps1`, because the servers need tokens and running apps (Jupyter, Android Studio).

The manifest has `jupyter` (`jupyter-mcp-server`), `word` (`word-mcp-live`, Codex only), `android-studio`, a stdio bridge to the MCP server inside Android Studio that is kept in this repo at `mcp/android-studio/android-studio-mcp.py`, `literarthur`, the Dashboard MCP bridge of the LiterArthur repository (`literarthur mcp`; the `literarthur` command is installed by that repository's `dashboard/install.ps1`), and the ArtCraft apps `deckcraft`, `figcraft` and `pdfcraft` (see below). A server configured in a client but not in the manifest, such as Codex's own `node_repl`, is unmanaged: `list` shows it and nothing else touches it.

```bash
ai mcp                                       # list: pin vs latest per client, plus unmanaged servers
ai mcp install jupyter word                  # install or re-apply; keeps an existing pin, else pins the latest
ai mcp install                               # asks which servers to install (--all: every one except mcp-hub)
ai mcp update                                # move every installed server to the latest version
ai mcp update jupyter --client codex         # one server, one client (all|claude|codex)
ai mcp remove word                           # managed servers only
ai mcp install jupyter --env JUPYTER_TOKEN=<token>   # set or rotate a secret (--env is repeatable)
ai mcp update --dry-run                      # show what would change
```

The version is pinned in each client's config (`jupyter-mcp-server==2.2.5`), never in the repo, and fetched with uvx before it is written, so the first start does not time out. A secret such as `JUPYTER_TOKEN` comes from `--env`, else from the existing config of either client, else a hidden prompt; it never goes in the repo. `--yes` turns prompts off. Restart Claude Code / Codex after a change. In the PowerShell profile, `mcps` runs `ai mcp list`.

The OS changes a few details. On Windows, `npx` servers are registered as `cmd /c npx ...`, the repo's Python servers run with `python`, and uv is installed with winget when `uvx` is missing. On Linux and macOS they run with `python3`, and uv is not installed for you.

#### MCP hub

`ai mcp install mcp-hub` (preview with `--dry-run`) registers the MCP hub, `mcp/mcp-hub/mcp-hub.py`, in place of the Hub-served servers, so each client has one registration to manage. The Direct servers (`"direct": true`: `jupyter`, `solidcraft`, `orket`) stay registered themselves. The hub lists, describes and calls the servers behind it, installs or updates them through `ai mcp`, and can add a server for one machine only (the Hub overlay). `remove mcp-hub` rolls back. See [mcp/mcp-hub/README.md](mcp/mcp-hub/README.md).

#### Adding a server

Add an entry to `scripts/shared/mcp-servers.json`; the code needs no change. `kind` is one of:

- `uvx` / `npx`: a PyPI / npm `package` (uvx: `entry` when the command name differs from the package). Pinned and updated by `ai mcp`.
- `local`: a script kept in this repo (`path`, repo-relative) run with `command` (a string, or `{ "windows": ..., "linux": ... }`).
- `command`: a program you install yourself, such as DeckCraft. `command` is the program (absolute path or a name on PATH), or a list of candidates of which the first that exists is used (DeckCraft installs to `C:\Program Files\DeckCraft\` or, through the ArtCraft Launcher, `C:\Program Files\ArtCraft\DeckCraft\`), and `args` its arguments. It has no version: `ai mcp` writes it into the clients, `list` checks it matches the manifest, and `update` re-applies it when the manifest's command or args change. `install` is an optional hint shown when the program is missing.

Optional fields for every kind: `args` (or `live` + `headless`: the args of Live mode and Headless mode), `env` (plain values), `secrets` (env var names only), `clients`, `codex` (timeouts) and `direct` (`true`: registered in the clients even with the MCP hub). `node --test tests/managers/ai-mcp.test.js` checks the entry.

#### ArtCraft apps (DeckCraft, FigCraft, PdfCraft, GridCraft, WordCraft, VectorCraft, PhotoCraft, SolidCraft, AniCraft, Craft Anything)

Each ArtCraft app ships a `<app>-cli` with an `mcp` subcommand; the manifest has one `command` entry per installed app. Install the apps first (on Windows `ai mcp` looks in both `C:\Program Files\<App>` and `C:\Program Files\ArtCraft\<App>`, where the ArtCraft Launcher puts some of them; on Linux `<app>-cli` must be on PATH).

| Entry | Runs | Mode |
|---|---|---|
| `deckcraft` | `deckcraft-cli mcp --connect 7990` | drives the open window: start `deckcraft.exe --control 7990` |
| `figcraft` | `figcraft-cli mcp --attach 7991` | drives the open window: start `figcraft.exe --control 7991` |
| `pdfcraft` | `pdfcraft-cli mcp` | headless only (PdfCraft's MCP has no connected mode) |
| `gridcraft` | `gridcraft-cli mcp --connect 7992` | drives the open window: start `gridcraft.exe --control 7992` |
| `wordcraft` | `wordcraft-cli mcp --connect 127.0.0.1:7993` | drives the open window (`wordcraft.exe --control 7993`); headless when it is not running |
| `vectorcraft` | `vectorcraft-cli mcp --connect 7979` | drives the open window (`vectorcraft.exe --control 7979`); headless when it is not running |
| `photocraft` | `photocraft-cli mcp --bridge 7993` | drives the open window (`photocraft.exe --control 7993`); headless when it is not running |
| `solidcraft` | `solidcraft-cli mcp --headless` | headless (its connected mode takes a `--token`; not set up) |
| `anicraft` | `anicraft-cli mcp` | headless only |
| `craft-anything` | `craft-anything-cli mcp` | headless only; finds Ghidra through `GHIDRA_INSTALL_DIR` (check with `craft-anything-cli doctor`) |

```powershell
ai mcp install deckcraft figcraft pdfcraft gridcraft wordcraft vectorcraft solidcraft anicraft craft-anything
& "C:\Program Files\DeckCraft\deckcraft.exe" --control 7990   # before using the deckcraft MCP
& "C:\Program Files\FigCraft\figcraft.exe" --control 7991     # before using the figcraft MCP
```

Each app gets its own port so they can run together. To change one, edit the port in the entry's `args` and run `ai mcp update <name>`. For another ArtCraft app, check `<app>-cli mcp --help` for its connect flag (DeckCraft uses `--connect`, FigCraft `--attach`, some have none) and add an entry the same way.

---

## Repository layout

```text
dotfiles/
├── bootstrap.ps1              Windows installer (links, PATH, Geant4 doctor)
├── bootstrap.sh               Linux / macOS / Git Bash installer
├── dotfiles.code-workspace    VS Code workspace for editing this repo
├── .vscode/settings.json      VS Code user settings (linked into your profile)
├── git/
│   ├── .gitconfig             Global git config: identity, editor, VS Code diff/merge tool
│   ├── .gitconfig.windows     Windows-only git settings (sshCommand, safe.directory)
│   └── .gitignore_global      Global ignore patterns (OS, editors, Python, Rust, env files, logs)
├── shell/.bashrc              Uses the systemd ssh-agent socket if present, else starts ssh-agent; loads keys; sets GIT_SSH on Windows; adds bin/ to PATH on Linux/macOS
├── shell/systemd/ssh-agent.service   Linux user unit: ssh-agent on a fixed socket (install steps in its header)
├── shell/Microsoft.PowerShell_profile.ps1   PowerShell profile (linked by bootstrap.ps1 on Windows)
├── ssh/config                 github.com host entry with AddKeysToAgent
├── homerepo/                  HOMEREPO docs (README.md, SETUP-DEVICE.md); the per-device stores live in the private overlay
├── tools/
│   ├── ruff.toml              Ruff lint/format settings (line length 79; used via ruff.configuration)
│   └── cspell.json            Spell-check dictionary for physics / scientific Python words
├── bin/                       Manager launchers: bin/<manager> (bash) and bin/<manager>.cmd (Windows); ai, homerepo, machine, g4, gitx, ocr
├── scripts/
│   ├── managers/                  The Managers: one Python package, one module per manager (run.py, common.py, ai/)
│   │   └── tests/                     pytest tests of the Managers
│   └── shared/                    Data files and shared Python scripts read by the Managers
│       ├── build-geant4.features.json Geant4 build features of `g4 build` (vcpkg packages and cmake flags)
│       ├── mcp-servers.json           MCP manifest read by `ai mcp`
│       └── plugins.json               Plugin and marketplace list read by `ai plugins install`
├── tests/                     Node tests, black box: managers/ (the bin/ launchers), hooks/, mcp/ (node --test "tests/**/*.test.js")
├── mcp/
│   ├── android-studio/        stdio bridge to Android Studio's MCP server (android-studio MCP entry)
│   └── mcp-hub/               the MCP hub (mcp-hub MCP entry)
├── claude/                    Claude Code wiring: shared CLAUDE.md, settings, hooks, skills, HUD config
├── conda/
│   └── envs/                  Tracked conda environment specs
├── .github/workflows/         CI: node and pytest suites on every push
└── docs/                      ADRs (docs/adr/), designs and plans of larger changes
```

### Manager rules

The scripts are Managers (ADR 0007). Their rules are in `AGENTS.md` (Managers): one Python package (3.10+, standard library only), one module per manager, `bin/` launchers, subcommands named by verb, a `--dry-run` on every command that changes files, and files moved to `<name>.bak.<timestamp>` instead of deleted. Data files go in `scripts/shared/`.

---

## Day-to-day use

- **Change a setting:** edit it in VS Code or in your profile as usual. The
  link writes straight into this repo; review with `git diff` and commit.
- **Get updates on another machine:** `git -C ~/dotfiles pull`. The links pick
  up the changes; restart VS Code and your shell.
- **Add a new config file:** put it in the repo and add one line to the link
  list in each installer. In `bootstrap.ps1` that's the `$Links` array; in
  `bootstrap.sh`, the `link_one` calls. Run a dry run, then apply.
- **Never commit secrets.** Because the configs are linked, tools that write
  to your global config write into this repo. Examples: `git config --global`,
  credential helpers, `gh auth setup-git`. Check `git diff` before every commit.

## Projects by name

Act on a local dev project from anywhere, by name:

```powershell
p dotfiles                       # cd to the project
inp dotfiles gitx clean --dry-run   # run a command there, then come back (Windows also: in)
gitx clean dotfiles               # gitx clean takes the project name directly
homerepo find --refresh          # rescan after adding a repo
```

Project names tab-complete. `homerepo find` scans `${DEV_DIR}` for git repos (depth 4, not inside a repo), plus the `extra` folders and `aliases` of `scripts/shared/projects.json` (`ignore` globs skip folders). The scan is kept per machine in `scripts/shared/projects/<hostname>.json`, which is gitignored (local only). A name that matches two repos is an error: type `parent/name` or add an alias. `in` is PowerShell only, since it is a bash keyword.

`gpq` is a shell alias for `gitx push` (stage all, commit, push the current branch): `gpq "fix: typo"`, or `gpq` for the default message.

Aliases are short extra names, edited by hand in the `aliases` map of `scripts/shared/projects.json`. A value is either a project name (or `parent/name`), looked up in the scan so it works on every machine, or a path (`~/...`, `${DEV_DIR}/...`, absolute):

```json
"aliases": { "gps": "grill-plan-ship", "notes": "~/notes" }
```

`p gps` then goes to grill-plan-ship. An alias wins over a repo of the same name, never points at another alias, and fails with an error if its target is unknown or ambiguous. Aliases tab-complete like project names.

---

## Known limitations

Known and not fixed:

- **`.vscode/settings.json`** carries Windows-only Geant4/CMake/vcpkg settings
  that apply to every CMake project, and `templates.Author`. Edit them before
  linking it if you do not build Geant4 projects.
- **`shell/.bashrc`'s ssh-agent fallback** can start an extra agent in each
  shell when no keys load. On Windows it starts an agent that git's OpenSSH
  doesn't use. On Linux, `shell/systemd/ssh-agent.service` avoids this: with
  the unit running, shells use its fixed socket and start no agent. `bootstrap.sh`
  does not install the unit yet; follow the steps in its header.
- **Two patterns in `.gitignore_global` can't match.**
  `!.vscode/settings.json` has no effect after `.vscode/`, and an inline
  comment breaks the `Cargo.lock` line.
- **`bootstrap.ps1` rewrites the user `PATH` with variables expanded**, so an
  entry like `%G4_ROOT%\bin` becomes a fixed path.
- **The Geant4 doctor always runs** after `bootstrap.ps1`, and reports FAILs on
  machines without Geant4. Those are informational.
- **`bootstrap.sh` isn't marked executable in git.** Run it as
  `bash bootstrap.sh`.
- **Tests and CI:** `.github/workflows/test.yml` runs the node and pytest
  suites on every push. The installers' file-link behaviour is covered by tests
  against throwaway home folders, but the macOS branch of `bootstrap.sh` has
  never been run on macOS.

---

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `[Refused] cannot create symlinks …` | Windows needs Developer Mode or an admin shell for symlinks. Turn on Developer Mode (Settings → System → For developers), open a new terminal, and rerun. Nothing was changed. |
| `[Refused] this repo is at '…' but must be cloned to '…\dotfiles'` | Move or re-clone the repo to `~/dotfiles`. |
| `[Refused] git is not installed` | Install git and rerun `bootstrap.sh`. |
| `[FAIL] … is a directory` | A folder sits where a config file should be linked. Move it away and rerun. |
| `[FAIL] …: it is not a link into this repo` during restore | You replaced the link with your own file after installing. Both copies were kept: the backup is still in `~/.dotfiles-backup/<stamp>/`. Merge them by hand. |
| `git push` over SSH fails on Linux/macOS with `C:/Windows/System32/OpenSSH/ssh.exe: not found` | `~/.gitconfig.windows` exists on that machine; delete it. It is only meant for Windows. |
| `git commit` fails with `code: not found` | VS Code isn't installed. Add `[core] editor = nano` to `~/.gitconfig.local`. |
| The script is blocked by execution policy | `powershell -ExecutionPolicy Bypass -File "$HOME\dotfiles\bootstrap.ps1"` |
| The Geant4 doctor reports FAILs | Informational unless you build Geant4 projects; see [Geant4 toolchain doctor](#geant4-toolchain-doctor-windows). |

---

## License

[MIT](LICENSE), Copyright (c) 2026 Romain Tonneau.
