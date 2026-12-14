# Session: homerepo-add-pull-before-push

**Date:** 2026-12-14T12:52:30.037Z
**Status:** Grill phase complete
**Size:** Small

## Problem Statement

`homerepo add` (and alias, unalias, remove) commits the store's AGENTS.md and pushes, but never pulls first. When another device has pushed to the overlay repo (`dotfiles-private`), the push is rejected ("fetch first") and the user is left with a local commit to reconcile by hand.

## Context & Constraints

- **Current behavior:** the table is read from the local checkout, edited, committed, then `git push`; a rejected push keeps the commit, prints `next git push` and exits 1.
- **Pain point:** with several devices sharing the overlay, the local checkout is often behind, so the push fails.
- **Dependencies:** keep the commit-only-AGENTS.md rule, the detached-HEAD and no-git-repo behavior, `--dry-run` (nothing written) and `--no-commit` (table only); Manager rules (stdlib only, one action line per step).
- **Tech stack:** Python 3.10+ stdlib (`scripts/managers/homerepo.py`), git CLI; node black-box tests in `tests/managers/homerepo-add.test.js`.

## Success Metrics

- With the remote ahead, `homerepo add` prints a `pull` line, fast-forwards, commits and pushes successfully.
- With an unpushed local commit and the remote ahead (the reported state), the local commits are rebased on the remote (autostash keeps a dirty tree) and the push succeeds.
- A pull that conflicts is aborted: HEAD and the table are unchanged, exit 1 with a message.
- `--dry-run` prints `would: pull <upstream>` without fetching; `--no-commit` does not pull; no upstream or failed fetch (offline) keeps today's behavior.

## Architecture & Approach

New `sync_store(store, dry_run)` in homerepo.py, called by `cmd_add` and `_editor` before the table is read (unless `--no-commit`): skip when not in a git repo or no upstream; `git fetch`; count ahead/behind against `@{u}`; behind only → `merge --ff-only`; diverged → `rebase --autostash` (aborted on failure); failure raises HomerepoError. A shared `_git` helper replaces the local one in `commit`. Module docstring updated.

## Assumptions & Trade-offs

Rebasing local unpushed commits is acceptable in the private overlay (they are homerepo's own one-file commits). A failed fetch only prints a note so homerepo still works offline. No retry-after-rejected-push loop: a race between pull and push still exits 1 as before.

## Open Questions

N/A

## Notes

Sized Small by the agent; design choices made without a grill as nothing needed a product decision.
