// Tests for `gitx pr` (scripts/managers/gitx.py), run through bin/gitx. Run: node --test tests/managers/gitx-pr.test.js
// Each test builds a bare remote and a working clone in os.tmpdir() and puts a fake gh first on PATH:
// it logs its arguments to <root>/gh.log and answers from <root>/gh.json, so nothing touches GitHub.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { spawnSync } = require("child_process");

const { BASH, BIN_DIR, tmpdir, cleanup, nodeCli, isolatedBinDir, isolatedPath } = require("./helpers");

const GITX = path.join(BIN_DIR, "gitx");
test.after(cleanup);

// PATH without the real gh: on Windows its gh.exe would win over the fake gh.cmd.
const SYSTEM_PATH = isolatedBinDir(["gh"]);

// gh.json maps "<command> <subcommand>" to { out, err, code }, or to a list of them, one per call
// (the last one repeats). "<folder>: <command> <subcommand>" wins, for tests with several repos.
const FAKE_GH = `"use strict";
const fs = require("fs"), path = require("path");
const root = path.join(__dirname, "..");
const argv = process.argv.slice(2), key = argv.slice(0, 2).join(" ");
const log = path.join(root, "gh.log");
const dir = path.basename(process.cwd());
fs.appendFileSync(log, JSON.stringify({ dir, argv }) + "\\n");
const answers = JSON.parse(fs.readFileSync(path.join(root, "gh.json"), "utf8"));
let a = answers[dir + ": " + key] || answers[key];
if (Array.isArray(a)) {
  const n = fs.readFileSync(log, "utf8").split("\\n").filter(Boolean).map((l) => JSON.parse(l))
    .filter((c) => c.argv.slice(0, 2).join(" ") === key).length;
  a = a[Math.min(n, a.length) - 1];
}
a = a || { err: "unexpected gh " + argv.join(" "), code: 99 };
if (a.out !== undefined) process.stdout.write(typeof a.out === "string" ? a.out : JSON.stringify(a.out));
if (a.err) process.stderr.write(a.err + "\\n");
process.exitCode = a.code || 0;
`;

const NO_PR = { err: 'no pull requests found for branch "x"', code: 1 };
const URL_7 = "https://github.com/o/r/pull/7";
const DEFAULTS = {
  "repo view": { out: { defaultBranchRef: { name: "main" } } },
  "pr view": NO_PR,
  "pr create": { out: URL_7 + "\n" },
};

function git(sb, cwd, ...args) {
  const r = spawnSync("git", args, { cwd, env: sb.env, encoding: "utf8" });
  assert.equal(r.status, 0, `git ${args.join(" ")} failed:\n${r.stdout}${r.stderr}`);
  return r.stdout.trim();
}

function sandbox(answers = {}) {
  const root = tmpdir("gitx-pr-");
  const config = path.join(root, "gitconfig");
  fs.writeFileSync(config, ["[user]", "\tname = Test", "\temail = test@example.com", "[init]",
    "\tdefaultBranch = main", "[core]", "\tautocrlf = false", ""].join("\n"));
  const env = { ...process.env, GIT_CONFIG_GLOBAL: config, GIT_CONFIG_NOSYSTEM: "1",
    GIT_TERMINAL_PROMPT: "0", NO_COLOR: "1" };
  for (const k of ["GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GITX_ASSUME_TTY", "MANAGER_ASSUME_TTY"])
    delete env[k];
  for (const k of Object.keys(env)) if (k.toUpperCase() === "PATH") delete env[k];
  env.PATH = isolatedPath(path.join(root, "bin"), SYSTEM_PATH);
  nodeCli(path.join(root, "bin"), "gh", FAKE_GH);
  const sb = { root, env, remote: path.join(root, "remote.git"), work: path.join(root, "work") };
  answer(sb, answers);
  git(sb, root, "init", "-q", "--bare", "-b", "main", sb.remote);
  git(sb, root, "clone", "-q", sb.remote, sb.work);
  commit(sb, "init.txt", "initial");
  git(sb, sb.work, "push", "-q", "-u", "origin", "main");
  return sb;
}

function answer(sb, answers) {
  fs.writeFileSync(path.join(sb.root, "gh.json"), JSON.stringify({ ...DEFAULTS, ...answers }));
}

function commit(sb, file, message) {
  fs.writeFileSync(path.join(sb.work, file), message + "\n");
  git(sb, sb.work, "add", "-A");
  git(sb, sb.work, "commit", "-q", "-m", message);
}

// A sandbox on branch feat/x with one commit to propose.
function onBranch(answers) {
  const sb = sandbox(answers);
  git(sb, sb.work, "switch", "-q", "-c", "feat/x");
  commit(sb, "x.txt", "feat: x");
  return sb;
}

