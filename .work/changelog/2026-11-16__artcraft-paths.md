---
bump: patch
floor: patch
---

- `mcp-manage`: a `command` server's program can be a list of candidate paths; the first one that exists is used, and the "not found" message names them all.
- `mcp-manage`: `deckcraft`, `figcraft` and `pdfcraft` look in both `C:\Program Files\<App>\` and `C:\Program Files\ArtCraft\<App>\`, so `install` no longer fails when the app was installed outside the ArtCraft Launcher.
