---
bump: minor
floor: minor
---
- g4-study: new `plan` command. A Study's Run plan (each case with its purpose, run set, parameters, Geant4 install, sequential or `parallel xN` mode, repetitions and time estimate) is validated and shown as a table with `--dry-run`, then saved as a numbered revision once approved.
- g4-study: the skill asks for approval of the run plan table with AskUserQuestion before the first Study run, and again for every change; in a gps session, approving the ticket approves the plan.
- g4-study: `run` warns when a Study has no approved plan or a run set is in no planned case; `status <study>` shows each case's progress and the unplanned run sets.
- g4-study: `close` writes `plan-report.md` in the Study (final plan, outcome per case with wall time vs estimate and patch set, revision history, unplanned runs) and links it from the Study README.
