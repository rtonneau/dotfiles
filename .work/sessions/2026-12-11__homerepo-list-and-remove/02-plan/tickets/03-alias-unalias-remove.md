# Ticket 03: alias-unalias-remove

**Model:** heavy
**Effort:** high

**Acceptance Criteria:**
- [ ] `homerepo alias <alias> <target>` adds a row to the Aliases table, or updates the target of an existing alias, and creates the table (header and separator) after the projects table when missing. A target that does not resolve, or that names another alias, exits 1 and changes nothing. An alias with the same name as a repo prints a warning line and is still written.
- [ ] `homerepo unalias <alias>` removes that row. An unknown alias exits 1.
- [ ] `homerepo remove <project>` (name, alias, parent/name or path) removes the project's row from the projects table and every alias row that resolves to that folder. A project without a row exits 1.
- [ ] All three print one line per action, support `--dry-run` (nothing written), `--no-commit` and `--store`, and require the overlay. Commits hold only the store's AGENTS.md (messages `chore(homerepo): alias <a> -> <t> in <store>`, `chore(homerepo): unalias <a> in <store>`, `chore(homerepo): remove <path> from <store>`). They push like add; a failed push keeps the commit and exits 1. The commit-and-push code is shared with add, and add's behavior is unchanged.
- [ ] Text outside the two tables is kept byte for byte.
- [ ] Docstring, `homerepo/README.md` (new sections, and the "Remove rows by hand" sentence replaced), the AGENTS.md capability row (`homerepo list`, `alias`, `unalias`, `remove`) and a changelog fragment `.work/changelog/2026-12-11__homerepo-list-aliases-remove.md` (bump: minor, floor: patch; it says to re-add `gps` with `homerepo alias gps grill-plan-ship`) are written.
- [ ] Node black-box tests cover each command: success, dry-run, the error exits, the commit content and message, and the surrounding text being kept.

**Files to Touch:**
- `scripts/managers/homerepo.py`
- `tests/managers/homerepo-alias.test.js`
- `tests/managers/homerepo-add.test.js`
- `homerepo/README.md`
- `AGENTS.md`
- `.work/changelog/2026-12-11__homerepo-list-aliases-remove.md`

**Verification Step:**

Run:
```bash
node --test "tests/**/*.test.js" && python -m pytest scripts/managers/tests scripts/shared/tests -q
```

Expected:
All tests pass (fail 0; pytest no failures).

**Notes:**

Look at `Adder` in homerepo.py and its tests in `tests/managers/homerepo-add.test.js` for the commit/push pattern and the git sandbox. Factor the commit-and-push code into a helper that every writer uses. Never delete a file: rewrite AGENTS.md in place (it is a text edit of a tracked file, like add does).
