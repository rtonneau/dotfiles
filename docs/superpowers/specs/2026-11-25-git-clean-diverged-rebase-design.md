# git-clean: offer to rebase a diverged branch

## Intent

`git-clean` reports `main -> origin/main: diverged from origin; left as is` and moves on, so the run looks complete while `main` stays out of date. It should ask how to resolve this.

## Approaches

| Approach | Trade-off |
| --- | --- |
| **A. Rebase or skip (picked)** | Covers local commits on a stale branch with little risk. Anything else is done by hand. |
| B. Rebase, merge or skip | Can keep history unchanged, at the cost of a merge commit and a longer prompt. |
| C. B plus reset to `origin` | Can drop local commits (after a backup branch). A wrong keypress has a bigger effect. |

A was picked as the starting point. B or C can be added later.

## Behavior (both `git-clean.ps1` and `git-clean`)

In step 3, for the diverged branch that is checked out:

```
main -> origin/main: diverged (1 local commit, 120 on origin)
  3a1ea8f fix: report safe transcription failure diagnostics
Rebase onto origin/main? [r]ebase / [S]kip:
```

- Only `r` or `rebase` (any case) rebases. Enter, any other answer or end of input skips.
- Rebase runs `git rebase --autostash --rebase-merges <remote sha>`. Uncommitted edits are set aside and restored; local merge commits are kept.
- **Commits conflict:** run `git rebase --abort`, which puts the branch and edits back. Report it and continue with the next steps.
- **Rebase refuses to start** (for example, an untracked file is in the way): report it and continue.
- **Restoring the edits conflicts:** the rebase has succeeded and git keeps the stash. Say so, name the conflicted files, and say the edits are still in `git stash list`. Git can exit 0 here, so check for unmerged files.
- After a successful rebase, the branch stays ahead. `git-clean` never pushes.
- With `--confirm` / `-Confirm`, the rebase command is also confirmed, like every other change.

## When it does not ask

- **Dry run:** says that a real run would ask.
- **Non-interactive run:** keeps today's `left as is` report.
- **`--force` / `-Force`:** does not choose for you; it has no effect on this prompt.
- **Diverged branch that is not checked out:** report it and say to switch to it and rerun.

## Summary section

List every branch that is still diverged, so it is not missed higher up in the output.

## Non-goals

Merge, reset, pushing, resolving conflicts, and any change to ahead-only or behind-only branches.

## Tests and docs

Tests in both `tests/git-clean.test.js` files: rebase, skip, non-interactive, dry run, commit conflict, stash restore conflict, branch not checked out. Update both script header comments and add a changelog fragment (`bump: minor`, `floor: patch`).

## Left to the builder

- How tests supply an answer without a terminal (such as a test-only environment variable).
- Exact wording of messages, identical in both versions.
