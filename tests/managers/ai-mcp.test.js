// Tests for `ai mcp` (scripts/managers/ai/mcp.py), run through bin/ai without the real claude, uvx,
// npm or the network: HOME (USERPROFILE on Windows) is a temp dir with fixture ~/.claude.json and
// ~/.codex/config.toml, fake CLIs log their arguments (the fake claude also edits ~/.claude.json),
// and MCP_MANAGE_LATEST replaces the registry. Also checks scripts/shared/mcp-servers.json.
// Merged from scripts/linux/tests/mcp-manage.test.js, scripts/windows/tests/mcp-manage.test.js and
// scripts/windows/tests/mcp-manifest.test.js.
// Run: node --test tests/managers/ai-mcp.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const h = require("./helpers");

test.after(h.cleanup);

const REPO = h.REPO_DIR;
const ANDROID = path.join(REPO, "mcp", "android-studio", "android-studio-mcp.py");
const HUB_PY = path.join(REPO, "mcp", "mcp-hub", "mcp-hub.py");
// The program of the repo's local servers on this OS (manifest: { windows: "python", linux: "python3" }).
const PY = h.IS_WIN ? "python" : "python3";
// A path as `ai mcp` writes it in config.toml: '...' when it holds a backslash (Windows), else "...".
const tomlPath = (p) => (p.includes("\\") ? `'${p}'` : JSON.stringify(p));
const LATEST = JSON.stringify({ "jupyter-mcp-server": "2.2.5", "word-mcp-live": "1.6.22" });
const TOKEN = "s3cr3t-token-value";
const CRLF = "\r\n";
// The real python stays visible: bin/ai runs on it, and the local servers' program is checked on PATH.
const SYSTEM = h.isolatedBinDir(["claude", "codex", "npx", "npm", "uvx", "winget"]);

// Logs "<name> <json argv>" to <home>/calls.log; `claude mcp add` / `remove` edit ~/.claude.json.
function fake(bin, name) {
  h.nodeCli(bin, name, `const fs = require("fs"), path = require("path");
const argv = process.argv.slice(2);
fs.appendFileSync(path.join(__dirname, "..", "calls.log"), ${JSON.stringify(name)} + " " + JSON.stringify(argv) + "\\n");
if (${JSON.stringify(name)} === "claude" && argv[0] === "mcp") {
  const file = path.join(process.env.HOME, ".claude.json");
  const j = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, "utf8")) : {};
  j.mcpServers = j.mcpServers || {};
  const dd = argv.indexOf("--");
  const opts = dd < 0 ? argv : argv.slice(0, dd), cmd = dd < 0 ? [] : argv.slice(dd + 1);
  const pos = [], env = {};
  for (let i = 1; i < opts.length; i++) {
    if (opts[i] === "-s" || opts[i] === "-t") i++;
    else if (opts[i] === "-e") { const [k, ...v] = opts[++i].split("="); env[k] = v.join("="); }
    else pos.push(opts[i]);
  }
  if (pos[0] === "add") j.mcpServers[pos[1]] = { type: "stdio", command: cmd[0], args: cmd.slice(1), env };
  if (pos[0] === "remove") { if (!j.mcpServers[pos[1]]) process.exit(1); delete j.mcpServers[pos[1]]; }
  fs.writeFileSync(file, JSON.stringify(j, null, 2));
}
`);
}

function setup({ claude, codex, clis = ["claude", "uvx", "npm"] } = {}) {
  const home = h.tmpdir("ai-mcp-");
  const bin = path.join(home, "bin");
  fs.mkdirSync(bin);
  for (const c of clis) fake(bin, c);
  if (claude !== undefined) fs.writeFileSync(path.join(home, ".claude.json"), JSON.stringify(claude, null, 2));
  if (codex !== undefined) {
    fs.mkdirSync(path.join(home, ".codex"));
    fs.writeFileSync(path.join(home, ".codex", "config.toml"), codex);
  }
  const run = (args, env = {}) => h.runManager("ai", ["mcp", ...args],
    { env: { HOME: home, USERPROFILE: home, PATH: h.isolatedPath(bin, SYSTEM), CODEX_HOME: "", MCP_HUB_STATE: "",
      MCP_MANAGE_MANIFEST: "", MCP_MANAGE_LATEST: LATEST, MCP_MANAGE_OFFLINE: "", ...env } });
  const log = path.join(home, "calls.log");
  const calls = () => (fs.existsSync(log) ? fs.readFileSync(log, "utf8").split("\n").filter(Boolean) : []);
  const claudeCfg = () => JSON.parse(fs.readFileSync(path.join(home, ".claude.json"), "utf8"));
  const codexText = () => fs.readFileSync(path.join(home, ".codex", "config.toml"), "utf8");
  return { home, run, calls, claudeCfg, codexText };
}

const CODEX_FIXTURE = [
  'model = "gpt-5"',
  "",
  "[mcp_servers.node_repl]",
  "command = '/opt/node_repl'",
  "args = []",
  "",
  "[mcp_servers.jupyter]",
  "command = '/home/me/.local/bin/uvx'",
  'args = ["jupyter-mcp-server@latest", "start", "--transport", "stdio"]',
  "enabled = true",
  "startup_timeout_sec = 60",
  "",
  "[mcp_servers.jupyter.env]",
  `JUPYTER_TOKEN = "${TOKEN}"`,
  'JUPYTER_URL = "http://localhost:8888"',
  "",
  "[mcp_servers.jupyter.tools.execute_cell]",
  'approval_mode = "approve"',
  "",
  "[mcp_servers.word]",
  'command = "uvx"',
  'args = ["--from", "word-mcp-live==1.6.0", "word_mcp_server"]',
  "",
  "[hooks.state.'x']",
  'trusted_hash = "abc"',
  "",
].join("\n");

