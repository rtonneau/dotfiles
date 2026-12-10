// Tests for mcp/mcp-hub/mcp-hub.py: the MCP hub is driven over stdio against fake MCP servers
// (node scripts) listed in a temporary MCP manifest. Needs python3 (or python) and node only, so
// it runs on Windows too.
// Run: node --test tests/mcp/mcp-hub.test.js

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), os = require("os"), path = require("path");
const { spawn, spawnSync } = require("child_process");

const HUB = path.join(__dirname, "..", "..", "mcp", "mcp-hub", "mcp-hub.py");
const IS_WINDOWS = process.platform === "win32";

// python3 first, then python; a candidate must really run (the Windows Store stub does not).
const PYTHON = ["python3", "python"].find((p) => {
  const r = spawnSync(p, ["-c", "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)"]);
  return !r.error && r.status === 0;
});

// A fake MCP server. Options (argv): --name N, --fail (exit before answering), --hang (never
// answer). It appends its argv to <its dir>/argv.log and writes a line to stderr at start.
// Tools: echo (text of its arguments), image (an image block and a text block), die (exits).
const FAKE_SERVER = `
const fs = require("fs"), path = require("path");
const argv = process.argv.slice(2);
const opt = (k) => argv.includes(k);
const name = argv.includes("--name") ? argv[argv.indexOf("--name") + 1] : "fake";
fs.appendFileSync(path.join(__dirname, "argv.log"), name + " " + argv.join(" ") + "\\n");
process.stderr.write("fake " + name + " started\\n");
if (opt("--fail")) process.exit(4);
let buf = "";
const send = (m) => process.stdout.write(JSON.stringify(m) + "\\n");
process.stdin.on("data", (d) => {
  buf += d;
  let i;
  while ((i = buf.indexOf("\\n")) >= 0) {
    const line = buf.slice(0, i).trim(); buf = buf.slice(i + 1);
    if (!line || opt("--hang")) continue;
    const m = JSON.parse(line);
    if (m.id === undefined) continue;
    if (m.method === "initialize")
      send({ jsonrpc: "2.0", id: m.id, result: { protocolVersion: m.params.protocolVersion,
        capabilities: { tools: {} }, serverInfo: { name, version: "0.1" },
        instructions: name + " instructions (" + (opt("--live") ? "live" : "headless") + ")" } });
    else if (m.method === "tools/list")
      send({ jsonrpc: "2.0", id: m.id, result: { tools: [
        { name: "echo", description: "echo", inputSchema: { type: "object" } },
        { name: "image", description: "image", inputSchema: { type: "object" } },
        { name: "die", description: "die", inputSchema: { type: "object" } }] } });
    else if (m.method === "tools/call") {
      const t = m.params.name;
      if (t === "die") process.exit(5);
      if (t === "echo")
        send({ jsonrpc: "2.0", id: m.id, result: { content: [{ type: "text",
          text: name + ":" + JSON.stringify(m.params.arguments) }] } });
      else if (t === "image")
        send({ jsonrpc: "2.0", id: m.id, result: { content: [
          { type: "image", data: "iVBORw0KGgo=", mimeType: "image/png" },
          { type: "text", text: "é ✓" }], structuredContent: { w: 1 } } });
      else send({ jsonrpc: "2.0", id: m.id, error: { code: -32602, message: "Unknown tool: " + t } });
    } else send({ jsonrpc: "2.0", id: m.id, error: { code: -32601, message: "no " + m.method } });
  }
});
`;

function tmpdir() {
  return fs.mkdtempSync(path.join(os.tmpdir(), "mcp-hub-"));
}

// A manifest entry that runs the fake server with node.
function fakeEntry(dir, name, extra = {}) {
  const script = path.join(dir, "fake-server.js");
  const args = (a) => [script, "--name", name, ...a];
  const entry = { name, kind: "cli", description: name + " server",
    command: { windows: [process.execPath], linux: process.execPath } };
  if (extra.live) { entry.live = args(extra.live); entry.headless = args(extra.headless || []); }
  else entry.args = args(extra.args || []);
  if (extra.direct) entry.direct = true;
  return entry;
}