function run(sb, args, { env = {}, input = "", cwd = sb.work } = {}) {
  const r = spawnSync(BASH, [GITX, "pr", ...args], { cwd, env: { ...sb.env, ...env }, input, encoding: "utf8" });
  assert.equal(r.error, undefined, String(r.error));
  return { status: r.status, stdout: r.stdout, out: r.stdout + r.stderr };
}

function ghCalls(sb, key) {
  const log = path.join(sb.root, "gh.log");
  if (!fs.existsSync(log)) return [];
  return fs.readFileSync(log, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l))
    .filter((c) => c.argv.slice(0, 2).join(" ") === key);
}

const created = (sb) => ghCalls(sb, "pr create").map((c) => c.argv.slice(2));
const branches = (sb, cwd) => git(sb, cwd, "for-each-ref", "--format=%(refname:short)", "refs/heads").split("\n");
const subject = (sb, cwd, ref) => git(sb, cwd, "log", "-1", "--format=%s", ref);
const state = (sb) => [git(sb, sb.work, "status", "--porcelain", "--branch"),
  git(sb, sb.work, "for-each-ref"), git(sb, sb.remote, "for-each-ref")].join("\n");

// Runs gitx pr, expecting exit 1 with `message` and an untouched repo and remote.
function refuses(sb, args, message, opts) {
  const before = state(sb);
  const r = run(sb, args, opts);
  assert.equal(r.status, 1, r.out);
  assert.match(r.out, message);
  assert.equal(state(sb), before);
  assert.deepEqual(created(sb), []);
  return r;
}

test("pr without a subcommand prints the help", () => {
  const r = run(sandbox(), []);
  assert.equal(r.status, 0, r.out);
  assert.match(r.stdout, /usage: gitx pr/);
});

test("open pushes the branch and creates the PR from the commits", () => {
  const sb = onBranch();
  const r = run(sb, ["open"]);
  assert.equal(r.status, 0, r.out);
  assert.equal(subject(sb, sb.remote, "feat/x"), "feat: x");
  assert.equal(git(sb, sb.work, "rev-parse", "--abbrev-ref", "@{u}"), "origin/feat/x");
  assert.deepEqual(created(sb), [["--fill", "--base", "main"]]);
  assert.match(r.stdout, /pull\/7/);
});

test("open passes title, body, base and draft on", () => {
  const sb = onBranch();
  const r = run(sb, ["open", "--title", "My title", "--body", "Text", "--base", "dev", "--draft"]);
  assert.equal(r.status, 0, r.out);
  assert.deepEqual(created(sb), [["--fill", "--base", "dev", "--title", "My title", "--body", "Text", "--draft"]]);
});

