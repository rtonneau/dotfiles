[← Back to the README](../README.md)

# Claude Code and Codex

## Claude Code on a new machine

`ai bootstrap` gives another machine the same Claude Code setup in one command: the plugin-version line at session start, the shared hooks, skills, `CLAUDE.md` and settings, and the plugins. It checks that the repo is at `~/dotfiles` and that `git`, `node` and `claude` are on the PATH, then runs `ai claude setup` and `ai plugins install --client claude`, and finally checks that `~/.claude/hooks` links to the repo and that `settings.json` has the shared hook events. It does not touch git, SSH, VS Code or the PowerShell profile; run `bootstrap.ps1` or `bootstrap.sh` for those. `ai` is `bin\ai.cmd` from PowerShell and `bin/ai` from Git Bash, Linux and macOS (code: `scripts/managers/ai/claude.py`).

```powershell
git clone https://github.com/rtonneau/dotfiles "$HOME\dotfiles"
& "$HOME\dotfiles\bin\ai.cmd" bootstrap --dry-run        # preview; changes nothing
& "$HOME\dotfiles\bin\ai.cmd" bootstrap                  # interactive
& "$HOME\dotfiles\bin\ai.cmd" bootstrap --yes            # non-interactive
& "$HOME\dotfiles\bin\ai.cmd" bootstrap --skip-plugins   # hooks, skills, settings only
```

