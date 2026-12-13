# Implementation Plan

**Session:** readme-less-dense-with-agent-setup-prompt
**Date:** 2026-12-13T14:24:34.128Z

## Strategy

Build the code first (`machine sync`), so the runbook and README can name a command that exists. Then write the agent runbook, then trim the README and link everything.

## Tickets Overview

- **Ticket 1:** `machine sync [--dry-run]`: ff-only pull of ~/dotfiles and the overlay, then bootstrap, ai bootstrap, homerepo link; tests and docs.
- **Ticket 2:** docs/agent-setup.md: step-by-step runbook for a coding agent (install, private overlay via gh after asking, wiring, verify, sync).
- **Ticket 3:** README trimmed to about 100 lines with the agent prompt block; detail moved to docs/install.md and SETUP.md; every doc still listed; changelog fragment.

## Sequencing Rationale

The runbook names `machine sync`; the README links the runbook. Each ticket builds on the previous one.

## Risks & Mitigation

- **Risk:** sync runs real git pulls or installers in tests → **Mitigation:** test hooks (env vars) to replace the commands, like MACHINE_CHECK_ENV.
- **Risk:** content moved out of README is lost → **Mitigation:** check every removed table/section exists in docs/install.md or SETUP.md, and every doc link in the old README is still in the new one.

## Assumptions

- The overlay path is `DOTFILES_PRIVATE` or `~/dotfiles-private`; a missing overlay is skipped with a note.
- The repo lives at `~/dotfiles` (or the repo containing machine.py).
