# Ticket 02: pretty-list-find

**Status:** ✅ Done

## Local Test Result

`node --test "tests/**/*.test.js"` → tests 331, pass 308, fail 0, skipped 23 (platform skips, unchanged); `python -m pytest scripts/managers/tests scripts/shared/tests -q` → 255 passed, 1 skipped (scratch: 02-verify.txt).

## Review Notes

Inline. Base: b7c8288d7c36052f3778b9af15939f77c887e8c4; pre-existing: untracked `assets/` (user's, untouched).
- `--plain` added (via `common.add_plain`) to all 8 subcommands; `main` sets module-level `PRETTY = common.is_pretty(args.plain)`.
- `list`, `list <project>`, `find --list` go through `common.table` / `common.fields`; `(missing)` is a red cell; Pretty aliases joined by ", ", Plain by ",".
- `find <name>` untouched (bare path). Existing list tests unchanged and passing → Plain output identical.
- New node tests: pretty layout (NO_COLOR), colored header/(missing), `--plain` with the TTY hook equals piped output, pretty `find --list` header, bare `find <name>`.
- Docstring (usage, Output section, list/find lines, MANAGER_ASSUME_TTY test hook), argparse help and `homerepo/README.md` updated. Note: `main` already reconfigures stdout to UTF-8, so the helper's ASCII fallback only triggers outside homerepo. All criteria met.

## Blockers / Challenges

None

## Commits

- 47e16d9 feat(homerepo): pretty list and find --list on a terminal, --plain (ticket 02)

## Time Spent

3m (ticket-start.js to ticket-complete.js)
