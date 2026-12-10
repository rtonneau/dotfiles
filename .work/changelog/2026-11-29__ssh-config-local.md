---
bump: patch
floor: patch
---

- The shared `ssh/config` no longer lists a machine-specific key; it now includes an optional, untracked `~/.ssh/config.local`. On a machine that has such a key, create `~/.ssh/config.local` with a `Host github.com` block holding `IdentityFile ~/.ssh/<key>`.
