# Ticket 02: list

**Model:** medium
**Effort:** medium

**Acceptance Criteria:**
- [ ] `homerepo list` prints one tab-separated line per row of this device's HOMEREPO table: name (folder basename), native path, and the aliases that resolve to it joined by `,` (empty when none). A row whose folder is gone ends with `(missing)`.
- [ ] `homerepo list <project>` accepts a name, alias, parent/name or path. It prints the project's path on the first line, then one alias per line. An unknown or ambiguous project exits 1 with find's message.
- [ ] Without the overlay or a table, `homerepo list` prints nothing and exits 0.
- [ ] `--store` selects another store file (like add). `--help` describes the command.
- [ ] Docstring usage and a section for list are added.
- [ ] Node black-box tests cover: the list of all rows with aliases, a missing folder, list <alias>, list <path>, and an unknown name (exit 1).

**Files to Touch:**
- `scripts/managers/homerepo.py`
- `tests/managers/homerepo-list.test.js`

**Verification Step:**

Run:
```bash
node --test tests/managers/homerepo-list.test.js tests/managers/proj-find.test.js
```

Expected:
All tests pass (fail 0).

**Notes:**

The aliases of a project are those whose resolved path is the same as the project path (`same_path`). Resolving `<project>`: a path (starts with ~, ${DEV_DIR}, /, a drive letter, or `.`) is expanded; otherwise use the Finder's lookup.