// Starts the hub with a manifest (and state) in a fresh directory; returns a small client.
function startHub({ servers = [], state = null, env = {}, setup = null } = {}) {
  const dir = tmpdir();
  fs.writeFileSync(path.join(dir, "fake-server.js"), FAKE_SERVER);
  const list = typeof servers === "function" ? servers(dir) : servers;
  fs.writeFileSync(path.join(dir, "manifest.json"), JSON.stringify({ servers: list }));
  if (state) fs.writeFileSync(path.join(dir, "state.json"), JSON.stringify(typeof state === "function" ? state(dir) : state));
  if (setup) setup(dir);
  if (typeof env === "function") env = env(dir);
  const child = spawn(PYTHON, [HUB], { env: { ...process.env,
    MCP_HUB_MANIFEST: path.join(dir, "manifest.json"), MCP_HUB_STATE: path.join(dir, "state.json"),
    MCP_HUB_LOGS: path.join(dir, "logs"), MCP_HUB_LIVE_TIMEOUT: "2", ...env } });
  let buf = "", nextId = 0, stderr = "";
  const waiting = new Map();
  child.stderr.on("data", (d) => { stderr += d; });
  child.stdout.on("data", (d) => {
    buf += d;
    let i;
    while ((i = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, i); buf = buf.slice(i + 1);
      if (!line.trim()) continue;
      assert.ok(!line.endsWith("\r"), "the hub writes \\n line endings");
      const msg = JSON.parse(line);
      const w = waiting.get(msg.id);
      if (w) { waiting.delete(msg.id); w(msg); }
    }
  });
  const request = (method, params) => new Promise((resolve, reject) => {
    const id = ++nextId;
    const timer = setTimeout(() => reject(new Error(`no answer to ${method}; stderr: ${stderr}`)), 20000);
    waiting.set(id, (m) => { clearTimeout(timer); resolve(m); });
    child.stdin.write(JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n");
  });
  const tool = async (name, args = {}) => {
    const m = await request("tools/call", { name, arguments: args });
    assert.equal(m.error, undefined, JSON.stringify(m.error));
    return m.result;
  };
  const json = async (name, args) => {
    const r = await tool(name, args);
    assert.ok(!r.isError, r.content[0].text);
    return JSON.parse(r.content[0].text);
  };
  const close = () => new Promise((resolve) => {
    child.on("exit", () => { fs.rmSync(dir, { recursive: true, force: true }); resolve(); });
    child.stdin.end();
  });
  const argvLog = () => {
    const f = path.join(dir, "argv.log");
    return fs.existsSync(f) ? fs.readFileSync(f, "utf8").split("\n").filter(Boolean) : [];
  };
  return { dir, request, tool, json, close, argvLog };
}

const opts = { skip: PYTHON ? false : "python3/python not found" };

test("initialize lists the Hub-served servers; Direct servers and mcp-hub are not served", opts, async () => {
  const hub = startHub({ servers: (d) => [fakeEntry(d, "alpha"), fakeEntry(d, "beta", { direct: true }),
    { ...fakeEntry(d, "mcp-hub"), kind: "local", path: "mcp/mcp-hub/mcp-hub.py" }] });
  try {
    const init = await hub.request("initialize", { protocolVersion: "2025-06-18", capabilities: {},
      clientInfo: { name: "test", version: "1" } });
    assert.equal(init.result.serverInfo.name, "mcp-hub");
    assert.equal(init.result.protocolVersion, "2025-06-18");
    assert.match(init.result.instructions, /- alpha: alpha server/);
    assert.doesNotMatch(init.result.instructions, /beta|- mcp-hub/);
    const tools = (await hub.request("tools/list", {})).result.tools.map((t) => t.name);
    assert.deepEqual(tools, ["list_servers", "describe", "call", "reconnect", "install", "update", "remove", "add", "adopt"]);
    assert.match(init.result.instructions, /ask the user first, and pass confirm: true only after they agree/);
    const list = await hub.json("list_servers");
    assert.deepEqual(list.map((s) => s.name), ["alpha"]);
    assert.equal(list[0].status, "stopped", "nothing starts before its first use");
    assert.deepEqual(hub.argvLog(), []);
  } finally { await hub.close(); }
});

test("describe starts a server lazily and returns its instructions and tools", opts, async () => {
  const hub = startHub({ servers: (d) => [fakeEntry(d, "alpha"), fakeEntry(d, "gamma")] });
  try {
    const d = await hub.json("describe", { server: "alpha" });
    assert.equal(d.instructions, "alpha instructions (headless)");
    assert.deepEqual(d.tools.map((t) => t.name), ["echo", "image", "die"]);
    assert.deepEqual(d.tools[0], { name: "echo", description: "echo", inputSchema: { type: "object" } });
    const list = await hub.json("list_servers");
    assert.equal(list.find((s) => s.name === "alpha").status, "running");
    assert.equal(list.find((s) => s.name === "alpha").mode, "default");
    assert.equal(list.find((s) => s.name === "gamma").status, "stopped");
    assert.equal(hub.argvLog().length, 1, "only alpha was started");
    const log = fs.readFileSync(path.join(hub.dir, "logs", "alpha.log"), "utf8");
    assert.match(log, /fake alpha started/, "the server's stderr goes to its log");
  } finally { await hub.close(); }
});

test("call returns the server's result unchanged, image content included", opts, async () => {
  const hub = startHub({ servers: (d) => [fakeEntry(d, "alpha")] });
  try {
    const echo = await hub.tool("call", { server: "alpha", tool: "echo", arguments: { x: 1 } });
    assert.deepEqual(echo, { content: [{ type: "text", text: 'alpha:{"x":1}' }] });
    const img = await hub.tool("call", { server: "alpha", tool: "image" });
    assert.deepEqual(img, { content: [{ type: "image", data: "iVBORw0KGgo=", mimeType: "image/png" },
      { type: "text", text: "é ✓" }], structuredContent: { w: 1 } });
  } finally { await hub.close(); }
});

test("a server with live args falls back to headless when live fails, and reconnect tries live again", opts, async () => {
  const hub = startHub({ servers: (d) => [fakeEntry(d, "app", { live: ["--live", "--fail"], headless: ["--headless"] })] });
  try {
    const d = await hub.json("describe", { server: "app" });
    assert.equal(d.mode, "headless");
    assert.equal(d.instructions, "app instructions (headless)");
    const list = await hub.json("list_servers");
    assert.deepEqual(list[0].modes, ["live", "headless"]);
    assert.equal(list[0].mode, "headless");
    const r = await hub.json("reconnect", { server: "app" });
    assert.equal(r.status, "running");
    assert.equal(r.mode, "headless");
    const starts = hub.argvLog().map((l) => l.includes("--live") ? "live" : "headless");
    assert.deepEqual(starts, ["live", "headless", "live", "headless"]);
  } finally { await hub.close(); }
});

test("a live start that never answers times out and falls back to headless", opts, async () => {
  const hub = startHub({ servers: (d) => [fakeEntry(d, "app", { live: ["--live", "--hang"], headless: [] })],
    env: { MCP_HUB_LIVE_TIMEOUT: "1" } });
  try {
    const d = await hub.json("describe", { server: "app" });
    assert.equal(d.mode, "headless");
  } finally { await hub.close(); }
});

test("a server whose live mode works runs live", opts, async () => {
  const hub = startHub({ servers: (d) => [fakeEntry(d, "app", { live: ["--live"], headless: [] })] });
  try {
    const d = await hub.json("describe", { server: "app" });
    assert.equal(d.mode, "live");
    assert.equal(d.instructions, "app instructions (live)");
  } finally { await hub.close(); }
});

test("a crashed server is restarted once, then reported failed until reconnect", opts, async () => {
  const hub = startHub({ servers: (d) => [fakeEntry(d, "alpha")] });
  try {
    const die1 = await hub.tool("call", { server: "alpha", tool: "die" });
    assert.equal(die1.isError, true);
    assert.match(die1.content[0].text, /exited.*restarted on next use/);
    const ok = await hub.tool("call", { server: "alpha", tool: "echo" });
    assert.equal(ok.content[0].text, "alpha:{}", "restarted once");
    await hub.tool("call", { server: "alpha", tool: "die" });
    const failed = await hub.tool("call", { server: "alpha", tool: "echo" });
    assert.equal(failed.isError, true);
    assert.match(failed.content[0].text, /crashed again; reconnect/);
    assert.equal((await hub.json("list_servers"))[0].status, "failed");
    await hub.json("reconnect", { server: "alpha" });
    const back = await hub.tool("call", { server: "alpha", tool: "echo" });
    assert.equal(back.content[0].text, "alpha:{}");
    assert.equal(hub.argvLog().length, 3);
  } finally { await hub.close(); }
});

test("a server that cannot start is reported failed with its error", opts, async () => {
  const hub = startHub({ servers: (d) => [fakeEntry(d, "broken", { args: ["--fail"] }),
    { name: "missing", kind: "cli", description: "m", command: { windows: ["no-such-cli-x"], linux: "no-such-cli-x" },
      args: ["mcp"], install: "get it from somewhere" }] });
  try {
    const r = await hub.tool("describe", { server: "broken" });
    assert.equal(r.isError, true);
    assert.match(r.content[0].text, /broken exited/);
    const m = await hub.tool("call", { server: "missing", tool: "x" });
    assert.equal(m.isError, true);
    assert.match(m.content[0].text, /program not found \(no-such-cli-x\); install it first: get it from somewhere/);
    const list = await hub.json("list_servers");
    assert.deepEqual(list.map((s) => s.status), ["failed", "failed"]);
    assert.equal(list[1].launch.default, null);
  } finally { await hub.close(); }
});

test("unknown servers and tools are reported as tool errors", opts, async () => {
  const hub = startHub({ servers: (d) => [fakeEntry(d, "alpha")] });
  try {
    const s = await hub.tool("call", { server: "nope", tool: "echo" });
    assert.equal(s.isError, true);
    assert.match(s.content[0].text, /unknown server 'nope' \(known: alpha\)/);
    const t = await hub.tool("call", { server: "alpha", tool: "nope" });
    assert.equal(t.isError, true);
    assert.match(t.content[0].text, /Unknown tool: nope/);
    const h = await hub.tool("nope");
    assert.equal(h.isError, true);
    assert.match(h.content[0].text, /unknown tool 'nope'/);
    const m = await hub.request("resources/list", {});
    assert.equal(m.error.code, -32601);
  } finally { await hub.close(); }
});

test("Hub overlay servers are served, a manifest name wins, and Pins reach uvx", opts, async () => {
  // A fake uvx first on PATH that runs the fake server, so the uvx argv (with its Pin) is logged.
  const setup = (dir) => {
    const bin = path.join(dir, "bin");
    fs.mkdirSync(bin);
    const script = path.join(dir, "fake-server.js");
    if (IS_WINDOWS) fs.writeFileSync(path.join(bin, "uvx.cmd"), `@"${process.execPath}" "${script}" --name pinned %*\r\n`);
    else {
      fs.writeFileSync(path.join(bin, "uvx"), `#!/bin/sh\nexec "${process.execPath}" "${script}" --name pinned "$@"\n`);
      fs.chmodSync(path.join(bin, "uvx"), 0o755);
    }
  };
  const hub = startHub({
    servers: (d) => [fakeEntry(d, "alpha"), { name: "pinned", kind: "uvx", description: "p", package: "pkg", entry: "pkg-mcp" }],
    state: (d) => ({ pins: { pinned: "1.2.3" },
      servers: [{ ...fakeEntry(d, "alpha"), description: "overlay copy" }, fakeEntry(d, "extra")] }),
    setup,
    env: (d) => ({ PATH: path.join(d, "bin") + path.delimiter + process.env.PATH }),
  });
  try {
    const list = await hub.json("list_servers");
    assert.deepEqual(list.map((s) => [s.name, s.source]), [["alpha", "manifest"], ["extra", "overlay"], ["pinned", "manifest"]]);
    assert.equal(list[0].description, "alpha server", "the manifest entry wins over an overlay one");
    assert.equal(list[2].pin, "1.2.3");
    assert.deepEqual(list[2].launch.default.slice(1), ["--from", "pkg==1.2.3", "pkg-mcp"]);
    const r = await hub.tool("call", { server: "extra", tool: "echo" });
    assert.equal(r.content[0].text, "extra:{}");
    const p = await hub.tool("call", { server: "pinned", tool: "echo" });
    assert.equal(p.content[0].text, "pinned:{}");
    assert.ok(hub.argvLog().some((l) => l.includes("--from pkg==1.2.3 pkg-mcp")), hub.argvLog().join("\n"));
  } finally { await hub.close(); }
});

// ------------------------------------------------------------------ management tools
// A fake `ai mcp` (python, run by the hub's own python): logs its argv to <dir>/manage.log,
// prints a coloured line, exits 1 for a server named "bad", and on "update" writes Pin 2.0 for
// the named server to the Hub state file (MCP_HUB_STATE), as the real one would.
const FAKE_MANAGE = `
import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
with open(os.path.join(here, "manage.log"), "a") as f:
    f.write(" ".join(args) + "\\n")
print("\\x1b[32m  [OK]\\x1b[0m ai mcp " + " ".join(args))
if "bad" in args:
    print("  [FAIL] bad: not in the MCP manifest")
    sys.exit(1)
if args[0] == "update" and "--dry-run" not in args and not args[1].startswith("-"):
    st = os.environ["MCP_HUB_STATE"]
    state = json.load(open(st)) if os.path.exists(st) else {}
    state.setdefault("pins", {})[args[1]] = "2.0"
    state.setdefault("servers", [])
    json.dump(state, open(st, "w"))
`;

const manageEnv = (d) => ({ MCP_HUB_MANAGE: path.join(d, "fake-manage.py") });
const withManage = (d) => fs.writeFileSync(path.join(d, "fake-manage.py"), FAKE_MANAGE);
const manageLog = (hub) => {
  const f = path.join(hub.dir, "manage.log");
  return fs.existsSync(f) ? fs.readFileSync(f, "utf8").split(/\r?\n/).filter(Boolean) : [];
};
const readState = (hub) => JSON.parse(fs.readFileSync(path.join(hub.dir, "state.json"), "utf8"));
const backupsOf = (hub, file) => fs.readdirSync(hub.dir).filter((f) => f.startsWith(file + ".bak.") && /\.bak\.\d{8}T\d{6}Z$/.test(f));
// A valid command entry that runs the fake server (the hub validates added entries).
const commandEntry = (d, name) => ({ name, description: name + " (this machine)", kind: "command",
  command: { windows: [process.execPath], linux: process.execPath }, args: [path.join(d, "fake-server.js"), "--name", name] });

test("every management tool refuses without confirm: true and says to ask the user", opts, async () => {
  const hub = startHub({ servers: (d) => [fakeEntry(d, "alpha")], setup: withManage, env: manageEnv,
    state: (d) => ({ pins: {}, servers: [commandEntry(d, "extra")] }) });
  try {
    const before = fs.readFileSync(path.join(hub.dir, "state.json"), "utf8");
    const calls = [["install", { server: "alpha" }], ["update", {}], ["remove", { server: "alpha", confirm: "yes" }],
      ["add", { entry: commandEntry(hub.dir, "other") }], ["adopt", { server: "extra", confirm: false }]];
    for (const [name, args] of calls) {
      const r = await hub.tool(name, args);
      assert.equal(r.isError, true, name);
      assert.match(r.content[0].text, new RegExp(`^${name} changes this machine's MCP setup: ask the user first, then call it again with confirm: true`));
    }
    assert.deepEqual(manageLog(hub), [], "ai mcp never ran");
    assert.equal(fs.readFileSync(path.join(hub.dir, "state.json"), "utf8"), before);
    assert.deepEqual(backupsOf(hub, "state.json"), []);
    assert.equal(JSON.parse(fs.readFileSync(path.join(hub.dir, "manifest.json"), "utf8")).servers.length, 1);
  } finally { await hub.close(); }
});

test("install, update and remove run ai mcp with --yes; a changed Pin restarts the server", opts, async () => {
  const hub = startHub({ servers: (d) => [fakeEntry(d, "alpha")], setup: withManage, env: manageEnv });
  try {
    const dry = await hub.json("install", { server: "alpha", dry_run: true });
    assert.equal(dry.command, "ai mcp install alpha");
    assert.equal(dry.dry_run, true);
    assert.equal(dry.exit, 0);
    assert.equal(dry.output.trim(), "[OK] ai mcp install alpha --yes --dry-run", "dry_run needs no confirm; colours are removed");
    await hub.json("install", { server: "alpha", client: "codex", confirm: true });
    assert.equal(manageLog(hub)[1], "install alpha --yes --client codex");

    assert.equal((await hub.tool("call", { server: "alpha", tool: "echo" })).content[0].text, "alpha:{}");
    const u = await hub.json("update", { server: "alpha", confirm: true });
    assert.equal(u.exit, 0);
    const list = await hub.json("list_servers");
    assert.equal(list[0].pin, "2.0");
    assert.equal(list[0].status, "stopped", "the new Pin is used from the next start");
    await hub.tool("call", { server: "alpha", tool: "echo" });
    assert.equal(hub.argvLog().length, 2, "alpha was started again");

    await hub.json("update", { confirm: true });
    assert.equal(manageLog(hub)[3], "update --yes", "update without a server: every installed one");
    const bad = await hub.tool("remove", { server: "bad", confirm: true });
    assert.equal(bad.isError, true);
    assert.equal(JSON.parse(bad.content[0].text).exit, 1);
    assert.match(JSON.parse(bad.content[0].text).output, /\[FAIL\] bad: not in the MCP manifest/);
    const opt = await hub.tool("remove", { server: "--all", confirm: true });
    assert.equal(opt.isError, true);
    assert.match(opt.content[0].text, /'--all' is not a server name/);
    assert.match((await hub.tool("remove", { confirm: true })).content[0].text, /remove needs a server name/);
    assert.equal(manageLog(hub).length, 5);
  } finally { await hub.close(); }
});

test("without MCP_HUB_MANAGE, install runs the repo's ai mcp with the hub's Python", opts, async () => {
  // HOME and CODEX_HOME are the temp dir: the real client configs are never read.
  const hub = startHub({ servers: (d) => [commandEntry(d, "gamma")],
    env: (d) => ({ HOME: d, USERPROFILE: d, CODEX_HOME: d, MCP_HUB_MANAGE: "" }) });
  try {
    const dry = await hub.json("install", { server: "gamma", dry_run: true });
    assert.equal(dry.command, "ai mcp install gamma");
    assert.equal(dry.exit, 0, dry.output);
    assert.match(dry.output, /\[SKIP\] codex config not found/, "ai mcp ran");
    assert.doesNotMatch(dry.output, /\[FAIL\]/);
  } finally { await hub.close(); }
});

test("add validates the entry and writes it to the Hub overlay, backed up; it is then served", opts, async () => {
  const hub = startHub({ servers: (d) => [fakeEntry(d, "alpha"), fakeEntry(d, "beta", { direct: true })],
    state: { pins: { alpha: "1.0" }, servers: [] } });
  try {
    const invalid = [
      [{ name: "Bad Name", description: "x", kind: "uvx", package: "p" }, /name: lowercase/],
      [{ name: "x", description: "x", kind: "pip", package: "p" }, /kind: one of uvx, npx, local, command/],
      [{ name: "x", description: "x", kind: "uvx" }, /package: the uvx package name/],
      [{ name: "x", description: "x", kind: "npx", package: "p", entry: "e" }, /entry: only for uvx/],
      [{ name: "x", description: "x", kind: "local", path: "mcp/nope/nope.py", command: "python" }, /path: mcp\/nope\/nope\.py is not in the repo/],
      [{ name: "x", description: "x", kind: "command", command: "x", color: "red" }, /unknown key 'color'/],
      [{ name: "x", description: "x", kind: "uvx", package: "p", secrets: ["K"], env: { K: "v" } }, /a secret has no value in env/],
      [{ name: "x", description: "x", kind: "uvx", package: "p", direct: true }, /a Direct server goes in the MCP manifest/],
      [{ name: "beta", description: "x", kind: "uvx", package: "p" }, /'beta' is already in the MCP manifest/],
      [{ name: "mcp-hub", description: "x", kind: "uvx", package: "p" }, /'mcp-hub' is already in the MCP manifest/],
    ];
    for (const [entry, re] of invalid) {
      const r = await hub.tool("add", { entry, confirm: true });
      assert.equal(r.isError, true, JSON.stringify(entry));
      assert.match(r.content[0].text, re);
    }
    assert.deepEqual(backupsOf(hub, "state.json"), [], "nothing written for an invalid entry");

    const entry = { ...commandEntry(hub.dir, "extra"), secrets: ["EXTRA_KEY"] };
    const r = await hub.json("add", { entry, confirm: true });
    assert.equal(r.added, "extra");
    assert.match(r.secrets, /ai mcp install mcp-hub --env NAME=<value>/);
    assert.deepEqual(readState(hub), { pins: { alpha: "1.0" }, servers: [entry] });
    const [b] = backupsOf(hub, "state.json");
    assert.deepEqual(JSON.parse(fs.readFileSync(path.join(hub.dir, b), "utf8")), { pins: { alpha: "1.0" }, servers: [] });
    const list = await hub.json("list_servers");
    assert.deepEqual(list.map((s) => [s.name, s.source]), [["alpha", "manifest"], ["extra", "overlay"]]);
    assert.equal((await hub.tool("call", { server: "extra", tool: "echo" })).content[0].text, "extra:{}");
    assert.match((await hub.tool("add", { entry, confirm: true })).content[0].text, /'extra' is already in the Hub overlay/);
    const local = await hub.json("add", { entry: { name: "loc", description: "l", kind: "local",
      path: "mcp/mcp-hub/mcp-hub.py", command: { windows: "python", linux: "python3" } }, confirm: true });
    assert.equal(local.added, "loc", "a local path is checked against the repo");
  } finally { await hub.close(); }
});

test("adopt moves an overlay server into the manifest, formatting kept, and asks for a commit", opts, async () => {
  let original;
  const hub = startHub({
    servers: (d) => [fakeEntry(d, "alpha")],
    state: (d) => ({ pins: { extra: "3.1" }, servers: [{ ...commandEntry(d, "extra"), env: { A: "1", B: "2" } }, commandEntry(d, "keep")] }),
    // The manifest in its repo format (2-space JSON, inline lists), as adopt must keep it.
    setup: (d) => {
      const alpha = fakeEntry(d, "alpha");
      original = "{\n  \"servers\": [\n    {\n      \"name\": \"alpha\",\n      \"description\": \"alpha server\",\n" +
        "      \"kind\": \"cli\",\n      \"command\": { \"windows\": [" + JSON.stringify(process.execPath) + "], \"linux\": " +
        JSON.stringify(process.execPath) + " },\n      \"args\": " + JSON.stringify(alpha.args) + "\n    }\n  ]\n}\n";
      fs.writeFileSync(path.join(d, "manifest.json"), original);
    },
  });
  try {
    assert.match((await hub.tool("adopt", { server: "nope", confirm: true })).content[0].text,
      /'nope' is not in the Hub overlay \(overlay: extra, keep\)/);
    const r = await hub.json("adopt", { server: "extra", confirm: true });
    assert.equal(r.adopted, "extra");
    assert.match(r.next, /commit it \(git add scripts\/shared\/mcp-servers\.json, git commit\)/);
    const text = fs.readFileSync(path.join(hub.dir, "manifest.json"), "utf8");
    const head = original.slice(0, original.lastIndexOf("\n  ]"));
    assert.ok(text.startsWith(head + ",\n    {\n      \"name\": \"extra\",\n"), text);
    assert.ok(text.endsWith("      \"env\": {\n        \"A\": \"1\",\n        \"B\": \"2\"\n      }\n    }\n  ]\n}\n"), text);
    assert.match(text, /\n {6}"command": \{ "windows": \[.+\], "linux": .+ \},\n/);
    assert.deepEqual(JSON.parse(text).servers.map((s) => s.name), ["alpha", "extra"]);
    assert.equal(fs.readFileSync(path.join(hub.dir, backupsOf(hub, "manifest.json")[0]), "utf8"), original);
    const st = readState(hub);
    assert.deepEqual(st.servers.map((s) => s.name), ["keep"]);
    assert.deepEqual(st.pins, { extra: "3.1" }, "the Pin stays");
    assert.equal(backupsOf(hub, "state.json").length, 1);
    const list = await hub.json("list_servers");
    assert.deepEqual(list.map((s) => [s.name, s.source]), [["alpha", "manifest"], ["extra", "manifest"], ["keep", "overlay"]]);
    assert.match((await hub.tool("adopt", { server: "extra", confirm: true })).content[0].text, /not in the Hub overlay/);
  } finally { await hub.close(); }
});
