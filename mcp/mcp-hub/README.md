# mcp-hub

`mcp-hub.py` is the MCP hub: one MCP server (stdio) that the clients (Claude Code, Codex) register in place of the Hub-served servers of the MCP manifest (`scripts/shared/mcp-servers.json`). You manage one registration per client, and the agent gets one entry point that lists what is available and how to install more.

The hub is a gateway, not a proxy ([ADR 0002](../../docs/adr/0002-mcp-hub-is-a-gateway-not-a-proxy.md)). It does not re-expose the tools of the servers behind it. The agent asks the hub for a server's tools, then calls them through the hub. Python 3.8+ (3.10+ for `install`, `update` and `remove`, which run `ai mcp`), no dependencies.

## Which servers it serves

- **Hub-served server**: every server of the MCP manifest except the Direct servers and `mcp-hub` itself, plus the servers of the Hub overlay.
- **Direct server**: a server marked `"direct": true` in the manifest (today `jupyter`, `solidcraft` and `orket`). `ai mcp` registers it in the clients itself, as before the hub.

## Tools

| Tool | What it does |
| --- | --- |
| `list_servers` | Every Hub-served server: description, source (`manifest` or `overlay`), status (`stopped`, `running`, `failed`), mode, Pin and launch command. |
| `describe(server)` | The server's instructions and tool schemas. Starts it if needed. |
| `call(server, tool, arguments)` | Runs one of its tools and returns the result unchanged (images included). |
| `reconnect(server)` | Restarts it and tries Live mode again; clears a `failed` status. |
| `install(server)`, `update([server])`, `remove(server)` | Run `ai mcp` of this repo (`scripts/managers/run.py ai mcp`, with the hub's own Python, so no PATH lookup) with `--yes` and return its output and exit status. `client` narrows it to `claude` or `codex`. |
| `add(entry)` | Adds a server to the Hub overlay, for this machine only. The entry is in the MCP manifest's format and is validated with the manifest's rules. |
| `adopt(server)` | Moves a Hub overlay server into the MCP manifest. The repo change then needs a commit (and a push) for the other machines to get it. |

The management tools (`install`, `update`, `remove`, `add`, `adopt`) refuse to run without `confirm: true`. The hub's instructions tell the agent to ask you first. `dry_run: true` (on `install`, `update` and `remove`) shows what `ai mcp` would do and needs no confirmation.

A Hub-served server starts on first use (`describe` or `call`) and runs until the hub exits. A server that crashes is restarted once; after a second crash it is reported `failed` until `reconnect`. Each server's stderr goes to `~/.config/mcp-hub/logs/<name>.log`. When `install`, `update`, `remove`, `add` or `adopt` changes a server's Pin or entry, the server restarts on its next use.

## Live mode and Headless mode

A server for a desktop app has `live` and `headless` args in the manifest. The hub tries Live mode first, which attaches to the running app's window. When the app is closed, or Live mode does not answer within `MCP_HUB_LIVE_TIMEOUT` seconds, it falls back to Headless mode, an in-process session with no window. After you open the app, `reconnect(server)` attaches to it.

## Hub state file and Hub overlay

The Hub state file is `~/.config/mcp-hub/state.json` on each machine, outside git:

```json
{
  "pins": { "word": "1.6.22" },
  "servers": [ { "name": "my-tool", "description": "...", "kind": "uvx", "package": "my-tool-mcp" } ]
}
```

- `pins`: the Pin of each Hub-served server, written by `ai mcp install` / `update` (the hub's `install` / `update` tools run it).
- `servers`: the Hub overlay, servers for this machine only, written by `add` and moved into the manifest by `adopt`.

It never holds a secret. A secret reaches a Hub-served server through the hub's own environment, set in the hub's client registration: `ai mcp install mcp-hub --env NAME=<value>`. Run that in a terminal, not through the agent. Before any change, the hub and `ai mcp` copy the Hub state file to `state.json.bak.<UTC stamp>`; `adopt` also copies the manifest to `mcp-servers.json.bak.<UTC stamp>`.

## Migration

Preview first, then migrate. `ai` is `bin/ai` (Git Bash, Linux, macOS) or `bin\ai.cmd` (PowerShell, cmd).

```bash
ai mcp install mcp-hub --dry-run   # shows what would change
ai mcp install mcp-hub             # registers the hub, moves the Hub-served servers behind it
```

`install mcp-hub` does the following:

- Registers `mcp-hub` in each client, with the secrets of the servers it serves.
- Moves the Pins of those servers into the Hub state file.
- Removes their direct registrations.
- Leaves the Direct servers registered as they are.

Restart Claude Code / Codex afterwards. `ai mcp list` then shows each server as `hub, ...` or `direct, ...`, plus the `[OVERLAY]` servers.

## Rollback

```bash
ai mcp remove mcp-hub          # unregisters the hub; the Hub state file stays
ai mcp install word ...        # registers the servers you use directly again, at the hub's Pins
```

## Environment

| Variable | Default | Use |
| --- | --- | --- |
| `MCP_HUB_MANIFEST` | `scripts/shared/mcp-servers.json` of this repo | another manifest (tests) |
| `MCP_HUB_STATE` | `~/.config/mcp-hub/state.json` | another Hub state file (tests); passed on to `ai mcp` |
| `MCP_HUB_LOGS` | `~/.config/mcp-hub/logs` | server stderr logs |
| `MCP_HUB_LIVE_TIMEOUT` | `10` | seconds a Live mode start may take |
| `MCP_HUB_START_TIMEOUT` | `120` | seconds a start may take (uvx / npx may download) |
| `MCP_HUB_CALL_TIMEOUT` | `600` | seconds a call or an `ai mcp` run may take |
| `MCP_HUB_MANAGE` | `ai mcp` of this repo | a script run instead (tests): `.py` via python, else bash |

## Tests

```bash
node --test tests/mcp/mcp-hub.test.js
```

The tests drive the hub over stdio against fake MCP servers and a fake `ai mcp` (one test runs the real one in dry-run). They need node and python, and run on Windows too.
