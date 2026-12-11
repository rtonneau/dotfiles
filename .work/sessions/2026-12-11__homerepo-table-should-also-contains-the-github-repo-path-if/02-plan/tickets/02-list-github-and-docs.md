# Ticket 02: list-github-and-docs

**Model:** fast
**Effort:** medium

**Acceptance Criteria:**
- [ ] `homerepo list` Plain adds a GitHub tab-separated field with "(missing)" still last; Pretty adds a GITHUB column.
- [ ] `homerepo list <project>` Pretty adds `github:` ("-" when none); Plain output unchanged.
- [ ] Works on a 3-column store (empty GitHub).
- [ ] Module docstring, `homerepo/README.md` and any `docs/` mention updated.
- [ ] Changelog fragment `.work/changelog/2026-12-11__homerepo-github-column.md` with `bump: minor`, `floor: minor`.

**Files to Touch:**
- `scripts/managers/homerepo.py`
- `tests/managers/homerepo-list.test.js`
- `homerepo/README.md`
- `.work/changelog/2026-12-11__homerepo-github-column.md`

**Verification Step:**

Run:
```bash
node --test "tests/**/*.test.js" && python -m pytest scripts/managers/tests scripts/shared/tests -q
```

Expected:
All tests pass.

**Notes:**

Cell for list comes from the stored 4th column, not a live git call.
