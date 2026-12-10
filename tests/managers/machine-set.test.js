// Tests for `machine set` (scripts/managers/machine.py), run through bin/machine.
// Linux/macOS: every run gets its own HOME and XDG_CONFIG_HOME, so the real ~/.config is
// never touched. Windows: MACHINE_USER_ENV points the User-scope environment at a JSON file
// in os.tmpdir(), so HKCU\Environment is never read or written; MACHINE_CHECK_ENV swaps
// check-env.ps1 for a fake that prints what it sees (one test runs the real check-env.ps1).
// Run: node --test tests/managers/machine-set.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { spawnSync } = require("child_process");
const { BASH, BIN_DIR, IS_WIN, tmpdir, cleanup } = require("./helpers");

const MACHINE = path.join(BIN_DIR, "machine");
const skip = IS_WIN ? "Linux/macOS only" : false;
const winOnly = IS_WIN ? false : "Windows only";
const VARS = ["DEV_DIR", "G4_ROOT", "STUDIES_ROOT"];

test.after(cleanup);

// ----------------------------------------------------------------- Linux / macOS

function sandbox() {
  const home = tmpdir("machine-set-home-");
  const xdg = path.join(home, ".config");
  return { home, xdg, file: path.join(xdg, "dotfiles", "dev-env.sh") };
}

// stdin is not a terminal here (spawnSync pipes it), so the manager never prompts.
function run(sb, args = [], env = {}) {
  const childEnv = { ...process.env, HOME: sb.home, XDG_CONFIG_HOME: sb.xdg, ...env };
  if (!("DEV_DIR" in env)) delete childEnv.DEV_DIR;
  for (const [k, v] of Object.entries(env)) if (v === undefined) delete childEnv[k];
  const r = spawnSync(BASH, [MACHINE, "set", ...args], { env: childEnv, encoding: "utf8", input: "" });
  return { code: r.status, out: (r.stdout || "") + (r.stderr || "") };
}

// DEV_DIR as a new shell would see it after sourcing the file.
function sourced(file) {
  const r = spawnSync(BASH, ["-c", 'unset DEV_DIR; . "$1"; printf %s "$DEV_DIR"', "_", file], { encoding: "utf8" });
  return r.stdout;
}

test("--dev-dir writes the Dev env file and validates", { skip }, () => {
  const sb = sandbox();
  const dev = tmpdir("machine-set-dev-");
  const r = run(sb, ["--dev-dir", dev + "/"]);
  assert.equal(r.code, 0, r.out);
  assert.match(r.out, /\[OK\] DEV_DIR set: /);
  assert.match(r.out, /\[OK\] DEV_DIR = /);
  assert.match(r.out, /\[NOTE\] Restart your shell/);
  assert.equal(sourced(sb.file), dev);
});

test("a value with a quote survives the round trip", { skip }, () => {
  const sb = sandbox();
  const dev = path.join(tmpdir("machine-set-dev-"), "it's here");
  fs.mkdirSync(dev);
  assert.equal(run(sb, ["--dev-dir", dev]).code, 0);
  assert.equal(sourced(sb.file), dev);
});

test("~ is expanded", { skip }, () => {
  const sb = sandbox();
  fs.mkdirSync(path.join(sb.home, "DEV"));
  assert.equal(run(sb, ["--dev-dir", "~/DEV"]).code, 0);
  assert.equal(sourced(sb.file), path.join(sb.home, "DEV"));
});

test("not a directory: FAIL, exit 1, nothing written", { skip }, () => {
  const sb = sandbox();
  const r = run(sb, ["--dev-dir", path.join(sb.home, "missing")]);
  assert.equal(r.code, 1);
  assert.match(r.out, /\[FAIL\] DEV_DIR='.*missing' is not an existing directory - nothing changed/);
  assert.ok(!fs.existsSync(sb.file));
});

test("--dry-run writes nothing", { skip }, () => {
  const sb = sandbox();
  const dev = tmpdir("machine-set-dev-");
  const r = run(sb, ["--dev-dir", dev, "--dry-run"]);
  assert.equal(r.code, 0, r.out);
  assert.match(r.out, /would: write DEV_DIR=/);
  assert.ok(!fs.existsSync(sb.file));
});

test("same value again: SKIP, no backup", { skip }, () => {
  const sb = sandbox();
  const dev = tmpdir("machine-set-dev-");
  run(sb, ["--dev-dir", dev]);
  const r = run(sb, ["--dev-dir", dev]);
  assert.equal(r.code, 0);
  assert.match(r.out, /\[SKIP\] DEV_DIR already set to /);
  assert.deepEqual(fs.readdirSync(path.dirname(sb.file)), ["dev-env.sh"]);
});

