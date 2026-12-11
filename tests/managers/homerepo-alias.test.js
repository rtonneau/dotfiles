// Tests for `homerepo alias`, `unalias` and `remove` (scripts/managers/homerepo.py), run through
// bin/homerepo. Every store, project and HOME is a temp folder, so the real repo and home are never touched.
// Run: node --test tests/managers/homerepo-alias.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { spawnSync } = require("child_process");
const { BASH, BIN_DIR, tmpdir, cleanup } = require("./helpers");

const HOMEREPO = path.join(BIN_DIR, "homerepo");
const fwd = (p) => p.replace(/\\/g, "/");
test.after(cleanup);

const HEAD = "# HOMEREPO\n\nIntro text.\n\n";
const PROJECTS = "| Path | What it is | Instructions | GitHub |\n| --- | --- | --- | --- |\n" +
  "| `${DEV_DIR}/alpha` | a | x | |\n| `${DEV_DIR}/beta` | b | x | |\n| `${DEV_DIR}/gone` | c | x | |\n";
const TAIL = "\nTrailing text.\n";
const ALIASES = "\n| Alias | Project |\n| --- | --- |\n| a1 | `alpha` |\n| a2 | `alpha` |\n| b | `beta` |\n";

// A store folder whose table lists <root>/dev/{alpha,beta} (repos) and a missing folder `gone`;
// dev/g1/dup and dev/g2/dup are repos too (two projects named dup).
function sandbox(content = HEAD + PROJECTS + TAIL) {
  const root = tmpdir("homerepo-alias-");
  const dev = path.join(root, "dev"), home = path.join(root, "home"), store = path.join(root, "store");
  for (const r of ["alpha", "beta"]) fs.mkdirSync(path.join(dev, r, ".git"), { recursive: true });
  for (const g of ["g1", "g2"]) fs.mkdirSync(path.join(dev, g, "dup", ".git"), { recursive: true });
  fs.mkdirSync(home); fs.mkdirSync(store);
  fs.writeFileSync(path.join(store, "AGENTS.md"), content);
  return { root, dev, home, store, agents: path.join(store, "AGENTS.md"), cache: path.join(root, "cache") };
}
const GIT_ENV = { GIT_AUTHOR_NAME: "t", GIT_AUTHOR_EMAIL: "t@t", GIT_COMMITTER_NAME: "t", GIT_COMMITTER_EMAIL: "t@t" };
function git(cwd, ...args) {
  const r = spawnSync("git", args, { cwd, encoding: "utf8", env: { ...process.env, ...GIT_ENV } });
  assert.equal(r.status, 0, `git ${args.join(" ")}: ${r.stderr}`);
  return r.stdout.trimEnd();
}
// The store inside a git repo that tracks a bare remote, like homerepo/<host>-<user>.
function gitSandbox(content) {
  const s = sandbox(content);
  const remote = path.join(s.root, "remote.git"), repo = path.join(s.root, "repo");
  git(s.root, "init", "-q", "--bare", remote);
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
function run(s, args, extra = {}) {
  const env = { ...process.env, ...GIT_ENV, DEV_DIR: s.dev, HOME: s.home, PROJ_HOME: s.home, PROJ_CACHE_DIR: s.cache,
    PROJ_CONFIG: path.join(s.root, "none.json"), PROJ_HOST: "TestBox", PROJ_USER: "tester",
    GIT_CEILING_DIRECTORIES: s.root, GIT_TERMINAL_PROMPT: "0",
    DOTFILES_PRIVATE: path.join(s.root, "no-overlay"), ...extra };
  const withStore = args.includes("--store") ? args : [...args, "--store", s.store];
  const r = spawnSync(BASH, [HOMEREPO, ...withStore], { encoding: "utf8", env });
  assert.equal(r.error, undefined, String(r.error));
  return r;
}
const text = (s) => fs.readFileSync(s.agents, "utf8");

test("alias creates the Aliases table after the projects table and keeps the other text", () => {
  const s = sandbox();
  const r = run(s, ["alias", "al", "beta"]);
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /^add\s+alias al -> beta\n/);
  assert.equal(text(s), HEAD + PROJECTS + "\n| Alias | Project |\n| --- | --- |\n| al | `beta` |\n" + TAIL);
});

