# Ticket 01: aliases-from-store

**Status:** ✅ Done

## Local Test Result

Ran the ticket's Verification Step (node --test on proj-find, homerepo-link, homerepo-setup, git-clean; then pytest test_homerepo.py).
Result: node tests 67, pass 62, fail 0 (rest skipped); pytest 11 passed. Output: .scratch/tests/2026-12-11__homerepo-list-and-remove/evidence/01-verify.txt

## Review Notes

All five criteria checked: Finder reads the `| Alias | Project |` table via `alias_rows` (ALIAS_HEADER, table_index/table_cells reused); `config["aliases"]` no longer read and removed from projects.json; skeleton has an empty Aliases table; docstring, find help and CONTEXT.md (already updated) agree; proj-find tests use a store with an Aliases table, plus a new test that an `aliases` key in PROJ_CONFIG is ignored. Also fixed git-clean.test.js, which used a config alias (now a store alias). Two pytest tests added. No review rounds.

## Blockers / Challenges

None

## Commits

- d69eac3 feat(homerepo): read aliases from the store's Aliases table (ticket 01)

## Time Spent

4m (ticket-start.js to ticket-complete.js)
