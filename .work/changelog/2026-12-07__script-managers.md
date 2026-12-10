---
bump: major
floor: minor
reason: every command name changes; old names are removed without shims
---
- **Breaking:** every script is replaced by six Managers, written once in Python 3.10+ and put on `PATH` from `bin/` (re-run `bootstrap.ps1` or open a new shell so `bin/` replaces `scripts/windows` / `scripts/linux` on `PATH`). The old command names are removed, with no shims:
  - `ai`: `ai bootstrap`, `ai claude setup|sync-settings|sync-skills|hud|init-project`, `ai codex setup`, `ai plugins install [--client claude|codex]` (was `install-plugins`, `claude-install-plugins`, `codex-install-plugins`), `ai mcp list|install|update|remove` (was `mcp-manage`).
  - `homerepo setup|link|add|find` (was `homerepo-*` and `proj-find`; `p` and `inp` keep working).
  - `machine set` (was `setup-dev-env`), `machine pwsh-profile` (was `pwsh-append-profile.ps1`), `machine conda draft|restore` (was `conda-draft-env.ps1`, `conda-restore-envs.ps1`).
  - `g4 build`, `g4 doctor` (was `build-geant4.ps1`, `g4-doctor.ps1`).
  - `gitx clean`, `gitx push` (was `git-clean`, `git-push-quick`; `gpq` still works).
  - `ocr <pdfs>`, `ocr transcribe`, `ocr trim` (was `mistral-ocr` and the `mistral-transcribe.py` / `mistral-trim-md.py` entry points).
- Options are `--long` on every OS: PowerShell-style switches such as `-DryRun`, `-WhatIf`, `-Yes` and `-Client` become `--dry-run`, `--yes` and `--client`. Abbreviated options (`--f` for `--force`) are refused.
- `bootstrap.ps1` and `bootstrap.sh` link the files without Python; when Python 3.10+ is missing they skip the manager steps with one WARN line giving the install command. `bootstrap.sh` now also runs `ai claude setup` and `ai codex setup`, and both bootstraps warn when a manager step fails.
- Windows: MCP secrets and other arguments are no longer passed through `cmd.exe` when a CLI is an npm `.cmd` shim, so values with `%` or `"` reach the program as written.
- Without symlink rights (no Developer Mode), `homerepo link` and `homerepo setup` stop with a clear message instead of silently copying the files.
- `machine pwsh-profile` reads UTF-16 and ANSI profiles and keeps the profile's encoding and BOM. Backups made by the managers are always `<name>.bak.<timestamp>`, so an earlier backup is never overwritten.
- `g4 doctor --fix --dry-run` exits 1 when it would fix something, and `g4 build --dry-run` reports when installing a tool needs approval.
