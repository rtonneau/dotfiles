# Implementation Plan

**Session:** homerepo-list-and-remove
**Date:** 2026-12-11T10:46:39.731Z
**Estimated effort:** 3-4 hours

## Strategy

First move where aliases are read from (the store's Aliases table instead of the public projects.json), because both list and the write commands depend on it. Then add the read-only `list`. Then add the writing commands (`alias`, `unalias`, `remove`), which share the commit-and-push path that `add` uses, and finish the user docs and the changelog.

## Tickets Overview

- **Ticket 1:** `homerepo find` reads aliases from the `| Alias | Project |` table of the store's AGENTS.md; the public `aliases` key is dropped; the skeleton has an empty Aliases table.
- **Ticket 2:** `homerepo list` (the table's rows, with their aliases) and `homerepo list <project>` (one project's path and aliases).
- **Ticket 3:** `homerepo alias`, `unalias` and `remove`, committed like `add`; README, AGENTS.md row and changelog fragment.

## Sequencing Rationale

Ticket 2 needs the aliases-from-store reader of ticket 1 to show a project's aliases. Ticket 3 writes the table that tickets 1 and 2 read, and reuses ticket 2's project-to-row lookup for `remove`.

## Risks & Mitigation

- **Risk:** Rewriting AGENTS.md could damage the user's hand-written content around the tables. → **Mitigation:** Touch only the rows of the two named tables (the projects-table header regex, plus a new Aliases-table header regex), and test that the surrounding text is kept byte for byte.
- **Risk:** Existing tests (proj-find, git-clean) set aliases through PROJ_CONFIG. → **Mitigation:** Move the proj-find alias tests to a PROJ_STORE with an Aliases table. The git-clean test only passes an unused alias, so it still passes.
- **Risk:** Users lose `gps` until they re-add it. → **Mitigation:** Note it in the changelog fragment (re-add with `homerepo alias gps grill-plan-ship`).

## Assumptions

- The overlay is optional for find and list (without it: no table, no aliases). alias, unalias and remove need it (require_overlay).
- Tests run with the existing hooks (PROJ_STORE, PROJ_CONFIG, DOTFILES_PRIVATE, PROJ_HOST, PROJ_USER, PROJ_HOME).
