// Tests for `gitx clean` (scripts/managers/gitx.py), run through bin/gitx. Run: node --test tests/managers/git-clean.test.js
// Every test builds a bare remote, a working clone and a second "github" clone
// in os.tmpdir(); git runs with an isolated config, so the machine's
// ~/.gitconfig (identity, fetch.prune, ...) never leaks in.
//
// While editing, one area (cli, branch, tag, worktree or rebase):
//   node --test --test-reporter=spec --test-name-pattern="^rebase:" tests/managers/git-clean.test.js
// The flag goes before the file: after it, node ignores it and runs
// everything. A pattern that matches nothing (it is case-sensitive) still exits
// 0 with "pass 1", so check that the expected test names are listed.
// A targeted run doesn't replace the full run: AGENTS.md, "Rules for changes".
"use strict";
const nodeTest = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), os = require("os"), path = require("path");
const { spawn } = require("child_process");

const { BASH, BIN_DIR } = require("./helpers");

const GITX = path.join(BIN_DIR, "gitx");

// Tests run concurrently: each has its own sandbox and env object. Every helper
// below is async, so every call needs await; a missed one races its test.
const CONCURRENCY = 8;
const cases = [];
const test = (...args) => cases.push(args);

// Like spawnSync, without blocking the other tests. <input> goes to stdin,
// which is then closed.
function sh(cmd, args, { cwd, env, input = "" } = {}) {
  return new Promise((resolve) => {
    const child = spawn(cmd, args, { cwd, env });
    let stdout = "", stderr = "";
    child.stdout.setEncoding("utf8").on("data", (d) => { stdout += d; });
    child.stderr.setEncoding("utf8").on("data", (d) => { stderr += d; });
    child.stdin.on("error", () => {}); // the child may exit without reading it
    child.stdin.end(input);
    child.on("error", (error) => resolve({ error, stdout, stderr }));
    child.on("close", (status) => resolve({ status, stdout, stderr }));
  });
}

const roots = [];
nodeTest.after(() => {
  for (const root of roots) {
    try { fs.rmSync(root, { recursive: true, force: true, maxRetries: 3 }); } catch { /* best effort */ }
  }
});

async function sandbox() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "git-clean-"));
  roots.push(root);
  const config = path.join(root, "gitconfig");
  fs.writeFileSync(config, [
    "[user]", "\tname = Test", "\temail = test@example.com",
    "[init]", "\tdefaultBranch = main",
    "[fetch]", "\tprune = false", "\tpruneTags = false",
    "[core]", "\tautocrlf = false",
    "[advice]", "\tdetachedHead = false",
    "",
  ].join("\n"));
  const env = { ...process.env, GIT_CONFIG_GLOBAL: config, GIT_CONFIG_NOSYSTEM: "1",
    GIT_TERMINAL_PROMPT: "0", NO_COLOR: "1" };
  // A caller running inside a git hook would otherwise point every git call at its repo.
  for (const k of ["GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"]) delete env[k];
  const sb = { root, env, remote: path.join(root, "remote.git"),
    work: path.join(root, "work"), gh: path.join(root, "gh") };

  await git(sb, root, "init", "--bare", "-b", "main", sb.remote);
  await git(sb, root, "clone", "-q", sb.remote, sb.work);
  await commit(sb, sb.work, "initial");
  await git(sb, sb.work, "push", "-q", "-u", "origin", "main");
  return sb;
}

async function git(sb, cwd, ...args) {
  const r = await sh("git", args, { cwd, env: sb.env });
  assert.equal(r.status, 0, `git ${args.join(" ")} failed:\n${r.stdout}${r.stderr}`);
  return r.stdout.trim();
}

let counter = 0;
async function commit(sb, cwd, msg) {
  fs.writeFileSync(path.join(cwd, `f${++counter}.txt`), msg + "\n");
  await git(sb, cwd, "add", "-A");
  await git(sb, cwd, "commit", "-q", "-m", msg);
  return await git(sb, cwd, "rev-parse", "HEAD");
}

