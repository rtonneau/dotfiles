# Ticket 02: pr-list-status

**Model:** inherit
**Effort:** inherit

**Acceptance Criteria:**
- [ ] `gitx pr list [<project>]` shows number, title, branch, state, CI summary and URL of each open PR; `--plain` is tab-separated
- [ ] `--all` covers the HOMEREPO table's GitHub projects, each repo once, with a project column; a failing project is reported and skipped, and the exit code is 1
- [ ] `--all` together with a project name is a usage error (exit 2)
- [ ] `gitx pr status` shows state, draft, mergeability, review decision, each check and the URL, and exits 0 whatever the checks say
- [ ] `--watch` waits until no check is pending and exits 1 if any failed

**Files to Touch:**
- `scripts/managers/gitx.py`
- `scripts/managers/homerepo.py`
- `tests/managers/gitx-pr.test.js`
- `AGENTS.md`
- `README.md`
- `docs/usage.md`

**Verification Step:**

Run:
```bash
node --test "tests/**/*.test.js" && python -m pytest -q scripts/managers/tests scripts/shared/tests
```

Expected:
All tests pass, 0 failures.

**Notes:**

Run gh in each project's folder, so it picks the base repo of forks itself. Checks of a push run and a pull_request run can share a name: never merge them.
