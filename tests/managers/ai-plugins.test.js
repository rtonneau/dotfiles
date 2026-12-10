// Tests for `ai plugins install` (scripts/managers/ai/plugins.py), run through bin/ai against fake
// `claude`, `codex` and `npx` CLIs (the real ones are hidden from PATH, HOME is a temp dir), and
// for scripts/shared/plugins.json. Merged from scripts/linux/tests/install-plugins.test.js,
// scripts/windows/tests/codex-install-plugins.test.js and plugins-manifest.test.js.
// Run: node --test tests/managers/ai-plugins.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const h = require("./helpers");

test.after(h.cleanup);

const manifest = JSON.parse(fs.readFileSync(path.join(h.REPO_DIR, "scripts", "shared", "plugins.json"), "utf8"));
const forClient = (entries, client) => entries.filter((e) => e.clients === undefined || [].concat(e.clients).includes(client));
const claudePlugins = forClient(manifest.plugins, "claude").map((p) => p.id);
const claudeMarketplaces = forClient(manifest.marketplaces, "claude");
const codexPlugins = forClient(manifest.plugins, "codex").map((p) => p.id);
const codexMarketplaces = forClient(manifest.marketplaces, "codex");

const SYSTEM = h.isolatedBinDir(["claude", "codex", "npx"]);
const UNSLOP_LOCK = JSON.stringify({ skills: { unslop: { source: "theclaymethod/unslop" } } });

// clis: { claude: {marketplaces, plugins, failOn}, codex: {marketplaces, plugins, failOn, lists}, npx: true }
// codex.lists replaces the two JSON lists the fake codex prints.
function run(args, clis = {}, { skillLock = null, env = {}, sub = "install" } = {}) {
  const dir = h.tmpdir("ai-plugins-");
  const bin = path.join(dir, "bin"), home = path.join(dir, "home");
  fs.mkdirSync(home);
  fs.mkdirSync(bin);
  if (clis.claude) {
    h.fakeCli(bin, "claude", { failOn: clis.claude.failOn, outputs: {
      "plugin marketplace list --json": JSON.stringify(clis.claude.marketplaces.map((name) => ({ name }))),
      "plugin list --json": JSON.stringify(clis.claude.plugins.map((p) => (typeof p === "string" ? { id: p } : p))),
    } });
  }
  if (clis.codex) {
    h.fakeCli(bin, "codex", { failOn: clis.codex.failOn, outputs: clis.codex.lists || {
      "plugin marketplace list --json": JSON.stringify({ marketplaces: clis.codex.marketplaces.map((name) => ({ name, root: "/x" })) }),
      "plugin list --json": JSON.stringify({ installed: clis.codex.plugins.map((pluginId) => ({ pluginId, installed: true })), available: [] }),
    } });
  }
  if (clis.npx) h.fakeCli(bin, "npx");
  if (skillLock !== null) {
    fs.mkdirSync(path.join(home, ".agents"));
    fs.writeFileSync(path.join(home, ".agents", ".skill-lock.json"), skillLock);
  }
  const r = h.runManager("ai", ["plugins", sub, ...args],
    { env: { PATH: h.isolatedPath(bin, SYSTEM), HOME: home, USERPROFILE: home, ...env } });
  return { ...r, calls: h.calls(dir) };
}
// One client's steps alone: npx is there and unslop is already installed, so the skills step
// is a [SKIP] that runs nothing.
const client = (args, clis) => run(args, { ...clis, npx: true }, { skillLock: UNSLOP_LOCK });

const CLAUDE_LISTS = ["claude plugin marketplace list --json", "claude plugin list --json"];
const CODEX_LISTS = ["codex plugin marketplace list --json", "codex plugin list --json"];
const claudeAll = () => ({ marketplaces: claudeMarketplaces.map((m) => m.name), plugins: claudePlugins });
const codexAll = () => ({ marketplaces: codexMarketplaces.map((m) => m.name), plugins: codexPlugins });

