# Ticket 03: readme-trim

**Status:** ✅ Done

## Local Test Result

README 121 lines (from 218). node --test: 319 pass, 0 fail.

## Review Notes

Base c104e83. Inline, docs only. Link diff old vs new README: every doc still linked (only sub-anchors of listed docs dropped; module links kept in the Managers table). Symlink + platform tables moved to docs/install.md (plus overlay .gitconfig.local row); overlay detail already in SETUP.md Guide 3, README links it. Tests and contribution rules now pointed at AGENTS.md.

## Blockers / Challenges

121 lines instead of ~100: the agent prompt and two setup commands take the room; kept for usefulness.

## Commits

- 7afe77c docs: trim README, add agent setup prompt (ticket 03)

## Time Spent

2m (ticket-start.js to ticket-complete.js)
