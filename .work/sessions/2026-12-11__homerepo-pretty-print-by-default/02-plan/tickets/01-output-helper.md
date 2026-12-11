# Ticket 01: output-helper

**Model:** medium
**Effort:** medium

**Acceptance Criteria:**
- [ ] `common.py` exposes a small output API (documented in its header comment): `pretty(plain_flag)` → True when stdout is a TTY or `MANAGER_ASSUME_TTY=1`, and the `--plain` flag is not set; `add_plain(parser)` adds `--plain`.
- [ ] A table formatter: Pretty → columns padded to the widest cell, header row in bold, no trailing spaces; Plain → cells joined by a tab exactly as given (rows unchanged, no header).
- [ ] A labeled-fields formatter for Pretty (`name:    value`, labels padded to the same width).
- [ ] An action-line formatter: Plain → `f"{verb:<9}{rest}"` (today's homerepo text, e.g. `add      x`); Pretty → symbol + space + colored verb padded the same way + rest. Verb map: `+` green for add/link/mkdir/commit/push/creating; `~` yellow for update/relink/backup; `−` red for remove/unalias; `✓` dim for ok; `!` yellow for warn/missing; `·` dim for note/next/would; unknown verbs: no symbol color, `·`.
- [ ] Colors are ANSI codes, dropped when `NO_COLOR` is set (layout kept); symbols fall back to ASCII (`+ ~ - v ! .`) when `sys.stdout.encoding` cannot encode them.
- [ ] pytest covers: Plain table/action text, Pretty alignment, NO_COLOR, ASCII fallback, `--plain` beats `MANAGER_ASSUME_TTY`.

**Files to Touch:**
- `scripts/managers/common.py`
- `scripts/managers/tests/test_common.py`

**Verification Step:**

Run:
```bash
python -m pytest scripts/managers/tests scripts/shared/tests -q
```

Expected:
All tests pass, including the new helper tests.

**Notes:**

Standard library only. Keep it tiny and pure (formatters return strings; printing stays in the Manager) so it is easy to test. Don't change gitx's own color helpers.
