# Ticket 02: agent-setup-runbook

**Model:** medium
**Effort:** medium

**Acceptance Criteria:**
- [ ] docs/agent-setup.md is a numbered runbook for a coding agent: prerequisites, fork and clone to ~/dotfiles, setup script dry-run then apply, private overlay repo created with `gh repo create <you>/dotfiles-private --private` only after the user confirms (manual browser fallback without gh), push the overlay, `machine set`, `ai bootstrap`, `homerepo setup`/`link`, verification checks, and `machine sync` for later machines.
- [ ] Each step says what to check before moving on and which actions need the user's confirmation; it links SETUP.md for the human explanation.
- [ ] docs/README.md lists it.

**Files to Touch:**
- `docs/agent-setup.md`
- `docs/README.md`

**Verification Step:**

Run:
```bash
node --test "tests/**/*.test.js"
```

Expected:
All tests pass (doc link tests, if any, included).

**Notes:**

Commands and flags must match setup.sh/setup.ps1, homerepo and machine docstrings; check them.