// The "GitHub side": a second clone used to merge, push and delete on the remote,
// so the work clone keeps its stale origin/<branch> refs like after a merged PR.
async function gh(sb) {
  if (!fs.existsSync(sb.gh)) await git(sb, sb.root, "clone", "-q", sb.remote, sb.gh);
  else await git(sb, sb.gh, "fetch", "-q", "--tags", "origin");
  return sb.gh;
}

async function pushedBranch(sb, name) {
  await git(sb, sb.work, "switch", "-q", "-c", name);
  await commit(sb, sb.work, `${name} work`);
  await git(sb, sb.work, "push", "-q", "-u", "origin", name);
  await git(sb, sb.work, "switch", "-q", "main");
}

async function run(sb, ...args) {
  const r = await sh(BASH, [GITX, "clean", ...args], { cwd: sb.work, env: sb.env, input: "" });
  assert.equal(r.error, undefined, String(r.error));
  return r;
}

const hasRef = async (sb, ref) =>
  (await sh("git", ["rev-parse", "--verify", "--quiet", ref], { cwd: sb.work, env: sb.env })).status === 0;
const refs = async (sb) => await git(sb, sb.work, "for-each-ref", "--format=%(refname) %(objectname)");
const out = (r) => r.stdout + r.stderr;

test("branch: merged-and-deleted branch is removed", async () => {
  const sb = await sandbox();
  await pushedBranch(sb, "feat");
  await git(sb, await gh(sb), "push", "-q", "origin", "--delete", "feat");

  const r = await run(sb);
  assert.equal(r.status, 0, out(r));
  assert.equal(await hasRef(sb, "refs/heads/feat"), false, out(r));
  assert.equal(await hasRef(sb, "refs/remotes/origin/feat"), false, "stale tracking ref pruned");
  assert.match(r.stdout, /all commits were pushed to origin\/feat/);
  assert.match(r.stdout, /Branches deleted : 1/);
});

test("branch: gone branch with unpushed commits is kept, and removed with --force", async () => {
  const sb = await sandbox();
  await pushedBranch(sb, "wip");
  await git(sb, sb.work, "switch", "-q", "wip");
  await commit(sb, sb.work, "local only");
  await git(sb, sb.work, "switch", "-q", "main");
  await git(sb, await gh(sb), "push", "-q", "origin", "--delete", "wip");

  let r = await run(sb);
  assert.equal(r.status, 0, out(r));
  assert.equal(await hasRef(sb, "refs/heads/wip"), true, out(r));
  assert.match(r.stdout, /SKIP wip/);
  assert.match(r.stdout, /use --force to delete anyway/);

  r = await run(sb, "--force");
  assert.equal(r.status, 0, out(r));
  assert.equal(await hasRef(sb, "refs/heads/wip"), false, out(r));
});

test("branch: never-pushed branch is not touched", async () => {
  const sb = await sandbox();
  await git(sb, sb.work, "branch", "local-only");
  const r = await run(sb, "--force");
  assert.equal(r.status, 0, out(r));
  assert.equal(await hasRef(sb, "refs/heads/local-only"), true);
  assert.match(r.stdout, /no upstream on origin \(never pushed\?\):\n\s+local-only/);
});

test("branch: behind branches are fast-forwarded, current and not current", async () => {
  const sb = await sandbox();
  await pushedBranch(sb, "dev");
  const g = await gh(sb);
  await git(sb, g, "switch", "-q", "dev");
  const devTip = await commit(sb, g, "remote dev");
  await git(sb, g, "push", "-q", "origin", "dev");
  await git(sb, g, "switch", "-q", "main");
  const mainTip = await commit(sb, g, "remote main");
  await git(sb, g, "push", "-q", "origin", "main");

  const r = await run(sb);
  assert.equal(r.status, 0, out(r));
  assert.equal(await git(sb, sb.work, "rev-parse", "refs/heads/dev"), devTip, out(r));
  assert.equal(await git(sb, sb.work, "rev-parse", "refs/heads/main"), mainTip, out(r));
  assert.equal(await git(sb, sb.work, "status", "--porcelain"), "", "work tree updated with the branch");
  assert.match(r.stdout, /dev -> origin\/dev: behind by 1, fast-forward/);
});

