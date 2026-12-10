// Tests for `homerepo setup` (scripts/managers/homerepo.py), run through bin/homerepo.
// DOTFILES_PRIVATE points the stores at a temp overlay in os.tmpdir(), so the real overlay
// and home are never touched. Run: node --test tests/managers/homerepo-setup.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { spawnSync } = require("child_process");
const { BASH, BIN_DIR, tmpdir, cleanup } = require("./helpers");

const HOMEREPO = path.join(BIN_DIR, "homerepo");
test.after(cleanup);

// Symlinks need Developer Mode or an elevated shell on Windows; without them the tests
// that create links are skipped.
function canSymlink() {
  const d = tmpdir("symlink-probe-");
  fs.writeFileSync(path.join(d, "a"), "");
  try { fs.symlinkSync(path.join(d, "a"), path.join(d, "b")); return true; } catch { return false; }
}
const NO_SYMLINK = canSymlink() ? false : "this platform can't create symlinks (Windows: turn on Developer Mode)";

function setup() {
  const root = tmpdir("homerepo-setup-");
  const repo = path.join(root, "repo"), overlay = path.join(root, "overlay");
  fs.mkdirSync(repo, { recursive: true });
  fs.mkdirSync(overlay);
  return { root, repo, overlay };
}
const exec = (s, args) =>
  spawnSync(BASH, [HOMEREPO, "setup", ...args], { encoding: "utf8", env: { ...process.env, HOMEREPO_REPO: s.repo, DOTFILES_PRIVATE: s.overlay, ...(s.env || {}) } });
const run = (s, ...args) => exec(s, [...args, "--host", "box", "--user", "a"]);

test("creates a missing folder and the store, and links both files", { skip: NO_SYMLINK }, () => {
  const s = setup();
  const folder = path.join(s.root, "deep", "dev folder");
  const r = run(s, folder);
  assert.equal(r.status, 0, r.stderr);
  const store = path.join(s.overlay, "homerepo", "box-a");
  assert.equal(fs.readlinkSync(path.join(folder, "AGENTS.md")), path.join(store, "AGENTS.md"));
  assert.equal(fs.readlinkSync(path.join(folder, "CLAUDE.md")), path.join(store, "CLAUDE.md"));
  assert.match(fs.readFileSync(path.join(store, "AGENTS.md"), "utf8"), /\| Path \| What it is \| Instructions \|/);
  assert.match(r.stdout, /homerepo add/);
});

test("a second run is idempotent", { skip: NO_SYMLINK }, () => {
  const s = setup();
  const folder = path.join(s.root, "dev");
  assert.equal(run(s, folder).status, 0);
  const r = run(s, folder);
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /ok\s/);
});

test("--dry-run creates nothing, even with a missing folder", () => {
  const s = setup();
  const folder = path.join(s.root, "dev");
  const r = run(s, folder, "--dry-run");
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /would: mkdir/);
  assert.match(r.stdout, /would: homerepo link --init --target /);
  assert.ok(!fs.existsSync(folder));
  assert.ok(!fs.existsSync(path.join(s.overlay, "homerepo")));
});

test("--dry-run on an existing folder shows the link steps and creates nothing", () => {
  const s = setup();
  const folder = path.join(s.root, "dev");
  fs.mkdirSync(folder);
  const r = run(s, folder, "--dry-run");
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /creating store/);
  assert.match(r.stdout, /would: ln -s /);
  assert.deepEqual(fs.readdirSync(folder), []);
  assert.ok(!fs.existsSync(path.join(s.overlay, "homerepo")));
});

test("missing overlay: exit 1 naming it and how to create it; the folder is not created", () => {
  const s = setup();
  const gone = path.join(s.root, "no-overlay");
  const folder = path.join(s.root, "dev");
  const r = run({ ...s, env: { DOTFILES_PRIVATE: gone } }, folder);
  assert.equal(r.status, 1);
  assert.ok(r.stderr.includes(gone), r.stderr);
  assert.match(r.stderr, /git clone <url> /);
  assert.match(r.stderr, /git init /);
  assert.ok(!fs.existsSync(folder));
  assert.ok(!fs.existsSync(gone));
});

test("no folder argument fails with usage", () => {
  const s = setup();
  const r = exec(s, []);
  assert.equal(r.status, 2);
  assert.match(r.stderr, /usage: homerepo setup/);
});
