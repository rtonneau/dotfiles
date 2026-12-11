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
    "| Path | What it is | Instructions |", "| --- | --- | --- |",
    `| \`${fwd(path.join(dev, "alpha"))}\` | a | x |`,
    `| \`${fwd(path.join(dev, "beta"))}\` | b | x |`,
    `| \`${fwd(path.join(dev, "gone"))}\` | c | x |`, "",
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
  assert.deepEqual(r.lines, [`alpha\t${d}/alpha\ta1,a2`, `beta\t${d}/beta\tb`, `gone\t${d}/gone\t\t(missing)`]);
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
