---
bump: minor
floor: minor
---

- Removed the read-log Claude Code hooks: Claude's file reads are no longer logged to `.work/reads/`, and the read table after each reply is gone. Re-sync `~/.claude/settings.json` by hand (or delete its `PostToolUse` and `Stop` read-log entries) on other machines.
