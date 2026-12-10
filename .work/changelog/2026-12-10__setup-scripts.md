---
bump: minor
floor: patch
---

- New `setup.sh` (Linux, macOS, Raspberry Pi 5 on arm64) and `setup.ps1` (Windows x64 and ARM64): set up a new machine in one run. They install the missing prerequisites (git, Python 3.10+, Node.js 18+, VS Code) with brew, apt, dnf, pacman or winget, clone your fork to `~/dotfiles` with an `upstream` remote, clone or create the private overlay with your git identity, and run bootstrap. `--dry-run` / `-DryRun` changes nothing. See `SETUP.md`.
