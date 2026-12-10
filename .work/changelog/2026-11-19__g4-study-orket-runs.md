---
bump: minor
floor: minor
---
- `/g4-study submit` hands an approved Run plan's missing runs to orket: one stamp (`submitted`) and one orket job per run, launched from the Binary snapshot.
- `/g4-study orket-profile` writes the project's orket simulator profile and prints the `orketctl simulator register`/`update` command for the user to run.
- `/g4-study sync` completes the stamps of finished orket jobs (exit code, times, logs); `status` shows each case's state (planned, submitted, failed, ran, analyzed) and the runs waiting for sync, also in the Study README.
- orket is added to the MCP manifest as a direct server (`orketctl mcp`).
