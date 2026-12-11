# Ticket 03: pretty-action-lines

**Model:** medium
**Effort:** medium

**Acceptance Criteria:**
- [ ] Every action line of homerepo (`say(f"verb     ...")` in link, setup, add incl. --scan `missing`, commit/push `commit`/`push`/`note`/`next`, alias/unalias/remove, `warn`, `would:` lines) goes through the helper's action-line formatter.
- [ ] Plain output (piped or `--plain`) is byte-for-byte today's text; all existing node tests pass unchanged.
- [ ] Pretty output (TTY or `MANAGER_ASSUME_TTY=1`) shows symbol + colored verb; multi-line prose (setup's `next:` hint, `scan:` summaries) stays readable and dimmed or unchanged.
- [ ] New node tests (alias test file is enough) assert pretty action lines with `MANAGER_ASSUME_TTY=1 NO_COLOR=1` (symbols, alignment) and that `--plain` restores today's text.

**Files to Touch:**
- `scripts/managers/homerepo.py`
- `tests/managers/homerepo-alias.test.js`

**Verification Step:**

Run:
```bash
node --test "tests/**/*.test.js" && python -m pytest scripts/managers/tests scripts/shared/tests -q
```

Expected:
All node and pytest tests pass.

**Notes:**

`would:` lines use the form `would: <text>`; keep that exact plain text (the verb formatter must not re-pad it — pass it through a variant that keeps `would: `). The `[FAIL]` error path in `main` stays on stderr unchanged.
