---
bump: minor
floor: patch
---

- New `git-push-quick [<message>]` (Windows `.ps1` and Linux): stages everything, commits and pushes the current branch. Default message `chore: quick update`; `--dry-run` / `-DryRun` shows the git commands.
- Shell alias `gpq` for `git-push-quick` in the PowerShell profile and `.bashrc`.
