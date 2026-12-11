# Ticket 01: output-helper

**Status:** ✅ Done

## Local Test Result

`python -m pytest scripts/managers/tests scripts/shared/tests -q` → `255 passed, 1 skipped, 7 subtests passed` (scratch: 01-pytest.txt).

## Review Notes

Inline. Base: e496984a2291b695d070f5bff1bcc5fbfd4118c4; pre-existing changes: untracked `assets/` (user's, not touched) and `CONTEXT.md` glossary terms added during the grill (owned by this session, committed with this ticket).
- API in common.py, documented in its header: `add_plain`, `is_pretty(plain, stream)` (named `is_pretty` instead of `pretty` to avoid clashing with local `pretty` booleans in callers), `use_color`, `paint`, `table`, `fields`, `action`.
- table: Plain tab-joined without header; Pretty bold header, aligned, no trailing spaces; cells may be `(text, color)`.
- action: Plain `f"{verb:<9}{rest}"`, a verb ending in `:` gets one space (for `would:`); Pretty symbol + colored verb with the same padding; ASCII fallback by encoding check.
- NO_COLOR, ASCII fallback, `--plain` over MANAGER_ASSUME_TTY covered by pytest. All criteria met.

## Blockers / Challenges

None

## Commits

- ba91e99 feat(common): add Pretty/Plain output helper (ticket 01)

## Time Spent

1m (ticket-start.js to ticket-complete.js)