test("rebase: diverged branch is only reported", async () => {
  const sb = await sandbox();
  await pushedBranch(sb, "dev");
  await git(sb, sb.work, "switch", "-q", "dev");
  const localTip = await commit(sb, sb.work, "local dev");
  await git(sb, sb.work, "switch", "-q", "main");
  const g = await gh(sb);
  await git(sb, g, "switch", "-q", "dev");
  await commit(sb, g, "remote dev");
  await git(sb, g, "push", "-q", "origin", "dev");

  const r = await run(sb);
  assert.equal(r.status, 0, out(r));
  assert.match(r.stdout, /dev -> origin\/dev: diverged from origin; left as is/);
  assert.equal(await git(sb, sb.work, "rev-parse", "refs/heads/dev"), localTip);
});

test("tag: remote-deleted tag is removed locally, --skip-tags keeps it", async () => {
  const sb = await sandbox();
  await git(sb, sb.work, "tag", "v1");
  await git(sb, sb.work, "push", "-q", "origin", "v1");
  await git(sb, await gh(sb), "push", "-q", "origin", "--delete", "refs/tags/v1");

  let r = await run(sb, "--skip-tags");
  assert.equal(r.status, 0, out(r));
  assert.equal(await hasRef(sb, "refs/tags/v1"), true, out(r));
  assert.doesNotMatch(r.stdout, /Tags deleted/);

  r = await run(sb);
  assert.equal(r.status, 0, out(r));
  assert.equal(await hasRef(sb, "refs/tags/v1"), false, out(r));
  assert.match(r.stdout, /delete local-only tag: v1/);
  assert.match(r.stdout, /Tags deleted {5}: 1/);
});

test("tag: missing tag is fetched, differing tag only overwritten with --force", async () => {
  const sb = await sandbox();
  const g = await gh(sb);
  await git(sb, g, "tag", "v2");
  await git(sb, g, "push", "-q", "origin", "v2");
  await git(sb, sb.work, "tag", "v3");
  await git(sb, sb.work, "push", "-q", "origin", "v3");
  await git(sb, g, "fetch", "-q", "origin", "refs/tags/v3:refs/tags/v3");
  await commit(sb, g, "move v3");
  await git(sb, g, "tag", "-f", "v3");
  await git(sb, g, "push", "-q", "-f", "origin", "v3");
  const remoteV3 = await git(sb, g, "rev-parse", "v3");

  let r = await run(sb);
  assert.equal(r.status, 0, out(r));
  assert.equal(await hasRef(sb, "refs/tags/v2"), true, out(r));
  assert.match(r.stdout, /tag v3 differs from origin .*use --force to overwrite/);
  assert.notEqual(await git(sb, sb.work, "rev-parse", "v3"), remoteV3);

  r = await run(sb, "--force");
  assert.equal(r.status, 0, out(r));
  assert.equal(await git(sb, sb.work, "rev-parse", "v3"), remoteV3, out(r));
});

test("branch: --dry-run changes no ref", async () => {
  const sb = await sandbox();
  await pushedBranch(sb, "feat");
  await pushedBranch(sb, "dev");
  await pushedBranch(sb, "wip");
  await git(sb, sb.work, "tag", "v1");
  await git(sb, sb.work, "push", "-q", "origin", "v1");
  const g = await gh(sb);
  await git(sb, g, "push", "-q", "origin", "--delete", "feat", "wip", "refs/tags/v1");
  await git(sb, g, "switch", "-q", "dev");
  await commit(sb, g, "remote dev");
  await git(sb, g, "push", "-q", "origin", "dev");
  await git(sb, g, "tag", "v9");
  await git(sb, g, "push", "-q", "origin", "v9");

  const before = await refs(sb);
  const r = await run(sb, "--dry-run", "--force");
  assert.equal(r.status, 0, out(r));
  assert.equal(await refs(sb), before, out(r));
  assert.match(r.stdout, /DRY RUN - nothing will be changed\./);
  assert.match(r.stdout, /\[dry-run\] would run: git fetch --prune origin/);
  assert.match(r.stdout, /will prune: origin\/feat/);
  assert.match(r.stdout, /\[dry-run\] would run: git tag -d v1/);
  assert.match(r.stdout, /\[dry-run\] would run: git fetch origin refs\/tags\/v9:refs\/tags\/v9/);
  assert.match(r.stdout, /\[dry-run\] would run: git branch -D feat/);
  assert.match(r.stdout, /\[dry-run\] would run: git branch -D wip/);
  assert.match(r.stdout, /Dry run complete\./);
});

