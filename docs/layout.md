[← Back to the README](../README.md)

# Repository layout

```text
dotfiles/
├── bootstrap.ps1              Windows installer (links, PATH, Geant4 doctor)
├── bootstrap.sh               Linux / macOS / Git Bash installer
├── dotfiles.code-workspace    VS Code workspace for editing this repo
├── .vscode/settings.json      VS Code user settings (linked into your profile)
├── git/
│   ├── .gitconfig             Global git config: identity, editor, VS Code diff/merge tool
│   ├── .gitconfig.windows     Windows-only git settings (sshCommand, safe.directory)
│   └── .gitignore_global      Global ignore patterns (OS, editors, Python, Rust, env files, logs)
├── shell/.bashrc              Uses the systemd ssh-agent socket if present, else starts ssh-agent; loads keys; sets GIT_SSH on Windows; adds bin/ to PATH on Linux/macOS
├── shell/systemd/ssh-agent.service   Linux user unit: ssh-agent on a fixed socket (install steps in its header)
├── shell/Microsoft.PowerShell_profile.ps1   PowerShell profile (linked by bootstrap.ps1 on Windows)
├── ssh/config                 github.com host entry with AddKeysToAgent
├── homerepo/                  HOMEREPO docs (README.md, SETUP-DEVICE.md); the per-device stores live in the private overlay
├── tools/
│   ├── ruff.toml              Ruff lint/format settings (line length 79; used via ruff.configuration)
│   └── cspell.json            Spell-check dictionary for physics / scientific Python words
├── bin/                       Manager launchers: bin/<manager> (bash) and bin/<manager>.cmd (Windows); ai, homerepo, machine, g4, gitx, ocr
├── scripts/
│   ├── managers/                  The Managers: one Python package, one module per manager (run.py, common.py, ai/)
│   │   └── tests/                     pytest tests of the Managers
│   └── shared/                    Data files and shared Python scripts read by the Managers
│       ├── build-geant4.features.json Geant4 build features of `g4 build` (vcpkg packages and cmake flags)
│       ├── mcp-servers.json           MCP manifest read by `ai mcp`
│       └── plugins.json               Plugin and marketplace list read by `ai plugins install`
├── tests/                     Node tests, black box: managers/ (the bin/ launchers), hooks/, mcp/ (node --test "tests/**/*.test.js")
├── mcp/
│   ├── android-studio/        stdio bridge to Android Studio's MCP server (android-studio MCP entry)
│   └── mcp-hub/               the MCP hub (mcp-hub MCP entry)
├── claude/                    Claude Code wiring: shared CLAUDE.md, settings, hooks, skills, HUD config
├── conda/
│   └── envs/                  Tracked conda environment specs
├── .github/workflows/         CI: node and pytest suites on every push
└── docs/                      ADRs (docs/adr/), designs and plans of larger changes
```

## Manager rules

The scripts are Managers (ADR 0007). Their rules are in `AGENTS.md` (Managers): one Python package (3.10+, standard library only), one module per manager, `bin/` launchers, subcommands named by verb, a `--dry-run` on every command that changes files, and files moved to `<name>.bak.<timestamp>` instead of deleted. Data files go in `scripts/shared/`.
