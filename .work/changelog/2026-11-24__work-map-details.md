---
bump: minor
floor: patch
---
- `/work-map` cards can unfold: an optional `details` field per item adds History (past gps sessions and PRs), Tickets, a numbered Step-by-step guide (for work outside a gps session) and clickable Links, rendered as a native `<details>`. Each card opens on its own click; an "expand all" button opens them all. `check` validates the field and refuses links that are not `http(s)` or relative paths; a Now or Next item with a guide no longer needs a `command`.
- Card text renders `[label](url)` links. `gather` prints each session's `INDEX.md` path and its ticket lines with their spec and commit-log links rewritten relative to `.work/`, ready to paste into `details.tickets`, and each pull request's URL.
- `gather` now reads a session's pull request when `INDEX.md` gives it as a URL (`**Pull request:** https://…/pull/10`); it used to report none.
