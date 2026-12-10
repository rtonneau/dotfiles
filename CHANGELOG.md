# Changelog

All notable changes to this project. Versions follow [semantic versioning](https://semver.org/).

## 2.0.0 (2026-11-15)

- New `homerepo/<hostname>-<user>/` stores and `scripts/linux/homerepo-link`: each user on each machine keeps their HOMEREPO `AGENTS.md`/`CLAUDE.md` (the top view of their dev projects) in this repo, so one device can host several users. The script symlinks them into the local projects folder (`~/projects` by default; `--init` creates a store on a new user; `--host`/`--user` override the names; a link into another store of this repo is replaced without a backup). `scripts/windows/homerepo-link.ps1` is the PowerShell port (default target `%DEV_DIR%`; `-Init`, `-DryRun`, `-HostName`, `-UserName`). The first store is `raspberrypi-dev`.
- `scripts/shared/mistral-trim-md.py` trims Mistral OCR markdown for LLM use: it drops running headers/footers and back matter (acknowledgements, funding, declarations, references) but keeps appendices, and writes `<name>_lite.md` next to each input.
- `mcp-manage` has a new `command` kind for MCP servers built into a program you install yourself (no version, re-applied by `update` when the manifest changes), and entries for the ArtCraft apps: `mcp-manage.ps1 install deckcraft figcraft pdfcraft` adds DeckCraft and FigCraft in connected mode (`--connect 7990`, `--attach 7991`) and PdfCraft headless to Claude Code and Codex.
- The PowerShell profile no longer activates the GEANT4 env. It loads conda from Miniconda lazily on the first `conda` call (pwsh starts ~3 s faster), and writes the hook itself because `conda init` mis-encodes the `é` in the OneDrive profile path.
- The knowledge-base tooling is gone: `claude-setup` no longer expects `KNOWLEDGE_BASE_BUILDER.md` or the `/kb-*` commands, and `claude-init-project` no longer grants the `geant4-v<X>-kb` directory.
- Geant4 source trees use the flat layout `${DEV_DIR}/GEANT4/geant4-v<X>-source` (holds `CMakeLists.txt` directly) in `COMMON_CLAUDE.md`, `claude-init-project` (examples at `geant4-v<X>-source/examples`) and `g4-doctor.ps1`.
- `build-geant4.ps1` accepts `-Version 11.4.3` or `v11.4.3` and always names the trees `geant4-v<X>-source|-build|-install`, matching the `G4_ROOT` convention.

- New `scripts/claude-bootstrap.ps1` sets up Claude Code on a new machine in one command: it checks the prerequisites, runs `claude-setup.ps1` and `install-plugins.ps1 -Client claude`, then verifies the hooks link and the settings.
- New `scripts/windows/claude-install-hud.ps1` installs the claude-hud status line (marketplace, plugin, `statusLine` in `settings.json`) and applies the HUD display options saved in `claude/claude-hud-config.json`. It replaces a foreign `statusLine` or a differing `config.json` only after confirmation or with `-Overwrite`.
- New `scripts/linux/claude-install-hud`, the Bash port of `claude-install-hud.ps1` (options `--yes`, `--overwrite`, `--update`, `--dry-run`). It uses the plugin's `posix` statusLine flavour.
- `scripts/` is split by OS: PowerShell scripts are now in `scripts/windows/`, shell scripts in `scripts/linux/`, and the data files they read (`plugins.json`, `build-geant4.features.json`) in `scripts/shared/`. Update any call to an old `scripts/<name>.ps1` path.
- `bootstrap.ps1` replaces `<repo>\scripts` on the user PATH with `<repo>\scripts\windows`; re-run it once after pulling. On Linux and macOS, `shell/.bashrc` puts `scripts/linux` on PATH.
- New `scripts/linux/git-clean.sh`, a bash port of `git-clean.ps1` with the same steps and safety rules (`--dry-run`, `--force`, `--skip-tags`, `--remote`, `--main-branch`, `--confirm`).
- New `build-geant4.ps1` (with `build-geant4.features.json`) and the `/build-geant4` Claude command build Geant4 with its vcpkg dependencies.
- `claude-setup.ps1`, `codex-setup.ps1`, `conda-draft-env.ps1` and `conda-restore-envs.ps1` now also run under Windows PowerShell 5.1.
- Project aliases can now point at a project name instead of a path: with `"aliases": { "gps": "grill-plan-ship" }` in `scripts/shared/projects.json`, `p gps`, `inp gps <command>` and `git-clean gps` reach grill-plan-ship on every machine. Path values (`~/...`, `${DEV_DIR}/...`, absolute) still work, an alias with an unknown or ambiguous target fails with an error naming the alias, and aliases tab-complete. `gps` ships as the first alias.
- New `scripts/windows/mcp-manage.ps1` manages the MCP servers of `scripts/shared/mcp-servers.json` (`jupyter`, `word`, `android-studio`) in Claude Code and Codex: `list` (pin vs latest per client, plus unmanaged servers), `install [names|-All]`, `update [names]` and `remove <names>`, with `-Client`, `-Env NAME=VALUE`, `-Yes` and `-WhatIf`. Versions are pinned in each client's config and pre-fetched; secrets come from `-Env`, the existing config or a hidden prompt and never go in the repo. It replaces `mcp-install-jupyter.ps1` and `mcp-jupyter-servers.json`.
- New `scripts/linux/mcp-manage`, the Bash port of `mcp-manage.ps1` (`--client`, `--all`, `--env`, `--yes`, `--dry-run`).
- The android-studio MCP bridge now lives in the repo at `mcp/android-studio/android-studio-mcp.py`; `mcp-manage install android-studio` points both clients at it.
- The PowerShell profile's `mcps` now runs `mcp-manage.ps1 list`.
- Act on local dev projects by name from anywhere: `p dotfiles` changes to the project folder, `inp dotfiles <command>` runs a command there and comes back (`in` on Windows too), and `git-clean dotfiles` cleans that repo. Project names tab-complete in PowerShell and bash.
- New `scripts/windows/proj-find.ps1` and its port `scripts/linux/proj-find` turn a project name into its path. They scan `${DEV_DIR}` for git repos and add the extra folders, aliases and ignore globs of `scripts/shared/projects.json`. Each machine's scan is committed in `scripts/shared/projects/<hostname>.json`; rescan with `-Refresh` / `--refresh`. Ambiguous names list their candidates; type `parent/name` to pick one.
- `git-clean` (`git-clean.ps1` and the Linux port) now removes the linked worktree of a branch whose PR was merged and whose remote branch was deleted, then deletes the branch by the usual rules (kept if it has unpushed commits, unless `-Force`/`--force`). Worktrees with uncommitted or untracked changes, locked worktrees, the main worktree and the one you run from are kept and reported. Stale entries for worktree folders deleted by hand are pruned, and the summary shows a `Worktrees removed` count with `git worktree add` restore hints.
- HOMEREPO stores are now per user, so one device can serve several users. Rename an existing `homerepo/<hostname>/` to `homerepo/<hostname>-<user>/`, then rerun `homerepo-link` to relink.
- New `homerepo-setup <folder>` (`scripts/linux/homerepo-setup`, `scripts/windows/homerepo-setup.ps1`) sets a device up for HOMEREPO in one command: it creates the projects folder if missing, creates this user's store and links it (`homerepo-link --init`). The folder can be any path, and a device has one. `homerepo/SETUP-DEVICE.md` is the runbook an agent follows to do it on a new device.
- New `homerepo-add` (`scripts/linux/homerepo-add`, `scripts/windows/homerepo-add.ps1`) registers a project in the projects table of the store's `AGENTS.md`, which acts as a router to projects anywhere on the device. Run it at a project root or pass a path. `--desc` sets the description (otherwise the first line of the project's `AGENTS.md` or `README.md`), and `--scan` lists the projects `proj-find` knows that are not in the table (`--yes` adds them). Rows are identified by path and written as `~/...` or `${DEV_DIR}/...`.
- `proj-find` (so `p`, `inp` and `git-clean <name>`) now also reads the rows of this device's HOMEREPO table, repos or not, so one `homerepo-add` makes a project reachable by name. `DEV_DIR` is optional now: without it nothing is scanned, instead of failing, and the table, `extra` folders and aliases that do not use `${DEV_DIR}` still resolve.
- `AGENTS.md` is now a map of the dotfiles capabilities (scripts, runbooks, rules for changes), and `CLAUDE.md` imports it.