test("a new value backs up the previous file", { skip }, () => {
  const sb = sandbox();
  const a = tmpdir("machine-set-a-"), b = tmpdir("machine-set-b-");
  run(sb, ["--dev-dir", a]);
  const r = run(sb, ["--dev-dir", b]);
  assert.equal(r.code, 0, r.out);
  assert.match(r.out, /\[BACKUP\] /);
  assert.match(r.out, /\[OK\] DEV_DIR changed: .* -> /);
  const files = fs.readdirSync(path.dirname(sb.file));
  const bak = files.find((f) => f.startsWith("dev-env.sh.bak."));
  assert.ok(bak, files.join(","));
  assert.equal(sourced(path.join(path.dirname(sb.file), bak)), a);
  assert.equal(sourced(sb.file), b);
});

test("no option, file already set: SKIP, keeps it", { skip }, () => {
  const sb = sandbox();
  const dev = tmpdir("machine-set-dev-");
  run(sb, ["--dev-dir", dev]);
  const r = run(sb);
  assert.equal(r.code, 0, r.out);
  assert.match(r.out, /\[SKIP\] DEV_DIR already set: .* \(from .*dev-env\.sh\)/);
});

test("no option, DEV_DIR only in the environment: SKIP", { skip }, () => {
  const sb = sandbox();
  const dev = tmpdir("machine-set-dev-");
  const r = run(sb, [], { DEV_DIR: dev });
  assert.equal(r.code, 0, r.out);
  assert.match(r.out, /\[SKIP\] DEV_DIR already set: .* \(from the environment\)/);
  assert.ok(!fs.existsSync(sb.file));
});

test("no option, nothing set, no terminal: FAIL, exit 1", { skip }, () => {
  const sb = sandbox();
  const r = run(sb);
  assert.equal(r.code, 1);
  assert.match(r.out, /\[FAIL\] DEV_DIR is not set and there is no terminal to ask: pass --dev-dir <path>/);
});

test("--g4-root / --studies-root are refused on Linux/macOS (ADR 0004)", { skip }, () => {
  const sb = sandbox();
  const r = run(sb, ["--g4-root", sb.home]);
  assert.equal(r.code, 2);
  assert.match(r.out, /Windows only/);
  assert.ok(!fs.existsSync(sb.file));
});

test("unknown option: exit 2", () => {
  assert.equal(run(sandbox(), ["--bogus"]).code, 2);
});

// ----------------------------------------------------------------- Windows (through the seam)

// A fake check-env: prints the three variables it sees, exits 0.
function fakeCheckEnv() {
  const file = path.join(tmpdir("machine-set-check-"), "check-env.js");
  fs.writeFileSync(file, `for (const n of ${JSON.stringify(VARS)}) console.log("  [SEEN] " + n + "=" + (process.env[n] || ""));\n`);
  return JSON.stringify([process.execPath, file]);
}

function winSandbox() {
  const root = tmpdir("machine-set-win-");
  return { root, store: path.join(root, "user-env.json") };
}

function winRun(sb, args = [], { realCheck = false } = {}) {
  const env = { ...process.env, MACHINE_USER_ENV: sb.store, NO_COLOR: "1" };
  for (const n of VARS) delete env[n];
  delete env.MACHINE_CHECK_ENV;
  if (!realCheck) env.MACHINE_CHECK_ENV = fakeCheckEnv();
  const r = spawnSync(BASH, [MACHINE, "set", ...args], { env, encoding: "utf8", input: "" });
  return { code: r.status, out: (r.stdout || "") + (r.stderr || "") };
}

const userEnv = (sb) => (fs.existsSync(sb.store) ? JSON.parse(fs.readFileSync(sb.store, "utf8")) : {});

// A DEV_DIR and G4_ROOT that check-env.ps1 accepts.
function geant4Tree(root) {
  const dev = path.join(root, "DEV");
  fs.mkdirSync(path.join(dev, "vcpkg", "scripts", "buildsystems"), { recursive: true });
  fs.writeFileSync(path.join(dev, "vcpkg", "scripts", "buildsystems", "vcpkg.cmake"), "");
  fs.mkdirSync(path.join(dev, "GEANT4", "SIM"), { recursive: true });
  fs.mkdirSync(path.join(dev, "GEANT4", "geant4-v11.9.9-source"), { recursive: true });
  const g4 = path.join(dev, "GEANT4", "geant4-v11.9.9-install");
  fs.mkdirSync(path.join(g4, "lib", "cmake", "Geant4"), { recursive: true });
  fs.writeFileSync(path.join(g4, "lib", "cmake", "Geant4", "Geant4Config.cmake"), "");
  return { dev, g4 };
}

test("Windows: sets the three User-scope variables and validates with check-env.ps1", { skip: winOnly }, () => {
  const sb = winSandbox();
  const { dev, g4 } = geant4Tree(sb.root);
  const studies = path.join(sb.root, "studies");
  const r = winRun(sb, ["--dev-dir", dev + "\\", "--g4-root", g4, "--studies-root", studies], { realCheck: true });
  assert.equal(r.code, 0, r.out);
  assert.match(r.out, /\[OK\] DEV_DIR set: /);
  assert.match(r.out, /\[OK\] G4_ROOT set: /);
  assert.match(r.out, /\[OK\] created .*studies/);
  assert.match(r.out, /\[OK\] DEV_DIR = /);
  assert.match(r.out, /\[OK\] Geant4 11\.9\.9: install and source tree match/);
  assert.match(r.out, /\[NOTE\] Restart your terminals/);
  assert.deepEqual(userEnv(sb), { DEV_DIR: dev, G4_ROOT: g4, STUDIES_ROOT: studies });
});

