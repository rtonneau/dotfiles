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
  <a href="#set-it-up-with-a-coding-agent">Agent setup</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#the-managers">Managers</a> ·
  <a href="#documentation">Documentation</a> ·
  <a href="SETUP.md">Setup guide</a>
</p>

> [!IMPORTANT]
> **No support is promised.** Read the scripts before you run them. A few files carry
> the author's identity and Windows paths: [`SETUP.md`](SETUP.md) shows what to change.

- **Safe:** every command that changes files has a dry run; replaced files go to a
  backup, and `--restore` puts them back.
- **Linked, not copied:** edit a config in your profile and you edit this repo.
- **Same tools everywhere:** Windows, Linux and Raspberry Pi (macOS untested).
- **Nothing private in public:** your identity and per-device notes live in a
  [private overlay](SETUP.md#3-the-private-overlay) repo.

## Set it up with a coding agent

Paste this into Claude Code, Codex or another coding agent with a shell:

```text
Set up my dotfiles from https://github.com/rtonneau/dotfiles on this machine.
Read https://github.com/rtonneau/dotfiles/blob/main/docs/agent-setup.md and follow it
step by step: fork the repo, run the setup script (dry run first), create my private
overlay repo dotfiles-private on GitHub, then wire the dev variables, Claude Code and
Codex, and HOMEREPO. Ask me before anything that touches my GitHub account, and run
each step's check before moving on.
```

The runbook is [`docs/agent-setup.md`](docs/agent-setup.md). On a machine that is
already set up, get the latest changes with `machine sync --dry-run`, then `machine sync`.

## Quick start

By hand: download the setup script, read it, preview, then run it without the dry-run flag.

```powershell
# Windows (PowerShell, Developer Mode on)
Invoke-WebRequest https://raw.githubusercontent.com/rtonneau/dotfiles/main/setup.ps1 -OutFile setup.ps1
powershell -ExecutionPolicy Bypass -File .\setup.ps1 -DryRun -Repo https://github.com/<you>/dotfiles `
    -GitName "Your Name" -GitEmail you@example.com -DevDir C:\DEV
```

```bash
# Linux, Raspberry Pi, macOS
curl -fsSLO https://raw.githubusercontent.com/rtonneau/dotfiles/main/setup.sh
bash setup.sh --dry-run --repo https://github.com/<you>/dotfiles \
  --git-name "Your Name" --git-email you@example.com --dev-dir ~/dev
```

Step by step: [`SETUP.md`](SETUP.md). Installer options, what gets linked, undo:
[`docs/install.md`](docs/install.md).

<details>
<summary><b>Visual guide: install, personalize, verify</b></summary>
<br>

![Setup guide: first install, personalize and verify, how your profile connects to the repo, and which command to use](docs/assets/dotfiles-setup-guide.svg)

</details>

## The Managers

Command-line tools, each with `--help` and `--dry-run`. The full reference is the
docstring at the top of each module.

| Manager | What it does |
|---|---|
| [**`ai`**](scripts/managers/ai/__init__.py) | Wires Claude Code and Codex: settings, skills, hooks, HUD, plugins, MCP servers |
| [**`homerepo`**](scripts/managers/homerepo.py) | Per-device router of all projects; `p <name>` jumps to one |
| [**`machine`**](scripts/managers/machine.py) | Dev variables (`DEV_DIR`, `G4_ROOT`, `STUDIES_ROOT`), `machine sync`, PowerShell profile, conda envs |
| [**`g4`**](scripts/managers/g4.py) | Geant4 on Windows: `g4 build`, `g4 doctor` |
| [**`gitx`**](scripts/managers/gitx.py) | `gitx clean` (tidy branches after merges), `gitx push` (alias `gpq`), `gitx pr` (open, list and follow pull requests), `gitx release` (gps release from the shell) |
| [**`ocr`**](scripts/managers/ocr.py) | PDF to markdown and audio transcription with Mistral |

## Documentation

| I want to... | Read |
|---|---|
| Let a coding agent set up a machine | [`docs/agent-setup.md`](docs/agent-setup.md) |
| Set up a new machine, step by step | [`SETUP.md`](SETUP.md) |
| Install, preview, undo, or try the installer safely | [`docs/install.md`](docs/install.md) |
| Use the repo day to day (updates, `machine sync`, projects by name) | [`docs/usage.md`](docs/usage.md) |
| Set up Claude Code, Codex, plugins and MCP servers | [`docs/claude-code.md`](docs/claude-code.md) |
| Set up HOMEREPO on a device | [`homerepo/README.md`](homerepo/README.md), [`homerepo/SETUP-DEVICE.md`](homerepo/SETUP-DEVICE.md) |
| Rebuild conda environments on another machine | [`docs/conda.md`](docs/conda.md) |
| Check or build the Geant4 toolchain on Windows | [`docs/geant4.md`](docs/geant4.md) |
| Convert PDFs to markdown, or transcribe audio | [`docs/ocr.md`](docs/ocr.md) |
| Find a file in this repo, or the Manager rules | [`docs/layout.md`](docs/layout.md) |
| Fix an error message | [`docs/troubleshooting.md`](docs/troubleshooting.md) |
| Understand why it is built this way | [`docs/adr/`](docs/adr/), [`CONTEXT.md`](CONTEXT.md) |
| See what changed | [`CHANGELOG.md`](CHANGELOG.md) |
| Contribute (tests, rules for changes) | [`AGENTS.md`](AGENTS.md) |

All guides: [`docs/README.md`](docs/README.md).

## License

[MIT](LICENSE), Copyright (c) 2026 Romain Tonneau.