test("open pushes to an open PR and prints its URL", () => {
  const sb = onBranch({ "pr view": { out: { number: 7, state: "OPEN", url: URL_7 } } });
  const r = run(sb, ["open", "--title", "Other"]);
  assert.equal(r.status, 0, r.out);
  assert.match(r.stdout, /#7 is already open: https:\/\/github\.com\/o\/r\/pull\/7/);
  assert.equal(subject(sb, sb.remote, "feat/x"), "feat: x");
  assert.deepEqual(created(sb), []);
});

test("open creates a new PR when the branch's last one was merged", () => {
  const sb = onBranch({ "pr view": { out: { number: 6, state: "MERGED", url: "u" } } });
  assert.equal(run(sb, ["open"]).status, 0);
  assert.equal(created(sb).length, 1);
});

test("open on the default branch needs --branch", () => {
  const sb = sandbox();
  commit(sb, "x.txt", "feat: x");
  refuses(sb, ["open"], /--branch <name>/);
});

test("open --branch creates the branch and reports main's unpushed commits", () => {
  const sb = sandbox();
  commit(sb, "x.txt", "feat: x");
  const r = run(sb, ["open", "--branch", "feat/x"]);
  assert.equal(r.status, 0, r.out);
  assert.match(r.stdout, /1 unpushed commit\(s\) of 'main'/);
  assert.equal(git(sb, sb.work, "branch", "--show-current"), "feat/x");
  assert.equal(subject(sb, sb.work, "main"), "feat: x");
  assert.equal(subject(sb, sb.remote, "main"), "initial");
  assert.equal(subject(sb, sb.remote, "feat/x"), "feat: x");
});

test("open --branch refuses an existing or invalid name, and another branch than the default", () => {
  const sb = sandbox();
  git(sb, sb.work, "branch", "taken");
  commit(sb, "x.txt", "feat: x");
  refuses(sb, ["open", "--branch", "taken"], /already exists/);
  refuses(sb, ["open", "--branch", "a..b"], /not a valid branch name/);
  git(sb, sb.work, "switch", "-q", "-c", "feat/x");
  refuses(sb, ["open", "--branch", "feat/y"], /'feat\/x' is checked out/);
});

test("open with uncommitted changes and no terminal stops and names the flags", () => {
  const sb = onBranch();
  fs.writeFileSync(path.join(sb.work, "stray.txt"), "x\n");
  const r = refuses(sb, ["open"], /stray\.txt/);
  assert.match(r.out, /--commit/);
  assert.match(r.out, /--skip-uncommitted/);
});

test("open --commit commits everything, also as the only change on a new branch", () => {
  const sb = sandbox();
  fs.writeFileSync(path.join(sb.work, "new.txt"), "x\n");
  const r = run(sb, ["open", "--branch", "feat/new", "--commit", "feat: new"]);
  assert.equal(r.status, 0, r.out);
  assert.equal(subject(sb, sb.remote, "feat/new"), "feat: new");
  assert.equal(subject(sb, sb.work, "main"), "initial");
  assert.equal(git(sb, sb.work, "status", "--porcelain"), "");
});

test("open --skip-uncommitted leaves the changes out", () => {
  const sb = onBranch();
  fs.writeFileSync(path.join(sb.work, "stray.txt"), "x\n");
  const r = run(sb, ["open", "--skip-uncommitted"]);
  assert.equal(r.status, 0, r.out);
  assert.match(r.stdout, /Left out: 1 uncommitted/);
  assert.equal(git(sb, sb.work, "status", "--porcelain"), "?? stray.txt");
  assert.equal(subject(sb, sb.remote, "feat/x"), "feat: x");
});

test("open asks in a terminal: all, skip, or cancel by default", () => {
  const tty = (input) => ({ env: { GITX_ASSUME_TTY: "1" }, input });
  const dirty = () => {
    const sb = onBranch();
    fs.writeFileSync(path.join(sb.work, "stray.txt"), "x\n");
    return sb;
  };
  let sb = dirty();
  assert.equal(run(sb, ["open"], tty("a\nfix: stray\n")).status, 0);
  assert.equal(subject(sb, sb.remote, "feat/x"), "fix: stray");
  sb = dirty();
  assert.equal(run(sb, ["open"], tty("s\n")).status, 0);
  assert.equal(git(sb, sb.work, "status", "--porcelain"), "?? stray.txt");
  refuses(dirty(), ["open"], /Cancelled/, tty("\n"));
  refuses(dirty(), ["open"], /Cancelled/, tty(""));
});

test("open refuses --commit with --skip-uncommitted", () => {
  assert.equal(run(onBranch(), ["open", "--commit", "x", "--skip-uncommitted"]).status, 2);
});

test("open stops when there is nothing to propose", () => {
  const sb = sandbox();
  git(sb, sb.work, "switch", "-q", "-c", "empty");
  refuses(sb, ["open"], /Nothing to propose/);
});

test("open stops on a detached HEAD", () => {
  const sb = onBranch();
  git(sb, sb.work, "switch", "-q", "--detach");
  refuses(sb, ["open"], /Detached HEAD/);
});

test("open relays a gh error before changing anything", () => {
  refuses(onBranch({ "repo view": { err: "run gh auth login", code: 4 } }), ["open"], /gh auth login/);
});

test("open without gh says where to get it", () => {
  const sb = onBranch();
  const bin = path.join(sb.root, "empty-bin");
  fs.mkdirSync(bin);
  refuses(sb, ["open"], /gh not found/, { env: { PATH: isolatedPath(bin, SYSTEM_PATH) } });
});

test("open says the branch is pushed when creating the PR fails", () => {
  const sb = onBranch({ "pr create": { err: "boom", code: 1 } });
  const r = run(sb, ["open"]);
  assert.equal(r.status, 1, r.out);
  assert.match(r.out, /boom/);
  assert.match(r.out, /'feat\/x' is pushed/);
  assert.equal(subject(sb, sb.remote, "feat/x"), "feat: x");
});

test("open --dry-run prints the plan and changes nothing", () => {
  const sb = sandbox();
  fs.writeFileSync(path.join(sb.work, "new.txt"), "x\n");
  const before = state(sb);
  const r = run(sb, ["open", "--branch", "feat/x", "--commit", "feat: x", "--dry-run"]);
  assert.equal(r.status, 0, r.out);
  assert.equal(state(sb), before);
  assert.deepEqual(branches(sb, sb.remote), ["main"]);
  assert.deepEqual(created(sb), []);
  assert.deepEqual(r.stdout.trim().split(/\r?\n/), [
    "[dry-run] git switch --no-track -c feat/x",
    "[dry-run] git add -A",
    "[dry-run] git commit -m feat: x",
    "[dry-run] git push -u origin feat/x",
    "[dry-run] gh pr create --fill --base main",
  ]);
});
