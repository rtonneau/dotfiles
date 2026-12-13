# Ticket 03: readme-trim

**Model:** medium
**Effort:** medium

**Acceptance Criteria:**
- [ ] README is about 100 lines: banner and badges, pitch, a copy-paste agent prompt block pointing at docs/agent-setup.md, short quick start, Managers one-liners, docs table.
- [ ] The docs table links every doc the old README linked, plus docs/agent-setup.md.
- [ ] The symlink table and platform table are in docs/install.md; the overlay detail is in SETUP.md; no content is lost.
- [ ] A changelog fragment `.work/changelog/2026-12-13__readme-agent-setup-machine-sync.md` (bump minor) covers the three changes.

**Files to Touch:**
- `README.md`
- `docs/install.md`
- `SETUP.md`
- `.work/changelog/2026-12-13__readme-agent-setup-machine-sync.md`

**Verification Step:**

Run:
```bash
wc -l README.md && node --test "tests/**/*.test.js"
```

Expected:
About 100 lines; all tests pass.

**Notes:**

Keep README anchors that other docs link to (e.g. `#private-overlay`) or update the linking docs.
