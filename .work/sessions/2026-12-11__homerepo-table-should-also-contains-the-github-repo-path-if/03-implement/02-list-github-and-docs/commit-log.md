# Ticket 02: list-github-and-docs

**Status:** ✅ Done

## Local Test Result

`node --test "tests/**/*.test.js"` -> 319 pass, 0 fail; `python -m pytest scripts/managers/tests scripts/shared/tests -q` -> all passed.

## Review Notes

Base 83cbfe7. Inline, no independent review (not risky; verification passed). Criteria: list Plain/Pretty GitHub field and column, (missing) last; list <project> Pretty github:, Plain unchanged; 3-column store tested; docstring, README, skeleton, changelog done. Also allowed git@github.com in the privacy guard (ssh remote user in tests).

## Blockers / Challenges

Privacy guard flagged git@github.com in test fixtures; allowlisted it.

## Commits

- b9cf34b feat(homerepo): list shows the GitHub column; docs (ticket 02)

## Time Spent

10m (ticket-start.js to ticket-complete.js)
