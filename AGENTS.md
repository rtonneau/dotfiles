# dotfiles

Personal config and tooling for several machines (Windows, Linux, Raspberry Pi). `CLAUDE.md` imports this file. This file is a map: read the document in the last column before changing a capability.

## Capabilities

| Capability | Entry points | Detail |
| --- | --- | --- |
| Install and undo the profile links | `bootstrap.sh`, `bootstrap.ps1` | `README.md`, `docs/install.md` |
| Set up a new machine (prerequisites, clone, overlay, bootstrap) | `setup.sh` (Linux, macOS, Raspberry Pi), `setup.ps1` (Windows) | `SETUP.md`, header of each script; tests in `tests/setup.test.js` |
| HOMEREPO: per-device router of all projects (stores live in the Private overlay `~/dotfiles-private` or `DOTFILES_PRIVATE`, not in this repo) | `homerepo setup`, `homerepo link`, `homerepo add`, `homerepo list`, `homerepo alias`, `homerepo unalias`, `homerepo remove` | `homerepo/README.md`, docstring of `scripts/managers/homerepo.py`, `docs/adr/0008-public-repo-with-private-overlay.md` |
| Project navigation by name | `homerepo find`, `p` and `inp` in `shell/.bashrc` and the PowerShell profile | docstring of `scripts/managers/homerepo.py`; it reads the HOMEREPO table too |
| Claude Code wiring (settings, skills, hooks, HUD) | `ai bootstrap`, `ai claude setup`, `ai claude sync-settings`, `ai claude sync-skills`, `ai claude hud` (`bin/ai`, `scripts/managers/ai/claude.py`) | module docstring of `scripts/managers/ai/claude.py`, `claude/COMMON_CLAUDE.md` (global instructions), `claude/common_settings.json` |
| Plugins and MCP servers (Claude, Codex) | `ai plugins install`, `ai mcp`, `ai codex setup` (`bin/ai`, `scripts/managers/ai/`) | module docstrings of `scripts/managers/ai/plugins.py`, `mcp.py` and `codex.py`, `scripts/shared/plugins.json`, `scripts/shared/mcp-servers.json` |
| MCP hub: one MCP entry point for the Hub-served servers | `mcp/mcp-hub/mcp-hub.py`, `ai mcp install mcp-hub` | `mcp/mcp-hub/README.md` |
| Update a machine after the repos changed (pull dotfiles and overlay, re-run the wiring) | `machine sync` | module docstring of `scripts/managers/machine.py`, `docs/usage.md` |
| Dev environment variables (`DEV_DIR`, `G4_ROOT`, `STUDIES_ROOT`) | `machine set` (Linux: `DEV_DIR` only), `claude/hooks/check-env.ps1`, `claude/hooks/check-env` | `claude/COMMON_CLAUDE.md` (Path variables), `docs/adr/0004-linux-dev-env-is-dev-dir-only.md` |
| Geant4 on Windows | `g4 build`, `g4 doctor` (`bin/g4`, `scripts/managers/g4.py`) | module docstring of `scripts/managers/g4.py`, `geant4/`, `docs/geant4.md` |
| Simulation studies with provenance stamps (`/g4-study`) | `claude/skills/g4-study/scripts/g4-study.ps1` | `claude/skills/g4-study/SKILL.md` |
| Raster image to SVG by tracing, with cut-outs and a render-back check (`png-to-svg` skill) | `claude/skills/png-to-svg/scripts/png2svg.py` (`uv run`) | `claude/skills/png-to-svg/SKILL.md`, header of the script; tests in `claude/skills/png-to-svg/tests/` (not in CI) |
| PDF to markdown with Mistral OCR (figures, references, BibTeX) | `ocr` (`ocr transcribe`, `ocr trim`) | `docs/ocr.md`, header of `scripts/shared/mistral-ocr.py` |
| Git branch cleanup | `gitx clean` | docstring of `scripts/managers/gitx.py` |
| Quick commit and push | `gitx push` (alias `gpq`) | docstring of `scripts/managers/gitx.py` |
| GitHub pull requests from the shell (through `gh`) | `gitx pr open`, `gitx pr list`, `gitx pr status` | docstring of `scripts/managers/gitx.py`; tests in `tests/managers/gitx-pr.test.js` |
| Run the gps plugin's release from the command line (installed `release.js`, flags passed through) | `gitx release` | docstring of `scripts/managers/gitx.py`; tests in `tests/managers/gitx-release.test.js` |

Every Manager module starts with a docstring that says what each subcommand does and its options. Read it before running or changing the Manager.

## Runbooks

- Set up dotfiles as a new user (procedure and guide): `SETUP.md`.
- Set up HOMEREPO on a device: `homerepo/SETUP-DEVICE.md`.

## Managers

The scripts are Managers (ADR 0007, `CONTEXT.md`). Rules:

- One Python package in `scripts/managers/` (3.10+, standard library only), one module per manager, started by `bin/<manager>` (bash, mode 100755, starts with a shebang) and `bin/<manager>.cmd`.
- Subcommands are named by verb. Options are `--long`. Parsers use `allow_abbrev=False`.
- Every subcommand that changes files has `--dry-run`, never deletes a file (it is moved to `<name>.bak.<timestamp>`) and prints one line per action. An `OSError` prints `[FAIL]` and exits 1.
- On Windows, external programs are started through `common.program_argv`.
- Tests: black box in `tests/` (node: `node --test "tests/**/*.test.js"`) and `scripts/managers/tests/` (pytest). Data files read by a Manager go in `scripts/shared/`.

## Rules for changes

- Never hardcode a machine path. Use `DEV_DIR`, `G4_ROOT` or `~`; if one is unset, stop and say so instead of guessing.
- Tests must pass; CI runs `tests/` (node) and the pytest folders (`python -m pytest scripts/managers/tests scripts/shared/tests`) on every push. Report any failure.
- gitx clean: a targeted run (`--test-name-pattern`, see the header of its test file) is for the edit loop only. Before each commit that touches `gitx clean` (`scripts/managers/gitx.py`) or `tests/managers/git-clean.test.js`, run that test file in full.
- A user-visible change needs a changelog entry, or `/gps release` leaves it out. Inside a gps session `/gps finish` writes it. Outside one, add `.work/changelog/<date>__<topic>.md` by hand (front matter `bump:` and `floor:`, each `patch`, `minor` or `major`, then bullets) and commit it with the change; never edit `CHANGELOG.md` for a new entry.

## Pointers

- `CONTEXT.md`: vocabulary (Idea, Backlog, Scope, Env spec, ...). Use these terms.
- `README.md`: overview and quick start; `docs/`: the guides it links (install, usage, Claude Code, conda, Geant4, OCR, layout, troubleshooting); `LICENSE`: MIT.
- `docs/adr/`: decisions. `docs/superpowers/specs/` and `docs/superpowers/plans/`: designs and plans of larger changes.
