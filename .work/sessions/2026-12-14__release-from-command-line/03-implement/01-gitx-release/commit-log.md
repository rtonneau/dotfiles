# Ticket 01: gitx-release

**Status:** ✅ Done

## Local Test Result

Ran the Verification Step (`node --test tests/managers/gitx-release.test.js tests/managers/git-push-quick.test.js tests/managers/launchers.test.js && node --test tests/managers/git-clean.test.js && python -m pytest scripts/managers/tests scripts/shared/tests -q`), output in `.scratch/tests/2026-12-14__release-from-command-line/01-verify.txt`: node 34/34 pass (twice: first group, then git-clean in full), pytest 263 passed, 1 skipped. Full CI node suite (`node --test "tests/**/*.test.js"`): 350 tests, 327 pass, 0 fail, 23 skipped (`01-full-node.txt`). Smoke run against the real plugin: `gitx release --dry-run --version 9.9.9 --json` printed the DRY-RUN line with the 4.2.3 release.js path, then release.js refused (not on main), exit 1 passed through.

## Review Notes

Base: a830eed94aa8981057a693bc71b870a9502c9e77 (no pre-existing changes besides the session record). Mode inline; ticket review `risk`, no independent reviewer: not security/migration/public API, automated verification seen passing.

- Subcommand and parser: `gitx release [<project>] [--version X.Y.Z] [--push] [--publish] [--approve-post-bump] [--json] [--dry-run]`, `allow_abbrev=False`; `<project>` through `enter_project` (now takes the command name for its error prefix). Met.
- Lookup: Claude `installed_plugins.json` (CLAUDE_CONFIG_DIR or ~/.claude) first entry with an existing release.js, else the highest numeric Codex cache version (CODEX_HOME or ~/.codex); invalid JSON = absent; neither = `[FAIL]` naming both places + `ai plugins install gps`, exit 1. Met; tests cover Claude, Codex fallback 4.10.0 > 4.9.0 with a non-version dir, invalid JSON, none. Using the real CLAUDE_CONFIG_DIR / CODEX_HOME variables replaced a dedicated test hook.
- Run: `node` through `program_argv`, cwd = project folder, streamed, exit code passed through (tests: 1, 2); missing node / OSError / CommandRefused = `[FAIL]` exit 1 (not tested: hiding node from PATH would also hide python on some machines).
- `--dry-run`: DRY-RUN line with all flags, then preview with only `--json`. Met, tested.
- Docs: docstring (Usage + section + exit codes), AGENTS.md row, README Managers row, docs/usage.md paragraph, changelog fragment (minor). Met.

## Blockers / Challenges

None.

## Commits

- 4dc578b feat(gitx): gitx release runs the gps plugin's release from the shell (ticket 01)

## Time Spent

5m (ticket-start.js to ticket-complete.js)
