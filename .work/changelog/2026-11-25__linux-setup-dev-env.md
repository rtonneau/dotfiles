---
bump: minor
floor: minor
---
- Linux/macOS: new `setup-dev-env [--dev-dir <path>] [--dry-run]` sets `DEV_DIR` and stores it in `~/.config/dotfiles/dev-env.sh`, which `shell/.bashrc` now sources. It handles only `DEV_DIR` (ADR 0004).
- Linux/macOS: new `claude/hooks/check-env` validates `DEV_DIR` (unset: warning; not a directory: failure) and runs as a Claude Code SessionStart hook. It does nothing on Windows.
- `p` with no argument now points Linux users to `setup-dev-env` instead of the Windows script when `DEV_DIR` is unset.
