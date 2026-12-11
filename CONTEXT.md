# Claude dotfiles tooling

Read Dispatcher vocabulary lives in `${DEV_DIR}/RUST/read-dispatcher/CONTEXT.md` (github.com/rtonneau/read-dispatcher).

## Language

**Env spec**:
A hand-curated `conda/envs/<name>.yml` that lists only an env's direct dependencies (conda-forge, with pip as the fallback). It is the source of truth used to rebuild that env on another machine.
_Avoid_: env export, lock file, snapshot

**Tracked env**:
A conda env that has an Env spec committed in this repo. Envs without one are local-only.
_Avoid_: managed env, synced env

**Reinstall**:
Rebuilding a Tracked env from scratch out of its Env spec, as opposed to updating it in place. The old env is kept as a backup until the new one has been created.
_Avoid_: recreate, reset, prune

**Idea**:
A piece of future work, written down so it isn't lost, but not started. It may be only captured, or also grilled and planned; its plan is part of it, not a separate thing.
_Avoid_: plan (that's the Idea's content), session (that's gps's unit of active work)

**Backlog**:
All the Ideas in one Scope.
_Avoid_: idea list, todo

**Scope**:
Where an Idea belongs. *Project scope* is the Backlog of the repo (or folder) the work is about; when that repo is dotfiles, it holds ideas about dotfiles itself. *Global scope* is a Backlog kept in dotfiles for work not tied to any repo.
_Avoid_: local/remote, generic

**Capture**:
Writing an Idea down in seconds (a name, a note and where it came up), with the grill left for later.
_Avoid_: quick add, note, draft

**Review**:
Revisiting an Idea to revise its grill and plan, without implementing anything.
_Avoid_: re-plan, update

**Promote**:
Turning an Idea into a real gps session, seeded with the Idea's content.
_Avoid_: start, convert

