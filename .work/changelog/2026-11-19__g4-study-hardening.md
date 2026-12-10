---
bump: minor
floor: minor
---
- The `/study` skill is renamed `/g4-study`. The wrapper is now `claude/skills/g4-study/scripts/g4-study.ps1`, and `g4-mark` is now `g4-study mark`; there is no alias for the old names.
  - Callers of the old path must be updated.
  - `claude-sync-skills.ps1 -Yes` installs the new junction once the old `~/.claude/skills/study` link is removed.
- Parallel `g4-study run` starts of one Study are safe: a Study lock and a project lock reserve run ids, the Binary snapshot and the `study.json`/index updates, so callers no longer need their own mutex.
- Runs always launch the Binary snapshot `bin/<key>/<exe>`, with the DLLs of its folder copied unless the folder is on PATH. `--target <file>` names the program behind a launcher:
  - The target is snapshotted and hashed too.
  - Every argument naming it is rewritten to its snapshot.
  - The Geant4 and input lookups start from its folder.
- `run` refuses an Unmarked Geant4 install, a Stale marker, or no Geant4 found, unless `--allow-unmarked` is passed, which the stamp records as `allowUnmarked`. An install, exe or target under `.scratch/` gives a warning.
- `g4-study status` flags `INDEX MISMATCH` when an `INDEX.md` row and its `study.json` disagree (missing row, status, report), or when a row of this machine has no `study.json`. The new `g4-study check` exits 1 on any mismatch.
- SKILL.md has a "Planning a Study in a gps session" section:
  - Ticket briefs load `/g4-study`.
  - Kernels are marked first.
  - The last ticket runs `analyze`, `close` and `check`.
