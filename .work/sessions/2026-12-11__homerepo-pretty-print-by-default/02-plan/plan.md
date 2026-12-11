# Implementation Plan

**Session:** homerepo pretty print by default
**Date:** 2026-12-11T12:49:02.490Z
**Estimated effort:** 3 hours

## Strategy

Build the shared Pretty/Plain output helper in `scripts/managers/common.py` first (unit-tested with pytest), then route homerepo's read-only outputs through it and add `--plain` to every subcommand, then route homerepo's action lines through it. Plain output must stay byte-for-byte today's text, so the existing node tests are the regression guard at each step.

## Tickets Overview

- **Ticket 1:** Shared output helper in common.py: Pretty vs Plain decision, colors with NO_COLOR, aligned tables, labeled fields, action lines with symbol + colored verb and ASCII fallback.
- **Ticket 2:** homerepo `list`, `list <project>` and `find --list` print Pretty output on a terminal; `--plain` on every subcommand; docs.
- **Ticket 3:** homerepo action lines (add, alias, unalias, remove, link, setup, commit/push) print through the helper.

## Sequencing Rationale

Tickets 2 and 3 both depend on the helper of ticket 1. Ticket 2 adds the `--plain` flag that ticket 3's action lines also honor, so it comes first.

## Risks & Mitigation

- **Risk:** Plain output drifts from today's text and breaks `.bashrc` completion or scripts → **Mitigation:** existing node tests stay unchanged and must pass; new tests assert `--plain` equals piped output.
- **Risk:** Unicode symbols crash on a cp1252 Windows console (UnicodeEncodeError) → **Mitigation:** the helper checks that stdout's encoding can encode the symbol and falls back to ASCII (`+ ~ - v ! x`).
- **Risk:** Pretty path untestable because tests pipe stdout → **Mitigation:** env test hook `MANAGER_ASSUME_TTY=1` forces Pretty output (documented with homerepo's other test hooks).

## Assumptions

- Python 3.10+ standard library only; ANSI colors work in Windows Terminal / modern consoles (gitx already relies on this).
- Only homerepo is converted; other Managers keep their output.
- Errors, stderr and exit codes are unchanged.
