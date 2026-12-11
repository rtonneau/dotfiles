# Implementation Plan

**Session:** homerepo table should also contains the github repo path if existing
**Date:** 2026-12-11T18:41:20.436Z
**Estimated effort:** 3 hours

## Strategy

Two tickets. First make the table layer understand the optional 4th GitHub column and fill it (header match, URL derivation, add, auto-upgrade of old stores). Then expose it in `homerepo list` and update docs and changelog.

## Tickets Overview

- **Ticket 1:** GitHub column in the projects table: URL from `origin`, 3- and 4-column headers accepted, `add` fills/refreshes it, write commands auto-upgrade and backfill old stores.
- **Ticket 2:** `homerepo list` GITHUB column and `github:` field, docstring/README/docs, changelog fragment.

## Sequencing Rationale

`list` reads what ticket 1 writes, so the table layer comes first.

## Risks & Mitigation

- **Risk:** Existing stores break on the new header → **Mitigation:** the header regex matches both forms and tests cover an old 3-column store.
- **Risk:** Row edits (`register` description update, remove) assume 3 cells → **Mitigation:** edit by cell index and keep extra cells.

## Assumptions

- Only github.com `origin` remotes produce a URL; others leave the cell empty.
- `git` is on PATH; a failing `git` call yields an empty cell, not an error.
