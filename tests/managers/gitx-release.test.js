// Tests for `gitx release` (scripts/managers/gitx.py), run through bin/gitx. Run: node --test tests/managers/gitx-release.test.js
// Each test builds fake Claude (CLAUDE_CONFIG_DIR) and Codex (CODEX_HOME) homes in os.tmpdir() holding
// a fake release.js that prints its argv and cwd as JSON and exits with FAKE_RELEASE_EXIT.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { spawnSync } = require("child_process");

const { BASH, BIN_DIR, tmpdir, cleanup } = require("./helpers");

const GITX = path.join(BIN_DIR, "gitx");
const RELEASE_JS = path.join("skills", "gps", "scripts", "release.js");
test.after(cleanup);

const FAKE = `"use strict";
console.log(JSON.stringify({ script: __filename, argv: process.argv.slice(2), cwd: process.cwd() }));
process.exit(Number(process.env.FAKE_RELEASE_EXIT || 0));
`;

function fakeRelease(root) {
  const file = path.join(root, RELEASE_JS);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, FAKE);
  return file;
}

// claude: install a Claude copy; codex: Codex cache versions to create (each with release.js).
function sandbox({ claude = false, codex = [] } = {}) {
  const root = tmpdir("gitx-release-");
  const sb = { root, claude: path.join(root, "claude"), codex: path.join(root, "codex"),
    work: path.join(root, "work") };
  fs.mkdirSync(sb.work, { recursive: true });
  fs.mkdirSync(path.join(sb.claude, "plugins"), { recursive: true });
  if (claude) {
    const install = path.join(sb.claude, "plugins", "cache", "grill-plan-ship", "grill-plan-ship", "4.2.3");
    sb.claudeScript = fakeRelease(install);
    fs.writeFileSync(path.join(sb.claude, "plugins", "installed_plugins.json"), JSON.stringify({
      version: 2, plugins: { "grill-plan-ship@grill-plan-ship": [{ scope: "user", installPath: install, version: "4.2.3" }] },
    }));
  }
  sb.codexScripts = {};
  for (const v of codex)
    sb.codexScripts[v] = fakeRelease(path.join(sb.codex, "plugins", "cache", "grill-plan-ship", "grill-plan-ship", v));
  return sb;
}

function run(sb, args, { extra = {}, cwd = sb.work } = {}) {
  const env = { ...process.env, CLAUDE_CONFIG_DIR: sb.claude, CODEX_HOME: sb.codex, NO_COLOR: "1" };
  delete env.FAKE_RELEASE_EXIT;
  Object.assign(env, extra);
  const r = spawnSync(BASH, [GITX, "release", ...args], { cwd, env, encoding: "utf8" });
  assert.equal(r.error, undefined, String(r.error));
  const out = (r.stdout || "") + (r.stderr || "");
  const line = (r.stdout || "").split(/\r?\n/).find((l) => l.startsWith("{"));
  return { status: r.status, out, call: line ? JSON.parse(line) : null };
}

const same = (a, b) => assert.equal(fs.realpathSync(a).toLowerCase(), fs.realpathSync(b).toLowerCase());

test("no flag: runs Claude's release.js in the current folder with no argument", () => {
  const sb = sandbox({ claude: true, codex: ["9.0.0"] });
  const r = run(sb, []);
  assert.equal(r.status, 0, r.out);
  same(r.call.script, sb.claudeScript);
  assert.deepEqual(r.call.argv, []);
  same(r.call.cwd, sb.work);
});

test("forwards the action flags as given", () => {
  const sb = sandbox({ claude: true });
  const r = run(sb, ["--version", "2.1.0", "--approve-post-bump", "--json"]);
  assert.equal(r.status, 0, r.out);
  assert.deepEqual(r.call.argv, ["--version", "2.1.0", "--approve-post-bump", "--json"]);
  assert.deepEqual(run(sb, ["--push"]).call.argv, ["--push"]);
  assert.deepEqual(run(sb, ["--publish", "--version", "3.0.0"]).call.argv, ["--version", "3.0.0", "--publish"]);
});

test("passes release.js's exit code through", () => {
  const sb = sandbox({ claude: true });
  assert.equal(run(sb, [], { extra: { FAKE_RELEASE_EXIT: "1" } }).status, 1);
  assert.equal(run(sb, [], { extra: { FAKE_RELEASE_EXIT: "2" } }).status, 2);
});

test("no Claude install: falls back to the highest Codex version (numeric order)", () => {
  const sb = sandbox({ codex: ["4.9.0", "4.10.0", "notes"] });
  const r = run(sb, []);
  assert.equal(r.status, 0, r.out);
  same(r.call.script, sb.codexScripts["4.10.0"]);
});

test("an invalid installed_plugins.json counts as no Claude install", () => {
  const sb = sandbox({ codex: ["4.2.3"] });
  fs.writeFileSync(path.join(sb.claude, "plugins", "installed_plugins.json"), "{not json");
  const r = run(sb, []);
  assert.equal(r.status, 0, r.out);
  same(r.call.script, sb.codexScripts["4.2.3"]);
});

test("nothing installed: [FAIL] with the install hint, exit 1", () => {
  const sb = sandbox();
  const r = run(sb, ["--version", "1.0.0"]);
  assert.equal(r.status, 1, r.out);
  assert.match(r.out, /\[FAIL\] gps release\.js not found/);
  assert.match(r.out, /ai plugins install gps/);
  assert.equal(r.call, null);
});

test("--dry-run prints the command and runs only the read-only preview (--json kept)", () => {
  const sb = sandbox({ claude: true });
  const r = run(sb, ["--dry-run", "--version", "2.1.0", "--push", "--json"]);
  assert.equal(r.status, 0, r.out);
  assert.match(r.out, /\[DRY-RUN\] would run: node .*release\.js --version 2\.1\.0 --push --json/);
  assert.deepEqual(r.call.argv, ["--json"]);
});

test("<project>: runs release.js in the project folder found by homerepo find", () => {
  const sb = sandbox({ claude: true });
  const dev = path.join(sb.root, "dev"), proj = path.join(dev, "G", "myproj");
  fs.mkdirSync(path.join(proj, ".git"), { recursive: true });
  const home = path.join(sb.root, "home");
  fs.mkdirSync(home, { recursive: true });
  const extra = { DEV_DIR: dev, PROJ_HOME: home, HOME: home, PROJ_CONFIG: path.join(sb.root, "projects.json"),
    PROJ_CACHE_DIR: path.join(sb.root, "cache"), PROJ_STORE: path.join(sb.root, "store.md"),
    PROJ_HOST: "TestBox", PROJ_USER: "tester", DOTFILES_PRIVATE: path.join(sb.root, "no-overlay") };
  const r = run(sb, ["myproj"], { extra });
  assert.equal(r.status, 0, r.out);
  same(r.call.cwd, proj);
  const missing = run(sb, ["nosuchproj"], { extra });
  assert.equal(missing.status, 1, missing.out);
  assert.match(missing.out, /gitx release:/);
});