test("branch: --confirm skips commands that are not confirmed", async () => {
  const sb = await sandbox();
  await pushedBranch(sb, "feat");
  await git(sb, await gh(sb), "push", "-q", "origin", "--delete", "feat");
  const r = await sh(BASH, [GITX, "clean", "--confirm"], { cwd: sb.work, env: sb.env, input: "y\nn\n" });
  assert.equal(r.status, 0, out(r));
  assert.match(r.stdout, /skipped: git branch -D feat/);
  assert.equal(await hasRef(sb, "refs/heads/feat"), true);
  assert.equal(await hasRef(sb, "refs/remotes/origin/feat"), false, "fetch --prune was confirmed");
});

test("cli: unknown flag exits 2 with usage", async () => {
  const sb = await sandbox();
  const before = await refs(sb);
  const r = await run(sb, "--bogus");
  assert.equal(r.status, 2, out(r));
  assert.match(r.stderr, /unrecognized arguments: --bogus/);
  assert.match(r.stderr, /usage: gitx/);
  assert.equal(await refs(sb), before);

  const m = await run(sb, "--remote");
  assert.equal(m.status, 2, out(m));
});

test("cli: an abbreviated option (--f for --force) is refused and changes nothing", async () => {
  const sb = await sandbox();
  const before = await refs(sb);
  const r = await run(sb, "--f");
  assert.equal(r.status, 2, out(r));
  assert.match(r.stderr, /unrecognized arguments: --f/);
  assert.equal(await refs(sb), before);
});

test("cli: -h prints usage and exits 0", async () => {
  const sb = await sandbox();
  const r = await run(sb, "-h");
  assert.equal(r.status, 0, out(r));
  assert.match(r.stdout, /usage: gitx/);
});

test("cli: a project name runs in that project, from any folder", async () => {
  const sb = await sandbox();
  await pushedBranch(sb, "feat");
  await git(sb, await gh(sb), "push", "-q", "origin", "--delete", "feat");
  const cfg = path.join(sb.root, "projects.json");
  fs.writeFileSync(cfg, JSON.stringify({}));
  const store = path.join(sb.root, "store.md");
  fs.writeFileSync(store, `## Aliases\n\n| Alias | Project |\n| --- | --- |\n| gone | \`${path.join(sb.root, "missing")}\` |\n`);
  const env = { ...sb.env, DEV_DIR: sb.root, PROJ_CONFIG: cfg, PROJ_CACHE_DIR: path.join(sb.root, "cache"),
    PROJ_STORE: store, DOTFILES_PRIVATE: path.join(sb.root, "no-overlay") };
  const r = await sh(BASH, [GITX, "clean", "work"], { cwd: os.tmpdir(), env, input: "" });
  assert.equal(r.status, 0, out(r));
  assert.equal(await hasRef(sb, "refs/heads/feat"), false, "feat deleted in the project");

  const u = await sh(BASH, [GITX, "clean", "nope"], { cwd: os.tmpdir(), env, input: "" });
  assert.equal(u.status, 1, out(u));
  assert.match(u.stderr, /no project named 'nope'/);

  // An alias to a folder that does not exist resolves, but entering it fails with exit 1.
  const g = await sh(BASH, [GITX, "clean", "gone"], { cwd: os.tmpdir(), env, input: "" });
  assert.equal(g.status, 1, out(g));
  assert.match(g.stderr, /cannot enter .*missing/);

  const two = await sh(BASH, [GITX, "clean", "work", "extra"], { cwd: os.tmpdir(), env, input: "" });
  assert.equal(two.status, 2, out(two));
});

