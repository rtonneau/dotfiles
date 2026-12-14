// Tests for `homerepo add` (scripts/managers/homerepo.py), run through bin/homerepo. Every
// store, project and HOME is a temp folder, so the real repo and home are never touched.
// Run: node --test tests/managers/homerepo-add.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { spawnSync } = require("child_process");
const { BASH, BIN_DIR, tmpdir, cleanup } = require("./helpers");

const HOMEREPO = path.join(BIN_DIR, "homerepo");
const fwd = (p) => p.replace(/\\/g, "/");
const HEADER3 = "| Path | What it is | Instructions |\n| --- | --- | --- |\n";
const HEADER = "| Path | What it is | Instructions | GitHub |\n| --- | --- | --- | --- |\n";
const HAND = "| `~/hand` | Hand written row | `~/hand/AGENTS.md` | |\n";
test.after(cleanup);

function setup({ table = HEADER + HAND + "\nAdd a row.\n" } = {}) {
  const root = tmpdir("homerepo-add-");
  const home = path.join(root, "home"), store = path.join(root, "store");
  fs.mkdirSync(home); fs.mkdirSync(store);
  const agents = path.join(store, "AGENTS.md");
  fs.writeFileSync(agents, "# HOMEREPO\n\n## Projects\n\n" + table);
  return { root, home, store, agents };
}
function project(s, name, files = {}) {
  const dir = path.join(s.home, name);
  fs.mkdirSync(dir, { recursive: true });
  for (const [f, text] of Object.entries(files)) fs.writeFileSync(path.join(dir, f), text);
  return dir;
}
// The projects `homerepo add --scan` finds: the "extra" folders of a temp overrides file
// (DEV_DIR is empty, so nothing is scanned; PROJ_STORE points at no table).
function findEnv(s, extra = []) {
  const cfg = path.join(s.root, "projects.json");
  fs.writeFileSync(cfg, JSON.stringify({ extra }));
  return { PROJ_CONFIG: cfg, PROJ_CACHE_DIR: path.join(s.root, "cache"), PROJ_STORE: path.join(s.root, "no-store.md") };
}
// HOME and PROJ_HOME both point at the sandbox home (Windows ignores HOME for ~).
const baseEnv = (s) => ({ ...process.env, HOME: s.home, PROJ_HOME: s.home, DEV_DIR: "",
  GIT_CEILING_DIRECTORIES: s.root, GIT_TERMINAL_PROMPT: "0", ...(s.env || findEnv(s)) });
const run = (s, cwd, ...args) =>
  spawnSync(BASH, [HOMEREPO, "add", "--store", s.store, ...args], { cwd, encoding: "utf8", env: baseEnv(s) });
const text = (s) => fs.readFileSync(s.agents, "utf8");

test("adds a row for the current directory, after the last row", () => {
  const s = setup();
  const p = project(s, "alpha", { "AGENTS.md": "# Alpha\n\nAlpha does things.\n" });
  const r = run(s, p);
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /add\s+~\/alpha/);
  assert.match(text(s), /\| `~\/hand` .*\n\| `~\/alpha` \| Alpha does things\. \| `~\/alpha\/AGENTS\.md` \| \|\n\nAdd a row\./);
});

test("a second run is ok and adds no duplicate", () => {
  const s = setup();
  const p = project(s, "alpha", { "AGENTS.md": "# A\n\nText.\n" });
  assert.equal(run(s, p).status, 0);
  const before = text(s);
  const r = run(s, p);
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /ok\s+~\/alpha/);
  assert.equal(text(s), before);
});

test("--desc wins, and on an existing row replaces only the description", () => {
  const s = setup();
  const p = project(s, "alpha", { "AGENTS.md": "# A\n\nFile text.\n" });
  assert.match(run(s, p, "--desc", "Given text").stdout, /add/);
  assert.match(text(s), /\| `~\/alpha` \| Given text \| `~\/alpha\/AGENTS\.md` \|/);
  const r = run(s, p, "--desc", "Newer text");
  assert.match(r.stdout, /update\s+~\/alpha/);
  assert.match(text(s), /\| `~\/alpha` \| Newer text \| `~\/alpha\/AGENTS\.md` \|/);
  assert.equal(text(s).match(/\| `~\/alpha` \|/g).length, 1);
});

