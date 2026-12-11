# Session: homerepo table should also contains the github repo path if existing

**Date:** 2026-12-11T18:39:57.421Z
**Status:** Grill phase complete
**Size:** Standard

## Problem Statement

The HOMEREPO projects table (store AGENTS.md) and `homerepo list` show a project's local path and description but not its GitHub repository. The user wants the GitHub path included when the project has one.

## Context & Constraints

- **Current behavior:** Projects table header is `| Path | What it is | Instructions |` (`TABLE_HEADER` in `scripts/managers/homerepo.py`). `homerepo list` prints NAME, PATH, ALIASES (+ "(missing)"); `list <project>` prints path/aliases. `homerepo add` writes rows via `Adder.register`.
- **Pain point:** No way to see or jump to a project's GitHub repo from the table.
- **Dependencies:** Existing stores use the 3-column header and must keep working; Manager rules (`--dry-run`, one line per action, commit/push in overlay, `--plain` stable text); tests in `tests/` (node) and `scripts/managers/tests/`; changelog fragment required.
- **Tech stack:** Python 3.10+ stdlib only, `git remote get-url origin` via `common.program_argv` on Windows.

## Success Metrics

- Projects table header becomes `| Path | What it is | Instructions | GitHub |`; the cell holds the full URL (https://github.com/owner/repo) derived from `origin` (https/ssh/.git normalized), empty when there is no github.com remote.
- Old 3-column tables are read correctly by find, list, remove, alias; the first write command (add/alias/unalias/remove) auto-upgrades the header, backfills every row whose folder exists, and prints an `upgrade` action line.
- `homerepo add` fills the GitHub cell for new rows and refreshes it on existing rows.
- `homerepo list` has a GITHUB column (Plain: tab-separated, "(missing)" stays last; Pretty: GITHUB column); `list <project>` Pretty gains a `github:` field, Plain unchanged.
- `--dry-run` writes nothing; `--no-commit` and commit/push behave as before; tests pass; docstring/README/docs updated.

## Architecture & Approach

Add a helper deriving the GitHub URL from a folder's `origin` remote. Make `TABLE_HEADER` match both 3- and 4-column headers; row editing preserves/extends cells. Add an upgrade step in `Adder` (shared by Editor) run before a write command's edits. Extend `cmd_list` rows and Pretty fields. Update tests, docstring, docs, changelog fragment.

## Assumptions & Trade-offs

- Only github.com remotes count; other hosts leave the cell empty.
- Remote is read from the folder's `origin` only.
- Not doing: other table columns, network calls, tracking non-origin remotes.

## Open Questions

None.

## Notes

User chose: both tables, full URL, auto-upgrade of the header, and `/gps auto` (no more stops).
