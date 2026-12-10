---
name: g4-study
description: Use when planning or running simulations whose results will be used (a sweep, a G-value comparison, any figure or number going into a report), when planning tickets that launch such runs, when asked what was run for a study or with which code, Geant4 install or patch set, or when marking a Geant4 install. Each Study's runs follow a Run plan the user approves, and each run gets a provenance stamp under STUDIES_ROOT, outside git.
---

# Simulation studies

A **Study** answers one scientific question. Its data live under the machine-local
**Studies root** (`STUDIES_ROOT`), never in git: `${STUDIES_ROOT}/<project>/<studyId>/`.
The project's repo keeps the **Study index** (one row per Study) and the report.
Every process of a Study is launched through the wrapper, which writes a
**provenance stamp** beside its output. That stamp is what answers "what was run,
with which commit, binary, Geant4 install and patch set".

Wrapper: `pwsh -NoProfile -File ~/.claude/skills/g4-study/scripts/g4-study.ps1 <command> ...`
(called `g4-study` below). Its header comment is the full command and option reference:
`g4-study help`.

## Study run or scratch run

- A run whose result is used (in a report, a figure, a number given to the user, a
  decision) is a **Study run**: it goes through `g4-study run`.
- Smoke runs, ctest, debugging and feasibility runs are scratch: they go to
  `.scratch/tests/<gps-session>/` as before. They need no Run plan.
- A scratch result that ends up being used is rerun as a Study run. Copying a scratch
  directory into a Study does not count: the stamp would be missing.

## Steps

1. **Check the setup.** `g4-study status` must list the project's Studies. It refuses when
   `STUDIES_ROOT` is unset (tell the user to run
   `machine set --studies-root <path>` and restart the
   shell) or when `.claude/.claude-project.json` has no
   `"studies": {"project": "<name>", "index": "<repo path>"}` block (add it).
2. **Open the Study** (once per question): `g4-study new <slug> --question "<one sentence>"
   [--session <gps session id>] [--report docs/<topic>/<file>.md]`. The id is
   `YYYY-MM-DD__<slug>`; the index gets a `planned` row. Commit the index change with
   the work it belongs to.
3. **Plan the runs.** Before the first Study run, get the **Run plan** approved:
   - Write it as JSON outside the Study (for example `.scratch/plan-<slug>.json`):
     ```json
     {
       "order": "sequential",
       "maxProcesses": 4,
       "cases": [
         { "case": "base", "purpose": "reference G-values", "runSet": "baseline",
           "params": { "doseRate": "1e6 Gy/s" }, "kernel": "pristine",
           "mode": "parallel x4", "reps": 4, "estimate": "20 min" },
         { "case": "p1", "purpose": "finder fix effect", "runSet": "p1",
           "params": { "doseRate": "1e6 Gy/s" }, "kernel": "p1",
           "mode": "sequential", "reps": 1, "estimate": "unknown" }
       ]
     }
     ```
     `order`: `sequential` (one case after another) or `together` (cases share the
     process cap). `maxProcesses`: most processes at once. Per case: `case` (a name),
     `purpose` (a few words), `runSet` (one per case), `params` (the varied
     parameters, an object or text), `kernel` (the Geant4 install or patch set),
     `mode` (`sequential` or `parallel xN`, N at most `maxProcesses`), `reps` (runs of
     the case, at least 1), `estimate` (wall time of the case, or `unknown`).
   - Run `g4-study plan <study> --file <json> --dry-run`. It validates the plan and
     prints its table, plus the changes from the current revision.
   - Ask with AskUserQuestion, "Approve the run plan of <study>?", with the printed
     table in the preview of each option: **Approve** (recommended), **Change**,
     **Cancel**. Without a question tool, ask in chat with the table.
   - Only after Approve, save it: `g4-study plan <study> --file <json>` writes
     `plan/r<N>.json`. On Change, edit the JSON and ask again. On Cancel, run nothing.
   - A change after approval (cases, reps, params, kernel, mode) is a new revision:
     dry run, ask, save, the same way. Rerunning a failed run (`--rerun`) is not a change.
   - With an `unknown` estimate, propose a scratch smoke run first to time one run.