// ---------------------------------------------------------------------------
// Worktrees
// ---------------------------------------------------------------------------
async function runIn(sb, cwd, ...args) {
  const r = await sh(BASH, [GITX, "clean", ...args], { cwd, env: sb.env, input: "" });
  assert.equal(r.error, undefined, String(r.error));
  return r;
}

// A pushed branch checked out in a linked worktree at <root>/wt-<name>.
async function worktreeBranch(sb, name) {
  await pushedBranch(sb, name);
  const wt = path.join(sb.root, `wt-${name}`);
  await git(sb, sb.work, "worktree", "add", "-q", wt, name);
  return wt;
}

const worktreeList = async (sb) => await git(sb, sb.work, "worktree", "list", "--porcelain");

test("worktree: clean worktree of a merged-and-deleted branch is removed, then the branch", async () => {
  const sb = await sandbox();
  const wt = await worktreeBranch(sb, "feat");
  await git(sb, await gh(sb), "push", "-q", "origin", "--delete", "feat");

  const r = await run(sb);
  assert.equal(r.status, 0, out(r));
  assert.equal(fs.existsSync(wt), false, out(r));
  assert.doesNotMatch(await worktreeList(sb), /wt-feat/);
  assert.equal(await hasRef(sb, "refs/heads/feat"), false, out(r));
  assert.match(r.stdout, /Worktrees removed: 1/);
  assert.match(r.stdout, /git worktree add ".*wt-feat" feat/);
});

test("worktree: unpushed commits: worktree removed, branch kept until --force", async () => {
  const sb = await sandbox();
  const wt = await worktreeBranch(sb, "wip");
  await commit(sb, wt, "local only");
  await git(sb, await gh(sb), "push", "-q", "origin", "--delete", "wip");

  let r = await run(sb);
  assert.equal(r.status, 0, out(r));
  assert.equal(fs.existsSync(wt), false, out(r));
  assert.equal(await hasRef(sb, "refs/heads/wip"), true, out(r));
  assert.match(r.stdout, /SKIP wip/);

  r = await run(sb, "--force");
  assert.equal(r.status, 0, out(r));
  assert.equal(await hasRef(sb, "refs/heads/wip"), false, out(r));
});

test("worktree: dirty worktree is kept with its branch, even with --force", async () => {
  const sb = await sandbox();
  const wt = await worktreeBranch(sb, "feat");
  fs.writeFileSync(path.join(wt, "untracked.txt"), "x\n");
  await git(sb, await gh(sb), "push", "-q", "origin", "--delete", "feat");

  const r = await run(sb, "--force");
  assert.equal(r.status, 0, out(r));
  assert.equal(fs.existsSync(path.join(wt, "untracked.txt")), true, out(r));
  assert.equal(await hasRef(sb, "refs/heads/feat"), true, out(r));
  assert.match(r.stdout, /uncommitted or untracked changes/);
  assert.match(r.stdout, /Worktrees removed: 0/);
});

test("worktree: locked worktree is kept with its branch, even with --force", async () => {
  const sb = await sandbox();
  const wt = await worktreeBranch(sb, "feat");
  await git(sb, sb.work, "worktree", "lock", wt);
  await git(sb, await gh(sb), "push", "-q", "origin", "--delete", "feat");

  const r = await run(sb, "--force");
  assert.equal(r.status, 0, out(r));
  assert.equal(fs.existsSync(wt), true, out(r));
  assert.equal(await hasRef(sb, "refs/heads/feat"), true, out(r));
  assert.match(r.stdout, /checked out in locked worktree/);
});

test("worktree: run from a linked worktree whose branch is gone: it is skipped, not switched", async () => {
  const sb = await sandbox();
  const wt = await worktreeBranch(sb, "feat");
  await git(sb, await gh(sb), "push", "-q", "origin", "--delete", "feat");

  const r = await runIn(sb, wt, "--force");
  assert.equal(r.status, 0, out(r));
  assert.equal(fs.existsSync(wt), true, out(r));
  assert.equal(await hasRef(sb, "refs/heads/feat"), true, out(r));
  assert.equal(await git(sb, wt, "branch", "--show-current"), "feat");
  assert.match(r.stdout, /run gitx clean from the main worktree/);
});