test("description falls back to README.md, then TODO; instructions to CLAUDE.md, then none", () => {
  const s = setup();
  const a = project(s, "a", { "README.md": "# R\n\nReadme text.\n", "CLAUDE.md": "@AGENTS.md\n" });
  const b = project(s, "b");
  const r = run(s, b);
  assert.equal(run(s, a).status, 0);
  assert.match(r.stdout + r.stderr, /no description/i);
  assert.match(text(s), /\| `~\/a` \| Readme text\. \| `~\/a\/CLAUDE\.md` \|/);
  assert.match(text(s), /\| `~\/b` \| TODO: describe \| none \|/);
});

test("a path outside HOME is written absolute", () => {
  const s = setup();
  const outside = path.join(s.root, "elsewhere");
  fs.mkdirSync(outside);
  assert.equal(run(s, s.root, outside, "--desc", "X").status, 0);
  assert.ok(text(s).includes("| `" + fwd(fs.realpathSync(outside)) + "` | X |"));
});

test("a path with spaces and a description containing | work", () => {
  const s = setup();
  const p = project(s, "my proj", { "AGENTS.md": "# T\n\nUses a | b pipes.\n" });
  assert.equal(run(s, p).status, 0);
  assert.match(text(s), /\| `~\/my proj` \| Uses a {1,2}b pipes\. \|/);
  assert.match(run(s, p).stdout, /ok/);
});