The steps also run on their own: `ai claude setup` (hooks link, skills, `CLAUDE.md` import, settings, and on Windows Git's `sh.exe` on the User PATH), `ai claude sync-skills`, `ai claude sync-settings` (`--check` reports only) and `ai codex setup`. Each takes `--dry-run` and `--help`. Links are junctions on Windows (no Developer Mode needed) and symlinks elsewhere; a file that is changed is first copied to a `backups` folder, and nothing is deleted. On Linux and macOS, `ai claude sync-settings` leaves out the Windows-only `powershell.exe` hook.

Restart Claude Code afterwards. Exits 1 if a check or step failed, otherwise 0.

## Claude Code and Codex plugins and skills

`ai plugins install` installs the Claude Code and Codex plugins listed in `scripts/shared/plugins.json`, then the unslop skill. `ai` is `bin\ai.cmd` from PowerShell and `bin/ai` from Git Bash, Linux and macOS (code: `scripts/managers/ai/plugins.py`); it works the same on every OS. It is not run by `bootstrap.ps1`; you can run it at any time.

It runs three steps, and a failing step does not stop the others:
1. `claude`: adds the marketplaces and installs each plugin with `claude plugin install`. It also removes the old `mattpocock-skills@claude-plugins-official` copy if present.
2. `codex`: adds the marketplaces with `codex plugin marketplace add` and installs each plugin with `codex plugin add`.
3. `skills`: the unslop skill, installed with `npx -y skills add theclaymethod/unslop -g -y`.

A manifest entry with a `clients` list (`["claude"]`, `["codex"]`) goes to those clients only.

Installs:
- 8 plugins from `scripts/shared/plugins.json`: grill-plan-ship, superpowers, mattpocock-skills, planning-with-files, deep-review, clangd-lsp, rust-analyzer-lsp, bumps
- 1 skill: unslop

With `--client all` (the default), a client whose CLI is not on the PATH is skipped. `--client claude` or `--client codex` runs one client only, and a missing CLI is a failure. A missing `npx` only affects the unslop step. Exits 1 if any step failed, otherwise 0.

```bash
ai plugins install                   # all clients, interactive: asks [s]kip/[u]pdate for installed items
ai plugins install --client codex    # one client only (all|claude|codex)
ai plugins install --yes             # non-interactive: skip already-installed items
ai plugins install --update          # update every installed plugin and the unslop skill
ai plugins install --dry-run         # show what would run; installed items are skipped (unless --update)
```

On Codex, `--update` only upgrades the marketplaces. Installed Codex plugins are not re-added, so run `codex plugin add <plugin@marketplace>` by hand if one must be refreshed.

### claude-hud status line

`ai claude hud` installs [claude-hud](https://github.com/jarrodwatts/claude-hud), the Claude Code status line, and configures it. It is separate from `ai plugins install` because the HUD also needs a `statusLine` entry and a config file. It runs four steps, and a failing step does not stop the others:
1. adds the `jarrodwatts/claude-hud` marketplace;
2. installs `claude-hud@claude-hud`;
3. runs the plugin's own installer, which copies the launcher into `~/.claude/plugins/claude-hud/`, backs up `settings.json` and sets `statusLine` (Windows: `scripts/setup.mjs --shell gitbash`, which also writes the `statusline.cmd` shim; Linux and macOS: `hud.mjs --shell posix`);
4. copies `claude/claude-hud-config.json` to `~/.claude/plugins/claude-hud/config.json`.

Needs `claude` and `node` on the PATH. A foreign `statusLine` or a differing `config.json` is only replaced after a confirmation, or with `--overwrite` (the old `config.json` is kept as `config.json.bak`).

```bash
ai claude hud               # interactive
ai claude hud --yes         # non-interactive: installs what is missing, replaces nothing
ai claude hud --overwrite   # also replace a foreign statusLine and a differing config.json
ai claude hud --update      # update the plugin if installed
ai claude hud --dry-run     # show what would run
```

To change the HUD, edit `claude/claude-hud-config.json` and rerun with `--overwrite`.

### MCP servers

`ai mcp` (code: `scripts/managers/ai/mcp.py`) manages the MCP servers listed in `scripts/shared/mcp-servers.json` (the MCP manifest) in Claude Code (user scope, through `claude mcp`) and Codex (`~/.codex/config.toml`, edited in place with a `config.toml.bak` backup). It is not run by `bootstrap.ps1`, because the servers need tokens and running apps (Jupyter, Android Studio).

The manifest has `jupyter` (`jupyter-mcp-server`), `word` (`word-mcp-live`, Codex only), `android-studio`, a stdio bridge to the MCP server inside Android Studio that is kept in this repo at `mcp/android-studio/android-studio-mcp.py`, `literarthur`, the Dashboard MCP bridge of the LiterArthur repository (`literarthur mcp`; the `literarthur` command is installed by that repository's `dashboard/install.ps1`), and the ArtCraft apps `deckcraft`, `figcraft` and `pdfcraft` (see below). A server configured in a client but not in the manifest, such as Codex's own `node_repl`, is unmanaged: `list` shows it and nothing else touches it.

```bash
ai mcp                                       # list: pin vs latest per client, plus unmanaged servers
ai mcp install jupyter word                  # install or re-apply; keeps an existing pin, else pins the latest
ai mcp install                               # asks which servers to install (--all: every one except mcp-hub)
ai mcp update                                # move every installed server to the latest version
ai mcp update jupyter --client codex         # one server, one client (all|claude|codex)
ai mcp remove word                           # managed servers only
ai mcp install jupyter --env JUPYTER_TOKEN=<token>   # set or rotate a secret (--env is repeatable)
ai mcp update --dry-run                      # show what would change
```

The version is pinned in each client's config (`jupyter-mcp-server==2.2.5`), never in the repo, and fetched with uvx before it is written, so the first start does not time out. A secret such as `JUPYTER_TOKEN` comes from `--env`, else from the existing config of either client, else a hidden prompt; it never goes in the repo. `--yes` turns prompts off. Restart Claude Code / Codex after a change. In the PowerShell profile, `mcps` runs `ai mcp list`.

The OS changes a few details. On Windows, `npx` servers are registered as `cmd /c npx ...`, the repo's Python servers run with `python`, and uv is installed with winget when `uvx` is missing. On Linux and macOS they run with `python3`, and uv is not installed for you.

#### MCP hub

`ai mcp install mcp-hub` (preview with `--dry-run`) registers the MCP hub, `mcp/mcp-hub/mcp-hub.py`, in place of the Hub-served servers, so each client has one registration to manage. The Direct servers (`"direct": true`: `jupyter`, `solidcraft`, `orket`) stay registered themselves. The hub lists, describes and calls the servers behind it, installs or updates them through `ai mcp`, and can add a server for one machine only (the Hub overlay). `remove mcp-hub` rolls back. See [mcp/mcp-hub/README.md](../mcp/mcp-hub/README.md).

#### Adding a server

Add an entry to `scripts/shared/mcp-servers.json`; the code needs no change. `kind` is one of:

- `uvx` / `npx`: a PyPI / npm `package` (uvx: `entry` when the command name differs from the package). Pinned and updated by `ai mcp`.
- `local`: a script kept in this repo (`path`, repo-relative) run with `command` (a string, or `{ "windows": ..., "linux": ... }`).
- `command`: a program you install yourself, such as DeckCraft. `command` is the program (absolute path or a name on PATH), or a list of candidates of which the first that exists is used (DeckCraft installs to `C:\Program Files\DeckCraft\` or, through the ArtCraft Launcher, `C:\Program Files\ArtCraft\DeckCraft\`), and `args` its arguments. It has no version: `ai mcp` writes it into the clients, `list` checks it matches the manifest, and `update` re-applies it when the manifest's command or args change. `install` is an optional hint shown when the program is missing.

Optional fields for every kind: `args` (or `live` + `headless`: the args of Live mode and Headless mode), `env` (plain values), `secrets` (env var names only), `clients`, `codex` (timeouts) and `direct` (`true`: registered in the clients even with the MCP hub). `node --test tests/managers/ai-mcp.test.js` checks the entry.

#### ArtCraft apps (DeckCraft, FigCraft, PdfCraft, GridCraft, WordCraft, VectorCraft, PhotoCraft, SolidCraft, AniCraft, Craft Anything)

Each ArtCraft app ships a `<app>-cli` with an `mcp` subcommand; the manifest has one `command` entry per installed app. Install the apps first (on Windows `ai mcp` looks in both `C:\Program Files\<App>` and `C:\Program Files\ArtCraft\<App>`, where the ArtCraft Launcher puts some of them; on Linux `<app>-cli` must be on PATH).

| Entry | Runs | Mode |
|---|---|---|
| `deckcraft` | `deckcraft-cli mcp --connect 7990` | drives the open window: start `deckcraft.exe --control 7990` |
| `figcraft` | `figcraft-cli mcp --attach 7991` | drives the open window: start `figcraft.exe --control 7991` |
| `pdfcraft` | `pdfcraft-cli mcp` | headless only (PdfCraft's MCP has no connected mode) |
| `gridcraft` | `gridcraft-cli mcp --connect 7992` | drives the open window: start `gridcraft.exe --control 7992` |
| `wordcraft` | `wordcraft-cli mcp --connect 127.0.0.1:7993` | drives the open window (`wordcraft.exe --control 7993`); headless when it is not running |
| `vectorcraft` | `vectorcraft-cli mcp --connect 7979` | drives the open window (`vectorcraft.exe --control 7979`); headless when it is not running |
| `photocraft` | `photocraft-cli mcp --bridge 7993` | drives the open window (`photocraft.exe --control 7993`); headless when it is not running |
| `solidcraft` | `solidcraft-cli mcp --headless` | headless (its connected mode takes a `--token`; not set up) |
| `anicraft` | `anicraft-cli mcp` | headless only |
| `craft-anything` | `craft-anything-cli mcp` | headless only; finds Ghidra through `GHIDRA_INSTALL_DIR` (check with `craft-anything-cli doctor`) |

```powershell
ai mcp install deckcraft figcraft pdfcraft gridcraft wordcraft vectorcraft solidcraft anicraft craft-anything
& "C:\Program Files\DeckCraft\deckcraft.exe" --control 7990   # before using the deckcraft MCP
& "C:\Program Files\FigCraft\figcraft.exe" --control 7991     # before using the figcraft MCP
```

Each app gets its own port so they can run together. To change one, edit the port in the entry's `args` and run `ai mcp update <name>`. For another ArtCraft app, check `<app>-cli mcp --help` for its connect flag (DeckCraft uses `--connect`, FigCraft `--attach`, some have none) and add an entry the same way.
