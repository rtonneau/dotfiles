# HOMEREPO as a project router: setup and add scripts

Status: draft, awaiting approval.

## Intent

Each device has exactly one HOMEREPO folder, at any path (`~/projects`, a
Windows folder that is not `%DEV_DIR%`, ...). The store's `AGENTS.md` acts as a
router: its projects table points an agent at projects that live anywhere on
the device. The owner needs a way to set the folder up on a new device and
several ways to register projects, one of them a script run at a project root.

## Goals

- `homerepo-setup <folder>`: one command that makes a device ready (store
  created, folder linked, table skeleton in place).
- `homerepo-add`: register a project in the store's table, from the project
  root, from anywhere with a path, or in bulk from `proj-find` knowledge.
- Both exist for Linux (`scripts/linux/<name>`, no extension, mode 100755) and
  Windows (`scripts/windows/<name>.ps1`), per the repo naming rule.
- Registering the same project twice never duplicates a row.

## Non-goals

- Several HOMEREPO folders per device.
- A second source of truth (no JSON registry). The markdown table is the record.
- Removing rows (delete them by hand; the table is a plain file).
- Committing or pushing. The scripts print a reminder; the owner commits.
- Changing the store key (`<hostname>-<user>`) or `homerepo-link` behaviour.

## Anti-goals

- Corrupting or reordering hand-written rows, or text outside the table.
- Writing machine-specific absolute paths when a portable form exists.

## Constraints

- Linux scripts: plain bash 3.2+, like `homerepo-link`. Windows: PowerShell,
  same options and output as the Linux script (port keeps the name).
- Data files read by scripts go in `scripts/shared/`; tests go beside the
  existing ones (`scripts/linux/tests/*.test.js`, `scripts/windows/tests`).
- The store is the repo's `homerepo/<host>-<user>/`; the scripts find the repo
  relative to themselves, as `homerepo-link` does.

## Approaches considered

- **A. The markdown table is the only record** (chosen by the owner).
  `homerepo-add` edits the table in `AGENTS.md` in place. One file, nothing to
  sync; costs markdown parsing in two languages.
- B. JSON registry per store, table generated from it. Reliable parsing, but a
  second file and hand edits to the table get overwritten.
- C. Hybrid with `<!-- homerepo:projects -->` markers. Rejected by the owner.

## Design

### `homerepo-add [path] [options]`

Registers one project (default: the current directory).

Options: `--desc TEXT`, `--store DIR` (default: this host-user store),
`--scan`, `--yes`, `--dry-run`.

Table handling:
- The table is the one whose header row is
  `| Path | What it is | Instructions |`. Its rows run until the first line
  that does not start with `|`. Nothing outside those rows is touched.
- A row's identity is its first cell (the path in backticks), compared after
  normalising to the portable form below.
- New rows are appended after the last row. Existing rows are never rewritten,
  except when the project is already listed and `--desc` is given: then only
  that row's description cell is replaced.

Row content:
- **Path:** portable form. `~/...` when under the home directory;
  `${DEV_DIR}/...` when under `DEV_DIR` (Windows, and Linux where set);
  otherwise the absolute path.
- **What it is:** `--desc` if given (wins); else the first non-heading,
  non-empty paragraph line of the project's `AGENTS.md`, falling back to
  `README.md`; else `TODO: describe`, and the script says so.
- **Instructions:** `<path>/AGENTS.md` if present, else `<path>/CLAUDE.md`,
  else `none`.

Output follows `homerepo-link`: one line per action (`add`, `update`, `ok`),
`would:` lines under `--dry-run`. On success it ends with a reminder to commit
`homerepo/<host>-<user>/`.

`--scan`: lists projects known to `proj-find --list` that are not in the table
and would be added with their derived description. Adds nothing unless `--yes`.

Errors (exit non-zero, nothing written): store missing (suggest
`homerepo-setup`), table header not found in `AGENTS.md`, path is not a
directory.

### `homerepo-setup <folder> [options]`

Options: `--host`, `--user`, `--dry-run` (passed through to `homerepo-link`).

1. Create `<folder>` if missing (reported; skipped under `--dry-run`).
2. Run `homerepo-link --init --target <folder>`, so the store is created with
   its skeleton `AGENTS.md`/`CLAUDE.md` and linked.
3. Print the next steps: run `homerepo-add` in each project, then commit.

The skeleton `AGENTS.md` written by `--init` already contains the exact table
header `homerepo-add` looks for (it does today), so no change to
`homerepo-link` is needed.

The folder is not stored anywhere: the symlinks in it are the record, and one
folder per device keeps that unambiguous.

### Tests

Mirror `homerepo-link.test.js`: temp store and target via `--store`/`--target`;
cover append, duplicate, `--desc` update, description fallbacks, portable
paths, missing table, `--dry-run`, `--scan` with and without `--yes`, and the
executable-bit check in `executable.test.js`.

## Left to the builder

- Exact wording of output lines and the fallback description.
- Whether `--scan` parses `proj-find --list` (tab-separated) directly.
- Windows path normalisation details (`\` vs `/`, case-insensitive compare).

## Calls I made (not yet agreed with the owner)

- Row identity is the path cell, so renaming a project's folder adds a row.
- `--desc` on an existing row updates it; without `--desc` an existing row is
  left alone even if its description is stale.
- `--scan` is dry by default and needs `--yes`.
- No new `homerepo-link` flags; setup is a thin wrapper.
