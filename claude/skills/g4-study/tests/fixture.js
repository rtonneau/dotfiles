// Shared fixtures for the g4-study.ps1 tests (not a test file itself).
// A fixture = a throwaway STUDIES_ROOT + a throwaway git project with the studies
// block, build/cmd.exe (a copy of cmd.exe standing in for sim.exe), build/foo.dll
// and build/macro/beam.in, plus a marked fake Geant4 install (fx.g4) first on the
// PATH the wrapper sees. That PATH (BASE_PATH) drops every folder holding a real
// G4global.dll, so the machine's own Geant4 never leaks into a test.
"use strict";
const assert = require("node:assert/strict");
const fs = require("fs"), os = require("os"), path = require("path"), crypto = require("crypto");
const { spawnSync, execFileSync } = require("child_process");

const SCRIPT = path.join(__dirname, "..", "scripts", "g4-study.ps1");
const SYS_CMD = path.join(process.env.SystemRoot || "C:\\Windows", "System32", "cmd.exe");
const skip = process.platform !== "win32" ? "Windows only" : false;

function tmp(prefix) { return fs.mkdtempSync(path.join(os.tmpdir(), prefix)); }

const BASE_PATH = (process.env.PATH || "").split(";")
  .filter((d) => d && !fs.existsSync(path.join(d, "G4global.dll"))).join(";");

// A fake install = bin/G4global.dll + bin/G4processes_core.dll (text files) and
// lib/cmake/Geant4/Geant4ConfigVersion.cmake.
function fakeInstall(version = "11.4.3") {
  const inst = tmp("g4-install-");
  fs.mkdirSync(path.join(inst, "bin"));
  fs.mkdirSync(path.join(inst, "lib", "cmake", "Geant4"), { recursive: true });
  fs.writeFileSync(path.join(inst, "bin", "G4global.dll"), "global v1\n");
  fs.writeFileSync(path.join(inst, "bin", "G4processes_core.dll"), "processes v1\n");
  fs.writeFileSync(path.join(inst, "lib", "cmake", "Geant4", "Geant4ConfigVersion.cmake"),
    `set(PACKAGE_VERSION "${version}")\n`);
  return inst;
}

// The marker `g4-study mark` would write (the fields the wrapper reads), without a pwsh call.
function writeMarker(inst) {
  const sha = (f) => crypto.createHash("sha256").update(fs.readFileSync(path.join(inst, "bin", f))).digest("hex");
  fs.writeFileSync(path.join(inst, "g4-build-info.json"), JSON.stringify({
    schemaVersion: 1, geant4Version: "11.4.3", patchSet: null, patches: [], buildType: "Release",
    markedBy: "test fixture", dlls: { "G4global.dll": sha("G4global.dll"), "G4processes_core.dll": sha("G4processes_core.dll") },
  }, null, 2));
}

// The PATH a run sees with this install's bin/ first.
const withBin = (inst) => ({ PATH: `${path.join(inst, "bin")};${BASE_PATH}` });

function git(cwd, ...args) { return execFileSync("git", args, { cwd, encoding: "utf8" }).trim(); }

function makeFixture() {
  const root = tmp("study-root-");
  const proj = tmp("study-proj-");
  fs.mkdirSync(path.join(proj, ".claude"));
  fs.writeFileSync(path.join(proj, ".claude", ".claude-project.json"),
    JSON.stringify({ studies: { project: "demo", index: "docs/studies/INDEX.md" } }, null, 2));
  fs.mkdirSync(path.join(proj, "build", "macro"), { recursive: true });
  fs.copyFileSync(SYS_CMD, path.join(proj, "build", "cmd.exe"));
  fs.writeFileSync(path.join(proj, "build", "foo.dll"), "not really a dll\n");
  fs.writeFileSync(path.join(proj, "build", "macro", "beam.in"), "/run/beamOn 2\n");
  fs.writeFileSync(path.join(proj, "README.md"), "demo\n");
  fs.writeFileSync(path.join(proj, ".gitignore"), "build/\n");
  git(proj, "init", "-q", "-b", "main");
  git(proj, "-c", "user.name=t", "-c", "user.email=t@t", "add", ".");
  git(proj, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init");
  const g4 = fakeInstall();
  writeMarker(g4);
  return { root, proj, exe: path.join(proj, "build", "cmd.exe"), g4 };
}

// The wrapper's environment: STUDIES_ROOT, PATH with the fixture's marked install
// first, then extraEnv (values of undefined unset the variable).
function envFor(fx, extraEnv = {}) {
  const env = { ...process.env, STUDIES_ROOT: fx.root, ...withBin(fx.g4), ...extraEnv };
  for (const k of Object.keys(env)) if (k !== "PATH" && k.toUpperCase() === "PATH") delete env[k];
  for (const [k, v] of Object.entries(extraEnv)) if (v === undefined) delete env[k];
  return env;
}

// Runs g4-study.ps1 in the fixture project.
function study(fx, args, extraEnv = {}) { return studyIn(fx, fx.proj, args, extraEnv); }

// Runs g4-study.ps1 from another working directory (for example the Study folder).
function studyIn(fx, cwd, args, extraEnv = {}) {
  const env = envFor(fx, extraEnv);
  const r = spawnSync("pwsh", ["-NoProfile", "-NonInteractive", "-File", SCRIPT, ...args],
    { cwd, env, encoding: "utf8" });
  return { code: r.status, out: r.stdout || "", err: r.stderr || "" };
}

const readJson = (p) => JSON.parse(fs.readFileSync(p, "utf8").replace(/^\uFEFF/, ""));

function newStudy(fx, slug = "demo-study") {
  const r = study(fx, ["new", slug, "--question", "Does it work?"]);
  assert.equal(r.code, 0, r.err + r.out);
  const id = fs.readdirSync(path.join(fx.root, "demo")).find((d) => d.endsWith(`__${slug}`));
  assert.ok(id, "study directory created");
  return { id, dir: path.join(fx.root, "demo", id) };
}

// A fake orketctl (fake-orketctl.js behind a .cmd) with its own state folder, so no
// test touches the real orket data. Returns { dir, env, calls }: env sets
// G4STUDY_ORKETCTL and FAKE_ORKET_DIR; calls() reads the recorded calls.
function fakeOrket() {
  const dir = tmp("fake-orket-");
  for (const d of ["simulators", "jobs", "logs"]) fs.mkdirSync(path.join(dir, d));
  const cmd = path.join(dir, "orketctl.cmd");
  fs.writeFileSync(cmd, `@node "${path.join(__dirname, "fake-orketctl.js")}" %*\r\n`);
  const log = path.join(dir, "calls.jsonl");
  const calls = () => !fs.existsSync(log) ? []
    : fs.readFileSync(log, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l));
  return { dir, env: { G4STUDY_ORKETCTL: cmd, FAKE_ORKET_DIR: dir }, calls };
}

module.exports = { fakeOrket, SCRIPT, SYS_CMD, BASE_PATH, skip, tmp, git, fakeInstall, writeMarker, withBin, makeFixture, envFor, study, studyIn, readJson, newStudy };