test("worktree: run from a linked worktree, a gone branch in the main worktree is kept", async () => {
  const sb = await sandbox();
  await pushedBranch(sb, "other");
  const wt = path.join(sb.root, "wt-other");
  await git(sb, sb.work, "worktree", "add", "-q", wt, "other");
  await pushedBranch(sb, "feat");
  await git(sb, sb.work, "switch", "-q", "feat");
  await git(sb, await gh(sb), "push", "-q", "origin", "--delete", "feat");

  const r = await runIn(sb, wt);
  assert.equal(r.status, 0, out(r));
  assert.equal(await hasRef(sb, "refs/heads/feat"), true, out(r));
  assert.match(r.stdout, /checked out in the main worktree/);
});

test("worktree: entry of a folder deleted by hand is pruned, and its branch deleted", async () => {
  const sb = await sandbox();
  const wt = await worktreeBranch(sb, "feat");
  fs.rmSync(wt, { recursive: true, force: true });
  await git(sb, await gh(sb), "push", "-q", "origin", "--delete", "feat");

  const r = await run(sb);
  assert.equal(r.status, 0, out(r));
  assert.match(r.stdout, /will prune worktree entry/);
  assert.doesNotMatch(await worktreeList(sb), /wt-feat/);
  assert.equal(await hasRef(sb, "refs/heads/feat"), false, out(r));
});

test("worktree: dry run changes no worktree", async () => {
  const sb = await sandbox();
  const wt = await worktreeBranch(sb, "feat");
  await git(sb, await gh(sb), "push", "-q", "origin", "--delete", "feat");
  const before = await refs(sb);

  const r = await run(sb, "--dry-run");
  assert.equal(r.status, 0, out(r));
  assert.equal(fs.existsSync(wt), true, out(r));
  assert.equal(await refs(sb), before);
  assert.match(r.stdout, /would run: git worktree remove .*wt-feat/);
  assert.match(r.stdout, /would run: git branch -D feat/);
});

// ---------------------------------------------------------------------------
// Diverged branch: offer to rebase
// ---------------------------------------------------------------------------
const OPTS = {};
const FLAGS = { dryRun: "--dry-run", force: "--force" };
// Runs the script with <input> on stdin; tty: treat that stdin as a terminal.
async function ask(sb, input, args = [], { tty = true } = {}) {
  const env = tty ? { ...sb.env, GITX_ASSUME_TTY: "1" } : sb.env;
  const r = await sh(BASH, [GITX, "clean", ...args], { cwd: sb.work, env, input });
  assert.equal(r.error, undefined, String(r.error));
  return r;
}

const write = (sb, name, text) => fs.writeFileSync(path.join(sb.work, name), text);
const read = (sb, name) => fs.readFileSync(path.join(sb.work, name), "utf8");
const tip = async (sb, ref = "HEAD") => await git(sb, sb.work, "rev-parse", ref);

async function commitFile(sb, cwd, name, text, msg) {
  fs.writeFileSync(path.join(cwd, name), text);
  await git(sb, cwd, "add", "--", name);
  await git(sb, cwd, "commit", "-q", "-m", msg);
  return await git(sb, cwd, "rev-parse", "HEAD");
}

// main has a shared.txt, one local commit and one remote commit.
// remote/local: [file, text] written by each side's commit.
async function diverged({ remote = ["remote.txt", "r\n"], local = ["local.txt", "l\n"] } = {}) {
  const sb = await sandbox();
  await commitFile(sb, sb.work, "shared.txt", "base\n", "add shared");
  await git(sb, sb.work, "push", "-q", "origin", "main");
  const g = await gh(sb);
  const remoteTip = await commitFile(sb, g, remote[0], remote[1], "remote change");
  await git(sb, g, "push", "-q", "origin", "main");
  const localTip = await commitFile(sb, sb.work, local[0], local[1], "local change");
  return { sb, remoteTip, localTip };
}

const rebasing = (sb) => ["rebase-merge", "rebase-apply"]
  .some((d) => fs.existsSync(path.join(sb.work, ".git", d)));
