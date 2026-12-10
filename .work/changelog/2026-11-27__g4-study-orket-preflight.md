---
bump: minor
floor: patch
---
- After a submit, `g4-study submit-run` and `submit` wait up to `--launch-check-s` seconds (default 5, `0` = off) for the job to start. A launch failure exits 1 with orket's reason; `submit` checks its first job and stops before queueing the rest.
- The skill tells agents to read the wrapper's whole output, to confirm a job started before reporting it as running, and to use `g4-study sync --dry-run` for live job states (`status` reads only stamps).
- `submit-run --rerun` now gives the new attempt its own orket idempotency key (`<study>/<runSet>/<runId>#a<N>`). With the first attempt's key, orket deduplicated the submit and handed back the old failed job, so a rerun never ran.
