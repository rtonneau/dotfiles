# Ticket 01: github-column-in-table

**Model:** medium
**Effort:** high

**Acceptance Criteria:**
- [ ] A helper returns `https://github.com/owner/repo` for https, ssh (`git@github.com:o/r.git`) and `.git` origins, and empty for no remote or non-github hosts.
- [ ] `TABLE_HEADER` matches both `| Path | What it is | Instructions |` and the same with `| GitHub |`.
- [ ] `homerepo add` writes the 4th cell for new rows and refreshes it on existing rows.
- [ ] The first write command (add/alias/unalias/remove) on a 3-column store rewrites the header and separator, backfills rows whose folder exists, and prints an `upgrade` action line; `--dry-run` writes nothing.
- [ ] Description updates and `remove` keep the GitHub cell intact; find/alias still work on old stores.

**Files to Touch:**
- `scripts/managers/homerepo.py`
- `scripts/managers/tests/test_homerepo.py`
- `tests/managers/homerepo-add.test.js`

**Verification Step:**

Run:
```bash
python -m pytest scripts/managers/tests/test_homerepo.py -q && node --test tests/managers/homerepo-add.test.js tests/managers/homerepo-alias.test.js
```

Expected:
All tests pass.

**Notes:**

Rows are edited through `table_cells`, `Adder.register`, `Editor.remove`; check each handles a 4th cell. Use `common.program_argv` for the git call on Windows. Tests may use PROJ_* hooks from existing test files.
