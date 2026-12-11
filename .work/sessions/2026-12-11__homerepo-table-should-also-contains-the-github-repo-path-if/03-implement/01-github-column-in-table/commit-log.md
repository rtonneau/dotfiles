# Ticket 01: github-column-in-table

**Status:** ✅ Done

## Local Test Result

`python -m pytest scripts/managers/tests/test_homerepo.py -q` -> 14 passed; `node --test tests/managers/homerepo-add.test.js tests/managers/homerepo-alias.test.js` -> 43 pass, 0 fail.

## Review Notes

Base 9b190e6591d8f354ec6b0bf5d9bf8a626144cb57; no pre-existing changes besides session files. Inline, no independent review (not security/migration/public API; automated verification passed). Criteria: github_url (https/ssh/.git, empty otherwise) tested in pytest; header regex already prefix-matches both; add fills/refreshes cell; upgrade() runs in save() with backfill, dry-run writes nothing; description update keeps cells 3+. Existing add/alias fixtures moved to the 4-column header.

## Blockers / Challenges

None

## Commits

- 83cbfe7 feat(homerepo): GitHub column in the projects table, with header upgrade (ticket 01)

## Time Spent

7m (ticket-start.js to ticket-complete.js)