test("alias adds a row to an existing table and updates the target of an existing alias", () => {
  const s = sandbox(HEAD + PROJECTS + ALIASES + TAIL);
  let r = run(s, ["alias", "bb", "g1/dup"]);
  assert.equal(r.status, 0, r.stderr);
  assert.equal(text(s), HEAD + PROJECTS + ALIASES + "| bb | `g1/dup` |\n" + TAIL);
  r = run(s, ["alias", "a1", "beta"]);
  assert.match(r.stdout, /^update\s+alias a1 -> beta\n/);
  assert.equal(text(s), HEAD + PROJECTS + ALIASES.replace("| a1 | `alpha` |", "| a1 | `beta` |") + "| bb | `g1/dup` |\n" + TAIL);
  const before = text(s);
  r = run(s, ["alias", "a1", "beta"]);
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /^ok\s+alias a1 -> beta\n/);
  assert.equal(text(s), before);
});

test("alias accepts a path target", () => {
  const s = sandbox();
  const r = run(s, ["alias", "pa", path.join(s.dev, "beta")]);
  assert.equal(r.status, 0, r.stderr);
  assert.ok(text(s).includes(`| pa | \`${fwd(path.join(s.dev, "beta"))}\` |`));
});

test("alias errors change nothing: unknown target, another alias, missing folder, ambiguous, bad name", () => {
  const s = sandbox(HEAD + PROJECTS + ALIASES + TAIL);
  const before = text(s);
  for (const [args, re] of [
    [["alias", "x", "nope"], /no project named 'nope'/],
    [["alias", "x", "a1"], /is an alias/],
    [["alias", "x", path.join(s.dev, "missing")], /is not a folder/],
    [["alias", "x y", "alpha"], /not an alias name/],
    [["alias", "x", "al|pha"], /no \| or `/],
  ]) {
    const r = run(s, args);
    assert.equal(r.status, 1, args.join(" "));
    assert.match(r.stderr, re);
    assert.equal(text(s), before);
  }
  const amb = run(s, ["alias", "x", "dup"]);
  assert.equal(amb.status, 1);
  assert.match(amb.stderr, /ambiguous/);
  assert.equal(text(s), before);
});

test("alias with the name of a repo warns and is still written", () => {
  const s = sandbox();
  const r = run(s, ["alias", "beta", "g1/dup"]);
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /^warn\s+alias 'beta' has the same name as a project\n/);
  assert.match(text(s), /\| beta \| `g1\/dup` \|/);
});

test("unalias removes the row and keeps the other text; an unknown alias exits 1", () => {
  const s = sandbox(HEAD + PROJECTS + ALIASES + TAIL);
  let r = run(s, ["unalias", "a2"]);
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /^unalias\s+a2\n/);
  assert.equal(text(s), HEAD + PROJECTS + ALIASES.replace("| a2 | `alpha` |\n", "") + TAIL);
  const before = text(s);
  r = run(s, ["unalias", "a2"]);
  assert.equal(r.status, 1);
  assert.match(r.stderr, /homerepo unalias: no alias 'a2'/);
  assert.equal(text(s), before);
  assert.equal(run(sandbox(), ["unalias", "x"]).status, 1, "no Aliases table");
});

test("remove drops the row and every alias of the folder, by name, alias, parent/name or path", () => {
  for (const query of ["beta", "b", null]) {
    const s = sandbox(HEAD + PROJECTS + ALIASES + TAIL);
    const r = run(s, ["remove", query || path.join(s.dev, "beta")]);
    assert.equal(r.status, 0, r.stderr);
    assert.match(r.stdout, /^remove\s+\$\{DEV_DIR\}\/beta\nunalias\s+b\n/);
    assert.equal(text(s), HEAD + PROJECTS.replace("| `${DEV_DIR}/beta` | b | x | |\n", "") +
      ALIASES.replace("| b | `beta` |\n", "") + TAIL);
  }
  const s = sandbox(HEAD + PROJECTS + ALIASES + TAIL);
  const r = run(s, ["remove", "a2"]);
  assert.match(r.stdout, /^remove\s+\$\{DEV_DIR\}\/alpha\nunalias\s+a1\nunalias\s+a2\n/);
  assert.equal(text(s), HEAD + PROJECTS.replace("| `${DEV_DIR}/alpha` | a | x | |\n", "") +
    "\n| Alias | Project |\n| --- | --- |\n| b | `beta` |\n" + TAIL);
});

test("remove works for a row whose folder is gone, and without an Aliases table", () => {
  const s = sandbox();
  const r = run(s, ["remove", "gone"]);
  assert.equal(r.status, 0, r.stderr);
  assert.equal(text(s), HEAD + PROJECTS.replace("| `${DEV_DIR}/gone` | c | x | |\n", "") + TAIL);
});

test("remove of a project without a row, or an ambiguous one, exits 1 and changes nothing", () => {
  const s = sandbox(HEAD + PROJECTS + ALIASES + TAIL);
  const before = text(s);
  let r = run(s, ["remove", "nope"]);
  assert.equal(r.status, 1);
  assert.match(r.stderr, /homerepo remove: no row for 'nope'/);
  r = run(s, ["remove", "g1/dup"]);   // a repo, but not in the table
  assert.equal(r.status, 1);
  assert.match(r.stderr, /no row for/);
  assert.equal(text(s), before);
});

test("--dry-run prints the actions and writes nothing", () => {
  const s = sandbox(HEAD + PROJECTS + ALIASES + TAIL);
  const before = text(s);
  for (const [args, re] of [
    [["alias", "x", "beta"], /^add\s+alias x -> beta\n/],
    [["unalias", "b"], /^unalias\s+b\n/],
    [["remove", "beta"], /^remove\s+\$\{DEV_DIR\}\/beta\nunalias\s+b\n/],
  ]) {
    const r = run(s, [...args, "--dry-run"]);
    assert.equal(r.status, 0, r.stderr);
    assert.match(r.stdout, re);
    assert.equal(text(s), before);
  }
  const git = gitSandbox(HEAD + PROJECTS + ALIASES + TAIL);
  const r = run(git, ["unalias", "b", "--dry-run"]);
  assert.match(r.stdout, /would: commit chore\(homerepo\): unalias b in dev-x\nwould: push\n/);
});

test("--no-commit changes the table only", () => {
  const s = gitSandbox(HEAD + PROJECTS + ALIASES + TAIL);
  const head = git(s.repo, "rev-parse", "HEAD");
  const r = run(s, ["unalias", "b", "--no-commit"]);
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /next\s+commit /);
  assert.equal(git(s.repo, "rev-parse", "HEAD"), head);
  assert.match(git(s.repo, "status", "--porcelain"), /M homerepo\/dev-x\/AGENTS\.md/);
});

test("each command commits only the store's AGENTS.md and pushes", () => {
  const s = gitSandbox(HEAD + PROJECTS + ALIASES + TAIL);
  fs.writeFileSync(path.join(s.repo, "other.txt"), "two\n");
  const subject = () => git(s.repo, "log", "-1", "--format=%s");
  for (const [args, msg, body] of [
    [["alias", "al", "g1/dup"], "chore(homerepo): alias al -> g1/dup in dev-x", ""],
    [["unalias", "a1"], "chore(homerepo): unalias a1 in dev-x", ""],
    [["remove", "alpha"], "chore(homerepo): remove ${DEV_DIR}/alpha from dev-x", "- unalias a2"],
  ]) {
    const r = run(s, args);
    assert.equal(r.status, 0, r.stderr);
    assert.ok(r.stdout.includes(`commit   ${msg}\n`), r.stdout);
    assert.match(r.stdout, /push\s+main/);
    assert.equal(subject(), msg);
    assert.equal(git(s.repo, "log", "-1", "--format=%b").trim(), body);
    assert.equal(git(s.repo, "show", "--name-only", "--format=", "HEAD"), "homerepo/dev-x/AGENTS.md");
    assert.equal(git(s.remote, "rev-parse", "main"), git(s.repo, "rev-parse", "HEAD"));
  }
  assert.equal(git(s.repo, "status", "--porcelain"), " M other.txt");
});

test("a failed push keeps the commit and exits 1", () => {
  const s = gitSandbox(HEAD + PROJECTS + ALIASES + TAIL);
  git(s.repo, "remote", "set-url", "origin", path.join(s.root, "gone.git"));
  const r = run(s, ["unalias", "b"]);
  assert.equal(r.status, 1);
  assert.match(r.stdout, /commit\s+chore\(homerepo\): unalias b in dev-x/);
  assert.match(r.stdout, /next\s+git push/);
  assert.equal(git(s.repo, "log", "-1", "--format=%s"), "chore(homerepo): unalias b in dev-x");
});

test("a CRLF file and a file without a final newline keep their line ends", () => {
  const crlf = (HEAD + PROJECTS + TAIL).replace(/\n/g, "\r\n");
  const s = sandbox(crlf);
  assert.equal(run(s, ["alias", "al", "beta"]).status, 0);
  assert.equal(text(s), (HEAD + PROJECTS + "\n| Alias | Project |\n| --- | --- |\n| al | `beta` |\n" + TAIL).replace(/\n/g, "\r\n"));
  const bare = sandbox(HEAD + PROJECTS + ALIASES.trimEnd());
  assert.equal(run(bare, ["unalias", "b"]).status, 0);
  assert.equal(text(bare), HEAD + PROJECTS + ALIASES.replace("\n| b | `beta` |\n", ""));
});

test("without --store the overlay is required, and the store is the overlay's", () => {
  const s = sandbox();
  for (const args of [["alias", "x", "beta"], ["unalias", "x"], ["remove", "beta"]]) {
    const bare = spawnSync(BASH, [HOMEREPO, ...args], { encoding: "utf8",
      env: { ...process.env, DEV_DIR: s.dev, HOME: s.home, PROJ_HOME: s.home, DOTFILES_PRIVATE: path.join(s.root, "none") } });
    assert.equal(bare.status, 1, bare.stderr);
    assert.match(bare.stderr, /private overlay .* does not exist/);
  }
  const overlay = path.join(s.root, "overlay"), store = path.join(overlay, "homerepo", "testbox-tester");
  fs.mkdirSync(store, { recursive: true });
  fs.copyFileSync(s.agents, path.join(store, "AGENTS.md"));
  const r = spawnSync(BASH, [HOMEREPO, "alias", "al", "beta", "--no-commit"], { encoding: "utf8",
    env: { ...process.env, DEV_DIR: s.dev, HOME: s.home, PROJ_HOME: s.home, PROJ_CACHE_DIR: s.cache,
      PROJ_CONFIG: path.join(s.root, "none.json"), PROJ_HOST: "TestBox", PROJ_USER: "tester", DOTFILES_PRIVATE: overlay } });
  assert.equal(r.status, 0, r.stderr);
  assert.match(fs.readFileSync(path.join(store, "AGENTS.md"), "utf8"), /\| al \| `beta` \|/);
});

// Pretty output: forced with MANAGER_ASSUME_TTY=1 (stdout is a pipe here), colors off with NO_COLOR.
const PRETTY = { MANAGER_ASSUME_TTY: "1", NO_COLOR: "1" };

test("pretty action lines get a symbol before the same padded verb", () => {
  const s = sandbox(HEAD + PROJECTS + ALIASES + TAIL);
  let r = run(s, ["alias", "al", "beta", "--no-commit"], PRETTY);
  assert.equal(r.status, 0, r.stderr);
  assert.equal(r.stdout.split("\n")[0], "+ add      alias al -> beta");
  assert.match(r.stdout, /\n\u00b7 next     commit /);
  r = run(s, ["alias", "al", "alpha", "--no-commit"], PRETTY);
  assert.equal(r.stdout.split("\n")[0], "~ update   alias al -> alpha");
  r = run(s, ["alias", "al", "alpha", "--no-commit"], PRETTY);
  assert.equal(r.stdout.split("\n")[0], "\u2713 ok       alias al -> alpha");
  r = run(s, ["remove", "alpha", "--no-commit", "--dry-run"], PRETTY);
  assert.equal(r.stdout.split("\n")[0], "\u2212 remove   ${DEV_DIR}/alpha");
  assert.match(r.stdout, /\n\u2212 unalias  a1\n/);
});

test("pretty action lines are colored unless NO_COLOR, and --plain gives today's text", () => {
  const s = sandbox(HEAD + PROJECTS + ALIASES + TAIL);
  let r = run(s, ["unalias", "b", "--no-commit", "--dry-run"], { MANAGER_ASSUME_TTY: "1", NO_COLOR: "" });
  assert.equal(r.stdout, "\x1b[31m\u2212\x1b[0m \x1b[31munalias\x1b[0m  b\n");
  r = run(s, ["unalias", "b", "--no-commit", "--dry-run", "--plain"], PRETTY);
  assert.equal(r.stdout, "unalias  b\n");
});
