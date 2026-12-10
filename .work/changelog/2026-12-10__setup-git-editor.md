---
bump: patch
floor: patch
---

- `setup.sh` / `setup.ps1`: when VS Code is skipped or missing, the `.gitconfig.local` they create also sets `core.editor` (`nano` or `vi`; `notepad` on Windows), so `git commit` works without VS Code. When they did not write that file and no editor is set, they print a WARN.
