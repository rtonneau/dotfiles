// Tests for scope + git. Run: node --test claude/skills/idea/tests/*.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { makeRepo, makeFakeDotfiles, git, tmpDir } = require("./helpers");
const { findDotfilesRoot, repoRoot, defaultBranch, resolveScope, listIdeaSlugs } = require("../scripts/lib/scope");
const { commitPaths } = require("../scripts/lib/git");

function withEnv(value, fn) {
  const old = process.env.IDEA_DOTFILES_ROOT;
  if (value === undefined) delete process.env.IDEA_DOTFILES_ROOT;
  else process.env.IDEA_DOTFILES_ROOT = value;
  try {
    return fn();
  } finally {
    if (old === undefined) delete process.env.IDEA_DOTFILES_ROOT;
    else process.env.IDEA_DOTFILES_ROOT = old;
  }
}

test("findDotfilesRoot: env override wins", () => {
  withEnv("/some/where", () => assert.equal(findDotfilesRoot("/nonexistent"), "/some/where"));
});

test("findDotfilesRoot: walks up through a symlinked dir to the SKILL.md holder", (t) => {
  const dot = makeFakeDotfiles();
  const scriptDir = path.join(dot, "claude", "skills", "idea", "scripts");
  const link = path.join(tmpDir("idea-link-"), "scripts-link");
  try {
    fs.symlinkSync(scriptDir, link, "junction");
  } catch {
    t.skip("cannot create symlink");
    return;
  }
  withEnv(undefined, () => {
    assert.equal(findDotfilesRoot(scriptDir), dot);
    assert.equal(findDotfilesRoot(link), dot);
  });
});

test("findDotfilesRoot: throws when no marker above", () => {
  withEnv(undefined, () => assert.throws(() => findDotfilesRoot(tmpDir())));
});

test("repoRoot: top-level from a subdirectory, null outside a repo", () => {
  const repo = makeRepo();
  const sub = path.join(repo, "a", "b");
  fs.mkdirSync(sub, { recursive: true });
  assert.equal(repoRoot(sub), repo);
  assert.equal(repoRoot(repo), repo);
  assert.equal(repoRoot(tmpDir()), null);
});

test("defaultBranch: from origin/HEAD", () => {
  const repo = makeRepo({ branch: "trunk", remote: true });
  assert.equal(defaultBranch(repo), "trunk");
});

test("defaultBranch: only master", () => {
  assert.equal(defaultBranch(makeRepo({ branch: "master" })), "master");
});

test("defaultBranch: main preferred over master", () => {
  const repo = makeRepo({ branch: "main" });
  git(repo, ["branch", "master"]);
  assert.equal(defaultBranch(repo), "main");
});

test("defaultBranch: neither gives null", () => {
  assert.equal(defaultBranch(makeRepo({ branch: "trunk" })), null);
});

test("resolveScope: project scope from a subdirectory uses the repo root", () => {
  const repo = makeRepo();
  const sub = path.join(repo, "src");
  fs.mkdirSync(sub);
  const s = resolveScope({ cwd: sub, global: false, dotfilesRoot: undefined });
  assert.equal(s.scope, "project");
  assert.equal(s.ideaDir, path.join(repo, ".work", "idea"));
  assert.equal(s.gitRoot, repo);
  assert.equal(s.inRepo, true);
  assert.equal(s.workDirExists, false);
  assert.equal(s.branch, "main");
  assert.equal(s.defaultBranch, "main");
  assert.equal(s.offDefaultBranch, false);
  fs.mkdirSync(path.join(repo, ".work"));
  assert.equal(resolveScope({ cwd: sub, dotfilesRoot: undefined }).workDirExists, true);
});

test("resolveScope: offDefaultBranch on a feature branch", () => {
  const repo = makeRepo();
  git(repo, ["checkout", "-q", "-b", "feat/x"]);
  const s = resolveScope({ cwd: repo, global: false });
  assert.equal(s.branch, "feat/x");
  assert.equal(s.defaultBranch, "main");
  assert.equal(s.offDefaultBranch, true);
});

test("resolveScope: offDefaultBranch false when defaultBranch is null", () => {
  const repo = makeRepo({ branch: "trunk" });
  git(repo, ["checkout", "-q", "-b", "feat/x"]);
  const s = resolveScope({ cwd: repo });
  assert.equal(s.defaultBranch, null);
  assert.equal(s.offDefaultBranch, false);
});

