---
bump: minor
floor: minor
---
- g4-study Submitted runs (`submit`, `submit-run`) now run in their run dir under `STUDIES_ROOT` instead of the caller's cwd, and each argument that names an input file points at its copy in `input\`. This lets orket's contained Geant4 jobs work with a `[[write]]` runs root on the studies root and no grant on `DEV_DIR` (ADR 0006). A macro that includes another by a relative path now resolves it against the run dir. Direct `run` is unchanged.
- orket's submission warnings are stored in the stamp (`orket.warnings`) and printed.
- `g4-study orket-profile` also prints the kind-profile `[[write]]` lines for `STUDIES_ROOT` and the `orketctl contain approve` step.
