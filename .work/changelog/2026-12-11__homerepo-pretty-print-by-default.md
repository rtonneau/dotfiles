---
bump: minor
floor: minor
---
- homerepo prints Pretty output on a terminal: `homerepo list` and `homerepo find --list` show aligned columns with a header, `homerepo list <project>` shows `name:`, `path:` and `aliases:` fields, and action lines (add, alias, unalias, remove, link, setup, commit, push) get a symbol and a colored verb. `NO_COLOR` turns the colors off.
- Piped output, or any homerepo command with the new `--plain` flag, keeps the tab-separated Plain output for scripts; `homerepo find <name>` still prints only the path.