## 1.1.0 (2026-10-28)

- Fix `conda-restore-envs.ps1 -Reinstall` failing with a call-depth-overflow error by renaming its local conda-invoking helper away from `Invoke-Conda`, which collided with the function `conda init powershell` installs.
- `claude-install-plugins.ps1` now installs `mattpocock-skills` from Matt Pocock's own marketplace (`mattpocock/skills`), so new releases are detected. It also removes the old copy pinned in `claude-plugins-official`.
- Added the `ppt_figures` Claude Code skill to `claude/skills/`, so it installs on any machine via `claude-setup.ps1`.
- Add `scripts/claude-sync-skills.ps1`, a standalone script whose sole job is syncing Claude Code skills from `claude/skills/` into `~/.claude/skills`; `claude-setup.ps1` now delegates its skills step to it instead of doing it inline.
- New `scripts/codex-setup.ps1` keeps a copy of the shared conventions in `~/.codex/AGENTS.md`, replacing the `@` import line Codex never expanded (backup made first), and `bootstrap.ps1` now runs it.
- The shared conventions file no longer mentions the knowledge base (`/kb-*` commands, `kbPath`), for Claude Code and Codex alike.
- The PowerShell profile now lives in `shell/Microsoft.PowerShell_profile.ps1`, and `bootstrap.ps1` links it into your Documents folder (OneDrive-redirected or not). `conda activate GEANT4` is skipped with a warning when conda or the env is missing.
- New `scripts/install-plugins.ps1` installs the Claude Code and Codex plugins listed in `scripts/plugins.json` (now 7, including rust-analyzer-lsp), then the unslop skill. `-Client all|claude|codex` picks the clients; a missing CLI is skipped under `all`.
- New `scripts/codex-install-plugins.ps1` adds the Codex marketplaces and plugins; `claude-install-plugins.ps1` now reads the same list and no longer installs unslop. On Codex, `-Update` only upgrades the marketplaces.

## 1.0.0 (2026-10-06)

- `conda-restore-envs.ps1 -Name <name> -Reinstall` rebuilds a conda env from scratch from its spec. It keeps the old env as `<name>__old` and restores it if the new env can't be created.
