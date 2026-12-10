---
bump: patch
floor: patch
---

- `g4-study submit`/`submit-run` copy an input named with placeholders (`macros/{case}_{rep}.in`) into each run's `input/` and list it in the stamp; before, such a macro was skipped (`inputs: []`).
- `g4-study run`, `analyze`, `submit-run` and `submit` started outside every project (for example from a Study folder, the usual orket working dir) find the project above the executable, so `--project-root` is no longer needed there.
