---
bump: minor
floor: minor
---
- The `git-tidy` and `work-map` skills moved to the BUMPS plugin (`rtonneau/BUMPS`), now listed in `scripts/shared/plugins.json` (`bumps@bumps`); they are invoked as `bumps:git-tidy` and `bumps:work-map`. `claude-sync-skills` no longer links them: remove the old `~/.claude/skills/git-tidy` and `~/.claude/skills/work-map` links on each machine.