const PROMPT = /Rebase onto origin\/main\? \[r\]ebase \/ \[S\]kip: /;

test("rebase: r rebases, keeps uncommitted edits, never pushes", OPTS, async () => {
  const { sb, remoteTip } = await diverged();
  write(sb, "shared.txt", "edited\n");
  const r = await ask(sb, "r\n");
  assert.equal(r.status, 0, out(r));
  assert.match(r.stdout, /main -> origin\/main: diverged \(1 local commit\(s\), 1 on origin\)/);
  assert.match(r.stdout, /[0-9a-f]{7,} local change/);
  assert.match(r.stdout, PROMPT);
  assert.match(r.stdout, /rebased; 1 commit\(s\) ahead of origin\/main \(not pushed\)/);
  assert.equal(await tip(sb, "HEAD~1"), remoteTip, out(r));
  assert.equal(read(sb, "shared.txt"), "edited\n");
  assert.equal(await git(sb, sb.work, "stash", "list"), "");
  assert.equal(await git(sb, sb.remote, "rev-parse", "main"), remoteTip);
  assert.doesNotMatch(r.stdout, /Still diverged/);
});

for (const [label, input] of [["end of input", ""], ["another answer", "y\n"]]) {
  test(`rebase: ${label} skips and the summary lists it`, OPTS, async () => {
    const { sb, localTip } = await diverged();
    const r = await ask(sb, input);
    assert.equal(r.status, 0, out(r));
    assert.match(r.stdout, PROMPT);
    assert.match(r.stdout, /main -> origin\/main: diverged from origin; left as is/);
    assert.match(r.stdout, /Still diverged {3}: 1 branch\(es\):\r?\n\s+main/);
    assert.equal(await tip(sb), localTip);
  });
}

test("rebase: non-interactive run does not ask, even with r on stdin", OPTS, async () => {
  const { sb, localTip } = await diverged();
  const r = await ask(sb, "r\n", [], { tty: false });
  assert.equal(r.status, 0, out(r));
  assert.doesNotMatch(r.stdout, PROMPT);
  assert.match(r.stdout, /main -> origin\/main: diverged from origin; left as is/);
  assert.match(r.stdout, /Still diverged/);
  assert.equal(await tip(sb), localTip);
});

test("rebase: dry run does not ask or rebase", OPTS, async () => {
  const { sb, localTip } = await diverged();
  await git(sb, sb.work, "fetch", "-q", "origin");
  const r = await ask(sb, "r\n", [FLAGS.dryRun]);
  assert.equal(r.status, 0, out(r));
  assert.doesNotMatch(r.stdout, PROMPT);
  assert.match(r.stdout, /a real run asks whether to rebase onto origin\/main/);
  assert.equal(await tip(sb), localTip);
});

test("rebase: --force does not answer the question; Enter skips", OPTS, async () => {
  const { sb, localTip } = await diverged();
  const r = await ask(sb, "\n", [FLAGS.force]);
  assert.equal(r.status, 0, out(r));
  assert.match(r.stdout, PROMPT);
  assert.match(r.stdout, /main -> origin\/main: diverged from origin; left as is/);
  assert.match(r.stdout, /Still diverged {3}: 1 branch\(es\):\r?\n\s+main/);
  assert.equal(await tip(sb), localTip);
});

test("rebase: conflicting commits: aborted and everything restored", OPTS, async () => {
  const { sb, localTip } = await diverged({ remote: ["shared.txt", "remote\n"], local: ["shared.txt", "local\n"] });
  write(sb, "staged.txt", "x\n");
  await git(sb, sb.work, "add", "staged.txt");
  const r = await ask(sb, "r\n");
  assert.equal(r.status, 0, out(r));
  assert.match(r.stdout, /rebase stopped .*aborted, branch left as it was/);
  assert.equal(rebasing(sb), false, out(r));
  assert.equal(await git(sb, sb.work, "branch", "--show-current"), "main");
  assert.equal(await tip(sb), localTip);
  assert.equal(read(sb, "staged.txt"), "x\n");
  assert.match(r.stdout, /Still diverged/);
});

