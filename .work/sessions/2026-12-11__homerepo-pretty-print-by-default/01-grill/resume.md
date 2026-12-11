# Session: homerepo pretty print by default

**Date:** 2026-12-11T12:35:03.844Z
**Status:** Grill phase complete
**Size:** Standard

## Problem Statement

`homerepo list` and the other homerepo commands print tab-separated or bare text meant for scripts, which is hard to read on a terminal. They should pretty print by default, while scripts and tests keep getting the stable plain text.

## Context & Constraints

- **Current behavior:** `homerepo list` prints `name<TAB>path<TAB>aliases[<TAB>(missing)]` per table row; `homerepo list <project>` prints the path then one alias per line; `homerepo find --list` prints `name<TAB>path`; add/alias/unalias/remove/link/setup print aligned action lines (`add      alias x -> y`, `ok ...`, `warn ...`).
- **Pain point:** no header, no alignment, no color: the tab output is unreadable when paths vary in length.
- **Dependencies:** `shell/.bashrc:86` pipes `homerepo find --list | cut -f1` for completion; `p`/`inp` use `homerepo find <name>` in `$(...)`; the node tests under `tests/managers/homerepo-*.test.js` pipe stdout and assert today's text. `gitx.py` already uses "color only when stdout.isatty() and no NO_COLOR".
- **Tech stack:** Python 3.10+ standard library (scripts/managers), node --test black-box tests, pytest.

## Success Metrics

- On a terminal (or with the TTY test hook), `homerepo list` shows aligned `NAME  PATH  ALIASES` columns with a bold header, aliases joined by `, `, `(missing)` rows in red; `homerepo find --list` shows aligned `NAME  PATH` columns with a header; `homerepo list <project>` shows labeled fields `name:`, `path:`, `aliases:` (`-` when none).
- On a terminal, action lines of add/alias/unalias/remove/link/setup keep their text and alignment, prefixed with a symbol and a colored verb: `+` add/link green, `~` update yellow, `−` remove/unalias red, `✓` ok/skip dim, `!` warn yellow, `✗ [FAIL]` red; Unicode symbols fall back to ASCII when stdout cannot encode them.
- When stdout is piped, or with `--plain` on any homerepo subcommand, output is byte-for-byte today's Plain output; `NO_COLOR` removes colors but keeps the pretty layout; `homerepo find <name>` always prints only the path. Existing tests pass unchanged; new node tests cover pretty and `--plain`, pytest covers the helper.

## Architecture & Approach

A shared helper in `scripts/managers/common.py` decides Pretty vs Plain output (stdout is a TTY, not `--plain`; a test hook env var forces TTY), applies colors unless `NO_COLOR`, formats aligned tables with a header, labeled fields, and action lines (symbol + colored verb, ASCII fallback). homerepo routes its read-only outputs (`list`, `list <project>`, `find --list`) and its action lines through the helper and accepts `--plain` on every subcommand. Other Managers can adopt the helper later. Docs: homerepo docstring, `homerepo/README.md`, glossary terms *Pretty output* and *Plain output* in `CONTEXT.md` (added), changelog fragment.

## Assumptions & Trade-offs

- TTY auto-detection plus `--plain` rather than always-pretty: scripts and tests need no change.
- Only homerepo is converted now; gitx, ai, machine, g4 and ocr are not touched (the helper is shared so they can follow).
- Errors, stderr messages and exit codes are unchanged.
- `homerepo find <name>` is never prettified: it is consumed by `$(...)`.

## Open Questions

N/A

## Notes

Glossary terms Pretty output / Plain output were added to CONTEXT.md during the grill. User chose `/gps auto` after approval.
