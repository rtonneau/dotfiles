---
bump: minor
floor: minor
---
- `homerepo-add` (and `homerepo-add.ps1`) now commits the store's `AGENTS.md` and pushes it after each change, with a message like `chore(homerepo): add ~/projects/knap to <hostname>-<user>`. Only that file goes into the commit. `--no-commit` (`-NoCommit`) keeps the old behaviour. If the push fails, the commit is kept and the script exits 1.
- A description that `homerepo-add` takes from a project's `AGENTS.md` or `README.md` is now the whole first paragraph (up to 160 characters), not just its first line.
