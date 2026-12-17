# Session: gitx pr

**Date:** 2026-12-17T10:56:32.382Z
**Status:** Grill phase complete
**Size:** Standard

## Problem Statement

gitx covers pushing (`gitx push`), tidying after merges (`gitx clean`) and releasing (`gitx release`), but not the step in between: opening a GitHub pull request and following it. Add `gitx pr` with `open`, `list` and `status`.

## Context & Constraints

- **Current behavior:** `gitx push` commits everything and pushes the current branch; it never creates branches. PRs are opened with gh, on GitHub or by `/gps finish`.
- **Pain point:** opening a PR from the shell takes several git and gh commands, and nothing shows the open PRs of all projects.
- **Dependencies:** the GitHub CLI (`gh`), signed in. `gitx push`, `clean` and `release` keep their behavior. Project names resolve through `homerepo`.
- **Tech stack:** Python 3.10+ standard library (`scripts/managers/gitx.py`, `common.py`, `homerepo.py`); node black-box tests in `tests/managers/`.

## Success Metrics

- `gitx pr open` pushes the branch and creates its PR, or prints the URL of the PR already open, without changing its title or body.
- On the default branch, `gitx pr open` stops unless `--branch <name>` is given, which creates the branch.
- Uncommitted changes: a terminal gets the question commit all / skip / cancel (cancel is the default); without a terminal it exits 1 unless `--commit "<message>"` or `--skip-uncommitted` is given.
- `gitx pr list` shows the open PRs of one project; `--all` those of every HOMEREPO project on GitHub, each repo once, with failures reported and skipped (exit 1 if any failed).
- `gitx pr status` shows the current branch's PR and its checks; `--watch` waits for the checks and exits 1 if any failed.

## Architecture & Approach

`gitx pr <open|list|status> [<project>]` in `gitx.py`, on top of `gh`. Bare `gitx pr` prints the help.

- **open** `[--branch <name>] [--commit "<msg>" | --skip-uncommitted] [--title] [--body] [--base <branch>] [--draft] [--remote] [--dry-run]`: checks everything first (gh present and signed in, GitHub remote, HEAD not detached, something to propose), then creates the branch, commits, pushes (never with force) and creates the PR. Title and body come from the commits (`gh --fill`); `--title` and `--body` override. "Commit all" in a terminal then asks for a message. Unpushed commits on local main are reported and left there.
- **list** `[--all] [--plain]`: number, title, branch, draft/review state, CI summary, URL; `--all` adds a project column.
- **status** `[--watch]`: state, draft, mergeability, review decision, each check, URL. Without `--watch` the exit code is 0 whatever the checks say.

## Assumptions & Trade-offs

- Out of scope: merging, editing and closing PRs.
- If creating the PR fails after the push, the branch stays pushed and the command can be run again.
- Depends on gh rather than the GitHub API, so sign-in and forks are gh's job.

## Open Questions

None.

## Notes

Tests use a fake `gh` and a local bare remote; nothing touches GitHub. Docs (module docstring, AGENTS.md, README.md, docs/usage.md) and a changelog entry are part of the work.
