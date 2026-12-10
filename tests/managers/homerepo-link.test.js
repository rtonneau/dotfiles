// Tests for `homerepo link` (scripts/managers/homerepo.py), run through bin/homerepo.
// DOTFILES_PRIVATE points the stores at a temp overlay in os.tmpdir() and --target at a temp
// folder, so the real overlay and ~/projects are never touched.
// Run: node --test tests/managers/homerepo-link.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { spawnSync } = require("child_process");
const { BASH, BIN_DIR, tmpdir, cleanup } = require("./helpers");

const HOMEREPO = path.join(BIN_DIR, "homerepo");
test.after(cleanup);

// Symlinks need Developer Mode or an elevated shell on Windows; without them the tests
// that create links are skipped (homerepo link then fails with a clear message).
function canSymlink() {
  const d = tmpdir("symlink-probe-");
  fs.writeFileSync(path.join(d, "a"), "");
  try { fs.symlinkSync(path.join(d, "a"), path.join(d, "b")); return true; } catch { return false; }
}
const NO_SYMLINK = canSymlink() ? false : "this platform can't create symlinks (Windows: turn on Developer Mode)";

function setup() {
  const root = tmpdir("homerepo-");
  const repo = path.join(root, "repo"), overlay = path.join(root, "overlay"), target = path.join(root, "projects");
  fs.mkdirSync(repo, { recursive: true });
  fs.mkdirSync(overlay);
  fs.mkdirSync(target);
  return { root, repo, overlay, target };
}
const runIn = (s, ...args) =>
  spawnSync(BASH, [HOMEREPO, "link", ...args], { encoding: "utf8", env: { ...process.env, HOMEREPO_REPO: s.repo, DOTFILES_PRIVATE: s.overlay, ...(s.env || {}) } });
const run = (s, ...args) => runIn(s, "--target", s.target, ...args);

test("--init creates a per-user store and links it", { skip: NO_SYMLINK }, () => {
  const s = setup();
  const r = run(s, "--host", "box", "--user", "alice", "--init");
  assert.equal(r.status, 0, r.stderr);
  const store = path.join(s.overlay, "homerepo", "box-alice");
  assert.equal(fs.readlinkSync(path.join(s.target, "AGENTS.md")), path.join(store, "AGENTS.md"));
  assert.match(fs.readFileSync(path.join(store, "AGENTS.md"), "utf8"), /of alice on box/);
  assert.match(fs.readFileSync(path.join(store, "AGENTS.md"), "utf8"), /\| `~\/dotfiles` \|/);
});

test("two users on one host get separate stores", { skip: NO_SYMLINK }, () => {
  const s = setup();
  assert.equal(run(s, "--host", "box", "--user", "a", "--init").status, 0);
  const t2 = path.join(path.dirname(s.target), "projects2");
  fs.mkdirSync(t2);
  const r = runIn(s, "--target", t2, "--host", "box", "--user", "b", "--init");
  assert.equal(r.status, 0, r.stderr);
  assert.ok(fs.existsSync(path.join(s.overlay, "homerepo", "box-a", "AGENTS.md")));
  assert.ok(fs.existsSync(path.join(s.overlay, "homerepo", "box-b", "AGENTS.md")));
});

test("missing store without --init fails", () => {
  const s = setup();
  const r = run(s, "--host", "box", "--user", "a");
  assert.equal(r.status, 1);
  assert.match(r.stderr, /no store at .*box-a/);
});

test("missing overlay: exit 1 with its path and how to create it, nothing created", () => {
  const s = setup();
  const gone = path.join(s.root, "no-overlay");
  const r = run({ ...s, env: { DOTFILES_PRIVATE: gone } }, "--host", "box", "--user", "a", "--init");
  assert.equal(r.status, 1);
  assert.ok(r.stderr.includes(gone), r.stderr);
  assert.match(r.stderr, /git clone <url> .*no-overlay/);
  assert.match(r.stderr, /git init/);
  assert.ok(!fs.existsSync(gone));
  assert.deepEqual(fs.readdirSync(s.target), []);
});

test("without DOTFILES_PRIVATE the overlay is ~/dotfiles-private (PROJ_HOME)", () => {
  const s = setup();
  const e = { ...process.env, HOMEREPO_REPO: s.repo, PROJ_HOME: s.root };
  delete e.DOTFILES_PRIVATE;
  const r = spawnSync(BASH, [HOMEREPO, "link", "--target", s.target, "--host", "box", "--user", "a", "--init", "--dry-run"],
    { encoding: "utf8", env: e });
  assert.equal(r.status, 1);
  assert.ok(r.stderr.includes("dotfiles-private"), r.stderr);
});

test("--dry-run --init creates nothing and prints each step", () => {
  const s = setup();
  const r = run(s, "--host", "box", "--user", "a", "--init", "--dry-run");
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /creating store .*box-a/);
  assert.match(r.stdout, /would: mkdir -p /);
  assert.match(r.stdout, /link {5}.*AGENTS\.md -> /);
  assert.match(r.stdout, /would: ln -s /);
  assert.ok(!fs.existsSync(path.join(s.overlay, "homerepo")));
  assert.deepEqual(fs.readdirSync(s.target), []);
});

test("unknown or abbreviated options are refused with exit 2", () => {
  const s = setup();
  assert.equal(run(s, "--ini").status, 2);
  assert.equal(run(s, "--nope").status, 2);
});

test("stale link into homerepo/ is relinked without a backup; a regular file is backed up", { skip: NO_SYMLINK }, () => {
  const s = setup();
  assert.equal(run(s, "--host", "box", "--user", "a", "--init").status, 0);
  fs.unlinkSync(path.join(s.target, "AGENTS.md"));
  fs.symlinkSync(path.join(s.overlay, "homerepo", "old", "AGENTS.md"), path.join(s.target, "AGENTS.md"));
  fs.unlinkSync(path.join(s.target, "CLAUDE.md"));
  fs.writeFileSync(path.join(s.target, "CLAUDE.md"), "mine");
  const r = run(s, "--host", "box", "--user", "a");
  assert.equal(r.status, 0, r.stderr);
  const names = fs.readdirSync(s.target);
  assert.equal(names.filter((n) => n.startsWith("AGENTS.md.bak")).length, 0);
  assert.equal(names.filter((n) => n.startsWith("CLAUDE.md.bak")).length, 1);
  assert.ok(fs.readlinkSync(path.join(s.target, "AGENTS.md")).endsWith(path.join("box-a", "AGENTS.md")));
});

test("without symlink rights the link step fails with a clear message", { skip: NO_SYMLINK ? false : "symlinks work here" }, () => {
  const s = setup();
  const r = run(s, "--host", "box", "--user", "a", "--init");
  assert.equal(r.status, 1);
  assert.match(r.stderr, /cannot create the symlink .*Developer Mode/);
});
