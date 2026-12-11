---
bump: minor
floor: minor
---

- `homerepo`: the projects table has a new `GitHub` column with the full URL of the folder's `origin` remote (empty when none or not on github.com). `homerepo add` fills and refreshes it; `homerepo list` shows it (GITHUB column, `github:` field).
- An existing three-column store keeps working; the first `add`, `alias`, `unalias` or `remove` upgrades its header and fills the column for every row whose folder exists.