// ---------------------------------------------------------------- claude
test("claude: missing claude fails with --client claude before running anything", () => {
  const r = client(["--yes", "--client", "claude"], {});
  assert.equal(r.status, 1, r.out);
  assert.match(r.out, /\[FAIL\] claude not found on PATH/);
  assert.deepEqual(r.calls, []);
});

test("claude: everything installed, only the lists are read", () => {
  const r = client(["--yes", "--client", "claude"], { claude: claudeAll() });
  assert.equal(r.status, 0, r.out);
  assert.deepEqual(r.calls, CLAUDE_LISTS);
  for (const id of claudePlugins) assert.match(r.out, new RegExp(`\\[SKIP\\] plugin ${id} already installed`));
});

test("claude: installs what is missing, migrates the old mattpocock copy", () => {
  const claude = { marketplaces: claudeMarketplaces.slice(1).map((m) => m.name),
    plugins: [...claudePlugins.slice(1), "mattpocock-skills@claude-plugins-official"] };
  const r = client(["--yes", "--client", "claude"], { claude });
  assert.equal(r.status, 0, r.out);
  assert.deepEqual(r.calls, [...CLAUDE_LISTS,
    `claude plugin marketplace add ${claudeMarketplaces[0].source}`,
    "claude plugin uninstall mattpocock-skills@claude-plugins-official",
    `claude plugin install ${claudePlugins[0]}`]);
});

test("claude: --dry-run runs nothing, --update updates every installed plugin", () => {
  const w = client(["--dry-run", "--client", "claude"], { claude: { marketplaces: [], plugins: [] } });
  assert.equal(w.status, 0, w.out);
  assert.deepEqual(w.calls, CLAUDE_LISTS);
  assert.match(w.out, /\[DRY-RUN\] would run: claude plugin install/);
  const u = run(["--update", "--client", "claude"], { claude: claudeAll(), npx: true }, { skillLock: UNSLOP_LOCK });
  assert.equal(u.status, 0, u.out);
  assert.deepEqual(u.calls, [...CLAUDE_LISTS, ...claudePlugins.map((id) => `claude plugin update ${id}`),
    "npx -y skills update unslop -g -y"]);
});

test("claude: a failing command exits 1 and the others still run", () => {
  const r = client(["--yes", "--client", "claude"], { claude: { marketplaces: [], plugins: [], failOn: "plugin marketplace add" } });
  assert.equal(r.status, 1, r.out);
  assert.equal(r.calls.filter((c) => c.startsWith("claude plugin install ")).length, claudePlugins.length);
  assert.match(r.out, /\[FAIL\] claude plugin marketplace add/);
});

test("claude: a list that cannot be read stops that client with a FAIL", () => {
  const r = client(["--yes", "--client", "claude"], { claude: { marketplaces: [], plugins: [], failOn: "plugin list" } });
  assert.equal(r.status, 1, r.out);
  assert.match(r.out, /\[FAIL\] could not read 'claude plugin list --json'/);
  assert.deepEqual(r.calls, CLAUDE_LISTS);
});

// ---------------------------------------------------------------- codex
test("codex: missing codex is a SKIP with --client all and a FAIL with --client codex", () => {
  const r = client(["--yes"], { claude: claudeAll() });
  assert.equal(r.status, 0, r.out);
  assert.match(r.out, /\[SKIP\] codex not found on PATH/);
  const req = client(["--yes", "--client", "codex"], {});
  assert.equal(req.status, 1, req.out);
  assert.match(req.out, /\[FAIL\] codex not found on PATH\. Install Codex/);
});

test("codex: everything installed, every plugin is skipped", () => {
  for (const flags of [["--yes"], ["--dry-run"]]) {
    const r = client([...flags, "--client", "codex"], { codex: codexAll() });
    assert.equal(r.status, 0, r.out);
    assert.deepEqual(r.calls, CODEX_LISTS);
    for (const id of codexPlugins) assert.match(r.out, new RegExp(`\\[SKIP\\] plugin ${id} already installed`));
  }
});

