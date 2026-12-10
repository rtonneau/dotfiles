---
bump: minor
floor: patch
---

- `git-clean` now asks whether to rebase the checked-out branch when it has diverged from the remote. It lists your local commits first, and Enter skips. Uncommitted edits are set aside and restored, merge commits are kept, a rebase that stops is aborted, and nothing is pushed. Dry runs and non-interactive runs don't ask.
- The `git-clean` summary now lists every branch that is still diverged.
