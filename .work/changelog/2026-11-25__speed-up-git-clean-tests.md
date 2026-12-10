---
bump: patch
floor: patch
---
- The `git-clean` tests now run concurrently, which makes a full run much faster. Test names start with an area (`cli`, `branch`, `tag`, `worktree`, `rebase`), so one area can be run on its own while editing; the header of each test file gives the command.
