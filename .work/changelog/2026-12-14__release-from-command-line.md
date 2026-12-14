---
bump: minor
floor: minor
---
- New `gitx release [<project>]` runs the release of the grill-plan-ship (gps) plugin from the shell, without an agent session: it finds the installed `release.js` (Claude Code's `installed_plugins.json`, else the newest version in Codex's plugin cache) and passes `--version`, `--push`, `--publish`, `--approve-post-bump` and `--json` through, with its output and exit code. No flag prints the suggested version and changes nothing; `--dry-run` shows the command and runs only that preview. Not installed: `[FAIL]` with the hint `ai plugins install gps`.