test("codex: missing marketplace and plugin are added; --dry-run runs nothing", () => {
  const codex = { marketplaces: codexMarketplaces.slice(1).map((m) => m.name), plugins: codexPlugins.slice(1) };
  const r = client(["--yes", "--client", "codex"], { codex });
  assert.equal(r.status, 0, r.out);
  assert.deepEqual(r.calls, [...CODEX_LISTS, `codex plugin marketplace add ${codexMarketplaces[0].source}`, `codex plugin add ${codexPlugins[0]}`]);
  const w = client(["--dry-run", "--client", "codex"], { codex });
  assert.equal(w.status, 0, w.out);
  assert.deepEqual(w.calls, CODEX_LISTS);
  assert.match(w.out, /\[DRY-RUN\] would run: codex plugin add/);
});

test("codex: --update upgrades the marketplaces and says plugins are not re-added", () => {
  const r = client(["--update", "--client", "codex"], { codex: codexAll() });
  assert.equal(r.status, 0, r.out);
  assert.deepEqual(r.calls.filter((c) => !c.startsWith("npx")),
    [...CODEX_LISTS, ...codexMarketplaces.map((m) => `codex plugin marketplace upgrade ${m.name}`)]);
  assert.match(r.out, /\[WARN\] installed plugins were not re-added/);
});

test("codex: a failing command exits 1 and the others still run", () => {
  const r = client(["--yes", "--client", "codex"], { codex: { marketplaces: [], plugins: [], failOn: "plugin marketplace add" } });
  assert.equal(r.status, 1, r.out);
  assert.equal(r.calls.filter((c) => c.startsWith("codex plugin add ")).length, codexPlugins.length);
  assert.match(r.out, /\[FAIL\] codex plugin marketplace add/);
});

test("codex: only plugins with installed: true count; marketplace names come from the list", () => {
  // Was the Get-InstalledPluginIds / Get-MarketplaceNames pwsh tests.
  const lists = {
    "plugin marketplace list --json": JSON.stringify({ marketplaces: codexMarketplaces.map((m) =>
      ({ name: m.name, root: "C:\\x", marketplaceSource: { sourceType: "git" } })) }),
    "plugin list --json": JSON.stringify({
      installed: [
        ...codexPlugins.slice(1).map((pluginId) => ({ pluginId, installed: true, enabled: false })),
        { pluginId: codexPlugins[0], installed: false, enabled: false },
      ],
      available: [{ pluginId: "superpowers@superpowers-marketplace", installed: false }],
    }),
  };
  const r = client(["--yes", "--client", "codex"], { codex: { lists } });
  assert.equal(r.status, 0, r.out);
  assert.deepEqual(r.calls, [...CODEX_LISTS, `codex plugin add ${codexPlugins[0]}`]);
  const bad = client(["--yes", "--client", "codex"], { codex: { lists: { "plugin marketplace list --json": "[1]", "plugin list --json": "{}" } } });
  assert.equal(bad.status, 1, bad.out);
  assert.match(bad.out, /\[FAIL\] could not parse the codex plugin lists/);
});

// ---------------------------------------------------------------- both clients and unslop
test("install: runs both clients and installs unslop", () => {
  const r = run(["--yes"], { claude: claudeAll(), codex: codexAll(), npx: true });
  assert.equal(r.status, 0, r.out);
  assert.deepEqual(r.calls, [...CLAUDE_LISTS, ...CODEX_LISTS, "npx -y skills add theclaymethod/unslop -g -y"]);
});

test("install: --client all skips a missing CLI; a named client fails", () => {
  const all = run(["--yes"], { claude: claudeAll(), npx: true });
  assert.equal(all.status, 0, all.out);
  assert.match(all.out, /\[SKIP\] codex not found on PATH/);
  const named = run(["--yes", "--client", "codex"], { npx: true });
  assert.equal(named.status, 1, named.out);
  assert.match(named.out, /\[FAIL\] codex not found on PATH/);
});