test("resolveScope: outside a repo uses cwd", () => {
  const dir = tmpDir();
  const s = resolveScope({ cwd: dir });
  assert.equal(s.inRepo, false);
  assert.equal(s.gitRoot, null);
  assert.equal(s.ideaDir, path.join(dir, ".work", "idea"));
  assert.equal(s.branch, null);
  assert.equal(s.defaultBranch, null);
  assert.equal(s.offDefaultBranch, false);
});

test("resolveScope: inside dotfiles, project and global dirs are distinct", () => {
  const dot = makeFakeDotfiles();
  const sub = path.join(dot, "claude");
  const p = resolveScope({ cwd: sub, global: false, dotfilesRoot: dot });
  const g = resolveScope({ cwd: sub, global: true, dotfilesRoot: dot });
  assert.equal(p.ideaDir, path.join(dot, ".work", "idea"));
  assert.equal(g.ideaDir, path.join(dot, ".work", "idea", "global"));
  assert.notEqual(p.ideaDir, g.ideaDir);
  assert.equal(g.gitRoot, dot);
  assert.equal(g.scope, "global");
  assert.equal(g.globalDir, g.ideaDir);
  assert.equal(g.branch, "main");
  assert.equal(g.defaultBranch, "main");
});

test("resolveScope: global scope from an unrelated cwd reads branch fields from dotfiles", () => {
  const dot = makeFakeDotfiles();
  git(dot, ["checkout", "-q", "-b", "feat/y"]);
  const g = resolveScope({ cwd: tmpDir(), global: true, dotfilesRoot: dot });
  assert.equal(g.gitRoot, dot);
  assert.equal(g.branch, "feat/y");
  assert.equal(g.offDefaultBranch, true);
});

test("listIdeaSlugs: project listing skips the global/ subdirectory", () => {
  const dot = makeFakeDotfiles();
  const p = resolveScope({ cwd: dot, dotfilesRoot: dot });
  const g = resolveScope({ cwd: dot, global: true, dotfilesRoot: dot });
  fs.mkdirSync(g.ideaDir, { recursive: true });
  fs.writeFileSync(path.join(p.ideaDir, "alpha.md"), "x");
  fs.writeFileSync(path.join(g.ideaDir, "beta.md"), "x");
  assert.deepEqual(listIdeaSlugs(p.ideaDir), ["alpha"]);
  assert.deepEqual(listIdeaSlugs(g.ideaDir), ["beta"]);
  assert.deepEqual(listIdeaSlugs(path.join(dot, "missing")), []);
});

test("commitPaths: commits only the given paths, unrelated staged file stays staged", () => {
  const repo = makeRepo();
  fs.writeFileSync(path.join(repo, "other.txt"), "other");
  git(repo, ["add", "other.txt"]);
  fs.mkdirSync(path.join(repo, ".work", "idea"), { recursive: true });
  fs.writeFileSync(path.join(repo, ".work", "idea", "a.md"), "idea");
  const before = git(repo, ["rev-parse", "HEAD"]).trim();
  const r = commitPaths(repo, [".work/idea/a.md"], "feat(idea): a");
  assert.match(r.sha, /^[0-9a-f]{40}$/);
  assert.equal(r.sha, git(repo, ["rev-parse", "HEAD"]).trim());
  assert.notEqual(r.sha, before);
  assert.equal(git(repo, ["show", "--name-only", "--format=", "HEAD"]).trim(), ".work/idea/a.md");
  assert.equal(git(repo, ["diff", "--cached", "--name-only"]).trim(), "other.txt");
  assert.equal(git(repo, ["log", "-1", "--format=%s"]).trim(), "feat(idea): a");
});

test("commitPaths: skips outside a git repository", () => {
  const dir = tmpDir();
  fs.writeFileSync(path.join(dir, "a.md"), "x");
  assert.deepEqual(commitPaths(dir, ["a.md"], "msg"), { sha: null, skipped: "not a git repository" });
});

test("commitPaths: nothing changed gives a skip, not an error", () => {
  const repo = makeRepo();
  fs.writeFileSync(path.join(repo, "a.md"), "x");
  commitPaths(repo, ["a.md"], "first");
  const r = commitPaths(repo, ["a.md"], "again");
  assert.equal(r.sha, null);
  assert.equal(r.skipped, "nothing to commit");
});
