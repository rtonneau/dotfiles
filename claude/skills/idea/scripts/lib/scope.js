"use strict";
// Scope resolution for the idea skill: where Ideas live (project vs global) and git context.

const fs = require("node:fs");
const path = require("node:path");
const { git } = require("./git");

const SKILL_MARKER = path.join("claude", "skills", "idea", "SKILL.md");

// Dotfiles root. IDEA_DOTFILES_ROOT is a test hook only. Otherwise walk up from the
// symlink-resolved script directory to the first directory holding the skill marker.
function findDotfilesRoot(scriptDir) {
  const override = process.env.IDEA_DOTFILES_ROOT;
  if (override) return override;
  let dir = fs.realpathSync.native(scriptDir);
  for (;;) {
    if (fs.existsSync(path.join(dir, SKILL_MARKER))) return dir;
    const parent = path.dirname(dir);
    if (parent === dir) throw new Error(`dotfiles root not found above ${scriptDir}`);
    dir = parent;
  }
}

function repoRoot(cwd) {
  try {
    const top = git(cwd, ["rev-parse", "--show-toplevel"]).trim();
    return top === "" ? null : path.resolve(top);
  } catch {
    return null;
  }
}

function hasLocalBranch(root, name) {
  try {
    git(root, ["show-ref", "--verify", "--quiet", `refs/heads/${name}`]);
    return true;
  } catch {
    return false;
  }
}

function defaultBranch(root) {
  try {
    const ref = git(root, ["symbolic-ref", "--short", "refs/remotes/origin/HEAD"]).trim();
    if (ref.startsWith("origin/") && ref.length > "origin/".length) return ref.slice("origin/".length);
  } catch {
    // no origin/HEAD: fall through to local branches
  }
  for (const name of ["main", "master"]) {
    if (hasLocalBranch(root, name)) return name;
  }
  return null;
}

function currentBranch(root) {
  try {
    const name = git(root, ["symbolic-ref", "--short", "-q", "HEAD"]).trim();
    return name === "" ? null : name;
  } catch {
    return null;
  }
}

function resolveScope({ cwd, global = false, dotfilesRoot }) {
  const globalDir = dotfilesRoot ? path.join(dotfilesRoot, ".work", "idea", "global") : null;
  let scope, ideaDir, gitRoot, workRoot;
  if (global) {
    if (!dotfilesRoot) throw new Error("resolveScope: dotfilesRoot required for global scope");
    scope = "global";
    ideaDir = globalDir;
    workRoot = dotfilesRoot;
    gitRoot = repoRoot(dotfilesRoot);
  } else {
    scope = "project";
    gitRoot = repoRoot(cwd);
    workRoot = gitRoot || path.resolve(cwd);
    ideaDir = path.join(workRoot, ".work", "idea");
  }
  const inRepo = gitRoot !== null;
  const branch = inRepo ? currentBranch(gitRoot) : null;
  const def = inRepo ? defaultBranch(gitRoot) : null;
  return {
    scope,
    ideaDir,
    gitRoot,
    inRepo,
    workDirExists: fs.existsSync(path.join(workRoot, ".work")),
    branch,
    defaultBranch: def,
    offDefaultBranch: def !== null && branch !== null && branch !== def,
    globalDir,
  };
}

// Idea slugs in a directory; "global" is a reserved subdirectory, never an Idea.
function listIdeaSlugs(ideaDir) {
  let entries;
  try {
    entries = fs.readdirSync(ideaDir, { withFileTypes: true });
  } catch {
    return [];
  }
  return entries
    .filter((e) => e.isFile() && e.name.endsWith(".md"))
    .map((e) => e.name.slice(0, -3))
    .sort();
}

module.exports = { findDotfilesRoot, repoRoot, defaultBranch, currentBranch, resolveScope, listIdeaSlugs };
