// Tests for `homerepo find` (scripts/managers/homerepo.py), run through bin/homerepo; merges the
// Linux and Windows proj-find tests. Run: node --test tests/managers/proj-find.test.js
// Each test builds a fake DEV_DIR, overrides file and cache dir in os.tmpdir().
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { BASH, BIN_DIR, tmpdir, cleanup } = require("./helpers");
const { spawnSync } = require("child_process");

const HOMEREPO = path.join(BIN_DIR, "homerepo");
const fwd = (p) => p.replace(/\\/g, "/");
test.after(cleanup);

// <root>/dev/{A/alpha, B/alpha, B/deep/x/beta, skip/gamma, alpha/inner(nested)}, <root>/<home dir>/extra
// `aliases` ({alias: target}) become rows of the Aliases table of the sandbox store (PROJ_STORE).
function sandbox({ aliases = {}, ...config } = {}) {
  const root = tmpdir("proj-find-");
  const dev = path.join(root, "dev"), home = path.join(root, "home");
  for (const r of ["A/alpha", "B/alpha", "B/deep/x/beta", "skip/gamma", "A/alpha/sub/inner", "home-unused"])
    fs.mkdirSync(path.join(dev, r, ".git"), { recursive: true });
  fs.mkdirSync(path.join(home, "extra", ".git"), { recursive: true });
  const cfg = path.join(root, "projects.json");
  fs.writeFileSync(cfg, JSON.stringify({ depth: 4, extra: ["~/extra"], ignore: ["skip"], ...config }));
  const store = path.join(root, "store.md");
  writeAliases(store, aliases);
  return { root, dev, home, cfg, store, cache: path.join(root, "cache") };
}

const ALIAS_TABLE = "| Alias | Project |\n| --- | --- |\n";
function writeAliases(store, aliases, head = "") {
  fs.writeFileSync(store, head + "## Aliases\n\n" + ALIAS_TABLE
    + Object.entries(aliases).map(([a, t]) => `| ${a} | \`${t}\` |\n`).join(""));
}

// HOME and PROJ_HOME both point at the sandbox home (Windows ignores HOME for ~).
function env(sb, extra = {}) {
  return { ...process.env, DEV_DIR: sb.dev, HOME: sb.home, PROJ_HOME: sb.home, PROJ_CONFIG: sb.cfg, PROJ_CACHE_DIR: sb.cache,
    PROJ_HOST: "TestBox", PROJ_USER: "tester", PROJ_STORE: sb.store, ...extra };
}

function run(sb, args, extra = {}) {
  const r = spawnSync(BASH, [HOMEREPO, "find", ...args], { encoding: "utf8", env: env(sb, extra) });
  assert.equal(r.error, undefined, String(r.error));
  return { status: r.status, out: fwd(r.stdout.trim()), err: r.stderr };
}

test("unique name resolves to its path and writes the host cache", () => {
  const sb = sandbox();
  const r = run(sb, ["beta"]);
  assert.equal(r.status, 0, r.err);
  assert.equal(r.out, fwd(path.join(sb.dev, "B/deep/x/beta")));
  const cache = JSON.parse(fs.readFileSync(path.join(sb.cache, "testbox.json"), "utf8"));
  assert.ok(cache.projects.some((p) => p.path === "${DEV_DIR}/B/deep/x/beta"));
});

test("extra folder from overrides resolves via ~", () => {
  const sb = sandbox();
  assert.equal(run(sb, ["extra"]).out, fwd(path.join(sb.home, "extra")));
});

test("ambiguous name fails listing candidates; parent/name disambiguates", () => {
  const sb = sandbox();
  const r = run(sb, ["alpha"]);
  assert.equal(r.status, 1);
  assert.match(r.err, /ambiguous/);
  assert.match(fwd(r.err), /A\/alpha/);
  assert.match(fwd(r.err), /B\/alpha/);
  assert.equal(run(sb, ["B/alpha"]).out, fwd(path.join(sb.dev, "B/alpha")));
});

test("alias wins over scanned names", () => {
  const sb = sandbox({ aliases: { alpha: "${DEV_DIR}/A/alpha" } });
  assert.equal(run(sb, ["alpha"]).out, fwd(path.join(sb.dev, "A/alpha")));
});

