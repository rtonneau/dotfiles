# Session: readme-less-dense-with-agent-setup-prompt

**Date:** 2026-12-13T14:22:10.328Z
**Status:** Grill phase complete
**Size:** Standard

## Problem Statement

README.md (218 lines) is too dense. New users also lack a copy-paste prompt for a coding agent (Claude Code, Codex, ...) that installs dotfiles, creates the private overlay repo and wires everything step by step. Other machines lack one command to run after the repos are updated.

## Context & Constraints

- **Current behavior:** README holds the banner, a two-column quick start, a platform table, the symlink table, the overlay section, the Managers table, examples and the docs table. After a `git pull` the user re-runs bootstrap / ai / homerepo steps by hand.
- **Pain point:** too much detail on the landing page; no agent runbook; no single post-sync command.
- **Dependencies:** every doc must stay listed in README; Manager rules (AGENTS.md: `--dry-run`, `[FAIL]` exit 1, `common.program_argv`, `allow_abbrev=False`, tests); changelog fragment required.
- **Tech stack:** Markdown; Python 3.10+ stdlib Manager `scripts/managers/machine.py`; pytest and node tests.

## Success Metrics

- README is about 100 lines and still links every doc (including the new docs/agent-setup.md); the symlink and platform tables live in docs/install.md, overlay detail in SETUP.md.
- README has a short copy-paste agent prompt that points the agent at docs/agent-setup.md, a step-by-step runbook: prerequisites, fork/clone, setup script dry-run then apply, private overlay created with `gh repo create <you>/dotfiles-private --private` only after asking the user (manual fallback without gh), machine set, ai bootstrap, homerepo setup/link, verify, and `machine sync` on later machines.
- `machine sync [--dry-run]` pulls ~/dotfiles and the private overlay with `git pull --ff-only`, refuses with `[FAIL]` (exit 1) naming the repo when it is dirty or cannot fast-forward, then runs bootstrap (links), `ai bootstrap` and `homerepo link`; tested; documented; changelog fragment added.

## Architecture & Approach

Three parts: (1) README trimmed, detail moved to docs/install.md and SETUP.md; (2) new docs/agent-setup.md runbook plus README prompt block; (3) new `sync` subcommand in scripts/managers/machine.py with tests, listed in the docstring, docs/usage.md and AGENTS.md.

## Assumptions & Trade-offs

Overlay missing → sync skips it with a note. No git hook (explicit command, dry-runnable). `homerepo find --refresh` is not part of sync. No auto-stash of dirty repos.

## Open Questions

None.

## Notes

User chose /gps auto after design approval.
