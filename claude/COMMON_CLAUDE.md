# Path variables (machine-specific roots)
Two user-level environment variables exist on every machine. They are
validated at session start by `~/dotfiles/claude/hooks/check-env.ps1`.
On Linux/macOS only `DEV_DIR` is handled: `machine set` (`~/dotfiles/bin/machine`)
writes it to `~/.config/dotfiles/dev-env.sh` (sourced by `shell/.bashrc`), and
`~/dotfiles/claude/hooks/check-env` validates it at session start (unset is a
warning there, not a failure; `G4_ROOT` is exported by hand on a Linux Geant4
machine). See `docs/adr/0004-linux-dev-env-is-dev-dir-only.md`.

- `DEV_DIR` — the dev root (e.g. `C:\DEV`). Everything below it has the
  same layout on every machine.
- `G4_ROOT` — the Geant4 **install** directory (may be on another drive).
- `STUDIES_ROOT` (optional) — data root of the `/g4-study` skill: simulation-study
  data, outside every repo and never in git. Only `/g4-study` needs it; when it is
  unset, `check-env.ps1` warns and `/g4-study` refuses to run (set it with
  `machine set --studies-root <path>`). Recorded paths under it are written
  as `${STUDIES_ROOT}/...`.

Rules:
- Any `${DEV_DIR}`, `${G4_ROOT}` or `${STUDIES_ROOT}` in a recorded path
  must be replaced by the variable's value **before** the path is used.
- Read the values from the environment (`$env:DEV_DIR` in PowerShell,
  `$DEV_DIR` in Git Bash).
- If a variable is unset or empty: STOP and tell the user to run
  `machine set` (`~/dotfiles/bin/machine.cmd` in PowerShell, `~/dotfiles/bin/machine` in
  Git Bash; Linux/macOS, `DEV_DIR` only:
  `machine set --dev-dir <path>`) and restart their shell. Never
  guess a value and never fall back to a hardcoded path.
