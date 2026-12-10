# ![dotfiles — Your setup, on every desktop.](docs/assets/dotfiles-banner.png)

<p align="center">
  <a href="https://github.com/rtonneau/dotfiles/actions/workflows/test.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/rtonneau/dotfiles/test.yml?branch=main&label=tests&style=flat-square&labelColor=112940"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/github/license/rtonneau/dotfiles?style=flat-square&labelColor=112940&color=68E3C6"></a>
  <a href="https://github.com/rtonneau/dotfiles/commits/main"><img alt="Last commit" src="https://img.shields.io/github/last-commit/rtonneau/dotfiles?style=flat-square&labelColor=112940&color=68E3C6"></a>
  <img alt="Platforms: Windows, Linux, Raspberry Pi, macOS (untested)" src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20Raspberry%20Pi%20%7C%20macOS%20(untested)-FFC982?style=flat-square&labelColor=112940">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-68E3C6?style=flat-square&labelColor=112940&logo=python&logoColor=white">
  <img alt="Shells: PowerShell and Bash" src="https://img.shields.io/badge/shell-PowerShell%20%7C%20Bash-68E3C6?style=flat-square&labelColor=112940&logo=gnubash&logoColor=white">
  <a href="docs/claude-code.md"><img alt="Claude Code and Codex ready" src="https://img.shields.io/badge/Claude%20Code%20%2B%20Codex-ready-FFC982?style=flat-square&labelColor=112940"></a>
  <img alt="No support promised" src="https://img.shields.io/badge/support-none%20promised-lightgrey?style=flat-square&labelColor=112940">
</p>

<p align="center">
  <b>One command links your configs into your profile. One more puts everything back.</b><br>
  Git, SSH, Bash, PowerShell, VS Code, Ruff, a Geant4 toolchain for Windows, Claude Code and Codex,
  and a set of small command-line tools.
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#what-you-get">What you get</a> ·
  <a href="#the-managers">Managers</a> ·
  <a href="#documentation">Documentation</a> ·
  <a href="SETUP.md">Setup guide</a> ·
  <a href="docs/troubleshooting.md">Troubleshooting</a>
</p>

> [!IMPORTANT]
> **No support is promised.** Issues and pull requests may go unanswered. Read the
> scripts before you run them, and expect to adapt the configs to your own machines.
> A few files carry the author's identity and Windows paths: [`SETUP.md`](SETUP.md)
> shows what to change.

## Why this repo

- **Safe by design.** Every command that changes files has a dry run. Existing files
  are never deleted: they move to a timestamped backup folder, and `--restore` puts
  them back.
- **Linked, not copied.** Edit a config in your profile and you edit this repo.
  A `git pull` updates every machine.
- **Same tools everywhere.** The Managers (`ai`, `homerepo`, `machine`, `g4`, `gitx`,
  `ocr`) behave the same on Windows, Linux and Raspberry Pi.