test("install: unslop in the skill lock is skipped, --update updates it", () => {
  const s = run(["--yes", "--client", "claude"], { claude: claudeAll(), npx: true }, { skillLock: UNSLOP_LOCK });
  assert.equal(s.status, 0, s.out);
  assert.match(s.out, /\[SKIP\] skill unslop already installed/);
  assert.ok(!s.calls.some((c) => c.startsWith("npx")));
  const u = run(["--update", "--client", "claude"], { claude: claudeAll(), npx: true }, { skillLock: UNSLOP_LOCK });
  assert.ok(u.calls.includes("npx -y skills update unslop -g -y"), u.out);
});

test("install: a skill lock that does not parse is a WARN and unslop is installed", () => {
  const r = run(["--yes", "--client", "claude"], { claude: claudeAll(), npx: true }, { skillLock: "{not json" });
  assert.equal(r.status, 0, r.out);
  assert.match(r.out, /\[WARN\] could not parse .*\.skill-lock\.json/);
  assert.ok(r.calls.includes("npx -y skills add theclaymethod/unslop -g -y"), r.out);
});

test("install: missing npx fails only the unslop step; bad --client is a usage error", () => {
  const r = run(["--yes", "--client", "claude"], { claude: claudeAll() });
  assert.equal(r.status, 1, r.out);
  assert.match(r.out, /\[FAIL\] npx not found/);
  assert.deepEqual(r.calls, CLAUDE_LISTS);
  assert.equal(run(["--client", "gemini"]).status, 2);
  assert.equal(h.runManager("ai", ["plugins", "install", "--cli", "x"]).status, 2, "abbreviations are refused");
});

// ---------------------------------------------------------------- install <plugin>
const SP = "superpowers@superpowers-marketplace";
const SP_SOURCE = manifest.marketplaces.find((m) => m.name === "superpowers-marketplace").source;

test("install <plugin>: installs only that plugin, no unslop", () => {
  const r = run([SP, "--client", "claude"], { claude: { marketplaces: ["superpowers-marketplace"], plugins: [] }, npx: true });
  assert.equal(r.status, 0, r.out);
  assert.deepEqual(r.calls, [...CLAUDE_LISTS, `claude plugin install ${SP}`]);
  const d = run([SP], { claude: { marketplaces: ["superpowers-marketplace"], plugins: [] }, npx: true });
  assert.equal(d.status, 0, d.out);
  assert.deepEqual(d.calls, [...CLAUDE_LISTS, `claude plugin install ${SP}`], "--client defaults to claude");
});

test("install <plugin>: adds a manifest marketplace first; an unknown one is a FAIL", () => {
  const r = run([SP], { claude: { marketplaces: [], plugins: [] } });
  assert.equal(r.status, 0, r.out);
  assert.deepEqual(r.calls, [...CLAUDE_LISTS, `claude plugin marketplace add ${SP_SOURCE}`, `claude plugin install ${SP}`]);
  const u = run(["foo@nowhere"], { claude: { marketplaces: [], plugins: [] } });
  assert.equal(u.status, 1, u.out);
  assert.match(u.out, /\[FAIL\] marketplace nowhere .*claude plugin marketplace add/);
  assert.deepEqual(u.calls, CLAUDE_LISTS);
  const b = run(["superpowers"], { claude: { marketplaces: [], plugins: [] } });
  assert.equal(b.status, 0, b.out);
  assert.deepEqual(b.calls, [...CLAUDE_LISTS, "claude plugin install superpowers"], "a bare name is passed through");
});

test("install <plugin>: installed is a SKIP, --update updates; --dry-run runs nothing", () => {
  const claude = { marketplaces: ["superpowers-marketplace"], plugins: [SP] };
  const s = run([SP, "--yes"], { claude });
  assert.equal(s.status, 0, s.out);
  assert.match(s.out, new RegExp(`\\[SKIP\\] plugin ${SP} already installed`));
  assert.deepEqual(s.calls, CLAUDE_LISTS);
  const u = run([SP, "--update"], { claude });
  assert.equal(u.status, 0, u.out);
  assert.deepEqual(u.calls, [...CLAUDE_LISTS, `claude plugin update ${SP}`]);
  const w = run([SP, "--dry-run"], { claude: { marketplaces: [], plugins: [] } });
  assert.equal(w.status, 0, w.out);
  assert.deepEqual(w.calls, CLAUDE_LISTS);
  assert.match(w.out, /\[DRY-RUN\] would run: claude plugin marketplace add/);
  assert.match(w.out, /\[DRY-RUN\] would run: claude plugin install/);
});

