# Ticket 03: alias-unalias-remove

**Status:** ✅ Done

## Local Test Result

Command: `node --test "tests/**/*.test.js" && python -m pytest scripts/managers/tests scripts/shared/tests -q`

Result: node `tests 326, pass 303, fail 0` (the rest are skipped platform tests); pytest `246 passed, 1 skipped, 7 subtests passed`.
New file `tests/managers/homerepo-alias.test.js` (15 tests) and one new test in `tests/managers/homerepo-list.test.js`; `homerepo-add.test.js` passes unchanged.

## Review Notes

Review rounds: 0 (no review yet).
- alias/unalias/remove are an `Editor(Adder)` class in homerepo.py. The git code of `Adder.commit_push` moved into `Adder.commit(commit, msg, body)`, used by add and by Editor.finish; add's output and order of steps are unchanged.
- Added `table_end()` (also used by add's insert). Editor keeps the file's final-newline state (`always_final_eol = False`); add still always ends with a newline.
- alias: target must be a project name/parent/name/path that resolves (never via an alias); alias names are rejected; a path target must be an existing folder; stored as typed (forward slashes); a same-name repo prints `warn`. Same target again prints `ok` and commits nothing.
- remove: a name is matched against the table rows (so a row whose folder is gone can be removed); alias and path also work; ambiguity and no row exit 1.
- Fixed `homerepo list ${DEV_DIR}/x` with DEV_DIR unset (exit 1 with a message), with a test.
- Docs: module docstring, homerepo/README.md (new section, "Remove rows by hand" sentence replaced, stale `aliases of projects.json` sentence fixed), AGENTS.md row, changelog fragment `.work/changelog/2026-12-11__homerepo-list-aliases-remove.md`.
- Known limit: a file with mixed LF/CRLF is normalised to its dominant (first-seen CRLF) style, as add already does.

## Blockers / Challenges

None

## Commits

- d311d4e feat(homerepo): add alias, unalias and remove (ticket 03)

## Time Spent

8m (ticket-start.js to ticket-complete.js)
