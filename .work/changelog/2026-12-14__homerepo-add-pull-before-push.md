---
bump: patch
floor: patch
---
- `homerepo add`, `alias`, `unalias` and `remove` now pull the overlay repo before reading the table (a `pull` line): fast-forward, or rebase unpushed local commits when the branches diverged, so the push is no longer rejected when another device pushed first. Offline or without an upstream it carries on as before; a pull that fails is undone and exits 1 before anything is written.
