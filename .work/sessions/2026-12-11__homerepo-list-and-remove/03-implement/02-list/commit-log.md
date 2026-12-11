# Ticket 02: list

**Status:** ✅ Done

## Local Test Result

`node --test tests/managers/homerepo-list.test.js tests/managers/proj-find.test.js`: tests 23, pass 23, fail 0.

## Review Notes

All six criteria checked by the new tests (rows with aliases, missing folder, alias, path, unknown name, no overlay) and the docstring/--help. `--store` takes a store folder (AGENTS.md inside), like `add`, not a file. A `list <path>` is not checked against the table. No review rounds yet.

## Blockers / Challenges

None

## Commits

- e1201f0 feat(homerepo): add homerepo list (ticket 02)

## Time Spent

2m (ticket-start.js to ticket-complete.js)
