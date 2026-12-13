# Ticket 01: machine-sync

**Model:** medium
**Effort:** medium

**Acceptance Criteria:**
- [ ] `machine sync` runs `git pull --ff-only` in the dotfiles repo and the private overlay (skipped with a note when absent), then bootstrap (bootstrap.ps1 on Windows, bootstrap.sh elsewhere), `ai bootstrap`, `homerepo link`, printing one line per action.
- [ ] A dirty repo or one that cannot fast-forward stops before any re-wire step with `[FAIL]` naming the repo, exit 1.
- [ ] `--dry-run` prints the planned actions and runs nothing (passes --dry-run to the sub-steps or only lists them).
- [ ] Module docstring, docs/usage.md (Get updates) and AGENTS.md capability table describe it; tests cover ok, dirty, dry-run, missing overlay.

**Files to Touch:**
- `scripts/managers/machine.py`
- `scripts/managers/tests/test_machine.py` or `tests/managers/machine-sync.test.js`
- `docs/usage.md`
- `AGENTS.md`

**Verification Step:**

Run:
```bash
node --test "tests/**/*.test.js" && python -m pytest scripts/managers/tests scripts/shared/tests
```

Expected:
All tests pass.

**Notes:**

External programs through `common.program_argv`. Add a test hook to replace the commands run (git/bootstrap/ai/homerepo), in the style of MACHINE_CHECK_ENV.
