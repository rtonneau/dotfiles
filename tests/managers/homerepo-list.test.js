// Tests for `homerepo list` (scripts/managers/homerepo.py), run through bin/homerepo.
// Run: node --test tests/managers/homerepo-list.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { BASH, BIN_DIR, tmpdir, cleanup } = require("./helpers");
const { spawnSync } = require("child_process");

const HOMEREPO = path.join(BIN_DIR, "homerepo");
const fwd = (p) => p.replace(/\\/g, "/");
test.after(cleanup);

// A store folder (AGENTS.md) whose table lists <root>/dev/{alpha,beta} and a missing folder.
function sandbox() {
  const root = tmpdir("homerepo-list-");
  const dev = path.join(root, "dev"), home = path.join(root, "home"), store = path.join(root, "store");
  for (const r of ["alpha", "beta"]) fs.mkdirSync(path.join(dev, r, ".git"), { recursive: true });
  fs.mkdirSync(home, { recursive: true });
  fs.mkdirSync(store, { recursive: true });
  fs.writeFileSync(path.join(store, "AGENTS.md"), [
    "| Path | What it is | Instructions | GitHub |", "| --- | --- | --- | --- |",
    `| \`${fwd(path.join(dev, "alpha"))}\` | a | x | https://github.com/own/alpha |`,
    `| \`${fwd(path.join(dev, "beta"))}\` | b | x | |`,
    `| \`${fwd(path.join(dev, "gone"))}\` | c | x | |`, "",
    "| Alias | Project |", "| --- | --- |", "| a1 | `alpha` |", "| a2 | `alpha` |", "| b | `beta` |", ""].join("\n"));
  return { root, dev, home, store, cache: path.join(root, "cache") };
}

function run(sb, args, extra = {}) {
  const env = { ...process.env, DEV_DIR: sb.dev, HOME: sb.home, PROJ_HOME: sb.home, PROJ_CACHE_DIR: sb.cache,
    PROJ_CONFIG: path.join(sb.root, "none.json"), PROJ_HOST: "TestBox", PROJ_USER: "tester",
    DOTFILES_PRIVATE: path.join(sb.root, "no-overlay"), ...extra };
  const r = spawnSync(BASH, [HOMEREPO, "list", ...args], { encoding: "utf8", env });
  assert.equal(r.error, undefined, String(r.error));
  return { status: r.status, lines: fwd(r.stdout).split("\n").filter(Boolean), err: r.stderr };
}

test("list prints every row with its aliases and marks a missing folder", () => {
  const sb = sandbox();
  const r = run(sb, ["--store", sb.store]);
  assert.equal(r.status, 0, r.err);
  const d = fwd(sb.dev);
  assert.deepEqual(r.lines, [`alpha\t${d}/alpha\ta1,a2\thttps://github.com/own/alpha`, `beta\t${d}/beta\tb\t`,
    `gone\t${d}/gone\t\t\t(missing)`]);
});

test("a 3-column table still lists, with an empty GitHub field", () => {
  const sb = sandbox();
  const agents = path.join(sb.store, "AGENTS.md");
  const old = fs.readFileSync(agents, "utf8").split("\n").map((l) => (l.startsWith("| Path") ? "| Path | What it is | Instructions |"
    : l.startsWith("| --- | --- | --- | ---") ? "| --- | --- | --- |"
    : l.startsWith("| `") && l.includes(" | x | ") ? l.replace(/ [^|]*\|$/, "") : l));
  fs.writeFileSync(agents, old.join("\n"));
  const r = run(sb, ["--store", sb.store]);
  assert.equal(r.status, 0, r.err);
  assert.equal(r.lines[0], `alpha\t${fwd(sb.dev)}/alpha\ta1,a2\t`);
  assert.equal(run(sb, ["a1", "--store", sb.store], { MANAGER_ASSUME_TTY: "1", NO_COLOR: "1" }).lines.pop(), "github:  -");
});

test("list <alias> prints the path then its aliases", () => {
  const sb = sandbox();
  const r = run(sb, ["a2", "--store", sb.store]);
  assert.equal(r.status, 0, r.err);
  assert.deepEqual(r.lines, [`${fwd(sb.dev)}/alpha`, "a1", "a2"]);
});

test("list <path> accepts a folder path", () => {
  const sb = sandbox();
  const r = run(sb, [path.join(sb.dev, "beta"), "--store", sb.store]);
  assert.deepEqual(r.lines, [`${fwd(sb.dev)}/beta`, "b"]);
});

