# Implementation Plan

**Session:** gitx pr
**Date:** 2026-12-17T11:02:05.962Z

## Strategy

Add the nested `gitx pr` parser with `open` first, since it holds the writes and the decisions, then add the two read-only commands on the same gh helpers.

## Tickets Overview

- **Ticket 1:** `gitx pr open`: branch, commit, push and create the PR, with its tests and docs.
- **Ticket 2:** `gitx pr list` (with `--all`) and `gitx pr status` (with `--watch`), with their tests and docs.

## Sequencing Rationale

Ticket 1 brings the parser, the gh helpers and the fake gh of the tests; ticket 2 reuses them.

## Risks & Mitigation

- **Risk:** something is changed before a problem is found → **Mitigation:** every check runs before the first write, and a test asserts that refused runs leave the repo untouched.
- **Risk:** the fake gh drifts from the real one → **Mitigation:** run the read-only commands against the real repo too.

## Assumptions

- gh 2.x with JSON output for `repo view`, `pr view`, `pr list` and `pr checks`.
