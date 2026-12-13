# Documentation

Guides for the [dotfiles](../README.md) repo. Start with the [README](../README.md)
for the overview, or [`SETUP.md`](../SETUP.md) to set up a new machine.

| Guide | What is in it |
|---|---|
| [Set up with a coding agent](agent-setup.md) | Runbook for Claude Code, Codex or another agent: install, create the private overlay repo, wire everything, keep machines in sync |
| [Install, undo and try](install.md) | What the installers do, prerequisites, `bootstrap` options, exit codes, backups, undo, a trial run in a throwaway home |
| [Daily use](usage.md) | Change a setting, update another machine, add a config file, projects by name |
| [Claude Code and Codex](claude-code.md) | `ai bootstrap`, plugins and skills, the status line, MCP servers, the MCP hub, ArtCraft apps |
| [Conda environments](conda.md) | Tracked env specs and how to restore them on another machine |
| [Geant4 toolchain doctor](geant4.md) | `g4 doctor` checks and fixes (Windows) |
| [PDF and audio with Mistral](ocr.md) | `ocr` for PDF to markdown, and audio transcription |
| [Repository layout](layout.md) | What each folder holds, and the Manager rules |
| [Troubleshooting](troubleshooting.md) | Known limitations and error messages |

Design records live in [`adr/`](adr/); larger designs and plans in
[`superpowers/`](superpowers/); the images used by the README in [`assets/`](assets/).
