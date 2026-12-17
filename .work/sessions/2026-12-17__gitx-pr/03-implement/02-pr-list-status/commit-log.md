# Ticket 02: pr-list-status

**Status:** ✅ Done

## Local Test Result

`node --test "tests/**/*.test.js"`: 378 tests, 355 pass, 0 fail, 23 skipped. `python -m pytest -q scripts/managers/tests scripts/shared/tests`: 263 passed, 1 skipped.

With the real gh: `gitx pr list` and `gitx pr status` in this repo (no open PR: exit 0 and exit 1), and `gitx pr list --all` (four open PRs in four repos, exit 0).

## Review Notes

Base: e4bf40fbb58a264b6ff78dc35ddafaa4ca139ab6, clean tree apart from the session record. Inline; no independent review (not a risk ticket, verification seen passing).

Each acceptance criterion has a test in gitx-pr.test.js. status reads `gh pr checks`; list reads statusCheckRollup, where push and pull_request runs of one name stay separate.

## Blockers / Challenges

None.

## Commits

- 78d50b2 feat(gitx): gitx pr list and gitx pr status show pull requests and their checks (ticket 02)

## Time Spent

5m (ticket-start.js to ticket-complete.js)