test("rebase: uncommitted edits that conflict: rebased, file named, stash kept", OPTS, async () => {
  const { sb, remoteTip } = await diverged({ remote: ["shared.txt", "remote\n"] });
  write(sb, "shared.txt", "uncommitted\n");
  const r = await ask(sb, "r\n");
  assert.equal(r.status, 0, out(r));
  assert.match(r.stdout, /restoring your uncommitted edits conflicted in:\r?\n\s+shared\.txt/);
  assert.match(r.stdout, /still saved in 'git stash list'/);
  assert.equal(await tip(sb, "HEAD~1"), remoteTip, out(r));
  assert.notEqual(await git(sb, sb.work, "stash", "list"), "");
  assert.doesNotMatch(r.stdout, /Still diverged/);
});

test("rebase: untracked file in the way: nothing changes and the run continues", OPTS, async () => {
  const { sb, localTip } = await diverged();
  write(sb, "remote.txt", "mine\n");
  const r = await ask(sb, "r\n");
  assert.equal(r.status, 0, out(r));
  assert.match(r.stdout, /rebase (did not run|stopped)/);
  assert.equal(rebasing(sb), false, out(r));
  assert.equal(await git(sb, sb.work, "branch", "--show-current"), "main");
  assert.equal(await tip(sb), localTip);
  assert.equal(read(sb, "remote.txt"), "mine\n");
  assert.match(r.stdout, /==> Summary/);
});

test("rebase: keeps a local merge commit and moves no other branch", OPTS, async () => {
  const { sb, remoteTip } = await diverged();
  await git(sb, sb.work, "switch", "-q", "-c", "side", "HEAD~1");
  await commitFile(sb, sb.work, "side.txt", "s\n", "side change");
  await git(sb, sb.work, "switch", "-q", "main");
  await git(sb, sb.work, "merge", "-q", "--no-ff", "-m", "merge side", "side");
  await git(sb, sb.work, "branch", "marker", "HEAD^1");
  const marker = await tip(sb, "marker"), side = await tip(sb, "side");
  await git(sb, sb.work, "config", "rebase.updateRefs", "true");

  const r = await ask(sb, "r\n");
  assert.equal(r.status, 0, out(r));
  assert.equal(await git(sb, sb.work, "log", "-1", "--format=%s"), "merge side", out(r));
  assert.equal((await git(sb, sb.work, "log", "-1", "--format=%P")).split(" ").length, 2, out(r));
  await git(sb, sb.work, "merge-base", "--is-ancestor", remoteTip, "HEAD");
  assert.equal(await tip(sb, "marker"), marker);
  assert.equal(await tip(sb, "side"), side);
});

test("rebase: diverged branch that is not checked out is not asked about", OPTS, async () => {
  const { sb, localTip } = await diverged();
  await git(sb, sb.work, "switch", "-q", "-c", "elsewhere");
  const r = await ask(sb, "r\n");
  assert.equal(r.status, 0, out(r));
  assert.doesNotMatch(r.stdout, PROMPT);
  assert.match(r.stdout, /left as is \(switch to main and re-run to rebase it\)/);
  assert.equal(await tip(sb, "main"), localTip);
});

test("rebase: --confirm also asks before the rebase", async () => {
  const { sb, localTip } = await diverged();
  const r = await ask(sb, "y\nr\nn\n", ["--confirm", "--skip-tags"]);
  assert.equal(r.status, 0, out(r));
  assert.match(r.stdout, /skipped: git -c rebase\.updateRefs=false rebase/);
  assert.match(r.stdout, /rebase did not run; left as is/);
  assert.equal(await tip(sb), localTip);
});

// Keeps --test-name-pattern="^<area>:" selecting a whole area (see the header).
const AREA = /^(cli|branch|tag|worktree|rebase): /;
test("cli: every test name starts with an area prefix", () => {
  assert.deepEqual(cases.map(([name]) => name).filter((name) => !AREA.test(name)), []);
});

nodeTest.describe("gitx clean", { concurrency: CONCURRENCY }, () => {
  for (const args of cases) nodeTest(...args);
});
