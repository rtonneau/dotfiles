# Study runs execute the binary snapshot, not the build folder

_ADR 0003, recorded 2026-11-19 (session 2026-11-19__g4-study-hardening)._

<!-- Format adapted from mattpocock-skills' domain-modeling (ADR-FORMAT.md): https://github.com/mattpocock/skills.git -->

The `/study` wrapper copied the exe and its folder's DLLs into `<study>/bin/<key>/` but still launched the build-folder exe, so the copy was an archive and a rebuild during a sweep changed what later runs executed. `g4-study run` now always launches the snapshot (and the `--target` behind a launcher, its path argument rewritten to the snapshot), with no in-place opt-out, so the stamp's binary is by construction the one that ran. Consequence: an executable that finds files beside itself (dnachem-min's `<exeDir>/macro`) must receive them by explicit path; `analyze` tools (python) are still only hashed.
