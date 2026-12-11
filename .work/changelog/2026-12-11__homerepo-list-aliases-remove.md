---
bump: minor
floor: patch
---

- `homerepo list` shows this device's HOMEREPO table with its aliases; `homerepo list <project>` prints a project's path and its aliases.
- `homerepo alias`, `homerepo unalias` and `homerepo remove` edit the store from the command line (rows of the Aliases table, or a project row with its aliases), with `--dry-run`, `--no-commit` and `--store`; each change is committed and pushed in the overlay repo like `homerepo add`.
- Aliases now live in the store's `| Alias | Project |` table (in the overlay), no longer in `scripts/shared/projects.json`. Re-add yours there; for example `gps` with `homerepo alias gps grill-plan-ship`.