const CLAUDE_FIXTURE = {
  numStartups: 3,
  mcpServers: {
    jupyter: { type: "stdio", command: "uvx", args: ["jupyter-mcp-server==2.2.4"], env: { JUPYTER_TOKEN: TOKEN, JUPYTER_URL: "http://localhost:8888" } },
    other: { type: "stdio", command: "foo", args: [] },
  },
};

// ------------------------------------------------------------------ usage and list
test("--help prints usage; an unknown option or command is a usage error", () => {
  const t = setup();
  const h1 = t.run(["--help"]);
  assert.equal(h1.status, 0, h1.out);
  assert.match(h1.out, /usage: ai mcp/);
  const u = t.run(["--bogus"]);
  assert.equal(u.status, 2, u.out);
  assert.match(u.out, /unrecognized arguments: --bogus/);
  assert.equal(t.run(["frobnicate"]).status, 2);
  assert.equal(t.run(["install", "jupyter", "--env", "no-equals"]).status, 2);
  assert.equal(t.run(["install", "jupyter", "--cli", "claude"]).status, 2, "abbreviations are refused");
});

test("list shows pins, latest, missing and unmanaged servers per client", () => {
  const t = setup({ claude: CLAUDE_FIXTURE, codex: CODEX_FIXTURE });
  const r = t.run(["list"]);
  assert.equal(r.status, 0, r.out);
  const claude = r.out.slice(r.out.indexOf("== claude"), r.out.indexOf("== codex"));
  const codex = r.out.slice(r.out.indexOf("== codex"));
  assert.match(claude, /\[INFO\] jupyter: 2\.2\.4 -> 2\.2\.5 available/);
  assert.match(claude, /\[INFO\] android-studio: not installed/);
  assert.doesNotMatch(claude, /] word:/, "word targets codex only");
  assert.match(claude, /\[UNMANAGED\] other/);
  assert.match(codex, /\[INFO\] jupyter: unpinned/);
  assert.match(codex, /\[INFO\] word: 1\.6\.0 -> 1\.6\.22 available/);
  assert.match(codex, /\[UNMANAGED\] node_repl/);
  assert.doesNotMatch(r.out, new RegExp(TOKEN), "secrets are never printed");
  assert.deepEqual(t.calls(), [], "list runs no CLI");
});

test("list is the default command and shows up-to-date pins as OK", () => {
  const cfg = structuredClone(CLAUDE_FIXTURE);
  cfg.mcpServers.jupyter.args = ["jupyter-mcp-server==2.2.5"];
  cfg.mcpServers["android-studio"] = { type: "stdio", command: PY, args: [ANDROID] };
  const t = setup({ claude: cfg });
  const r = t.run(["--client", "claude"]);
  assert.equal(r.status, 0, r.out);
  assert.match(r.out, /\[OK\] jupyter: 2\.2\.5 \(latest 2\.2\.5\)/);
  assert.match(r.out, /\[OK\] android-studio: local/);
  assert.doesNotMatch(r.out, /== codex/);
});

test("list offline shows '?' as latest", () => {
  const t = setup({ claude: CLAUDE_FIXTURE });
  const r = t.run(["list", "--client", "claude"], { MCP_MANAGE_LATEST: "", MCP_MANAGE_OFFLINE: "1" });
  assert.equal(r.status, 0, r.out);
  assert.match(r.out, /\[OK\] jupyter: 2\.2\.4 \(latest \?\)/);
});

test("a missing client is a SKIP with --client all and a FAIL when named", () => {
  const t = setup({ claude: CLAUDE_FIXTURE });
  const all = t.run([]);
  assert.equal(all.status, 0, all.out);
  assert.match(all.out, /\[SKIP\] codex config not found/);
  const named = t.run(["list", "--client", "codex"]);
  assert.equal(named.status, 1, named.out);
  assert.match(named.out, /\[FAIL\] codex config not found/);
  const noCli = setup({ claude: CLAUDE_FIXTURE, codex: CODEX_FIXTURE, clis: [] });
  const r = noCli.run(["list", "--client", "claude"]);
  assert.equal(r.status, 1, r.out);
  assert.match(r.out, /\[FAIL\] claude CLI not found/);
});