**Work map**:
A project's work items drawn in five lanes (Done, Now, Next, Later, Open), kept as `.work/work-map.json` and rendered to `.work/work-map.html` by `/work-map`. It lists work; the gps-dashboard Master's Roadmap holds direction and lists none.
_Avoid_: roadmap (that's the Master's), plan (that's an Idea's or a session's)

**MCP manifest**:
`scripts/shared/mcp-servers.json`: the curated list of MCP servers that `ai mcp` can install, with how to launch each one, which env vars are secrets, and which clients (Claude Code, Codex) get it.
_Avoid_: catalog, registry

**Managed server**:
An MCP server configured in a client under a name that the MCP manifest lists. Only managed servers are installed, updated or removed by `ai mcp`.
_Avoid_: installed MCP

**Unmanaged server**:
A server configured in a client that the MCP manifest does not list, such as Codex's own `node_repl`. `ai mcp list` shows it and never changes it.
_Avoid_: foreign, external server

**Pin**:
The exact package version written into a client's config for a managed server (`pkg==1.2.3`, `pkg@1.2.3`). It lives only in the client config, never in the repo. `update` moves it to the latest published version.
_Avoid_: lock, version spec

**Project name**:
How a local dev project is addressed from anywhere: the folder name of a git repo found under `${DEV_DIR}` (or an extra folder), an alias, or `parent/name` when the folder name alone matches more than one repo.
_Avoid_: project id, slug

**Project overrides**:
`scripts/shared/projects.json`: the committed extra folders and ignore globs that `homerepo find` adds to the scan (aliases are not here: see Project alias).
_Avoid_: project registry, config

**Project alias**:
A short extra Project name, per user and device: a row of the Aliases table (`| Alias | Project |`) in this user's HOMEREPO store `AGENTS.md`, in the private overlay, changed with `homerepo alias` / `homerepo unalias`. Its target is another Project name or a path (`~/...`, `${DEV_DIR}/...`, absolute). An alias wins over a repo of the same name and never points at another alias. The aliases *of* a project are those whose target resolves to its folder.
_Avoid_: shortcut, nickname

**MCP hub**:
`mcp-hub`, the one MCP server registered in the clients in place of the Hub-served servers. It lists them, describes them, forwards calls to them (starting each on first use) and runs `ai mcp` for its management tools.
_Avoid_: wrapper, master, proxy, gateway

**Hub-served server**:
A Managed server reached through the MCP hub, not registered in the clients itself.
_Avoid_: child, backend

**Direct server**:
A Managed server marked `"direct": true` in the MCP manifest: `ai mcp` registers it in the clients itself, as before the hub. The MCP hub does not serve it.
_Avoid_: native, opt-out server

**Hub state file**:
`~/.config/mcp-hub/state.json`, per machine and outside git: the Pins of Hub-served servers and the Hub overlay. It never holds a secret.
_Avoid_: hub config, cache

**Hub overlay**:
The servers added on one machine only, kept in the Hub state file in the MCP manifest's format. Adopting one moves it into the MCP manifest, so every machine gets it.
_Avoid_: local manifest, extra servers

**Live mode** / **Headless mode**:
How a Hub-served server for a desktop app runs: attached to the running app's window (its manifest `live` args) or as an in-process session with no window (`headless` args). The hub tries live mode first and falls back to headless; `reconnect` tries again.
_Avoid_: connect mode, window mode

**Binary snapshot**:
`<study>/bin/<key>/`: the copy of a Study run's executable and the DLLs of its folder, one per distinct build (key = hash of their hashes). `g4-study run` launches the snapshot, never the build-folder exe.
_Avoid_: archive copy, bin cache

**Target executable**:
The program a Study run is really about when a launcher sits in between (`JobLauncher.exe` runs `history.exe`), named with `g4-study run --target`. It gets its own hashes and Binary snapshot, and the Geant4 install is looked up from it.
_Avoid_: real exe, inner exe

**Install marker**:
`g4-build-info.json` at a Geant4 install's root: the source, patch set and two DLL hashes the install was built with. *Unmarked*: no marker. *Stale*: the DLL hashes no longer match (rebuilt after marking).
_Avoid_: build info, tag

**Run plan**:
The approved list of a Study's simulation cases, written as JSON and saved with `g4-study plan` after the user approves it. Each **Plan case** has a name, a purpose of a few words, one Run set, its varied parameters, its Geant4 install, a mode (`sequential` or `parallel xN`), a repetition count and a time estimate. The plan also gives the case order (`sequential` or `together`) and a process cap. Required before Study runs, but `run` only warns when a run set is in no plan.
_Avoid_: run list, schedule, sweep plan

**Plan revision**:
One approved version of a Run plan (`r1`, `r2`, ...). A change to cases, repetitions, parameters or install needs a new revision, approved the same way; earlier revisions are kept. Rerunning a failed run is not a change.
_Avoid_: plan update, amendment

**Plan report**:
`<study>/plan-report.md`, written by `g4-study close`: the last revision's table, the outcome of each case (runs vs repetitions, wall time vs estimate, recorded patch set), the revision history and the unplanned runs.
_Avoid_: run summary

**Submitted run**:
A Study run handed to orket by `g4-study submit-run` (one run) or `g4-study submit` (each missing run of a Run plan, through submit-run). Its stamp exists from submission (`status: submitted`, the orket job id, Binary snapshot, inputs, git state) and is completed by Stamp sync. The orket job's metadata names the Study, run set and run id.
_Avoid_: queued run, orket run

**g4-study simulator**:
The one orket simulator per machine through which every Submitted run of every project goes (default name `g4-study`). Its profile, written by `g4-study orket-profile` and registered once by the user, trusts executables under STUDIES_ROOT and working directories under DEV_DIR and STUDIES_ROOT, and takes up to 64 optional string arguments, so any command line fits without a new registration.
_Avoid_: project simulator, orket profile per project

**Stamp sync**:
`g4-study sync`: it reads orket's state for a Study's Submitted runs and completes the stamps of the finished ones (exit code, times, peak memory, stdout.log). It runs only when the user asks; `status` only reports how many runs are waiting for it.
_Avoid_: finalize, refresh

**Case state**:
Where a Plan case stands, derived and never set by hand: *planned*, *submitted*, *ran* (all repetitions succeeded) or *failed*, then *analyzed* (an analysis stamp lists its run set in `--from`). The Study README shows each case's state.
_Avoid_: analysis flag, done flag

**Project cache**:
`scripts/shared/projects/<hostname>.json`: one machine's last scan, kept on that machine only (gitignored). Paths are written as `${DEV_DIR}/...` or `~/...`. Refreshed only on request.
_Avoid_: index, registry

**Manager**:
A command on PATH (from `bin/`) that groups one topic's operations as subcommands: `ai`, `homerepo`, `machine`, `g4`, `gitx`, `ocr`. All Managers are one Python package and behave the same on every OS (ADR 0007).
_Avoid_: script, tool, CLI

**Dev env file**:
`~/.config/dotfiles/dev-env.sh` (under `$XDG_CONFIG_HOME` when set): the Linux store of `DEV_DIR`, written by `machine set` and sourced by `shell/.bashrc`. It plays the role of the User-scope variables on Windows.
_Avoid_: profile, dotenv, .env

**Private overlay**:
The private git repo `~/dotfiles-private` (override: `DOTFILES_PRIVATE`) that holds what must not be public: the HOMEREPO stores and machine notes, per-machine git settings. The public dotfiles read it when present and work without it.
_Avoid_: private dotfiles, secrets repo, submodule

**Archive repo**:
`dotfiles-archive`, this repo's private full history, frozen at the switch to the public repo. Nothing is developed there.
_Avoid_: old repo, backup

**Privacy guard**:
The test that fails CI when a tracked file holds private data: private IPs, `*.ts.net` hosts, emails other than the public identity and GitHub noreply, absolute user paths.
_Avoid_: secret scan, linter

**Pretty output**:
What a Manager prints when stdout is a terminal: aligned columns with a header, labeled fields, colored action verbs with a symbol. Colors are dropped under `NO_COLOR`; the layout stays.
_Avoid_: rich output, human mode, table mode

**Plain output**:
What a Manager prints when stdout is not a terminal, or with `--plain`: tab-separated fields and uncolored action lines, stable for scripts (`cut -f1`) and tests.
_Avoid_: raw, machine output, TSV mode
