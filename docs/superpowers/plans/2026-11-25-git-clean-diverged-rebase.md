# git-clean Diverged-Branch Rebase Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `git-clean` offers to rebase the checked-out branch when it has diverged.

**Architecture:** Only step 3 and the Summary change, in both scripts. A small helper in each script handles the question and the rebase, using the existing `run_git` / `Invoke-Git`.

**Tech Stack:** bash 3.2+, PowerShell 5.1+/7, `node:test`.

**Spec:** `docs/superpowers/specs/2026-11-25-git-clean-diverged-rebase-design.md`

## Global Constraints

- Same behavior and messages in `scripts/linux/git-clean` and `scripts/windows/git-clean.ps1`.
- Only `r` / `rebase` (any case) rebases; anything else, including end of input, skips.
- Never push. `--force` has no effect on the question.
- Bash stays 3.2 compatible.

## Review Focus

- Uncommitted edits that collide with incoming changes: rebase succeeds, stash kept, user told.
- Local commits that conflict: branch and edits restored.
- An untracked file that the rebase would overwrite: nothing changes, run continues.
- A local merge commit: still a merge commit afterwards.
- `rebase.updateRefs=true` in the user's config: other branches must not move.

---

### Task 1: Linux script

**Files:** Modify `scripts/linux/git-clean`; Test `scripts/linux/tests/git-clean.test.js`

**Interfaces — Produces:**
- Test hook: `GIT_CLEAN_ASSUME_TTY=1` treats piped stdin as a terminal. Otherwise the script asks only when stdin is a terminal.
- Command: `git -c rebase.updateRefs=false rebase --autostash --rebase-merges <remote sha>`
- Messages (`<l>` = `<branch> -> origin/<branch>:`):
  - `<l> diverged (N local commit(s), M on origin)`, then up to 20 `<sha> <subject>` lines, then `... and K more`
  - prompt `Rebase onto origin/<branch>? [r]ebase / [S]kip: `
  - skip, or non-interactive: `<l> diverged from origin; left as is`
  - not checked out: the same plus ` (switch to <branch> and re-run to rebase it)`; in another worktree: ` (run git-clean in its worktree to rebase it)`
  - dry run: `<l> a real run asks whether to rebase onto origin/<branch>`
  - `<l> rebased; N commit(s) ahead of origin/<branch> (not pushed)`
  - `<l> rebase stopped (see git's message above); aborted, branch left as it was`
  - `<l> rebase did not run; left as is`
  - `<l> rebased, but restoring your uncommitted edits conflicted in:` + files + `Your edits are still saved in 'git stash list'. Resolve these files, then drop that stash entry.`
  - Summary: `Still diverged   : N branch(es):` + names (only when N > 0)

- [ ] **Step 1:** Add tests: `r` rebases (new tip's parent is the remote tip, uncommitted edit survives, remote unchanged, no "Still diverged"); Enter and end of input skip (tip unchanged, Summary lists the branch); non-interactive with `r` on stdin does not ask; `--dry-run` and `--force` do not rebase; commit conflict aborts (tip, branch, edit restored, no rebase in progress); stash conflict reports the file and keeps the stash; untracked file blocks; merge commit kept and other branch not moved with `rebase.updateRefs=true`; branch not checked out is not asked; `--confirm` with `r`, then `n` to the rebase leaves the tip.
- [ ] **Step 2:** `node --test scripts/linux/tests/git-clean.test.js` — new tests FAIL.
- [ ] **Step 3:** Implement `resolve_diverged <name> <sha> <remote_sha> <rname>` (returns 0 only when the branch was rebased), the Summary list, header comment and `usage`. A stopped rebase is detected by the `rebase-merge` / `rebase-apply` directory (`git rev-parse --git-path`); stash conflicts by `git diff --name-only --diff-filter=U` (git exits 0).
- [ ] **Step 4:** Run the tests — PASS.
- [ ] **Step 5:** Commit.

### Task 2: Windows port, docs

**Files:** Modify `scripts/windows/git-clean.ps1`, `README.md` (if it describes git-clean); Test `scripts/windows/tests/git-clean.test.js`; Create `.work/changelog/2026-11-25__git-clean-rebase-diverged.md` (`bump: minor`, `floor: patch`)

**Interfaces — Consumes:** Task 1's hook, command and messages. Produces `Resolve-Diverged $Branch $RemoteSha` returning `$true` only when rebased.

- [ ] **Step 1:** Add the same tests, run with `-NoProfile -NonInteractive`.
- [ ] **Step 2:** Run — new tests FAIL.
- [ ] **Step 3:** Implement, with comment help updated; add the changelog fragment.
- [ ] **Step 4:** Run both test files and then `node --test "scripts/linux/tests/*.test.js"` — PASS.
- [ ] **Step 5:** Commit.