// ------------------------------------------------------------------ install
test("install keeps the highest pin, keeps the token and edits Codex in place", () => {
  const t = setup({ claude: CLAUDE_FIXTURE, codex: CODEX_FIXTURE });
  const r = t.run(["install", "jupyter", "--yes"]);
  assert.equal(r.status, 0, r.out);
  assert.doesNotMatch(r.out, new RegExp(TOKEN));
  const j = t.claudeCfg().mcpServers.jupyter;
  assert.deepEqual(j.args, ["jupyter-mcp-server==2.2.4"]);
  assert.equal(j.command, "uvx");
  assert.deepEqual(j.env, { JUPYTER_URL: "http://localhost:8888", ALLOW_IMG_OUTPUT: "true", RECONNECT_INTERVAL: "5", JUPYTER_TOKEN: TOKEN });
  assert.equal(t.claudeCfg().numStartups, 3, "other keys of ~/.claude.json are kept");
  const toml = t.codexText();
  assert.ok(toml.includes('[mcp_servers.jupyter]\ncommand = "uvx"\nargs = ["jupyter-mcp-server==2.2.4"]\nenabled = true\nstartup_timeout_sec = 60\ntool_timeout_sec = 120\n'), toml);
  assert.ok(toml.includes(`[mcp_servers.jupyter.env]\nALLOW_IMG_OUTPUT = "true"\nJUPYTER_TOKEN = "${TOKEN}"\nJUPYTER_URL = "http://localhost:8888"\nRECONNECT_INTERVAL = "5"\n`), toml);
  assert.ok(toml.includes('[mcp_servers.jupyter.tools.execute_cell]\napproval_mode = "approve"'), "sub-tables kept");
  assert.ok(toml.includes('args = ["--from", "word-mcp-live==1.6.0", "word_mcp_server"]'), "other servers untouched");
  assert.ok(toml.includes("[hooks.state.'x']\ntrusted_hash = \"abc\""));
  assert.equal(fs.readFileSync(path.join(t.home, ".codex", "config.toml.bak"), "utf8"), CODEX_FIXTURE);
  const calls = t.calls();
  assert.ok(calls.includes('uvx ["--from","jupyter-mcp-server==2.2.4","python","-c","pass"]'), calls.join("\n"));
  assert.ok(calls.some((c) => c.startsWith('claude ["mcp","add","-s","user","-t","stdio","jupyter"')), calls.join("\n"));
});