- **Nothing private in public.** Per-device notes and your git identity live in an
  optional [private overlay](#private-overlay), not here.

## Quick start

The fastest way is the setup script. It installs the missing prerequisites, clones
your fork, creates the private overlay with your git identity and runs the installer.
Download it, read it, then run it. Always preview first.

<table>
<tr>
<th width="50%">Windows (PowerShell)</th>
<th width="50%">Linux, Raspberry Pi, macOS</th>
</tr>
<tr>
<td valign="top">

Turn on **Developer Mode** first.

```powershell
Invoke-WebRequest https://raw.githubusercontent.com/rtonneau/dotfiles/main/setup.ps1 -OutFile setup.ps1
powershell -ExecutionPolicy Bypass -File .\setup.ps1 -DryRun `
    -Repo https://github.com/<you>/dotfiles `
    -GitName "Your Name" -GitEmail you@example.com `
    -DevDir C:\DEV
```

</td>
<td valign="top">

Linux asks for `sudo` when you apply.

```bash
curl -fsSLO https://raw.githubusercontent.com/rtonneau/dotfiles/main/setup.sh
bash setup.sh --dry-run \
  --repo https://github.com/<you>/dotfiles \
  --git-name "Your Name" --git-email you@example.com \
  --dev-dir ~/dev
```

</td>
</tr>
</table>

Read the preview, then run the same command without `-DryRun` / `--dry-run`.
Restart your terminal and VS Code afterwards.

Prefer to run the installer by hand, or just want to see what it does first?

```bash
git clone https://github.com/rtonneau/dotfiles ~/dotfiles
bash ~/dotfiles/bootstrap.sh --dry-run      # preview; changes nothing (Windows: bootstrap.ps1 -DryRun)
bash ~/dotfiles/bootstrap.sh                # apply
bash ~/dotfiles/bootstrap.sh --restore      # undo (Windows: bootstrap.ps1 -Restore)
```

> [!TIP]
> New here? Follow [`SETUP.md`](SETUP.md): a step-by-step procedure plus a guide that
> explains each step. The scripts assume the repo lives at `~/dotfiles`.

<details>
<summary><b>Visual guide: install, personalize, verify</b></summary>
<br>

![Setup guide: first install, personalize and verify, how your profile connects to the repo, and which command to use](docs/assets/dotfiles-setup-guide.svg)

</details>

| Platform | Installer | Needs |
|---|---|---|
| **Windows** | `setup.ps1`, `bootstrap.ps1` | Windows PowerShell 5.1 or PowerShell 7, Developer Mode (or an admin shell) |
| **Linux, Raspberry Pi, Git Bash** | `setup.sh`, `bootstrap.sh` | bash 3.2 or newer, `git` |
| **macOS** | `setup.sh`, `bootstrap.sh` | has a macOS branch that has **never been run on macOS**: treat it as untested |

Full install reference (options, exit codes, backups, undo, a safe trial run):
[`docs/install.md`](docs/install.md).

## What you get

Both installers create the symlinks below. On Linux and macOS, `bootstrap.sh`
keeps your `~/.bashrc` and appends one line that sources `shell/.bashrc` instead of
linking it. Because they are links, not copies, editing a config in your profile
edits the file in this repo, and a `git pull` updates your profile. Nothing else in
your profile is touched.

| Repo file | Linked to | Notes |
|---|---|---|
| `.vscode/settings.json` | VS Code user `settings.json` | Windows: `%APPDATA%\Code\User`; Linux: `~/.config/Code/User`; macOS: `~/Library/Application Support/Code/User`. `bootstrap.sh` skips it when VS Code isn't installed |
| `shell/.bashrc` | `~/.bashrc` | Windows (both installers): replaces the whole file. Linux, macOS: sourced from your existing `~/.bashrc` |
| `git/.gitconfig` | `~/.gitconfig` | Holds the public identity of the author; includes `~/.gitconfig.windows` and `~/.gitconfig.local` when present |
| `git/.gitconfig.windows` | `~/.gitconfig.windows` | Windows only: `sshCommand` (put `safe.directory` entries in `~/.gitconfig.local`) |
| `git/.gitignore_global` | `~/.gitignore_global` | Global ignore patterns |
| `ssh/config` | `~/.ssh/config` | Only key names, no key material; `bootstrap.sh` sets mode 600 |
| `shell/Microsoft.PowerShell_profile.ps1` | `<Documents>\PowerShell\Microsoft.PowerShell_profile.ps1` | Windows only (`bootstrap.ps1`); `<Documents>` is your Documents folder |

Besides the links, the installers put the Manager launchers on your `PATH`, set up
the dev environment variables and wire Claude Code and Codex. The details are in
[What else the installers do](docs/install.md#what-else-the-installers-do).

### Private overlay

What must not be public (per-device HOMEREPO stores and machine notes, per-machine
git settings) lives in a separate private Git repo, the *private overlay*:
`~/dotfiles-private`, or the folder named by `DOTFILES_PRIVATE`. Everything works
without it. When it exists, `bootstrap` links `<overlay>/git/.gitconfig.local` to
`~/.gitconfig.local`, and `homerepo` keeps its stores in `<overlay>/homerepo/`. To
use your own, create a repo of that name (`git init ~/dotfiles-private`). See
[`homerepo/README.md`](homerepo/README.md) and
[ADR 0008](docs/adr/0008-public-repo-with-private-overlay.md).

## The Managers

The command-line tools of this repo. Each one is started by `bin/<manager>` (bash) or
`bin/<manager>.cmd` (Windows), and `<manager> --help` lists its subcommands. Every
command that changes files has `--dry-run`. The full description of a manager, with
all its subcommands and options, is the docstring at the top of its module.

| Manager | What it does | Read more |
|---|---|---|
| **`ai`** | Wires Claude Code and Codex: settings, skills, hooks, HUD, plugins and MCP servers (`ai bootstrap`, `ai claude ...`, `ai plugins install`, `ai mcp`, `ai codex setup`) | [Claude Code and Codex](docs/claude-code.md), [`ai/__init__.py`](scripts/managers/ai/__init__.py) |
| **`homerepo`** | HOMEREPO, the per-device router of all projects: set up a device, link its store, register projects, find a project by name | [`homerepo/README.md`](homerepo/README.md), [Projects by name](docs/usage.md#projects-by-name) |
| **`machine`** | Machine setup: the dev environment variables (`DEV_DIR`, `G4_ROOT`, `STUDIES_ROOT`), the PowerShell profile and conda environments | [Conda environments](docs/conda.md), [`machine.py`](scripts/managers/machine.py) |
| **`g4`** | Geant4 on Windows: build it with MSVC, Ninja and vcpkg (`g4 build`) and check the toolchain (`g4 doctor`) | [Geant4 toolchain doctor](docs/geant4.md), [`g4.py`](scripts/managers/g4.py) |
| **`gitx`** | Git helpers: make local branches and tags match the remote after merges (`gitx clean`), quick commit and push (`gitx push`, alias `gpq`) | [`gitx.py`](scripts/managers/gitx.py) |
| **`ocr`** | PDF to markdown with Mistral OCR, plus audio transcription and a lighter markdown copy (`ocr transcribe`, `ocr trim`) | [PDF and audio with Mistral](docs/ocr.md), [`ocr.py`](scripts/managers/ocr.py) |

Pick one at a glance:

```bash
ai bootstrap --dry-run              # give a new machine the same Claude Code setup
homerepo find --list                # list the projects found on this machine
p dotfiles                          # cd to a project by name (also: inp, gpq)
machine conda restore --dry-run     # rebuild the tracked conda environments
g4 doctor                           # check the Geant4 toolchain (Windows)
gitx clean --dry-run                # tidy local branches after merges
ocr paper.pdf --dry-run             # convert a PDF to markdown (needs a Mistral key)
```

The rules every Manager follows are in [Manager rules](docs/layout.md#manager-rules).

## Documentation

| I want to... | Read |
|---|---|
| Set up a new machine, step by step | [`SETUP.md`](SETUP.md) |
| Install, preview, undo, or try the installer safely | [`docs/install.md`](docs/install.md) |
| Use the repo day to day (updates, new config files, projects by name) | [`docs/usage.md`](docs/usage.md) |
| Set up Claude Code, Codex, plugins and MCP servers | [`docs/claude-code.md`](docs/claude-code.md) |
| Rebuild conda environments on another machine | [`docs/conda.md`](docs/conda.md) |
| Check or build the Geant4 toolchain on Windows | [`docs/geant4.md`](docs/geant4.md) |
| Convert PDFs to markdown, or transcribe audio | [`docs/ocr.md`](docs/ocr.md) |
| Find a file in this repo | [`docs/layout.md`](docs/layout.md) |
| Fix an error message | [`docs/troubleshooting.md`](docs/troubleshooting.md) |
| Understand why it is built this way | [`docs/adr/`](docs/adr/), [`CONTEXT.md`](CONTEXT.md) |
| See what changed | [`CHANGELOG.md`](CHANGELOG.md) |
| Set up HOMEREPO on a device | [`homerepo/SETUP-DEVICE.md`](homerepo/SETUP-DEVICE.md) |

The index of the `docs/` folder is [`docs/README.md`](docs/README.md).

## Contributing and tests

Issues and pull requests are accepted but may go unanswered (see the note on support above). CI runs the node suite
and the pytest suites on every push:

```bash
node --test "tests/**/*.test.js"
python -m pytest scripts/managers/tests scripts/shared/tests
```

Changes to this repo follow [`AGENTS.md`](AGENTS.md), which is also the map for
coding agents.

## License

[MIT](LICENSE), Copyright (c) 2026 Romain Tonneau.