test("alias to a project name or parent/name resolves through the repos", () => {
  const sb = sandbox({ aliases: { b: "beta", ba: "B/alpha", ex: "extra" } });
  assert.equal(run(sb, ["b"]).out, fwd(path.join(sb.dev, "B/deep/x/beta")));
  assert.equal(run(sb, ["ba"]).out, fwd(path.join(sb.dev, "B/alpha")));
  assert.equal(run(sb, ["ex"]).out, fwd(path.join(sb.home, "extra")));
});

test("alias to a path still works (~ and absolute)", () => {
  const sb = sandbox();
  const abs = fwd(path.join(sb.dev, "A/alpha"));
  writeAliases(sb.store, { h: "~/extra", abs });
  assert.equal(run(sb, ["h"]).out, fwd(path.join(sb.home, "extra")));
  assert.equal(run(sb, ["abs"]).out, abs);
});

test("alias with an unknown or ambiguous target fails naming the alias", () => {
  const sb = sandbox({ aliases: { nope: "missing", amb: "alpha", chain: "b", b: "beta" } });
  let r = run(sb, ["nope"]);
  assert.equal(r.status, 1);
  assert.match(r.err, /alias 'nope' -> 'missing': no project named 'missing'/);
  r = run(sb, ["amb"]);
  assert.equal(r.status, 1);
  assert.match(r.err, /alias 'amb' -> 'alpha' is ambiguous/);
  // Aliases never chain: 'chain' -> 'b' looks for a repo named b.
  assert.equal(run(sb, ["chain"]).status, 1);
});

test("--list shows resolved aliases and skips unresolved ones", () => {
  const sb = sandbox({ aliases: { b: "beta", nope: "missing" } });
  const r = run(sb, ["--list"]);
  assert.equal(r.status, 0, r.err);
  const lines = r.out.split(/\r?\n/);
  assert.ok(lines.includes(`b\t${fwd(path.join(sb.dev, "B/deep/x/beta"))}`));
  assert.ok(!lines.some((l) => l.startsWith("nope\t")));
});

test("an aliases key in PROJ_CONFIG is ignored", () => {
  const sb = sandbox({ aliases: { store: "beta" } });
  fs.writeFileSync(sb.cfg, JSON.stringify({ depth: 4, extra: ["~/extra"], ignore: ["skip"], aliases: { cfg: "beta" } }));
  assert.equal(run(sb, ["cfg"]).status, 1);
  assert.equal(run(sb, ["store"]).out, fwd(path.join(sb.dev, "B/deep/x/beta")));
  assert.ok(!run(sb, ["--list"]).out.split(/\r?\n/).some((l) => l.startsWith("cfg\t")));
});

test("ignored folders and nested repos are not projects; unknown fails", () => {
  const sb = sandbox();
  assert.equal(run(sb, ["gamma"]).status, 1);
  const r = run(sb, ["inner"]);
  assert.equal(r.status, 1);
  assert.match(r.err, /no project named 'inner'/);
});

test("cache is reused until --refresh", () => {
  const sb = sandbox();
  run(sb, ["beta"]);
  fs.mkdirSync(path.join(sb.dev, "C/delta/.git"), { recursive: true });
  assert.equal(run(sb, ["delta"]).status, 1);
  assert.equal(run(sb, ["--refresh", "delta"]).status, 0);
});

test("--list prints name<TAB>path lines", () => {
  const sb = sandbox();
  const lines = run(sb, ["--list"]).out.split(/\r?\n/);
  assert.ok(lines.includes(`beta\t${fwd(path.join(sb.dev, "B/deep/x/beta"))}`));
  assert.ok(lines.some((l) => l.startsWith("extra\t")));
});

const TABLE = "| Path | What it is | Instructions |\n| --- | --- | --- |\n";

test("rows of the HOMEREPO table are projects, repo or not; rows with a missing folder are skipped", () => {
  const sb = sandbox();
  fs.mkdirSync(path.join(sb.home, "plain", "sub"), { recursive: true });
  const store = path.join(sb.root, "AGENTS.md");
  fs.writeFileSync(store, "# H\n\n" + TABLE + "| `~/plain/sub` | not a repo | none |\n| `~/gone` | x | none |\n| `${DEV_DIR}/A/alpha` | dup | none |\n\nText\n");
  const env = { PROJ_STORE: store };
  assert.equal(run(sb, ["sub"], env).out, fwd(path.join(sb.home, "plain", "sub")));
  assert.equal(run(sb, ["gone"], env).status, 1);
  const lines = run(sb, ["--list"], env).out.split(/\r?\n/);
  assert.equal(lines.filter((l) => l.startsWith(`alpha\t${fwd(path.join(sb.dev, "A/alpha"))}`)).length, 1);
});

