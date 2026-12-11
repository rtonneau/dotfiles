---
bump: minor
floor: minor
---
- `homerepo`: the projects table has a new `GitHub` column with the full URL of the folder's `origin` remote (empty when there is none or it is not on github.com). `homerepo add` fills and refreshes it, and `homerepo list` shows it (GITHUB column, `github:` field).
- An existing three-column store keeps working; the first `add`, `alias`, `unalias` or `remove` on it adds the column and fills it for every row whose folder exists.
