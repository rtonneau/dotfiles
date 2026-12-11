# Ticket 01: aliases-from-store

**Model:** medium
**Effort:** medium

**Acceptance Criteria:**
- [ ] Finder reads aliases from the `| Alias | Project |` table of the store's AGENTS.md (the PROJ_STORE file, else this host's store), with the same resolution rules as now (a target is a name, parent/name, or a path; an alias wins over a repo; an alias never points at another alias; an unresolved alias is skipped in --list and reported by find).
- [ ] `config["aliases"]` in projects.json is no longer read, and the key is removed from `scripts/shared/projects.json`.
- [ ] The skeleton for new stores (link --init / setup) contains an empty Aliases table after the projects table.
- [ ] Module docstring (find section) and CONTEXT.md agree with the new location.
- [ ] proj-find alias tests use a store file with an Aliases table and pass. A test checks that an `aliases` key in PROJ_CONFIG is ignored.

**Files to Touch:**
- `scripts/managers/homerepo.py`
- `scripts/shared/projects.json`
- `tests/managers/proj-find.test.js`
- `scripts/managers/tests/test_homerepo.py`

**Verification Step:**

Run:
```bash
node --test tests/managers/proj-find.test.js tests/managers/homerepo-link.test.js tests/managers/homerepo-setup.test.js tests/managers/git-clean.test.js && python -m pytest scripts/managers/tests/test_homerepo.py -q
```

Expected:
All tests pass (fail 0; pytest "passed", no failures).

**Notes:**

Add an `ALIAS_HEADER` regex next to `TABLE_HEADER` and reuse `table_index`/`table_cells` (they take a header) to parse it. Alias cells: the alias name in the first column and the target in the second, optionally wrapped in backticks (strip them as for paths).
