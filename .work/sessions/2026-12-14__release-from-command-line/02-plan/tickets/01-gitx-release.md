# Ticket 01: gitx-release

**Model:** medium
**Effort:** medium

**Acceptance Criteria:**
- [ ] `gitx release [<project>] [--version X.Y.Z] [--push] [--publish] [--approve-post-bump] [--json] [--dry-run]` exists; parser uses `allow_abbrev=False`; `<project>` is resolved like `gitx clean` (`enter_project`), default the current folder.
- [ ] `release.js` is found at `<installPath>/skills/gps/scripts/release.js` for `grill-plan-ship@grill-plan-ship` in `~/.claude/plugins/installed_plugins.json`; else in the highest numeric version dir under `~/.codex/plugins/cache/grill-plan-ship/grill-plan-ship/`; neither → `[FAIL]` naming both places and the hint `ai plugins install gps`, exit 1. Unreadable/invalid JSON is treated as absent.
- [ ] It runs `node <release.js> <flags>` (flags in the order given, only those passed) with cwd = project folder, output streamed, and exits with release.js's exit code. `node` missing or an `OSError` → `[FAIL]`, exit 1.
- [ ] `--dry-run` prints `[DRY-RUN] would run: node <release.js> <flags>` and runs release.js with only `--json` kept (if given), i.e. the read-only preview.
- [ ] Black-box node tests in `tests/managers/gitx-release.test.js` cover: Claude lookup, Codex fallback picking the highest version (e.g. 4.10.0 over 4.9.0), nothing installed, flag forwarding and cwd, exit code pass-through, `--dry-run`, `<project>` resolution if the existing helpers allow it cheaply.
- [ ] Docs: gitx module docstring (Usage + section), AGENTS.md capability row, docs/usage.md where it lists gitx, changelog fragment `.work/changelog/2026-12-14__release-from-command-line.md` (bump: minor).

**Files to Touch:**
- `scripts/managers/gitx.py`
- `tests/managers/gitx-release.test.js`
- `AGENTS.md`
- `docs/usage.md`
- `.work/changelog/2026-12-14__release-from-command-line.md`

**Verification Step:**

Run:
```bash
node --test tests/managers/gitx-release.test.js tests/managers/git-push-quick.test.js tests/managers/launchers.test.js && node --test tests/managers/git-clean.test.js && python -m pytest scripts/managers/tests scripts/shared/tests -q
```

Expected:
All tests pass (0 failures).

**Notes:**

Look at `tests/managers/helpers.js` and `git-push-quick.test.js` for how gitx is launched in tests and how the home is faked. Keep the subcommand thin: no prompts, no flag-combination checks (release.js refuses invalid ones). Run the full `git-clean.test.js` because gitx.py changes (AGENTS.md rule).