test("install <plugin>: --client codex or all is a usage error; missing claude is a FAIL", () => {
  for (const c of ["codex", "all"]) assert.equal(run([SP, "--client", c], { claude: claudeAll() }).status, 2);
  const m = run([SP], {});
  assert.equal(m.status, 1, m.out);
  assert.match(m.out, /\[FAIL\] claude not found on PATH/);
});

// ---------------------------------------------------------------- update <plugin_name>
const upd = (args, clis) => run(args, clis, { sub: "update" });

test("update <plugin_name>: a bare name or a full id updates the installed plugin", () => {
  const claude = { marketplaces: [], plugins: [SP, "bumps@bumps"] };
  for (const name of ["superpowers", SP]) {
    const r = upd([name, "--client", "claude"], { claude });
    assert.equal(r.status, 0, r.out);
    assert.deepEqual(r.calls, [...CLAUDE_LISTS, `claude plugin update ${SP}`]);
  }
  const w = upd(["superpowers", "--dry-run"], { claude });
  assert.equal(w.status, 0, w.out);
  assert.deepEqual(w.calls, CLAUDE_LISTS);
  assert.match(w.out, /\[DRY-RUN\] would run: claude plugin update superpowers@superpowers-marketplace/);
});

test("update <plugin_name>: not installed or ambiguous is a FAIL", () => {
  const n = upd(["superpowers"], { claude: { marketplaces: [], plugins: ["bumps@bumps"] } });
  assert.equal(n.status, 1, n.out);
  assert.match(n.out, /\[FAIL\] plugin superpowers is not installed/);
  assert.deepEqual(n.calls, CLAUDE_LISTS);
  const s = upd(["superpowers"], { claude: { marketplaces: [], plugins: [SP, { id: "superpowers@synced", scope: "synced" }] } });
  assert.equal(s.status, 0, s.out);
  assert.deepEqual(s.calls, [...CLAUDE_LISTS, `claude plugin update ${SP}`], "a claude.ai synced entry is not installed");
  const a = upd(["superpowers"], { claude: { marketplaces: [], plugins: [SP, "superpowers@other"] } });
  assert.equal(a.status, 1, a.out);
  assert.match(a.out, /\[FAIL\] plugin superpowers matches several installed plugins: superpowers@other, superpowers@superpowers-marketplace/);
  assert.deepEqual(a.calls, CLAUDE_LISTS);
});

test("update <plugin_name>: no name, --client codex or all is a usage error", () => {
  const claude = { marketplaces: [], plugins: [SP] };
  assert.equal(upd([], { claude }).status, 2);
  for (const c of ["codex", "all"]) assert.equal(upd(["superpowers", "--client", c], { claude }).status, 2);
  assert.equal(upd(["superpowers", "--cli", "claude"], { claude }).status, 2, "abbreviations are refused");
});

test("aliases: update and install resolve a manifest alias to the full id", () => {
  const GPS = "grill-plan-ship@grill-plan-ship";
  const u = upd(["gps"], { claude: { marketplaces: [], plugins: [GPS] } });
  assert.equal(u.status, 0, u.out);
  assert.deepEqual(u.calls, [...CLAUDE_LISTS, `claude plugin update ${GPS}`]);
  const n = upd(["gps"], { claude: { marketplaces: [], plugins: [] } });
  assert.equal(n.status, 1, n.out);
  assert.match(n.out, new RegExp(`\\[FAIL\\] plugin ${GPS} is not installed`));
  const i = run(["sp"], { claude: { marketplaces: ["superpowers-marketplace"], plugins: [] } });
  assert.equal(i.status, 0, i.out);
  assert.deepEqual(i.calls, [...CLAUDE_LISTS, `claude plugin install ${SP}`]);
});

