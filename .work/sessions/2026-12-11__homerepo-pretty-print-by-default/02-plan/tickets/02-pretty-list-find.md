# Ticket 02: pretty-list-find

**Model:** medium
**Effort:** medium

**Acceptance Criteria:**
- [ ] Every homerepo subcommand accepts `--plain` (after the subcommand).
- [ ] Pretty `homerepo list`: header `NAME  PATH  ALIASES`, aligned, aliases joined by `, `; a row whose folder is gone shows `(missing)` in red in its own trailing column/cell.
- [ ] Pretty `homerepo list <project>`: `name:`, `path:`, `aliases:` labeled fields (`-` when no alias).
- [ ] Pretty `homerepo find --list`: header `NAME  PATH`, aligned.
- [ ] `homerepo find <name>` always prints only the path.
- [ ] Piped or `--plain` output is byte-for-byte today's; existing `tests/managers/homerepo-*.test.js` pass unchanged.
- [ ] New node tests (in `tests/managers/homerepo-list.test.js`) run with `MANAGER_ASSUME_TTY=1` and `NO_COLOR=1` to assert the pretty layout, and assert `--plain` with the hook equals plain output.
- [ ] homerepo docstring (usage lines, list section, test hooks) and `homerepo/README.md` describe Pretty/Plain output and `--plain`.

**Files to Touch:**
- `scripts/managers/homerepo.py`
- `tests/managers/homerepo-list.test.js`
- `homerepo/README.md`

**Verification Step:**

Run:
```bash
node --test "tests/**/*.test.js" && python -m pytest scripts/managers/tests scripts/shared/tests -q
```

Expected:
All node and pytest tests pass.

**Notes:**

`.bashrc:86` pipes `find --list | cut -f1`: plain must stay tab-separated. Use the helper from ticket 1; no formatting logic duplicated in homerepo.
