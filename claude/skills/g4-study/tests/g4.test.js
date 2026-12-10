// Tests for the Geant4 identity part of g4-study.ps1 (mark, the stamp's geant4 block)
// and for the patch-set argument checks of `g4 build` (bin/g4, scripts/managers/g4.py).
// Run (from the dotfiles root): node --test "claude/skills/g4-study/tests/*.test.js"
// Fake installs (fixture.js) are seen by a run through their bin/ first on PATH.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { spawnSync } = require("child_process");
const { skip, tmp, BASE_PATH, fakeInstall, withBin, makeFixture, study, readJson, newStudy } = require("./fixture.js");

const G4_RUN = path.join(__dirname, "..", "..", "..", "..", "scripts", "managers", "run.py");

test("mark: writes the marker with version, patch set and hashes", { skip }, () => {
  const fx = makeFixture();
  const inst = fakeInstall();
  const patch = path.join(tmp("g4-patch-"), "fix.patch");
  fs.writeFileSync(patch, "--- a\n+++ b\n");
  const r = study(fx, ["mark", inst, "--patch-set", "mf-ti", "--patch", patch, "--source", inst]);
  assert.equal(r.code, 0, r.err + r.out);
  assert.match(r.out, /Geant4 11\.4\.3, patch set mf-ti \(1 patch/);
  const m = readJson(path.join(inst, "g4-build-info.json"));
  assert.equal(m.schemaVersion, 1);
  assert.equal(m.geant4Version, "11.4.3", "version read from Geant4ConfigVersion.cmake");
  assert.equal(m.patchSet, "mf-ti");
  assert.equal(m.patches.length, 1);
  assert.match(m.patches[0].sha256, /^[0-9a-f]{64}$/);
  assert.equal(m.buildType, "Release");
  assert.equal(m.markedBy, "g4-study mark");
  assert.match(m.dlls["G4global.dll"], /^[0-9a-f]{64}$/);
  assert.match(m.dlls["G4processes_core.dll"], /^[0-9a-f]{64}$/);
  assert.ok(m.builtAt && m.markedAt);
});

test("mark: refuses an existing marker without --force", { skip }, () => {
  const fx = makeFixture();
  const inst = fakeInstall();
  assert.equal(study(fx, ["mark", inst]).code, 0);
  const again = study(fx, ["mark", inst]);
  assert.equal(again.code, 1);
  assert.match(again.err, /--force/);
  assert.equal(study(fx, ["mark", inst, "--force"]).code, 0);
  assert.equal(readJson(path.join(inst, "g4-build-info.json")).patchSet, null);
});

test("mark: argument errors", { skip }, () => {
  const fx = makeFixture();
  const inst = fakeInstall();
  const mismatch = study(fx, ["mark", inst, "--version", "11.2.0"]);
  assert.equal(mismatch.code, 1);
  assert.match(mismatch.err, /does not match/);
  assert.equal(study(fx, ["mark", inst, "--patch", "x.patch"]).code, 2, "--patch without --patch-set");
  assert.equal(study(fx, ["mark", inst, "--patch-set", "mf"]).code, 2, "--patch-set without --patch");
  const notInstall = study(fx, ["mark", tmp("g4-empty-")]);
  assert.equal(notInstall.code, 1);
  assert.match(notInstall.err, /not a Geant4 install/);
  assert.ok(!fs.existsSync(path.join(inst, "g4-build-info.json")), "nothing written on error");
});

test("run: the stamp records the marked install found on PATH", { skip }, () => {
  const fx = makeFixture();
  const inst = fakeInstall();
  assert.equal(study(fx, ["mark", inst]).code, 0);
  const { dir } = newStudy(fx);
  const r = study(fx, ["run", "demo-study", "s", "--", fx.exe, "/c", "exit 0"], withBin(inst));
  assert.equal(r.code, 0, r.err);
  assert.doesNotMatch(r.err, /g4-build-info|differ from the hashes/);
  const g = readJson(path.join(dir, "runs", "s", "r001", "stamp.json")).geant4;
  assert.equal(g.version, "11.4.3");
  assert.equal(path.resolve(g.binDir), path.resolve(inst, "bin"));
  assert.equal(path.resolve(g.installDir), path.resolve(inst));
  assert.equal(g.marker.geant4Version, "11.4.3");
  assert.equal(g.dllsMatchMarker, true);
  assert.equal(g.dlls["G4global.dll"], g.marker.dlls["G4global.dll"]);
});

test("run: an Unmarked install is refused; --allow-unmarked records it and warns", { skip }, () => {
  const fx = makeFixture();
  const inst = fakeInstall();
  const { dir } = newStudy(fx);
  const r = study(fx, ["run", "demo-study", "s", "--", fx.exe, "/c", "exit 0"], withBin(inst));
  assert.equal(r.code, 1);
  assert.match(r.err, /has no g4-build-info\.json \(Unmarked/);
  assert.match(r.err, /g4-study\.ps1 mark <installDir>/);
  assert.match(r.err, /--allow-unmarked/);
  assert.ok(!fs.existsSync(path.join(dir, "runs")) || fs.readdirSync(path.join(dir, "runs")).length === 0, "a refused run leaves nothing");
  const ok = study(fx, ["run", "demo-study", "s", "--allow-unmarked", "--", fx.exe, "/c", "exit 0"], withBin(inst));
  assert.equal(ok.code, 0, ok.err);
  assert.match(ok.err, /WARNING: .*has no g4-build-info\.json/);
  const st = readJson(path.join(dir, "runs", "s", "r001", "stamp.json"));
  assert.equal(st.allowUnmarked, true);
  assert.equal(st.geant4.marker, null);
  assert.equal(st.geant4.dllsMatchMarker, null);
  assert.equal(st.geant4.version, "11.4.3");
});

test("run: a Stale marker (DLL changed after marking) is refused unless --allow-unmarked", { skip }, () => {
  const fx = makeFixture();
  const inst = fakeInstall();
  assert.equal(study(fx, ["mark", inst]).code, 0);
  fs.writeFileSync(path.join(inst, "bin", "G4processes_core.dll"), "processes v2 (rebuilt)\n");
  const { dir } = newStudy(fx);
  const r = study(fx, ["run", "demo-study", "s", "--", fx.exe, "/c", "exit 0"], withBin(inst));
  assert.equal(r.code, 1);
  assert.match(r.err, /differ from the hashes .*Stale/);
  assert.match(r.err, /mark <installDir> --force/);
  const ok = study(fx, ["run", "demo-study", "s", "--allow-unmarked", "--", fx.exe, "/c", "exit 0"], withBin(inst));
  assert.equal(ok.code, 0, ok.err);
  const st = readJson(path.join(dir, "runs", "s", "r001", "stamp.json"));
  assert.equal(st.geant4.dllsMatchMarker, false);
  assert.equal(st.allowUnmarked, true);
});

test("run: no Geant4 found is refused (pointing at analyze); analyze stays lenient", { skip }, () => {
  const fx = makeFixture();
  const { dir } = newStudy(fx);
  const env = { PATH: BASE_PATH };
  const r = study(fx, ["run", "demo-study", "s", "--", fx.exe, "/c", "exit 0"], env);
  assert.equal(r.code, 1);
  assert.match(r.err, /Geant4 install not found/);
  assert.match(r.err, /g4-study analyze/);
  const ok = study(fx, ["run", "demo-study", "s", "--allow-unmarked", "--", fx.exe, "/c", "exit 0"], env);
  assert.equal(ok.code, 0, ok.err);
  const st = readJson(path.join(dir, "runs", "s", "r001", "stamp.json"));
  assert.equal(st.geant4, null);
  assert.equal(st.allowUnmarked, true);
  // analyze: no refusal for a missing, Unmarked or Stale install
  const a = study(fx, ["analyze", "demo-study", "plots", "--", fx.exe, "/c", "exit 0"], env);
  assert.equal(a.code, 0, a.err);
  const unmarked = fakeInstall();
  const a2 = study(fx, ["analyze", "demo-study", "plots2", "--", fx.exe, "/c", "exit 0"], withBin(unmarked));
  assert.equal(a2.code, 0, a2.err);
  assert.match(a2.err, /WARNING: .*Unmarked/);
  assert.equal(readJson(path.join(dir, "analysis", "plots2", "stamp.json")).allowUnmarked, false);
  assert.equal(study(fx, ["analyze", "demo-study", "p3", "--allow-unmarked", "--", fx.exe, "/c", "exit 0"]).code, 2);
});

test("run: a marked install or exe under .scratch/ gives a warning", { skip }, () => {
  const fx = makeFixture();
  newStudy(fx);
  const scratch = path.join(fx.proj, ".scratch", "k1");
  fs.mkdirSync(scratch, { recursive: true });
  const inst = fakeInstall();
  fs.cpSync(inst, path.join(scratch, "inst"), { recursive: true });
  assert.equal(study(fx, ["mark", path.join(scratch, "inst")]).code, 0);
  const exe = path.join(scratch, "sim.exe");
  fs.copyFileSync(fx.exe, exe);
  const r = study(fx, ["run", "demo-study", "s", "--", exe, "/c", "exit 0"], withBin(path.join(scratch, "inst")));
  assert.equal(r.code, 0, r.err);
  assert.match(r.err, /WARNING: .*\.scratch\/k1\/sim\.exe is under \.scratch/);
  assert.match(r.err, /WARNING: .*\.scratch\/k1\/inst is under \.scratch/);
  const clean = study(fx, ["run", "demo-study", "s", "--", fx.exe, "/c", "exit 0"]);
  assert.equal(clean.code, 0, clean.err);
  assert.doesNotMatch(clean.err, /\.scratch/);
});

// The mandatory options point at an empty root: the patch-set checks must fail first.
// Runs scripts/managers/run.py g4 the way bin/g4.cmd does (py -3, else python).
function buildG4(args) {
  const root = tmp("g4-root-");
  const py = spawnSync("py", ["-3", "--version"]).status === 0 ? ["py", "-3"] : ["python"];
  const r = spawnSync(py[0], [...py.slice(1), "-I", G4_RUN, "g4", "build",
    "--version", "11.4.3", "--root", root, "--data-dir", path.join(root, "data"), ...args], { encoding: "utf8" });
  return { code: r.status, all: (r.stdout || "") + (r.stderr || "") };
}

test("g4 build: patch-set argument errors stop before any work", { skip }, () => {
  const patch = path.join(tmp("g4-patch-"), "fix.patch");
  fs.writeFileSync(patch, "--- a\n+++ b\n");
  const noSet = buildG4(["--action", "check", "--patches", patch]);
  assert.equal(noSet.code, 1, noSet.all);
  assert.match(noSet.all, /--patches needs --patch-set/);
  const noPatches = buildG4(["--action", "check", "--patch-set", "mf"]);
  assert.equal(noPatches.code, 1, noPatches.all);
  assert.match(noPatches.all, /--patch-set needs --patches/);
  const badName = buildG4(["--action", "check", "--patch-set", "bad/name", "--patches", patch]);
  assert.equal(badName.code, 1, badName.all);
  assert.match(badName.all, /must use letters/);
  const missing = buildG4(["--action", "check", "--patch-set", "mf", "--patches", path.join(tmp("g4-none-"), "nope.patch")]);
  assert.equal(missing.code, 1, missing.all);
  assert.match(missing.all, /patch not found/);
});