test("a CRLF config.toml keeps its CRLF line ends", () => {
  const crlf = CODEX_FIXTURE.replace(/\n/g, CRLF);
  const t = setup({ claude: CLAUDE_FIXTURE, codex: crlf });
  const r = t.run(["install", "jupyter", "--yes"]);
  assert.equal(r.status, 0, r.out);
  const toml = t.codexText();
  assert.match(toml, /\[mcp_servers\.jupyter\]\r\ncommand = "uvx"\r\nargs = \["jupyter-mcp-server==2\.2\.4"\]/);
  assert.match(toml, /enabled = true\r\nstartup_timeout_sec = 60\r\n/, "existing keys kept");
  assert.match(toml, /tool_timeout_sec = 120/, "missing timeout added");
  assert.ok(toml.includes(["[mcp_servers.jupyter.env]", 'ALLOW_IMG_OUTPUT = "true"', `JUPYTER_TOKEN = "${TOKEN}"`, 'JUPYTER_URL = "http://localhost:8888"', 'RECONNECT_INTERVAL = "5"'].join(CRLF)), toml);
  assert.match(toml, /\[mcp_servers\.jupyter\.tools\.execute_cell\]\r\napproval_mode = "approve"/, "sub-tables kept");
  assert.match(toml, /\[hooks\.state\.'x'\]\r\ntrusted_hash = "abc"/);
  assert.match(toml, /\[mcp_servers\.word\]\r\ncommand = "uvx"\r\nargs = \["--from", "word-mcp-live==1\.6\.0"/, "other servers untouched");
  assert.doesNotMatch(toml.replace(/\r\n/g, ""), /\n/, "no bare LF");
  assert.equal(fs.readFileSync(path.join(t.home, ".codex", "config.toml.bak"), "utf8"), crlf);
});

test("install of new and local servers appends Codex sections", () => {
  const t = setup({ claude: { mcpServers: {} }, codex: 'model = "x"\n' });
  const r = t.run(["install", "word", "jupyter", "android-studio", "--env", `JUPYTER_TOKEN=${TOKEN}`]);
  assert.equal(r.status, 0, r.out);
  const c = t.claudeCfg().mcpServers;
  assert.equal(c.word, undefined, "word targets codex only");
  assert.deepEqual(c.jupyter.args, ["jupyter-mcp-server==2.2.5"]);
  assert.deepEqual(c["android-studio"], { type: "stdio", command: PY, args: [ANDROID], env: {} });
  const toml = t.codexText();
  assert.ok(toml.includes('[mcp_servers.word]\ncommand = "uvx"\nargs = ["--from", "word-mcp-live==1.6.22", "word_mcp_server"]\n'), toml);
  assert.doesNotMatch(toml, /mcp_servers\.word\.env/);
  assert.ok(toml.includes('[mcp_servers.jupyter]\ncommand = "uvx"\nargs = ["jupyter-mcp-server==2.2.5"]\nstartup_timeout_sec = 60\ntool_timeout_sec = 120\n\n[mcp_servers.jupyter.env]'), toml);
  assert.match(toml, new RegExp(`JUPYTER_TOKEN = "${TOKEN}"`));
  assert.ok(toml.includes(`[mcp_servers.android-studio]\ncommand = "${PY}"\nargs = [${tomlPath(ANDROID)}]\n`), toml);
  const l = t.run(["list"]);
  assert.match(l.out, /\[OK\] android-studio: local/);
});

test("install without names fails when not interactive; unknown names are a usage error", () => {
  const t = setup({ claude: CLAUDE_FIXTURE, codex: CODEX_FIXTURE });
  const r = t.run(["install"]);
  assert.equal(r.status, 2, r.out);
  assert.match(r.out, /needs server names or --all/);
  const u = t.run(["install", "nope"]);
  assert.equal(u.status, 2, u.out);
  assert.match(u.out, /'nope' is not in the MCP manifest/);
  assert.deepEqual(t.calls(), []);
});

test("a missing secret fails that server; --env supplies it", () => {
  const t = setup({ claude: { mcpServers: {} } });
  const r = t.run(["install", "jupyter", "--yes", "--client", "claude"]);
  assert.equal(r.status, 1, r.out);
  assert.match(r.out, /\[FAIL\] jupyter: no value for JUPYTER_TOKEN; pass --env JUPYTER_TOKEN=<value>/);
  assert.equal(t.claudeCfg().mcpServers.jupyter, undefined);
  const ok = t.run(["install", "jupyter", "--client", "claude", "--env", "JUPYTER_TOKEN=abc", "--env", "JUPYTER_URL=http://h:1"]);
  assert.equal(ok.status, 0, ok.out);
  assert.equal(t.claudeCfg().mcpServers.jupyter.env.JUPYTER_TOKEN, "abc");
  assert.equal(t.claudeCfg().mcpServers.jupyter.env.JUPYTER_URL, "http://h:1", "--env overrides a plain env value");
});

test("--dry-run changes nothing", () => {
  const t = setup({ claude: CLAUDE_FIXTURE, codex: CODEX_FIXTURE });
  const r = t.run(["update", "--dry-run"]);
  assert.equal(r.status, 0, r.out);
  assert.match(r.out, /\[DRY-RUN\] would configure claude\/jupyter: jupyter-mcp-server==2\.2\.5/);
  assert.deepEqual(t.calls(), []);
  assert.equal(t.codexText(), CODEX_FIXTURE);
  assert.ok(!fs.existsSync(path.join(t.home, ".codex", "config.toml.bak")));
});

// ------------------------------------------------------------------ update and remove
test("update moves installed servers to the latest; a second run is a no-op", () => {
  const t = setup({ claude: CLAUDE_FIXTURE, codex: CODEX_FIXTURE });
  const r = t.run(["update"]);
  assert.equal(r.status, 0, r.out);
  assert.deepEqual(t.claudeCfg().mcpServers.jupyter.args, ["jupyter-mcp-server==2.2.5"]);
  assert.match(t.codexText(), /args = \["jupyter-mcp-server==2\.2\.5"\]/);
  assert.ok(t.codexText().includes('args = ["--from", "word-mcp-live==1.6.22", "word_mcp_server"]'));
  assert.match(t.codexText(), new RegExp(`JUPYTER_TOKEN = "${TOKEN}"`), "token kept");
  assert.match(r.out, /\[SKIP\] android-studio: not installed/);
  const again = t.run(["update", "jupyter"]);
  assert.equal(again.status, 0, again.out);
  assert.match(again.out, /\[OK\] claude: jupyter up to date \(2\.2\.5\)/);
  assert.match(again.out, /\[OK\] codex: jupyter up to date \(2\.2\.5\)/);
  assert.doesNotMatch(again.out, /Restart/);
  const off = t.run(["update", "jupyter"], { MCP_MANAGE_LATEST: "", MCP_MANAGE_OFFLINE: "1" });
  assert.equal(off.status, 1, off.out);
  assert.match(off.out, /\[FAIL\] jupyter: registry unreachable/);
});

test("remove deletes a managed server and its Codex tables, and refuses unmanaged ones", () => {
  const t = setup({ claude: CLAUDE_FIXTURE, codex: CODEX_FIXTURE });
  const r = t.run(["remove", "jupyter"]);
  assert.equal(r.status, 0, r.out);
  assert.equal(t.claudeCfg().mcpServers.jupyter, undefined);
  assert.ok(t.claudeCfg().mcpServers.other);
  const toml = t.codexText();
  assert.doesNotMatch(toml, /mcp_servers\.jupyter/);
  assert.match(toml, /\[mcp_servers\.node_repl\]/);
  assert.match(toml, /\[mcp_servers\.word\]/);
  assert.match(toml, /\[hooks\.state\.'x'\]/);
  const u = t.run(["remove", "node_repl"]);
  assert.equal(u.status, 2, u.out);
  assert.match(u.out, /not in the MCP manifest.*codex mcp remove/);
  const none = t.run(["remove"]);
  assert.equal(none.status, 2, none.out);
  assert.match(none.out, /remove needs server names/);
});

// ------------------------------------------------------------------ command servers
// A manifest with one installed-program server; the fake deckcraft-cli is first on PATH.
function commandManifest(home, args = ["mcp", "--connect", "7990"]) {
  const file = path.join(home, "manifest.json");
  fs.writeFileSync(file, JSON.stringify({ servers: [{
    name: "deckcraft", description: "d", kind: "command",
    command: { windows: "deckcraft-cli", linux: "deckcraft-cli" }, args, install: "the DeckCraft installer" }] }));
  return { MCP_MANAGE_MANIFEST: file };
}

test("a command server installs the program's command and args, with no version", () => {
  const t = setup({ claude: { mcpServers: {} }, codex: "", clis: ["claude", "deckcraft-cli"] });
  const env = commandManifest(t.home);
  const r = t.run(["install", "deckcraft"], env);
  assert.equal(r.status, 0, r.out);
  assert.match(r.out, /\[OK\] claude: deckcraft -> deckcraft-cli mcp --connect 7990/);
  assert.deepEqual(t.claudeCfg().mcpServers.deckcraft, { type: "stdio", command: "deckcraft-cli", args: ["mcp", "--connect", "7990"], env: {} });
  assert.ok(t.codexText().includes('[mcp_servers.deckcraft]\ncommand = "deckcraft-cli"\nargs = ["mcp", "--connect", "7990"]\n'), t.codexText());
  assert.deepEqual(t.calls().filter((c) => !c.startsWith("claude")), [], "nothing is fetched or run");
  assert.match(t.run(["list"], env).out, /\[OK\] deckcraft: deckcraft-cli mcp --connect 7990/);
  const u = t.run(["update"], env);
  assert.match(u.out, /\[OK\] claude: deckcraft up to date \(command\)/);
  assert.doesNotMatch(u.out, /Restart/);
});

test("a command server whose args changed in the manifest is re-applied by update", () => {
  const t = setup({ claude: { mcpServers: {} }, codex: "", clis: ["claude", "deckcraft-cli"] });
  t.run(["install", "deckcraft"], commandManifest(t.home));
  const env = commandManifest(t.home, ["mcp", "--connect", "8000"]);
  assert.match(t.run(["list"], env).out, /deckcraft: configured differently from the manifest/);
  const u = t.run(["update", "deckcraft"], env);
  assert.equal(u.status, 0, u.out);
  assert.deepEqual(t.claudeCfg().mcpServers.deckcraft.args, ["mcp", "--connect", "8000"]);
  assert.match(t.codexText(), /args = \["mcp", "--connect", "8000"\]/);
});

test("a missing program fails with the install hint", () => {
  const t = setup({ claude: { mcpServers: {} }, clis: ["claude"] });
  const r = t.run(["install", "deckcraft", "--client", "claude"], commandManifest(t.home));
  assert.equal(r.status, 1, r.out);
  assert.match(r.out, /\[FAIL\] deckcraft: deckcraft-cli not found; install it first: the DeckCraft installer/);
  assert.equal(t.claudeCfg().mcpServers.deckcraft, undefined);
});

test("a command server uses the first candidate that exists and names all when none does", () => {
  const t = setup({ claude: { mcpServers: {} }, codex: "", clis: ["claude", "deckcraft-cli"] });
  const file = path.join(t.home, "manifest.json");
  fs.writeFileSync(file, JSON.stringify({ servers: [{
    name: "deckcraft", description: "d", kind: "command",
    command: { windows: ["no-such-deckcraft", "deckcraft-cli"], linux: ["no-such-deckcraft", "deckcraft-cli"] },
    args: ["mcp"], install: "the DeckCraft installer" }] }));
  const r = t.run(["install", "deckcraft", "--client", "claude"], { MCP_MANAGE_MANIFEST: file });
  assert.equal(r.status, 0, r.out);
  assert.equal(t.claudeCfg().mcpServers.deckcraft.command, "deckcraft-cli");
  const t2 = setup({ claude: { mcpServers: {} }, clis: ["claude"] });
  fs.writeFileSync(path.join(t2.home, "manifest.json"), fs.readFileSync(file));
  const f = t2.run(["install", "deckcraft", "--client", "claude"], { MCP_MANAGE_MANIFEST: path.join(t2.home, "manifest.json") });
  assert.equal(f.status, 1, f.out);
  assert.match(f.out, /\[FAIL\] deckcraft: no-such-deckcraft or deckcraft-cli not found; install it first/);
});

test("a server with live/headless args is registered with its headless args", () => {
  const t = setup({ claude: { mcpServers: {} }, codex: "", clis: ["claude", "deckcraft-cli"] });
  const file = path.join(t.home, "headless-manifest.json");
  fs.writeFileSync(file, JSON.stringify({ servers: [{
    name: "deckcraft", description: "d", kind: "command",
    command: { windows: "deckcraft-cli", linux: "deckcraft-cli" },
    live: ["mcp", "--connect", "7990"], headless: ["mcp"] }] }));
  const env = { MCP_MANAGE_MANIFEST: file };
  const r = t.run(["install", "deckcraft"], env);
  assert.equal(r.status, 0, r.out);
  assert.match(r.out, /\[OK\] claude: deckcraft -> deckcraft-cli mcp$/m);
  assert.deepEqual(t.claudeCfg().mcpServers.deckcraft.args, ["mcp"]);
  assert.ok(t.codexText().includes('args = ["mcp"]\n'), t.codexText());
  assert.match(t.run(["list"], env).out, /\[OK\] deckcraft: deckcraft-cli mcp$/m);
  // A registration from before (the live args) is reported changed and re-applied by update.
  t.run(["install", "deckcraft"], commandManifest(t.home));
  assert.match(t.run(["list"], env).out, /deckcraft: configured differently from the manifest/);
  assert.equal(t.run(["update", "deckcraft"], env).status, 0);
  assert.deepEqual(t.claudeCfg().mcpServers.deckcraft.args, ["mcp"]);
});

// ------------------------------------------------------------------ Windows .cmd shims
// The npm cmd-shim template (as in %APPDATA%\npm\*.cmd), around a fake claude that edits
// ~/.claude.json. cmd.exe would expand %PATH% and run what follows & in a secret.
const NPM_SHIM = [
  "@ECHO off", "GOTO start", ":find_dp0", "SET dp0=%~dp0", "EXIT /b", ":start", "SETLOCAL", "CALL :find_dp0", "",
  "IF EXIST \"%dp0%\\node.exe\" (", "  SET \"_prog=%dp0%\\node.exe\"", ") ELSE (", "  SET \"_prog=node\"",
  "  SET PATHEXT=%PATHEXT:;.JS;=;%", ")", "",
  "endLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & \"%_prog%\"  \"%dp0%\\node_modules\\fake-claude\\cli.js\" %*", "",
].join("\r\n");
const FAKE_CLAUDE_JS = `const fs = require("fs"), path = require("path");
const argv = process.argv.slice(2);
const file = path.join(process.env.HOME, ".claude.json");
const j = JSON.parse(fs.readFileSync(file, "utf8"));
const dd = argv.indexOf("--"), opts = argv.slice(0, dd), cmd = argv.slice(dd + 1), env = {};
for (let i = 0; i < opts.length; i++) if (opts[i] === "-e") { const [k, ...v] = opts[++i].split("="); env[k] = v.join("="); }
if (argv[1] === "add") j.mcpServers[argv[6]] = { command: cmd[0], args: cmd.slice(1), env };
fs.writeFileSync(file, JSON.stringify(j, null, 2));
`;
const SECRET = 's3cr3t"x %PATH% &echo INJECTED&rem ^';

function shimSetup(cmdText) {
  const t = setup({ claude: { mcpServers: {} }, clis: ["tool-cli"] });
  const bin = path.join(t.home, "bin");
  fs.mkdirSync(path.join(bin, "node_modules", "fake-claude"), { recursive: true });
  fs.writeFileSync(path.join(bin, "node_modules", "fake-claude", "cli.js"), FAKE_CLAUDE_JS);
  fs.writeFileSync(path.join(bin, "claude.cmd"), cmdText);
  const file = path.join(t.home, "manifest.json");
  fs.writeFileSync(file, JSON.stringify({ servers: [{ name: "tool", description: "t", kind: "command",
    command: { windows: "tool-cli", linux: "tool-cli" }, args: ["mcp"], secrets: ["TOK"] }] }));
  // node on PATH: the shim's "_prog=node" branch (no node.exe next to it).
  const env = { MCP_MANAGE_MANIFEST: file, PATH: [bin, path.dirname(process.execPath), SYSTEM].join(path.delimiter) };
  return { t, install: (value) => t.run(["install", "tool", "--client", "claude", "--env", `TOK=${value}`], env) };
}

test("Windows: a secret reaches claude verbatim through an npm .cmd shim (no cmd.exe)", { skip: !h.IS_WIN }, () => {
  const { t, install } = shimSetup(NPM_SHIM);
  const r = install(SECRET);
  assert.equal(r.status, 0, r.out);
  assert.equal(t.claudeCfg().mcpServers.tool.env.TOK, SECRET);
  assert.ok(!r.out.includes("s3cr3t") && !r.out.includes("INJECTED"), r.out);
});

test("Windows: another .cmd gets no argument cmd.exe would reinterpret", { skip: !h.IS_WIN }, () => {
  const plain = ["@echo off", "call :run %*", "exit /b", ":run",
    `"${process.execPath}" "%~dp0node_modules\\fake-claude\\cli.js" %*`, ""].join("\r\n");
  const { t, install } = shimSetup(plain);
  const r = install(SECRET);
  assert.equal(r.status, 1, r.out);
  assert.match(r.out, /\[FAIL\] claude: argument contains a character cmd\.exe would reinterpret \(.+\)/);
  assert.ok(!r.out.includes("s3cr3t") && !r.out.includes("INJECTED"), "the secret is never echoed");
  assert.equal(t.claudeCfg().mcpServers.tool, undefined);
  const ok = install("plain-value");
  assert.equal(ok.status, 0, ok.out);
  assert.equal(t.claudeCfg().mcpServers.tool.env.TOK, "plain-value", "a safe argument still goes through cmd.exe");
});

// ------------------------------------------------------------------ MCP hub
const ANDROID_REG = { type: "stdio", command: PY, args: [ANDROID], env: {} };
const hubState = (t) => JSON.parse(fs.readFileSync(path.join(t.home, ".config", "mcp-hub", "state.json"), "utf8"));
const backups = (t) => fs.readdirSync(path.join(t.home, ".config", "mcp-hub")).filter((f) => /^state\.json\.bak\.\d{8}T\d{6}Z$/.test(f));

test("install mcp-hub moves the Hub-served servers behind the hub; --dry-run changes nothing", () => {
  const claude = { ...CLAUDE_FIXTURE, mcpServers: { ...CLAUDE_FIXTURE.mcpServers, "android-studio": ANDROID_REG } };
  const t = setup({ claude, codex: CODEX_FIXTURE });
  const d = t.run(["install", "mcp-hub", "--dry-run"]);
  assert.equal(d.status, 0, d.out);
  assert.match(d.out, /\[DRY-RUN\] would configure claude\/mcp-hub: .*mcp-hub\.py/);
  assert.match(d.out, /\[DRY-RUN\] would configure mcp-hub\/word: word-mcp-live==1\.6\.0/);
  assert.match(d.out, /\[DRY-RUN\] would remove claude\/android-studio \(served by mcp-hub\)/);
  assert.match(d.out, /\[DRY-RUN\] would remove codex\/word \(served by mcp-hub\)/);
  assert.deepEqual(t.calls(), []);
  assert.equal(t.codexText(), CODEX_FIXTURE);
  assert.ok(!fs.existsSync(path.join(t.home, ".config")), "no Hub state file in a dry run");

  const r = t.run(["install", "mcp-hub"]);
  assert.equal(r.status, 0, r.out);
  const c = t.claudeCfg().mcpServers;
  assert.deepEqual(c["mcp-hub"], { type: "stdio", command: PY, args: [HUB_PY], env: {} });
  assert.equal(c["android-studio"], undefined);
  assert.deepEqual(c.jupyter.args, ["jupyter-mcp-server==2.2.4"], "a Direct server keeps its registration");
  assert.ok(c.other, "unmanaged servers untouched");
  const toml = t.codexText();
  assert.ok(toml.includes(`[mcp_servers.mcp-hub]\ncommand = "${PY}"\nargs = [${tomlPath(HUB_PY)}]\n`), toml);
  assert.doesNotMatch(toml, /mcp_servers\.word/);
  assert.match(toml, /\[mcp_servers\.jupyter\]/);
  assert.match(toml, /\[mcp_servers\.node_repl\]/);
  assert.equal(fs.readFileSync(path.join(t.home, ".codex", "config.toml.bak"), "utf8"), CODEX_FIXTURE);
  assert.deepEqual(hubState(t), { pins: { word: "1.6.0" }, servers: [] });
  assert.match(r.out, /\[OK\] codex: removed word \(served by mcp-hub\)/);
  assert.match(r.out, /\[INFO\] claude: jupyter stays registered \(direct\)/);

  const l = t.run(["list"]);
  assert.equal(l.status, 0, l.out);
  const claudeOut = l.out.slice(l.out.indexOf("== claude"), l.out.indexOf("== codex"));
  assert.match(claudeOut, /\[OK\] mcp-hub: local \(.+mcp-hub\.py\)/);
  assert.match(claudeOut, /\[INFO\] jupyter: direct, 2\.2\.4 -> 2\.2\.5 available/);
  assert.match(claudeOut, /\[OK\] android-studio: hub, local/);
  assert.match(claudeOut, /\[INFO\] word: hub, 1\.6\.0 -> 1\.6\.22 available \(run update\)/, "the hub serves word in claude too");
  assert.match(claudeOut, /\[UNMANAGED\] other/);
});

test("with the hub, install, update and remove edit the Hub state file; remove mcp-hub rolls back", () => {
  const t = setup({ claude: { mcpServers: {} }, codex: CODEX_FIXTURE });
  assert.equal(t.run(["install", "mcp-hub", "--client", "codex"]).status, 0);
  assert.deepEqual(hubState(t).pins, { word: "1.6.0" });

  const u = t.run(["update", "word"]);
  assert.equal(u.status, 0, u.out);
  assert.match(u.out, /\[OK\] mcp-hub: word -> word-mcp-live==1\.6\.22/);
  assert.deepEqual(hubState(t).pins, { word: "1.6.22" });
  assert.equal(backups(t).length, 1, "the state file is backed up before a change");
  assert.doesNotMatch(t.codexText(), /mcp_servers\.word/, "not registered again");
  assert.match(t.run(["update", "word"]).out, /\[OK\] mcp-hub: word up to date \(1\.6\.22\)/);

  const i = t.run(["install", "word"]);
  assert.equal(i.status, 0, i.out);
  assert.match(i.out, /\[OK\] mcp-hub: word -> word-mcp-live==1\.6\.22/);
  assert.equal(t.claudeCfg().mcpServers.word, undefined);

  const rm = t.run(["remove", "word", "--dry-run"]);
  assert.match(rm.out, /\[DRY-RUN\] would remove the mcp-hub pin of word/);
  assert.deepEqual(hubState(t).pins, { word: "1.6.22" });
  assert.match(t.run(["remove", "word"]).out, /\[OK\] mcp-hub: removed the pin of word/);
  assert.deepEqual(hubState(t).pins, {});

  // Rollback: after remove mcp-hub, install registers word directly, at the pin the hub had.
  t.run(["install", "word"]);
  assert.deepEqual(hubState(t).pins, { word: "1.6.22" });
  const back = t.run(["remove", "mcp-hub"]);
  assert.equal(back.status, 0, back.out);
  assert.match(back.out, /\[OK\] codex: removed mcp-hub/);
  assert.match(back.out, /register the ones you use directly: ai mcp install/);
  assert.doesNotMatch(t.codexText(), /mcp-hub/);
  const again = t.run(["install", "word"], { MCP_MANAGE_LATEST: JSON.stringify({ "word-mcp-live": "1.7.0" }) });
  assert.equal(again.status, 0, again.out);
  assert.ok(t.codexText().includes('[mcp_servers.word]\ncommand = "uvx"\nargs = ["--from", "word-mcp-live==1.6.22", "word_mcp_server"]'), t.codexText());
  assert.match(t.run(["list"]).out, /\[OK\] word: 1\.6\.22 \(latest 1\.6\.22\)/);
});

test("the hub registration carries the secrets of the servers it serves; overlay servers are listed", () => {
  const t = setup({ claude: { mcpServers: { secret: { type: "stdio", command: "uvx", args: ["secret-mcp==1.0.0"], env: { API_TOKEN: TOKEN } } } } });
  const file = path.join(t.home, "hub-manifest.json");
  const real = JSON.parse(fs.readFileSync(path.join(REPO, "scripts", "shared", "mcp-servers.json"), "utf8")).servers;
  fs.writeFileSync(file, JSON.stringify({ servers: [real.find((s) => s.name === "mcp-hub"),
    { name: "secret", description: "s", kind: "uvx", package: "secret-mcp", secrets: ["API_TOKEN"], env: { MODE: "x" } },
    { name: "plain", description: "p", kind: "uvx", package: "plain-mcp", secrets: ["PLAIN_KEY"] }] }));
  fs.mkdirSync(path.join(t.home, ".config", "mcp-hub"), { recursive: true });
  fs.writeFileSync(path.join(t.home, ".config", "mcp-hub", "state.json"),
    JSON.stringify({ pins: {}, servers: [{ name: "extra", description: "an extra one", kind: "command", command: { linux: "x", windows: "x" } }] }));
  const env = { MCP_MANAGE_MANIFEST: file, MCP_MANAGE_LATEST: JSON.stringify({ "secret-mcp": "1.0.0", "plain-mcp": "2.0.0" }) };
  const r = t.run(["install", "mcp-hub", "--yes"], env);
  assert.equal(r.status, 0, r.out);
  assert.doesNotMatch(r.out, new RegExp(TOKEN));
  assert.match(r.out, /\[WARN\] plain: no value for PLAIN_KEY; pass it with: ai mcp install mcp-hub --env PLAIN_KEY=<value>/);
  const c = t.claudeCfg().mcpServers;
  assert.deepEqual(c["mcp-hub"].env, { API_TOKEN: TOKEN }, "the secret, not the manifest env (the hub sets that)");
  assert.equal(c.secret, undefined);
  const l = t.run(["list"], env);
  assert.match(l.out, /\[OK\] secret: hub, 1\.0\.0 \(latest 1\.0\.0\)/);
  assert.match(l.out, /\[INFO\] plain: hub, unpinned \(latest 2\.0\.0\) -> run install plain to pin/);
  assert.match(l.out, /\[OVERLAY\] extra: hub, this machine only \(an extra one\)/);
  const k = t.run(["install", "mcp-hub", "--env", "PLAIN_KEY=k"], env);
  assert.equal(k.status, 0, k.out);
  assert.deepEqual(t.claudeCfg().mcpServers["mcp-hub"].env, { API_TOKEN: TOKEN, PLAIN_KEY: "k" });
});

// ------------------------------------------------------------------ the MCP manifest
const manifest = JSON.parse(fs.readFileSync(path.join(REPO, "scripts", "shared", "mcp-servers.json"), "utf8"));
const CLIENTS = ["claude", "codex"];
const KINDS = ["uvx", "npx", "local", "command"];
const ENV_NAME = /^[A-Z][A-Z0-9_]*$/;
const KEYS = new Set(["name", "description", "kind", "package", "entry", "path", "command", "args", "live", "headless", "direct", "env", "secrets", "clients", "codex", "install"]);
// A program, or per OS a program or a list of candidates (e.g. two install locations).
const programOk = (p) => typeof p === "string" || (Array.isArray(p) && p.length > 0 && p.every((x) => typeof x === "string"));
const commandOk = (cmd) => typeof cmd === "string" || (cmd && programOk(cmd.windows) && programOk(cmd.linux));

test("manifest has servers with unique names", () => {
  assert.ok(Array.isArray(manifest.servers) && manifest.servers.length > 0);
  const names = manifest.servers.map((s) => s.name);
  assert.equal(new Set(names).size, names.length, "duplicate server names");
});

for (const s of manifest.servers) {
  test(`manifest server ${s.name}`, () => {
    assert.match(s.name, /^[a-z0-9][a-z0-9_-]*$/);
    for (const k of Object.keys(s)) assert.ok(KEYS.has(k), `unknown key ${k}`);
    assert.equal(typeof s.description, "string");
    assert.ok(KINDS.includes(s.kind), `bad kind ${s.kind}`);

    if (s.kind === "local") {
      assert.equal(s.package, undefined);
      assert.equal(typeof s.path, "string");
      assert.ok(!path.isAbsolute(s.path), "local path must be repo-relative");
      assert.ok(fs.existsSync(path.join(REPO, s.path)), `${s.path} missing`);
      assert.ok(commandOk(s.command), "command is a string or { windows, linux }");
    } else if (s.kind === "command") {
      assert.equal(s.package, undefined);
      assert.equal(s.path, undefined);
      assert.ok(commandOk(s.command), "command is a string or { windows, linux }");
    } else {
      assert.match(s.package, /^(@[a-z0-9._-]+\/)?[A-Za-z0-9._-]+$/);
      assert.equal(s.path, undefined);
      assert.equal(s.command, undefined);
      if (s.entry !== undefined) assert.equal(s.kind, "uvx", "entry is only for uvx");
    }

    const argList = (a) => Array.isArray(a) && a.every((x) => typeof x === "string");
    if (s.args !== undefined) assert.ok(argList(s.args), "args is a list of strings");
    if (s.live !== undefined || s.headless !== undefined) {
      assert.ok(argList(s.headless), "headless is a list of strings (live needs headless)");
      if (s.live !== undefined) assert.ok(argList(s.live), "live is a list of strings");
      assert.equal(s.args, undefined, "args and live/headless are exclusive");
    }
    if (s.direct !== undefined) assert.equal(s.direct, true, "direct is true or absent");
    if (s.env !== undefined) {
      for (const [k, v] of Object.entries(s.env)) {
        assert.match(k, ENV_NAME);
        assert.equal(typeof v, "string", `env ${k} must be a string`);
      }
    }
    if (s.secrets !== undefined) {
      assert.ok(Array.isArray(s.secrets));
      for (const n of s.secrets) {
        assert.match(n, ENV_NAME, "secrets lists env var names, not values");
        assert.ok(!(s.env && n in s.env), `secret ${n} must not have a value in env`);
      }
    }
    if (s.clients !== undefined) {
      assert.ok(Array.isArray(s.clients) && s.clients.length > 0 && s.clients.every((c) => CLIENTS.includes(c)));
    }
    if (s.codex !== undefined) {
      for (const [k, v] of Object.entries(s.codex)) {
        assert.ok(["startup_timeout_sec", "tool_timeout_sec"].includes(k), `unknown codex key ${k}`);
        assert.equal(typeof v, "number");
      }
    }
  });
}

test("install hints are only on command servers", () => {
  for (const s of manifest.servers) {
    if (s.install !== undefined) {
      assert.equal(s.kind, "command", `${s.name}: install is only for command servers`);
      assert.equal(typeof s.install, "string");
    }
  }
});
