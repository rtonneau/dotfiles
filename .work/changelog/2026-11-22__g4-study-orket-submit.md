---
bump: minor
floor: minor
---
- `/g4-study`: new `g4-study submit-run <study> <runSet> ... -- <exe> <args>` submits one Study run to orket. It takes the same arguments as `run`, plus `--priority`, `--cpu-reservation` and `--simulator`. It writes a `submitted` stamp and an `orket-job.json`, then returns once the job is queued; `g4-study sync` completes the stamp. `--dry-run` writes nothing. A submitted run is never rerun before it is synced. `submit` now submits each missing plan run through submit-run.
- `/g4-study`: one orket simulator per machine, `g4-study`, the default for every project. Its profile is `${STUDIES_ROOT}/orket/g4-study.profile.json` and accepts up to 64 arguments, so a new project, exe or argument list needs no new `orketctl` registration. The orket job runs in the caller's working directory, which must be under `DEV_DIR` or `STUDIES_ROOT` (the wrapper warns otherwise).
- `/g4-study`: a Submitted run's Binary snapshot also holds the DLLs of the Geant4 bin dir found at submission. The stamp lists them in `executable.geant4Dlls`, so the orket job loads the right Geant4 build without the daemon's PATH.
