# Ticket 01: pr-open

**Model:** inherit
**Effort:** inherit

**Acceptance Criteria:**
- [ ] `gitx pr open` pushes the current branch and runs `gh pr create` with `--fill`; `--title`, `--body`, `--base` and `--draft` are passed on
- [ ] A branch whose PR is already open is pushed and the URL printed; no PR is created and its text is unchanged
- [ ] On the default branch it exits 1 without `--branch`; with it, the branch is created, and unpushed commits on the local default branch are reported
- [ ] Uncommitted changes: question in a terminal (commit all, skip, cancel as default); exit 1 without a terminal unless `--commit` or `--skip-uncommitted` is given
- [ ] Missing gh, a gh error, a detached HEAD and nothing to propose each exit 1 and change nothing
- [ ] `--dry-run` changes nothing and prints one line per action

**Files to Touch:**
- `scripts/managers/gitx.py`
- `tests/managers/gitx-pr.test.js`
- `AGENTS.md`
- `README.md`
- `docs/usage.md`

**Verification Step:**

Run:
```bash
node --test tests/managers/gitx-pr.test.js tests/managers/git-push-quick.test.js tests/managers/gitx-release.test.js
```

Expected:
All tests pass, 0 failures.

**Notes:**

Push with an explicit remote and branch, never with force. `GITX_ASSUME_TTY=1` lets tests answer the question through a pipe. The commit touches gitx.py, but not `gitx clean`.