test("works when the table is the last block and the file has no trailing newline", () => {
  const s = setup({ table: HEADER + HAND.trimEnd() });
  const p = project(s, "alpha", {});
  assert.equal(run(s, p, "--desc", "D").status, 0, "");
  assert.match(text(s), /hand` .*\n\| `~\/alpha` \| D \| none \| \|\n$/);
});

test("missing store, missing table header and a non-directory fail without writing", () => {
  const s = setup({ table: "no table here\n" });
  const p = project(s, "alpha", {});
  let r = run(s, p);
  assert.equal(r.status, 1);
  assert.match(r.stderr, /homerepo add: .*table/);
  assert.equal(text(s), "# HOMEREPO\n\n## Projects\n\nno table here\n");
  r = spawnSync(BASH, [HOMEREPO, "add", "--store", path.join(s.root, "nope")], { cwd: p, encoding: "utf8", env: baseEnv(s) });
  assert.equal(r.status, 1);
  assert.match(r.stderr, /no store at .*homerepo setup/);
  fs.writeFileSync(s.agents, HEADER);
  r = run(s, p, path.join(p, "missing"));
  assert.equal(r.status, 1);
  assert.match(r.stderr, /not a directory/);
});

test("--dry-run writes nothing", () => {
  const s = setup();
  const before = text(s);
  const r = run(s, project(s, "alpha", {}), "--dry-run");
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /would/);
  assert.equal(text(s), before);
});

test("--scan lists projects missing from the table; --yes adds them", () => {
  const s = setup();
  const a = project(s, "scan-a", { "AGENTS.md": "# A\n\nScanned A.\n" });
  const h = project(s, "hand", {});
  s.env = findEnv(s, [a, h]);
  let r = run(s, s.root, "--scan");
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /scan-a/);
  assert.doesNotMatch(r.stdout, /would add\s+~\/hand/);
  assert.doesNotMatch(text(s), /scan-a/);
  r = run(s, s.root, "--scan", "--yes");
  assert.equal(r.status, 0, r.stderr);
  assert.match(text(s), /\| `~\/scan-a` \| Scanned A\. \|/);
  assert.equal(text(s).match(/\| `~\/hand`/g).length, 1);
});

test("a wrapped first paragraph becomes one description, cut to 160 chars", () => {
  const s = setup();
  const a = project(s, "wrap", { "AGENTS.md": "# W\n\nOne library that owns every read,\nexposed as a CLI\n  and a server.\n- a list\n" });
  assert.equal(run(s, a).status, 0);
  assert.match(text(s), /\| `~\/wrap` \| One library that owns every read, exposed as a CLI and a server\. \|/);
  const long = project(s, "long", { "README.md": "word ".repeat(30).trim() + "\nmore " .repeat(30) + "\n\nNext paragraph.\n" });
  assert.equal(run(s, long).status, 0);
  const cell = text(s).match(/\| `~\/long` \| ([^|]*) \|/)[1];
  assert.equal(cell.length, 160);
  assert.doesNotMatch(cell, /Next/);
});

// A store inside a git repo that tracks a bare remote, like homerepo/<host>-<user>.
const GIT_ENV = { GIT_AUTHOR_NAME: "t", GIT_AUTHOR_EMAIL: "t@t", GIT_COMMITTER_NAME: "t", GIT_COMMITTER_EMAIL: "t@t" };
function git(cwd, ...args) {
  const r = spawnSync("git", args, { cwd, encoding: "utf8", env: { ...process.env, ...GIT_ENV } });
  assert.equal(r.status, 0, `git ${args.join(" ")}: ${r.stderr}`);
  return r.stdout.trimEnd();
}
function gitSetup() {
  const s = setup();
  const remote = path.join(s.root, "remote.git"), repo = path.join(s.root, "repo");
  git(s.root, "init", "-q", "--bare", "-b", "main", remote);
  git(s.root, "init", "-q", "-b", "main", repo);
  const store = path.join(repo, "homerepo", "dev-x");
  fs.mkdirSync(store, { recursive: true });
  fs.copyFileSync(s.agents, path.join(store, "AGENTS.md"));
  fs.writeFileSync(path.join(repo, "other.txt"), "one\n");
  git(repo, "add", ".");
  git(repo, "commit", "-q", "-m", "init");
  git(repo, "remote", "add", "origin", remote);
  git(repo, "push", "-q", "-u", "origin", "main");
  Object.assign(s, { store, agents: path.join(store, "AGENTS.md"), repo, remote });
  return s;
}
const gitRun = (s, cwd, ...args) =>
  spawnSync(BASH, [HOMEREPO, "add", "--store", s.store, ...args], { cwd, encoding: "utf8",
    env: { ...baseEnv(s), ...GIT_ENV } });

test("a change is committed alone and pushed", () => {
  const s = gitSetup();
  fs.writeFileSync(path.join(s.repo, "other.txt"), "two\n");
  fs.writeFileSync(path.join(s.repo, "staged.txt"), "s\n");
  git(s.repo, "add", "staged.txt");
  const p = project(s, "alpha", { "AGENTS.md": "# A\n\nAlpha.\n" });
  const r = gitRun(s, p);
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /commit\s+chore\(homerepo\): add ~\/alpha to dev-x\n/);
  assert.match(r.stdout, /push\s+main/);
  assert.doesNotMatch(r.stdout, /next/);
  assert.equal(git(s.repo, "log", "-1", "--format=%s"), "chore(homerepo): add ~/alpha to dev-x");
  assert.equal(git(s.repo, "show", "--name-only", "--format=", "HEAD"), "homerepo/dev-x/AGENTS.md");
  assert.equal(git(s.repo, "status", "--porcelain"), " M other.txt\nA  staged.txt");
  assert.equal(git(s.remote, "rev-parse", "main"), git(s.repo, "rev-parse", "HEAD"));
});

test("an update is committed as update; a run that changes nothing commits nothing", () => {
  const s = gitSetup();
  const p = project(s, "alpha", {});
  assert.equal(gitRun(s, p, "--desc", "One").status, 0);
  const r = gitRun(s, p, "--desc", "Two");
  assert.equal(r.status, 0, r.stderr);
  assert.equal(git(s.repo, "log", "-1", "--format=%s"), "chore(homerepo): update ~/alpha in dev-x");
  const head = git(s.repo, "rev-parse", "HEAD");
  const ok = gitRun(s, p);
  assert.match(ok.stdout, /ok\s+~\/alpha/);
  assert.doesNotMatch(ok.stdout, /commit/);
  assert.equal(git(s.repo, "rev-parse", "HEAD"), head);
});

test("--no-commit and --dry-run make no commit", () => {
  const s = gitSetup();
  const head = git(s.repo, "rev-parse", "HEAD");
  const p = project(s, "alpha", {});
  let r = gitRun(s, p, "--dry-run");
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /would: commit chore\(homerepo\): add ~\/alpha to dev-x\nwould: push\n/);
  r = gitRun(s, p, "--no-commit");
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /next\s+commit /);
  assert.doesNotMatch(r.stdout, /commit\s+chore/);
  assert.equal(git(s.repo, "rev-parse", "HEAD"), head);
  assert.match(git(s.repo, "status", "--porcelain"), /M homerepo\/dev-x\/AGENTS\.md/);
});

// Another device pushes a commit to the remote (a clone, an edit of other.txt, a push).
function pushFromElsewhere(s, name = "other") {
  const clone = path.join(s.root, "clone-" + name);
  git(s.root, "clone", "-q", s.remote, clone);
  fs.writeFileSync(path.join(clone, "other.txt"), name + "\n");
  git(clone, "commit", "-q", "-am", "elsewhere " + name);
  git(clone, "push", "-q");
}

test("a remote ahead is pulled before the table is read, then the change is pushed", () => {
  const s = gitSetup();
  pushFromElsewhere(s);
  const r = gitRun(s, project(s, "alpha", {}));
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /pull\s+1 commit\(s\) from origin\/main\n/);
  assert.match(r.stdout, /push\s+main/);
  assert.equal(git(s.repo, "log", "-2", "--format=%s"), "chore(homerepo): add ~/alpha to dev-x\nelsewhere other");
  assert.equal(git(s.remote, "rev-parse", "main"), git(s.repo, "rev-parse", "HEAD"));
});

test("an unpushed local commit is rebased on the remote (dirty tree kept), then pushed", () => {
  const s = gitSetup();
  git(s.repo, "remote", "set-url", "--push", "origin", path.join(s.root, "gone.git"));
  assert.equal(gitRun(s, project(s, "alpha", {})).status, 1);   // committed, push rejected
  git(s.repo, "remote", "set-url", "--push", "origin", s.remote);
  pushFromElsewhere(s);
  fs.writeFileSync(path.join(s.repo, "dirty.txt"), "d\n");
  const r = gitRun(s, project(s, "beta", {}));
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /pull\s+1 commit\(s\) from origin\/main, 1 local rebased/);
  assert.equal(git(s.repo, "log", "-3", "--format=%s"),
    "chore(homerepo): add ~/beta to dev-x\nchore(homerepo): add ~/alpha to dev-x\nelsewhere other");
  assert.equal(git(s.remote, "rev-parse", "main"), git(s.repo, "rev-parse", "HEAD"));
  assert.equal(git(s.repo, "status", "--porcelain"), "?? dirty.txt");
});

test("a pull that conflicts is undone and exits 1 before the table is written", () => {
  const s = gitSetup();
  fs.writeFileSync(path.join(s.repo, "other.txt"), "mine\n");
  git(s.repo, "commit", "-q", "-am", "mine");
  pushFromElsewhere(s);
  const head = git(s.repo, "rev-parse", "HEAD"), before = text(s);
  const r = gitRun(s, project(s, "alpha", {}));
  assert.equal(r.status, 1);
  assert.match(r.stderr, /could not pull origin\/main/);
  assert.equal(git(s.repo, "rev-parse", "HEAD"), head);
  assert.equal(text(s), before);
  assert.equal(git(s.repo, "status", "--porcelain"), "");
});

test("--dry-run announces the pull and --no-commit skips it; neither fetches", () => {
  const s = gitSetup();
  pushFromElsewhere(s);
  const p = project(s, "alpha", {});
  let r = gitRun(s, p, "--dry-run");
  assert.match(r.stdout, /would: pull origin\/main\n/);
  r = gitRun(s, p, "--no-commit");
  assert.doesNotMatch(r.stdout, /pull/);
  assert.notEqual(git(s.repo, "rev-parse", "origin/main"), git(s.remote, "rev-parse", "main"));
});

test("a store outside a git repo gets a note and exit 0", () => {
  const s = setup();
  const r = run(s, project(s, "alpha", {}));
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /note\s+.* is not in a git repo; not committed/);
  assert.match(text(s), /~\/alpha/);
});

test("a failed push keeps the commit and exits 1", () => {
  const s = gitSetup();
  git(s.repo, "remote", "set-url", "origin", path.join(s.root, "gone.git"));
  const r = gitRun(s, project(s, "alpha", {}));
  assert.equal(r.status, 1);
  assert.match(r.stdout, /commit\s+chore/);
  assert.match(r.stdout, /next\s+git push/);
  assert.notEqual(r.stderr, "");
  assert.equal(git(s.repo, "log", "-1", "--format=%s"), "chore(homerepo): add ~/alpha to dev-x");
});

test("a detached HEAD commits but does not push", () => {
  const s = gitSetup();
  git(s.repo, "checkout", "-q", "--detach");
  const before = git(s.remote, "rev-parse", "main");
  const r = gitRun(s, project(s, "alpha", {}));
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /commit\s+chore/);
  assert.match(r.stdout, /note\s+detached HEAD; not pushed/);
  assert.equal(git(s.remote, "rev-parse", "main"), before);
});

test("--scan --yes commits every added row in one commit", () => {
  const s = gitSetup();
  const a = project(s, "scan-a", {}), b = project(s, "scan-b", {});
  s.env = findEnv(s, [a, b]);
  const r = gitRun(s, s.root, "--scan", "--yes");
  assert.equal(r.status, 0, r.stderr);
  assert.equal(git(s.repo, "log", "-1", "--format=%s"), "chore(homerepo): add 2 projects to dev-x");
  assert.equal(git(s.repo, "log", "-1", "--format=%b"), "- add ~/scan-a\n- add ~/scan-b");
});

test("--scan refuses a path or --desc, and --yes needs --scan (exit 2)", () => {
  const s = setup();
  assert.equal(run(s, s.root, "--scan", s.home).status, 2);
  assert.equal(run(s, s.root, "--scan", "--desc", "x").status, 2);
  const r = run(s, s.root, "--yes");
  assert.equal(r.status, 2);
  assert.match(r.stderr, /--yes only goes with --scan/);
  assert.equal(run(s, s.root, "--sca").status, 2, "abbreviated options are refused");
});

test("--scan with nothing missing says so", () => {
  const s = setup();
  s.env = findEnv(s, [project(s, "hand", {})]);
  const r = run(s, s.root, "--scan");
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /scan: every known project is in the table/);
});

// Without --store, the store is <overlay>/homerepo/<host>-<user>/ with the overlay from DOTFILES_PRIVATE.
const runOverlay = (s, overlay, cwd, ...args) =>
  spawnSync(BASH, [HOMEREPO, "add", ...args], { cwd, encoding: "utf8",
    env: { ...baseEnv(s), DOTFILES_PRIVATE: overlay, PROJ_HOST: "box", PROJ_USER: "a" } });

test("default store is in the overlay from DOTFILES_PRIVATE", () => {
  const s = setup();
  const overlay = path.join(s.root, "overlay");
  const store = path.join(overlay, "homerepo", "box-a");
  fs.mkdirSync(store, { recursive: true });
  fs.copyFileSync(s.agents, path.join(store, "AGENTS.md"));
  const p = project(s, "alpha", { "AGENTS.md": "# A\n\nAlpha text.\n" });
  const r = runOverlay(s, overlay, p, "--no-commit");
  assert.equal(r.status, 0, r.stderr);
  assert.match(fs.readFileSync(path.join(store, "AGENTS.md"), "utf8"), /\| `~\/alpha` \| Alpha text\. \|/);
  assert.equal(text(s).includes("alpha"), false, "the --store fixture is untouched");
});

test("missing overlay: exit 1 naming the path and how to create it, nothing written", () => {
  const s = setup();
  const gone = path.join(s.root, "no-overlay");
  const p = project(s, "alpha", { "AGENTS.md": "# A\n\nText.\n" });
  const r = runOverlay(s, gone, p);
  assert.equal(r.status, 1);
  assert.ok(r.stderr.includes(gone), r.stderr);
  assert.match(r.stderr, /git clone <url> /);
  assert.match(r.stderr, /git init /);
  assert.ok(!fs.existsSync(gone));
});


// GitHub column: the URL comes from the folder's origin remote; an old 3-column table is upgraded.
function repoWith(s, name, remote) {
  const p = project(s, name, { "AGENTS.md": "# A\n\nText.\n" });
  git(p, "init", "-q");
  if (remote) git(p, "remote", "add", "origin", remote);
  return p;
}

test("a new row gets the GitHub URL of origin (https, ssh and .git forms); other hosts stay empty", () => {
  const s = setup();
  for (const [name, remote] of [["h", "https://github.com/own/h.git"], ["g", "git@github.com:own/g.git"],
                                ["o", "https://gitlab.com/own/o.git"], ["n", ""]]) {
    assert.equal(run(s, repoWith(s, name, remote)).status, 0);
  }
  assert.match(text(s), /`~\/h` .* \| https:\/\/github\.com\/own\/h \|\n/);
  assert.match(text(s), /`~\/g` .* \| https:\/\/github\.com\/own\/g \|\n/);
  assert.match(text(s), /`~\/o` .* \| \|\n/);
  assert.match(text(s), /`~\/n` .* \| \|\n/);
});

test("an existing row's GitHub cell is refreshed, and its description is kept", () => {
  const s = setup();
  const p = repoWith(s, "alpha", "");
  assert.equal(run(s, p, "--desc", "Keep me").status, 0);
  git(p, "remote", "add", "origin", "https://github.com/own/alpha");
  const r = run(s, p);
  assert.match(r.stdout, /update\s+~\/alpha github/);
  assert.match(text(s), /`~\/alpha` \| Keep me \| `~\/alpha\/AGENTS\.md` \| https:\/\/github\.com\/own\/alpha \|\n/);
  assert.equal(run(s, p, "--desc", "New text").status, 0);
  assert.match(text(s), /`~\/alpha` \| New text \| `~\/alpha\/AGENTS\.md` \| https:\/\/github\.com\/own\/alpha \|\n/);
});

test("an old 3-column table is upgraded on the first write and rows with a folder are backfilled", () => {
  const s = setup({ table: HEADER3 + "| `~/old` | Old | none |\n| `~/gone` | Gone | none |\n\nAfter.\n" });
  repoWith(s, "old", "git@github.com:own/old.git");
  const p = repoWith(s, "alpha", "");
  const r = run(s, p);
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /upgrade\s+projects table: add GitHub column/);
  assert.equal(text(s), "# HOMEREPO\n\n## Projects\n\n" + HEADER +
    "| `~/old` | Old | none | https://github.com/own/old |\n| `~/gone` | Gone | none | |\n" +
    "| `~/alpha` | Text. | `~/alpha/AGENTS.md` | |\n\nAfter.\n");
  assert.doesNotMatch(run(s, p).stdout, /upgrade/);
});

test("--dry-run announces the upgrade and writes nothing", () => {
  const s = setup({ table: HEADER3 + "| `~/hand` | Hand written row | `~/hand/AGENTS.md` |\n\nAdd a row.\n" });
  const before = text(s);
  const r = run(s, repoWith(s, "alpha", ""), "--dry-run");
  assert.match(r.stdout, /upgrade\s+projects table/);
  assert.equal(text(s), before);
});
