# HOMEREPO router scripts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Add `homerepo-setup` and `homerepo-add` (Linux + Windows) so a device's HOMEREPO `AGENTS.md` works as a router for projects anywhere on the device.

**Architecture:** `homerepo-add` edits the projects table of the store's `AGENTS.md` in place (awk for the edit, bash for lookup). `homerepo-setup` is a thin wrapper over `homerepo-link --init --target`. Windows ports keep names and options.

**Tech Stack:** bash 3.2+, awk, PowerShell, `node --test` (like `homerepo-link.test.js`).

**Spec:** `docs/superpowers/specs/2026-11-15-homerepo-router-design.md`

## Global Constraints

- Linux scripts: no extension, `#!/usr/bin/env bash`, committed mode 100755; Windows: `scripts/windows/<name>.ps1`.
- Table header is exactly `| Path | What it is | Instructions |`; rows run until the first line not starting with `|`; nothing outside them is touched.
- Row identity is the path cell. New rows are appended; existing rows change only when `--desc` is given (description cell only).
- Description order: `--desc`, first prose line of `AGENTS.md`, then `README.md`, else `TODO: describe`.
- Path form: `~/...` under `$HOME`, `${DEV_DIR}/...` under `DEV_DIR`, else absolute.
- `--scan` adds nothing without `--yes`. Scripts never commit.

## Review Focus

- Project path containing spaces: row is written and found again (tested in task 1).
- Description containing `|`: stripped so the table is not broken (task 1).
- `AGENTS.md` without a trailing newline or with the table as the last block: row still appended (task 1).
- `homerepo-setup` on an existing, already linked folder: idempotent, exit 0 (task 2).
- Windows ports cannot be run here (no `pwsh`); they are written to mirror the Linux scripts and reported as untested (task 3).

---

### Task 1: `homerepo-add`

**Files:**
- Create: `scripts/linux/homerepo-add`, `scripts/linux/tests/homerepo-add.test.js`

**Interfaces:**
- Produces: `homerepo-add [path] [--desc TEXT] [--store DIR] [--scan] [--yes] [--dry-run]`; output lines `add|update|ok      <portable path>`; exit 1 with `homerepo-add: ...` on stderr for missing store, missing table header, non-directory path.

- [ ] **Step 1:** Write tests (store = temp dir with an `AGENTS.md` holding the skeleton table plus one hand row; `HOME` set to a temp dir; project dirs under it): `appends a row for the current directory`, `second run is ok and adds no duplicate`, `--desc wins over AGENTS.md text and updates an existing row's description only`, `description falls back AGENTS.md then README.md then TODO`, `path outside HOME is written absolute`, `path with spaces and a description with | work`, `table as last block without trailing newline`, `missing store / missing header / non-directory fail with exit 1 and no write`, `--dry-run writes nothing`, `--scan lists but does not add; --scan --yes adds` (fake `proj-find` next to the copied script printing `name<TAB>path`).
- [ ] **Step 2:** Run `node --test scripts/linux/tests/homerepo-add.test.js`; expect FAIL (script missing).
- [ ] **Step 3:** Implement `scripts/linux/homerepo-add`; chmod +x. Awk inserts the row before the first non-`|` line after the header (or at EOF); update rewrites cell 2 of the matched line.
- [ ] **Step 4:** Run the test file; expect PASS.
- [ ] **Step 5:** Commit `feat: add homerepo-add`.

### Task 2: `homerepo-setup`

**Files:**
- Create: `scripts/linux/homerepo-setup`, `scripts/linux/tests/homerepo-setup.test.js`

**Interfaces:**
- Consumes: `homerepo-link --init --target <folder> [--host H] [--user U] [--dry-run]` (sibling script).
- Produces: `homerepo-setup <folder> [--host H] [--user U] [--dry-run]`.

- [ ] **Step 1:** Tests (script copied with `homerepo-link` into a fake repo): `creates a missing folder, store and links`, `second run is idempotent (exit 0, links ok)`, `--dry-run creates nothing`, `no folder argument fails with usage`.
- [ ] **Step 2:** Run; expect FAIL.
- [ ] **Step 3:** Implement: `mkdir -p` the folder (reported), exec sibling `homerepo-link --init --target`, print next steps (`homerepo-add` in each project, then commit). Under `--dry-run` with a missing folder, print `would: mkdir -p` and skip the link call.
- [ ] **Step 4:** Run; expect PASS. Run `node --test "scripts/linux/tests/*.test.js"`; the executable-bit tests need both scripts staged with 100755 (`git add` first).
- [ ] **Step 5:** Commit `feat: add homerepo-setup`.

### Task 3: Windows ports and docs

**Files:**
- Create: `scripts/windows/homerepo-add.ps1`, `scripts/windows/homerepo-setup.ps1`
- Modify: `homerepo/README.md`

**Interfaces:**
- Produces: `-Path -Desc -Store -Scan -Yes -DryRun` and `-Folder -HostName -UserName -DryRun`, same output lines as Linux; `${DEV_DIR}` form for paths under `$env:DEV_DIR`, compared case-insensitively with `\` normalised to `/` in the stored row.

- [ ] **Step 1:** Write both ports mirroring the Linux logic and the `homerepo-link.ps1` style (`Fail`, UTF-8 without BOM, LF endings). `pwsh` is unavailable here: check by reading, state "untested" in the report.
- [ ] **Step 2:** Add a "Setting up a device" and "Registering projects" section to `homerepo/README.md` (commands for both platforms, the three ways to add: at project root, with a path, `--scan --yes`, or by hand).
- [ ] **Step 3:** Run the full Linux suite; expect PASS.
- [ ] **Step 4:** Commit `feat: add Windows ports of homerepo-add and homerepo-setup` plus the docs.