test("list of an unknown name exits 1", () => {
  const sb = sandbox();
  const r = run(sb, ["nope", "--store", sb.store]);
  assert.equal(r.status, 1);
  assert.match(r.err, /no project named 'nope'/);
});

test("list without the overlay prints nothing", () => {
  const r = run(sandbox(), []);
  assert.equal(r.status, 0, r.err);
  assert.deepEqual(r.lines, []);
});

test("list of a ${DEV_DIR} path without DEV_DIR exits 1 with a message", () => {
  const sb = sandbox();
  const r = run(sb, ["${DEV_DIR}/alpha", "--store", sb.store], { DEV_DIR: "" });
  assert.equal(r.status, 1);
  assert.match(r.err, /homerepo list: .*DEV_DIR/);
});

// Pretty output: forced with MANAGER_ASSUME_TTY=1 (stdout is a pipe here), colors off with NO_COLOR.
const PRETTY = { MANAGER_ASSUME_TTY: "1", NO_COLOR: "1" };

test("pretty list prints a header and aligned columns", () => {
  const sb = sandbox();
  const r = run(sb, ["--store", sb.store], PRETTY);
  assert.equal(r.status, 0, r.err);
  const d = fwd(sb.dev), w = `${d}/alpha`.length;
  const pad = (s, n) => s + " ".repeat(n - s.length);
  assert.deepEqual(r.lines, [
    `NAME   ${pad("PATH", w)}  ${pad("ALIASES", 7)}  GITHUB`,
    `alpha  ${d}/alpha  ${pad("a1, a2", 7)}  https://github.com/own/alpha`,
    `beta   ${pad(`${d}/beta`, w)}  b`,
    `gone   ${pad(`${d}/gone`, w)}  ${" ".repeat(7)}  ${" ".repeat(28)}  (missing)`,
  ]);
});

test("pretty list <project> prints labeled fields", () => {
  const sb = sandbox();
  const r = run(sb, ["a1", "--store", sb.store], PRETTY);
  assert.equal(r.status, 0, r.err);
  assert.deepEqual(r.lines, ["name:    alpha", `path:    ${fwd(sb.dev)}/alpha`, "aliases: a1, a2", "github:  https://github.com/own/alpha"]);
});

test("pretty list colors the header unless NO_COLOR", () => {
  const sb = sandbox();
  const r = run(sb, ["--store", sb.store], { MANAGER_ASSUME_TTY: "1", NO_COLOR: "" });
  assert.match(r.lines[0], /^\x1b\[1mNAME\x1b\[0m/);
  assert.match(r.lines[3], /\x1b\[31m\(missing\)\x1b\[0m$/);
});

test("--plain gives the plain output even on a terminal", () => {
  const sb = sandbox();
  const plain = run(sb, ["--store", sb.store]);
  const forced = run(sb, ["--store", sb.store, "--plain"], PRETTY);
  assert.deepEqual(forced.lines, plain.lines);
  assert.deepEqual(run(sb, ["a2", "--store", sb.store, "--plain"], PRETTY).lines, [`${fwd(sb.dev)}/alpha`, "a1", "a2"]);
});

test("pretty find --list has a header; find <name> stays a bare path", () => {
  const sb = sandbox();
  const env = { ...process.env, DEV_DIR: sb.dev, HOME: sb.home, PROJ_HOME: sb.home, PROJ_CACHE_DIR: sb.cache,
    PROJ_CONFIG: path.join(sb.root, "none.json"), PROJ_HOST: "TestBox", PROJ_USER: "tester",
    DOTFILES_PRIVATE: path.join(sb.root, "no-overlay"), ...PRETTY };
  const list = spawnSync(BASH, [HOMEREPO, "find", "--list"], { encoding: "utf8", env });
  const lines = fwd(list.stdout).split("\n").filter(Boolean);
  assert.equal(list.status, 0, list.stderr);
  assert.match(lines[0], /^NAME +PATH$/);
  assert.match(lines[1], /^alpha +.*\/dev\/alpha$/);
  const plain = spawnSync(BASH, [HOMEREPO, "find", "--list", "--plain"], { encoding: "utf8", env });
  assert.match(fwd(plain.stdout).split("\n")[0], /^alpha\t.*\/dev\/alpha$/);
  const one = spawnSync(BASH, [HOMEREPO, "find", "alpha"], { encoding: "utf8", env });
  assert.equal(fwd(one.stdout).trim(), `${fwd(sb.dev)}/alpha`);
});
