// Tests for `gitx push` (scripts/managers/gitx.py), run through bin/gitx. Run: node --test tests/managers/git-push-quick.test.js
// Each test builds a bare remote and a working clone in os.tmpdir(); git runs
// with an isolated config, so the machine's ~/.gitconfig never leaks in.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), os = require("os"), path = require("path");
const { spawnSync } = require("child_process");

const { BASH, BIN_DIR } = require("./helpers");

const GITX = path.join(BIN_DIR, "gitx");

const roots = [];
test.after(() => {
  for (const root of roots) {
    try { fs.rmSync(root, { recursive: true, force: true, maxRetries: 3 }); } catch { /* best effort */ }
  }
});

function git(sb, cwd, ...args) {
  const r = spawnSync("git", args, { cwd, env: sb.env, encoding: "utf8" });
  assert.equal(r.status, 0, `git ${args.join(" ")} failed:\n${r.stdout}${r.stderr}`);
  return r.stdout.trim();
}

function sandbox() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "git-push-quick-"));
  roots.push(root);
  const config = path.join(root, "gitconfig");
  fs.writeFileSync(config, [
    "[user]", "\tname = Test", "\temail = test@example.com",
    "[init]", "\tdefaultBranch = main",
    "[core]", "\tautocrlf = false",
    "",
  ].join("\n"));
  const env = { ...process.env, GIT_CONFIG_GLOBAL: config, GIT_CONFIG_NOSYSTEM: "1",
    GIT_TERMINAL_PROMPT: "0", NO_COLOR: "1" };
  for (const k of ["GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"]) delete env[k];
  const sb = { root, env, remote: path.join(root, "remote.git"), work: path.join(root, "work") };
  git(sb, root, "init", "--bare", "-b", "main", sb.remote);
  git(sb, root, "clone", "-q", sb.remote, sb.work);
  fs.writeFileSync(path.join(sb.work, "init.txt"), "init\n");
  git(sb, sb.work, "add", "-A");
  git(sb, sb.work, "commit", "-q", "-m", "initial");
  git(sb, sb.work, "push", "-q", "-u", "origin", "main");
  return sb;
}

function run(sb, ...args) {
  const r = spawnSync(BASH, [GITX, "push", ...args], { cwd: sb.work, env: sb.env, encoding: "utf8" });
  return { status: r.status, out: (r.stdout || "") + (r.stderr || "") };
}

const subject = (sb, cwd, ref) => git(sb, cwd, "log", "-1", "--format=%s", ref);

test("commits and pushes with a custom message",  () => {
  const sb = sandbox();
  fs.writeFileSync(path.join(sb.work, "new.txt"), "x\n");
  const r = run(sb, "fix: a thing");
  assert.equal(r.status, 0, r.out);
  assert.equal(subject(sb, sb.work, "HEAD"), "fix: a thing");
  assert.equal(subject(sb, sb.remote, "main"), "fix: a thing");
});

test("uses the default message",  () => {
  const sb = sandbox();
  fs.writeFileSync(path.join(sb.work, "init.txt"), "changed\n");
  assert.equal(run(sb).status, 0);
  assert.equal(subject(sb, sb.remote, "main"), "chore: quick update");
});

test("--dry-run changes nothing",  () => {
  const sb = sandbox();
  fs.writeFileSync(path.join(sb.work, "new.txt"), "x\n");
  const r = run(sb, "--dry-run");
  assert.equal(r.status, 0, r.out);
  assert.match(r.out, /dry-run/);
  assert.equal(subject(sb, sb.work, "HEAD"), "initial");
  assert.match(git(sb, sb.work, "status", "--porcelain"), /new\.txt/);
});

test("nothing to do exits 0",  () => {
  const sb = sandbox();
  const r = run(sb);
  assert.equal(r.status, 0, r.out);
  assert.match(r.out, /Nothing to commit/);
  assert.match(r.out, /Nothing to push/);
});

test("pushes a pending commit when the tree is clean",  () => {
  const sb = sandbox();
  fs.writeFileSync(path.join(sb.work, "a.txt"), "a\n");
  git(sb, sb.work, "add", "-A");
  git(sb, sb.work, "commit", "-q", "-m", "local only");
  assert.equal(run(sb).status, 0);
  assert.equal(subject(sb, sb.remote, "main"), "local only");
});

test("a new branch without upstream is pushed with -u",  () => {
  const sb = sandbox();
  git(sb, sb.work, "checkout", "-q", "-b", "topic");
  fs.writeFileSync(path.join(sb.work, "t.txt"), "t\n");
  const r = run(sb, "on topic");
  assert.equal(r.status, 0, r.out);
  assert.equal(subject(sb, sb.remote, "topic"), "on topic");
});

test("stops on a detached HEAD",  () => {
  const sb = sandbox();
  git(sb, sb.work, "checkout", "-q", "--detach");
  fs.writeFileSync(path.join(sb.work, "d.txt"), "d\n");
  const r = run(sb);
  assert.equal(r.status, 1);
  assert.match(r.out, /Detached HEAD/);
});

test("rejects an unknown option",  () => {
  const sb = sandbox();
  assert.equal(run(sb, "--nope").status, 2);
});
