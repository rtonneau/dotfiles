---
bump: major
floor: minor
reason: ai claude init-project is removed and HOMEREPO stores move out of the repo: existing setups must clone the overlay
---
- The repo is public under the MIT license, starting from a fresh history; the earlier history stays in a private archive.
- HOMEREPO stores (`homerepo/<hostname>-<user>/`) now live in a private overlay repo, `~/dotfiles-private` (or the folder in `DOTFILES_PRIVATE`). `homerepo setup`, `link` and `add` stop with a message naming the folder and how to create it when it is missing; `homerepo find` still works without it.
- `bootstrap.sh` and `bootstrap.ps1` link `~/.gitconfig.local` to `<overlay>/git/.gitconfig.local` when that file exists. Per-machine `safe.directory` entries moved there from `git/.gitconfig.windows`.
- The Project cache `scripts/shared/projects/<hostname>.json` is no longer committed; each machine keeps its own.
- `git/.gitconfig` now carries the public identity `r.tonneau@protonmail.com`; override it per machine in `~/.gitconfig.local`.
- Removed: `ai claude init-project`, the `CONFIG_RESOLUTION.md` and `g4-new` checks of `ai claude setup`, the Geant4-DNA coding rules of `claude/COMMON_CLAUDE.md` (only the Path variables section remains), the GitHub Copilot prompts, agents and skills under `.github/`, the never-built `g4run` spec, `geant4/CMakeUserPresets_AT_HOME.json` and two dated review documents.
- New privacy guard test (`tests/privacy-guard.test.js`, run in CI): it fails when a tracked file holds a personal IP address, a tailnet host, a personal email or an absolute user path.
