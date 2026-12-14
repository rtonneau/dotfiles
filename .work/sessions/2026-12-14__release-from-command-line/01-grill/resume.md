# Session: release-from-command-line

**Date:** 2026-12-14T14:59:22.684Z
**Status:** Grill phase complete
**Size:** Standard

## Problem Statement

The release action of the gps plugin (`/gps release`) can only be started from inside Claude Code or Codex. The user wants to run it from a shell command, without an agent session.

## Context & Constraints

- **Current behavior:** the plugin's `release.js` (in the installed plugin under `skills/gps/scripts/`) already runs standalone: no action flag prints the suggested version and `Candidates:` (read-only), `--version X.Y.Z` cuts the version (CHANGELOG, version files, commit, tag), `--push` pushes and publishes, `--publish [--version]` does both, `--approve-post-bump` approves post-bump commands, `--json` prints one JSON object. Its path is versioned (`.../grill-plan-ship/<version>/...`) and changes on every plugin update, so nobody can type it by hand.
- **Pain point:** no command on PATH finds and runs it; a release needs an agent session.
- **Dependencies:** the gitx Manager (`scripts/managers/gitx.py`, `bin/gitx`, `bin/gitx.cmd`) and its `<project>` resolution (as in `gitx clean`, through homerepo find); `common.program_argv` for starting `node` on Windows; Claude's `~/.claude/plugins/installed_plugins.json` (`installPath` of `grill-plan-ship@grill-plan-ship`); Codex's cache `~/.codex/plugins/cache/grill-plan-ship/grill-plan-ship/<version>/`. Manager rules (ADR 0007, AGENTS.md): `--long` options, `allow_abbrev=False`, `--dry-run`, `[FAIL]` + exit 1 on `OSError`.
- **Tech stack:** Python 3.10+ standard library (Manager), Node.js (runs release.js), node black-box tests in `tests/managers/`, pytest in `scripts/managers/tests/`.

## Success Metrics

- `gitx release [<project>]` with no action flag runs the installed `release.js` in the project folder and prints its suggestion unchanged (read-only).
- `gitx release --version X.Y.Z`, `--push`, `--publish [--version X.Y.Z]`, `--approve-post-bump` and `--json` are forwarded as is to `release.js`; its output streams through and its exit code is gitx's exit code.
- `release.js` is found from Claude's `installed_plugins.json`, else from the newest version in the Codex cache; neither → `[FAIL]` with the hint `ai plugins install gps` and exit 1. `node` missing → `[FAIL]`, exit 1.
- `--dry-run` prints `[DRY-RUN] would run: node <release.js> <flags>` and runs only the read-only preview (no action flags).
- Black-box tests cover lookup (Claude, Codex fallback, none), forwarding, exit code pass-through and `--dry-run`, with a fake `release.js`; all tests pass.

## Architecture & Approach

New subcommand `release` on the gitx Manager: `gitx release [<project>] [--version X.Y.Z] [--push] [--publish] [--approve-post-bump] [--json] [--dry-run]`.

1. Resolve the project folder like `gitx clean` (optional `<project>`, default the current folder).
2. Locate `release.js`: `installPath` of `grill-plan-ship@grill-plan-ship` in `~/.claude/plugins/installed_plugins.json` + `skills/gps/scripts/release.js` (must exist); else the highest version directory under `~/.codex/plugins/cache/grill-plan-ship/grill-plan-ship/` with that file; else `[FAIL]`. A test hook env var points at a fake `release.js` (or at fake homes) so tests don't depend on the real install.
3. Run `node <release.js> <forwarded flags>` through `common.program_argv` with cwd = the project folder; stream output; return its exit code.

Thin pass-through: gitx asks no questions and does not validate flag combinations; release.js owns refusals (dirty tree, wrong branch, invalid combinations). Docs: gitx module docstring, AGENTS.md capability row, docs/usage.md where it covers gitx, changelog fragment.

## Assumptions & Trade-offs

- Not interactive: the user reads the suggestion and runs `gitx release --version X.Y.Z` (and `--push`) by hand; no prompts mirroring the skill.
- Not a `gps` command: in PowerShell `gps` is a built-in alias of Get-Process and would shadow a `bin/gps`.
- Only the release action; other gps actions (status, clean) are out of scope.
- Claude's install wins over Codex's when both exist, even if Codex has a newer version.

## Open Questions

N/A

## Notes

`release.js --json` (checked on this repo) returns current, suggested, alternatives, raised sessions, versionFiles, postBump and postBumpApproved, so the pass-through gives scripts everything they need.
