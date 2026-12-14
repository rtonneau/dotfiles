# Implementation Plan

**Session:** release-from-command-line
**Date:** 2026-12-14T15:02:50.283Z

## Strategy

One ticket: add the `release` subcommand to the gitx Manager (lookup of the installed gps `release.js`, thin pass-through through `node`), its black-box tests with a fake `release.js` in fake Claude/Codex homes, and the docs (gitx docstring, AGENTS.md row, docs/usage.md, changelog fragment). It is one reviewable behavior and leaves the checks passing.

## Tickets Overview

- **Ticket 1:** `gitx release [<project>]` finds the installed gps `release.js` (Claude, then Codex) and runs it with the forwarded flags, with tests and docs.

## Sequencing Rationale

Single ticket; nothing to order.

## Risks & Mitigation

- **Risk:** tests depend on the real plugin install or on the home folder → **Mitigation:** the lookup reads the home through `Path.home()` (USERPROFILE/HOME), which tests override with a temp home holding fake `installed_plugins.json` / Codex cache and a fake `release.js` that echoes its argv and cwd and exits with a chosen code.
- **Risk:** version directories compared as strings ("4.10.0" < "4.9.0") → **Mitigation:** sort Codex version dirs by numeric tuple; non-numeric names ignored.
- **Risk:** `node` launch on Windows → **Mitigation:** start it through `common.program_argv`; missing `node` is `[FAIL]` exit 1.

## Assumptions

- `installed_plugins.json` keeps its `version: 2` shape (`plugins[id]` is a list of entries with `installPath`); the first entry with an existing `release.js` wins.
- `node` is on PATH wherever gps is installed.