test("aliases: a duplicate alias or one equal to a plugin name is a FAIL", () => {
  const dir = h.tmpdir("plugins-alias-");
  const claude = { marketplaces: [], plugins: [] };
  for (const [plugins, re] of [
    [[{ id: "a@m", alias: "x" }, { id: "b@m", alias: "x" }], /alias x is used by a@m and b@m/],
    [[{ id: "a@m", alias: "b" }, { id: "b@m" }], /alias b is also the plugin name of b@m/],
  ]) {
    const file = path.join(dir, "plugins.json");
    fs.writeFileSync(file, JSON.stringify({ marketplaces: [{ name: "m", source: "o/m" }], plugins }));
    const r = run(["x"], { claude }, { sub: "update", env: { AI_PLUGINS_MANIFEST: file } });
    assert.equal(r.status, 1, r.out);
    assert.match(r.out, re);
    assert.deepEqual(r.calls, []);
  }
});

// ---------------------------------------------------------------- the manifest
const CLIENTS = ["claude", "codex"];
const clientsOk = (e) => e.clients === undefined || (Array.isArray(e.clients) && e.clients.length > 0 && e.clients.every((c) => CLIENTS.includes(c)));

test("manifest shape", () => {
  assert.ok(Array.isArray(manifest.marketplaces) && manifest.marketplaces.length > 0);
  assert.ok(Array.isArray(manifest.plugins) && manifest.plugins.length > 0);
  for (const m of manifest.marketplaces) {
    assert.equal(typeof m.name, "string");
    assert.equal(typeof m.source, "string");
    assert.ok(clientsOk(m), `bad clients on marketplace ${m.name}`);
  }
  for (const p of manifest.plugins) {
    assert.match(p.id, /^[^@\s]+@[^@\s]+$/);
    assert.ok(clientsOk(p), `bad clients on plugin ${p.id}`);
  }
});

test("manifest content", () => {
  assert.equal(manifest.marketplaces.length, 7);
  const ids = manifest.plugins.map((p) => p.id);
  assert.ok(ids.includes("rust-analyzer-lsp@claude-plugins-official"));
  assert.ok(!JSON.stringify(manifest).includes("claude-hud"));
  const names = manifest.marketplaces.map((m) => m.name);
  for (const id of ids) assert.ok(names.includes(id.split("@")[1]), `${id}: unknown marketplace`);
});

test("clients filtering rule (JS)", () => {
  const e = [{ id: "a" }, { id: "b", clients: ["codex"] }, { id: "c", clients: ["claude"] }, { id: "d", clients: ["claude", "codex"] }];
  assert.deepEqual(forClient(e, "claude").map((x) => x.id), ["a", "c", "d"]);
  assert.deepEqual(forClient(e, "codex").map((x) => x.id), ["a", "b", "d"]);
});

test("ai plugins install follows the same clients rule", () => {
  // Was the Select-ForClient pwsh tests: the manifest is read by one implementation now.
  const dir = h.tmpdir("plugins-manifest-");
  const file = path.join(dir, "plugins.json");
  fs.writeFileSync(file, JSON.stringify({
    marketplaces: [{ name: "m", source: "o/m" }, { name: "x", source: "o/x", clients: ["codex"] }],
    plugins: [{ id: "a@m" }, { id: "b@m", clients: ["codex"] }, { id: "c@m", clients: ["claude"] }, { id: "d@m", clients: ["claude", "codex"] }],
  }));
  const empty = { marketplaces: [], plugins: [] };
  const opts = { skillLock: UNSLOP_LOCK, env: { AI_PLUGINS_MANIFEST: file } };
  const c = run(["--yes"], { claude: empty, codex: empty, npx: true }, opts);
  assert.equal(c.status, 0, c.out);
  assert.deepEqual(c.calls, [...CLAUDE_LISTS, "claude plugin marketplace add o/m",
    "claude plugin install a@m", "claude plugin install c@m", "claude plugin install d@m",
    ...CODEX_LISTS, "codex plugin marketplace add o/m", "codex plugin marketplace add o/x",
    "codex plugin add a@m", "codex plugin add b@m", "codex plugin add d@m"]);
});