test("the table is found in homerepo/<host>-<user>/ of the overlay (DOTFILES_PRIVATE) by default", () => {
  const sb = sandbox();
  fs.mkdirSync(path.join(sb.home, "viastore"), { recursive: true });
  const overlay = path.join(sb.root, "overlay");
  fs.mkdirSync(path.join(overlay, "homerepo", "testbox-tester"), { recursive: true });
  fs.writeFileSync(path.join(overlay, "homerepo", "testbox-tester", "AGENTS.md"), TABLE + "| `~/viastore` | d | none |\n");
  const e = env(sb, { DOTFILES_PRIVATE: overlay });
  delete e.PROJ_STORE;
  const r = spawnSync(BASH, [HOMEREPO, "find", "viastore"], { encoding: "utf8", env: e });
  assert.equal(r.status, 0, r.stderr);
  assert.equal(fwd(r.stdout.trim()), fwd(path.join(sb.home, "viastore")));
});

test("missing overlay: the table is skipped silently; the DEV_DIR scan and projects.json still answer (no store, so no aliases)", () => {
  const sb = sandbox();
  const e = env(sb, { DOTFILES_PRIVATE: path.join(sb.root, "no-overlay") });
  delete e.PROJ_STORE;
  const find = (...args) => spawnSync(BASH, [HOMEREPO, "find", ...args], { encoding: "utf8", env: e });
  const scan = find("B/deep/x/beta");   // found by the DEV_DIR scan
  assert.equal(scan.status, 0, scan.stderr);
  assert.equal(fwd(scan.stdout.trim()), fwd(path.join(sb.dev, "B/deep/x/beta")));
  assert.equal(scan.stderr, "");
  const extra = find("extra");   // the "extra" folder of projects.json
  assert.equal(extra.status, 0, extra.stderr);
  assert.equal(fwd(extra.stdout.trim()), fwd(path.join(sb.home, "extra")));
  assert.equal(find("--list").status, 0);
  assert.ok(!fs.existsSync(path.join(sb.root, "no-overlay")));
});

test("unset DEV_DIR: no scan, no cache; extra, aliases and the table still resolve", () => {
  const sb = sandbox();
  fs.mkdirSync(path.join(sb.home, "tbl"), { recursive: true });
  const store = path.join(sb.root, "AGENTS.md");
  writeAliases(store, { x: "${DEV_DIR}/A/alpha", e: "~/extra" },
    TABLE + "| `~/tbl` | d | none |\n| `${DEV_DIR}/A/alpha` | d | none |\n\n");
  const env = { DEV_DIR: "", PROJ_STORE: store };
  assert.equal(run(sb, ["tbl"], env).out, fwd(path.join(sb.home, "tbl")));
  assert.equal(run(sb, ["extra"], env).status, 0);
  assert.equal(run(sb, ["e"], env).out, fwd(path.join(sb.home, "extra")));
  const x = run(sb, ["x"], env);
  assert.equal(x.status, 1);
  assert.match(x.err, /needs DEV_DIR/);
  const r = run(sb, ["beta"], env);
  assert.equal(r.status, 1);
  assert.match(r.err, /no project named 'beta'.*DEV_DIR is not set/);
  assert.ok(!fs.existsSync(sb.cache), "no cache without a scan");
  assert.ok(!run(sb, ["--list"], env).out.includes("beta"));
});

test("options: unknown or abbreviated options are refused with exit 2; no name fails with usage", () => {
  const sb = sandbox();
  assert.equal(run(sb, ["--lis"]).status, 2);
  assert.equal(run(sb, ["--nope"]).status, 2);
  const r = run(sb, []);
  assert.equal(r.status, 1);
  assert.match(r.err, /usage: homerepo find/);
});

test("paths are printed with this OS's separator", () => {
  const sb = sandbox();
  const out = spawnSync(BASH, [HOMEREPO, "find", "beta"], { encoding: "utf8", env: env(sb) }).stdout.trim();
  assert.equal(out, path.join(sb.dev, "B", "deep", "x", "beta"));
});