4. **Run.** Run what the plan lists, and follow each case's mode and the process
   cap. `run` warns when the Study has no approved plan or the run set is in no case
   of it: stop and get the plan (or a new revision) approved. `g4-study status
   <study>` shows each case's progress (`base [baseline] 2/4 ok, 1 failed`) and the
   unplanned run sets. Use one `g4-study run` per process. A **Run set** groups runs that share a
   configuration (`baseline`, `o2-21pct`, `dose-scan`):
   ```
   g4-study run <study> <runSet> [--id <runId>] [--seed main=<n>] [--param energy=10keV] -- ./sim.exe beam.in --dir {output}
   ```
   Pass the output directory as `{output}`, and launch from where the executable
   expects to run (the child keeps the caller's working directory). The wrapper
   launches the **Binary snapshot** `bin/<key>/<exe>`, never the build-folder exe
   (ADR 0003), so a rebuild during a sweep cannot change later runs. An exe that finds
   files beside itself (`<exeDir>/macro`) must get them by explicit path.
   When a launcher sits in between (`JobLauncher.exe` runs `history.exe`), name the
   **Target executable** with `--target <file>`. It is snapshotted too, each argument
   naming it (also as `key=value` or `--opt=value`) is rewritten to its snapshot, and
   the Geant4 and input lookups start from its folder. Record every seed
   and every varied parameter with `--seed` and `--param`. A project runner that loops
   over runs (parallelism, resume, success checks) calls `g4-study run` for each one; the
   wrapper runs exactly one process and returns its exit code.

   **Submit to orket (default for an approved plan).** A **Submitted run** goes to
   orket (the local scheduler), so no session has to follow it. `submit-run` is the
   asynchronous twin of `run`: the same arguments, one stamp, one orket job, and it
   returns once the job is queued:
   ```
   g4-study submit-run <study> <runSet> [--id <runId>] [--seed main=<n>] [--param energy=10keV] [--priority <n>] [--cpu-reservation <n>] [--dry-run] -- ./sim.exe beam.in --dir {output}
   ```
   The stamp has `status: submitted` and an `orket` block (simulator, job id,
   idempotency key `<study>/<runSet>/<runId>`); `orket-job.json` is in the run dir.
   orket launches the Binary snapshot (ADR 0004) with the **run dir as its working
   directory** (ADR 0006), so a contained job writes under the studies root and needs no
   grant on the project. Each argument that names an input file (also as `key=value`
   or `--opt=value`) is rewritten to the absolute path of its `input\` copy in the
   job, and `commandLine` in the stamp shows it; `argsTemplate` keeps what you gave.
   Other relative paths in the arguments resolve against the run dir, and a macro that
   includes another file by a relative path finds it there only if you pass that file
   too (as an argument or `--input`). `run` keeps your working directory and
   arguments. The wrapper finds the project above the executable, so you can call it
   from the Study folder without `--project-root`. orket's warnings from `job submit` (a missing containment grant, for
   example) are printed and kept in `orket.warnings` of the stamp: read them.
   orket starts jobs with its daemon's PATH, not yours, so the snapshot of a Submitted run
   also holds every DLL of the Geant4 bin dir found at submission (ADR 0005, stamp
   `executable.geant4Dlls`). At most 64 arguments. A submitted run is never rerun:
   sync it first (or cancel its orket job, then sync). `--dry-run` prints the job,
   writes nothing, and asks orket itself (`orketctl job submit --dry-run --strict --json`
   on the would-be job: the executable as given, the would-be run dir as working dir,
   and arguments filled for the next run id). It prints orket's warnings (`WARNING: orket: ...`) and
   fails when orket would refuse or warn, e.g. a missing containment grant: fix those
   before submitting. Trust that answer; no separate grant check is needed. A **project runner** that loops over runs calls `g4-study submit-run`
   per run instead of `run`, and skips the runs already submitted or succeeded when it
   resumes.

   **Launch check.** After the submit the wrapper waits up to `--launch-check-s` (default
   5, `0` = off) for the job to start: a launch failure (a missing grant, a missing DLL, a
   refused path) exits 1 with orket's reason, and `submit` (which checks only its first job)
   stops before queueing the rest. A job still queued at the deadline is not checked: look
   at it once it starts.
   - Never filter the wrapper's output (`| tail`, `| grep`, `Out-Null`): its warnings and
     launch-check lines are how a doomed submission shows up. Read all of it.
   - Before reporting runs as running, confirm one really started: the launch-check line,
     or `g4-study sync --dry-run` (read-only, prints each job's orket state). `status`
     reads only stamps, so a submitted run that orket failed still shows `submitted`.

   `submit` is submit-run for each missing run of the approved plan:
   ```
   g4-study submit <study> [--case <name>]... [--target <file>] [--dry-run] -- ./sim.exe beam.in --dir {output}
   ```
   Placeholders: `{output}`, `{case}`, `{runSet}`, `{rep}` (the run id), `{param:<name>}`
   (from the case). An argument naming an input file may use them (`macros/{case}_{rep}.in`):
   each run's own file is copied to its `input/`. Throttling follows the plan (`maxProcesses` as cpu reservation,
   sequential order as priority). `--dry-run` asks orket once per case (its first missing run),
   as for submit-run, and fails when orket would refuse or warn.

   **The g4-study simulator, once per machine.** Every Submitted run of every project
   goes through one orket simulator, `g4-study` (`--simulator <name>` picks another).
   `g4-study orket-profile` writes its profile to
   `${STUDIES_ROOT}/orket/g4-study.profile.json`: it trusts executables under
   `STUDIES_ROOT` (the snapshots), working directories under `DEV_DIR` and
   `STUDIES_ROOT`, and takes up to 64 optional arguments. The user then runs the
   `orketctl simulator register` (or `update`) command it prints. When the geant4 kind
   runs contained (AppContainer), `orket-profile` also prints the kind-profile lines
   to add, `[[write]]` with `path = '<STUDIES_ROOT>'`, and the `orketctl contain
   approve <file>` step the user runs once: the studies root is then a runs root, and
   every run dir below it is writable from its first launch. A new project, exe
   or argument list needs no new registration. Keep `run` for one-off runs you watch.

   **Following submitted runs, from any session.** `g4-study status <study>` reads
   only stamps: each case shows `planned`, `submitted`, `failed`, `ran` or `analyzed`,
   and "N run(s) waiting for sync". It cannot tell a running job from one orket already
   failed: for the live states run `g4-study sync <study> --dry-run` (writes nothing, no
   need to ask) and report what it says. Ask the user before **Stamp sync**, `g4-study sync <study>
   [--dry-run]` (it reads orket job states and logs and completes the stamps), and
   ask again before starting an analysis on a `ran` case. Nothing starts by itself.
5. **Analyze.** Use `g4-study analyze <study> <name> --from <runSet>... -- python <script> ... {output}`.
   Analysis outputs (tables, every figure) go to `<study>/analysis/<name>/output/` with
   an analysis stamp naming the script, its git state and the input run sets.
6. **Report.** The report text lives in the repo (`docs/<topic>/`). Commit only the few
   final figures it shows. Each committed figure's manifest (`*.manifest.yaml`, see
   `ppt_figures`) carries `study: <studyId>` beside its `data:` and `generated_by:`.
   Everything else stays under the Study.
7. **Close.** Run `g4-study close <study> --status done [--report <repo path>]` (or
   `abandoned`). The index row gets the status and the report link. With a plan,
   `close` also writes the **Plan report** `<study>/plan-report.md` (the last
   revision's table, each case's runs, wall time vs estimate and patch set, the
   revision history and the unplanned runs) and links it from the Study README; an
   older report is kept as `.bak.<time>`. The Study is done
   when every number in the report traces to a stamped run or analysis. Run
   `g4-study check` before committing the index.

## Planning a Study in a gps session

When a gps plan has tickets that launch Study runs:

- **Load the skill in each brief.** A ticket brief that launches Study runs starts
  with "load `/g4-study` first", so a delegated agent runs them through the wrapper
  and not by hand.
- **Put the Run plan in the ticket.** At `/gps plan`, the ticket that launches Study
  runs carries the plan table (from `g4-study plan --dry-run`) and its JSON. Approving
  the ticket approves the plan: ask no second question. The ticket agent saves it
  with `g4-study plan` before its first run. When the plan must change, the agent
  stops and reports instead of saving a new revision itself.
- **Mark the kernels first.** Plan an early ticket that runs `g4-study mark` on each
  Geant4 install the runs use, or that moves the build out of `.scratch/`. Without
  it, `run` refuses the Unmarked install, and `--allow-unmarked` is no shortcut: it
  leaves the patch set unknown.
- **Submit, then resume later.** A ticket that launches a Study's runs submits them
  to orket and ends. Keep the whole Study in one gps session: a later ticket (or a
  later run of `/gps ship`) checks `status`, asks before `sync`, and analyzes.
- **Close the loop in the last ticket.** The last ticket of a Study runs
  `g4-study analyze` and then `g4-study close --status done --report <path>`, and its
  Verification Step is `g4-study check`. The index is never edited by hand: `close`
  writes the row.

## Layout

```
${STUDIES_ROOT}/<project>/<studyId>/
  study.json  README.md                 question, status + history, machine, gps session, report, plan revisions
  plan/r<N>.json                        approved Run plan revisions (r1, r2 ...)
  plan-report.md                        Plan report, written by close (older ones: plan-report.md.bak.<time>)
  runs/<runSet>/<runId>/                runId r001, r002 ... unless --id
    stamp.json  stdout.log  input/  output/  git.diff  git-untracked/
    orket-job.json                      the job submitted to orket (Submitted runs only)
  analysis/<name>/                      same files, stamp kind "analysis"
  bin/<key>/                            Binary snapshot: exe + its folder's DLLs, one per distinct build
                                        (+ the Geant4 DLLs for a Submitted run)
${STUDIES_ROOT}/orket/<name>.profile.json   the g4-study simulator's profile, one per machine (orket-profile)
```

- Paths written anywhere are tokenized as `${STUDIES_ROOT}`, `${DEV_DIR}` or `${G4_ROOT}`.
- A failed run is rerun with `--rerun`, which keeps the failed attempt beside it as
  `<runId>.prev-<time>`. A succeeded run is never replaced: give the new one another `--id`.
- `<study>` in commands is the full id or a unique slug.

## Stamp

`stamp.json` is written before launch (`status: running`) and completed after exit
(`succeeded`/`failed`):

- **what:** command line (tokenized, plus the `argsTemplate` with `{output}`), seeds,
  params, inputs (each argument that names a file, for example the macro found in
  `<exeDir>/macro` (`<targetDir>/macro` with `--target`), copied to `input/` with its SHA-256).
- **code:** git commit, branch and dirty flag. When the tree is dirty, `git.diff` is
  written and untracked files are listed and copied to `git-untracked/`.
- **binary:** `executable`, plus `target` with `--target`. Each has the original path,
  the SHA-256, the DLLs of its folder with their SHA-256, the snapshot `bin/<key>` and
  `ranFrom: "snapshot"`. The DLLs of a folder on PATH (System32) are not copied
  (`dllsSkipped`). A Submitted run's snapshot (the target's with `--target`) also
  holds the Geant4 bin dir's DLLs: `geant4Dlls` gives that dir and each DLL's SHA-256
  (ADR 0005). `commandLine` is what ran (snapshot paths, and for a Submitted run the
  `input/` copies of the input files, ADR 0006); `argsTemplate` is what
  was given. `analyze` runs its tool in place (`ranFrom: "path"`), and a tool outside
  the project (python) is only hashed.
- **Geant4:** the install the exe loads, its version, its `g4-build-info.json` marker
  (patch set), the hashes of two key DLLs, and `allowUnmarked`. `g4 build`
  (`~/dotfiles/bin/g4.cmd`, the /build-geant4 command) writes the marker of every install
  it builds. Marker format, `g4-study mark` and patched builds (`g4 build --patch-set`):
  [`references/g4-build-info.md`](references/g4-build-info.md).
- **where and how long:** machine (name, CPU, cores, memory, OS), start and end, exit
  code, wall time, peak working set, and the wrapper's own hash.

`run` refuses an **Unmarked** Geant4 install (no marker, patch set unknown), a
**Stale** marker (DLLs rebuilt after marking) and a run with no Geant4 found. Each
message names the fix (`g4-study mark`, a rebuild or `mark --force`, `analyze` for a
non-Geant4 tool). `--allow-unmarked` turns a refusal into a warning, and the stamp
records it as `allowUnmarked: true`; name it in the report. Heed the warnings too:
an install, exe or target under `.scratch/`, and no `{output}` in the arguments. Fix
them before the result is used, or name them in the report.

A **reconstructed** stamp (`reconstructed: true`) belongs to a legacy Study migrated
from prose provenance. It is only as accurate as that prose.

## Study index

The committed `studies.index` file (for example `docs/studies/INDEX.md`). The wrapper
writes it on `new` and `close` and updates rows in place:

```
| Study | Question | Status | Machine | Data | Report |
| 2026-11-15__dose-rate-study | Does ... ? | done | MYPC | `${STUDIES_ROOT}/dnachem-min/2026-11-15__dose-rate-study` | [docs/dose-rate/report.md](../dose-rate/report.md) |
```

A Data path resolves only on the machine named in its row. Find a Study's runs with
`g4-study status <study>` (`--json` for scripts).

Never edit a row by hand: change it with `g4-study close`, which rewrites the row
from `study.json`. `status` appends `INDEX MISMATCH: <what>` to a Study whose row is
missing or whose Status or Report differs from its `study.json`, and flags rows of
this machine that have no `study.json`. Rows of other machines are not checked.
`g4-study check` prints each mismatch and exits 1, or prints `index consistent` and
exits 0: run it before committing the index. A row whose Study was deleted is removed
by hand.
