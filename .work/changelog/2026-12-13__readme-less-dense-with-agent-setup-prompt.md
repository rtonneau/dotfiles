---
bump: minor
floor: minor
---
- `machine sync`: pull `~/dotfiles` and the private overlay (fast-forward only, refused when dirty), then re-run bootstrap, `ai bootstrap` and `homerepo link`; `--dry-run` previews.
- New `docs/agent-setup.md`: a step-by-step runbook a coding agent (Claude Code, Codex, ...) follows to install dotfiles, create the private overlay repo on GitHub and wire everything.
- README is shorter: it opens with a copy-paste agent prompt; the link and platform tables moved to `docs/install.md`.
