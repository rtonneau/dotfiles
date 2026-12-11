# Session: homerepo-list-and-remove

**Date:** 2026-12-11T10:39:13.844Z
**Status:** Grill phase complete
**Size:** Standard

## Problem Statement

HOMEREPO has no command to list the registered projects or the aliases of one project, and no command to add or remove an alias or to remove a project. Aliases are also stored in the wrong place: the public, shared `scripts/shared/projects.json`, although they depend on the user and the device.

## Context & Constraints

- **Current behavior:** `homerepo find --list` prints every name and path that find knows (DEV_DIR scan, HOMEREPO table rows, `extra` folders, aliases). Aliases are the `aliases` key of public `scripts/shared/projects.json` (`"gps": "grill-plan-ship"`) and are edited only by hand. `homerepo add` appends rows to this device's table (`<overlay>/homerepo/<host>-<user>/AGENTS.md`, header `| Path | What it is | Instructions |`), then commits and pushes in the overlay. Rows are removed only by hand.
- **Pain point:** You can't see the registered projects or one project's aliases at a glance. Changing aliases or removing projects means hand-editing two repos, and aliases are shared with machines where they make no sense.
- **Dependencies:** Keep `homerepo find`, `find --list`, `p` and `inp` working (they now read aliases from the store). Follow the Manager rules (verb subcommands, `--long` options, `allow_abbrev=False`, `--dry-run`, one line per action, `[FAIL]` and exit 1 on OSError, never delete a file). Keep `add`'s commit behavior (`--no-commit`, push, a failed push keeps the commit and exits 1).
- **Tech stack:** Python 3.10+ stdlib (`scripts/managers/homerepo.py`), pytest (`scripts/managers/tests/test_homerepo.py`), node black-box tests (`tests/managers/homerepo-*.test.js`).

## Success Metrics

- `homerepo list` prints one tab-separated line per row of this device's HOMEREPO table: name (folder basename), path, and aliases joined by commas. A row whose folder is gone is marked `(missing)`.
- `homerepo list <project>` (name, alias or path) prints the project's path and then its aliases, one per line. An unknown project exits 1.
- `homerepo alias <alias> <target>` adds or updates a row of the `| Alias | Project |` table in the store's AGENTS.md. It creates the table under the projects table when missing. It rejects a target that does not resolve or that is another alias (exit 1), and warns when the alias has the same name as a repo.
- `homerepo unalias <alias>` removes the alias row. An unknown alias exits 1.
- `homerepo remove <project>` (name, alias or path) removes the project's table row and every alias that resolves to it. A project without a row exits 1.
- alias, unalias and remove commit only the store's AGENTS.md in the overlay and push, like add. They support `--no-commit`, `--dry-run` and `--store`.
- `homerepo find` resolves aliases from the store's Aliases table and no longer reads `aliases` from `projects.json`; the key is removed from the public file.
- Tests (node and pytest) pass, and the new behavior is covered.

## Architecture & Approach

New subcommands `list`, `alias`, `unalias` and `remove` in `scripts/managers/homerepo.py`. They reuse the store and table helpers of `add` (table_index/table_cells, store_path, require_overlay) and its commit-and-push path, which is factored out so every writing subcommand shares it. A second markdown table, `| Alias | Project |`, in the store's AGENTS.md holds the aliases. The Finder reads it in place of `config["aliases"]` and keeps the current resolution rules (a target is a Project name or a path; an alias wins over a repo; an alias never points at another alias). The aliases *of* a project are those whose target resolves to its folder. The skeleton for new stores includes the empty Aliases table. Docs: module docstring, `homerepo/README.md`, the AGENTS.md capability row, CONTEXT.md (already updated in the grill), ADR 0009 (already recorded), and a changelog fragment (bump: minor).

## Assumptions & Trade-offs

- Aliases are per user and per device (ADR 0009). Without the overlay, find has no aliases.
- The public `aliases` key is dropped with no automatic migration: the user re-adds `gps` by hand on each device.
- `list` shows only the HOMEREPO table, not everything find knows (`find --list` still does that).
- `remove` only removes the table row and its aliases. A git repo under DEV_DIR is still found by the scan; hiding it with `ignore` is out of scope.
- `alias` with an existing alias name updates it (no `--force`).

## Open Questions

None.

## Notes

The glossary (CONTEXT.md: Project alias, Project overrides) and ADR 0009 were updated during the grill.