test("Windows: check-env sees the new values in the same run", { skip: winOnly }, () => {
  const sb = winSandbox();
  const { dev, g4 } = geant4Tree(sb.root);
  const r = winRun(sb, ["--dev-dir", dev, "--g4-root", g4]);
  assert.equal(r.code, 0, r.out);
  assert.match(r.out, /-- validating \(check-env\.ps1\)/);
  assert.ok(r.out.includes(`[SEEN] DEV_DIR=${dev}`), r.out);
  assert.ok(r.out.includes(`[SEEN] G4_ROOT=${g4}`), r.out);
  assert.match(r.out, /\[SKIP\] STUDIES_ROOT is not set \(optional; pass --studies-root <path> to set it\)/);
});

test("Windows: same value again (other case, trailing slash): SKIP", { skip: winOnly }, () => {
  const sb = winSandbox();
  const { dev, g4 } = geant4Tree(sb.root);
  winRun(sb, ["--dev-dir", dev, "--g4-root", g4]);
  const r = winRun(sb, ["--dev-dir", dev.toUpperCase() + "\\", "--g4-root", g4]);
  assert.equal(r.code, 0, r.out);
  assert.match(r.out, /\[SKIP\] DEV_DIR already set to /);
  assert.match(r.out, /\[SKIP\] G4_ROOT already set to /);
  assert.doesNotMatch(r.out, /\[NOTE\]/);
  assert.equal(userEnv(sb).DEV_DIR, dev);
});

test("Windows: a new value is reported as a change", { skip: winOnly }, () => {
  const sb = winSandbox();
  const a = tmpdir("machine-set-a-"), b = tmpdir("machine-set-b-");
  fs.writeFileSync(sb.store, JSON.stringify({ DEV_DIR: a, G4_ROOT: a }));
  const r = winRun(sb, ["--dev-dir", b]);
  assert.equal(r.code, 0, r.out);
  assert.ok(r.out.includes(`[OK] DEV_DIR changed: ${a} -> ${b}`), r.out);
  assert.match(r.out, /\[SKIP\] G4_ROOT already set: /);
  assert.equal(userEnv(sb).DEV_DIR, b);
});

test("Windows: not a directory: FAIL, exit 1, nothing written", { skip: winOnly }, () => {
  const sb = winSandbox();
  const r = winRun(sb, ["--dev-dir", path.join(sb.root, "missing"), "--g4-root", sb.root]);
  assert.equal(r.code, 1);
  assert.match(r.out, /\[FAIL\] DEV_DIR='.*missing' is not an existing directory - nothing changed/);
  assert.equal(userEnv(sb).DEV_DIR, undefined);
});

test("Windows: --dry-run writes nothing and creates no folder", { skip: winOnly }, () => {
  const sb = winSandbox();
  const { dev, g4 } = geant4Tree(sb.root);
  const studies = path.join(sb.root, "studies");
  const r = winRun(sb, ["--dev-dir", dev, "--g4-root", g4, "--studies-root", studies, "--dry-run"]);
  assert.equal(r.code, 0, r.out);
  assert.match(r.out, /would: set DEV_DIR=.* \(User scope\)/);
  assert.match(r.out, /would: create .*studies/);
  assert.ok(r.out.includes(`[SEEN] DEV_DIR=${dev}`), r.out);
  assert.ok(!fs.existsSync(sb.store));
  assert.ok(!fs.existsSync(studies));
});

test("Windows: no option, nothing set, no terminal: FAIL for DEV_DIR and G4_ROOT, exit 1", { skip: winOnly }, () => {
  const sb = winSandbox();
  const r = winRun(sb);
  assert.equal(r.code, 1);
  assert.match(r.out, /\[FAIL\] DEV_DIR is not set and there is no terminal to ask: pass --dev-dir <path>/);
  assert.match(r.out, /\[FAIL\] G4_ROOT is not set and there is no terminal to ask: pass --g4-root <path>/);
  assert.match(r.out, /\[SKIP\] STUDIES_ROOT is not set/);
});

test("Windows: no option, values already in the User scope: SKIP all", { skip: winOnly }, () => {
  const sb = winSandbox();
  fs.writeFileSync(sb.store, JSON.stringify({ DEV_DIR: sb.root, G4_ROOT: sb.root, STUDIES_ROOT: sb.root }));
  const r = winRun(sb);
  assert.equal(r.code, 0, r.out);
  for (const n of VARS) assert.match(r.out, new RegExp(`\\[SKIP\\] ${n} already set: `));
});
