// Tests for `submit-run` of claude/skills/g4-study/scripts/g4-study.ps1: one Study run
// handed to orket as one job (Submitted runs, ADR 0004). orketctl is the fake of
// fake-orketctl.js.
// Run (from the dotfiles root): node --test "claude/skills/g4-study/tests/*.test.js"
// Windows only: needs pwsh 7, node and git on PATH.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { skip, tmp, makeFixture, study, readJson, newStudy, fakeOrket, BASE_PATH } = require("./fixture.js");

const CMD = (fx) => ["--", fx.exe, "/c", "echo", "{rep}", "{output}"];
const submits = (o) => o.calls().filter((c) => c.argv[1] === "submit");

// DEV_DIR = the fixture project (the profile's trust roots; the job itself runs in its run dir).
const trusted = (fx, o) => ({ ...o.env, DEV_DIR: fx.proj });

test("submit-run: one submitted stamp, one orket job run from its run dir", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id, dir } = newStudy(fx);
  const r = study(fx, ["submit-run", id, "sweep", "--id", "rA", "--seed", "g4=7", "--param", "rate=1e6",
    "--priority", "5", "--cpu-reservation", "2", ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 0, r.err + r.out);
  assert.match(r.out, /submitted sweep\/rA as orket job job-1/);
  assert.match(r.out, /g4-study sync/);
  assert.match(r.err, /no approved Run plan/, "a run outside a plan only warns");

  const runDir = path.join(dir, "runs", "sweep", "rA");
  const stamp = readJson(path.join(runDir, "stamp.json"));
  assert.equal(stamp.status, "submitted");
  assert.equal(stamp.cwd, "${STUDIES_ROOT}/demo/" + id + "/runs/sweep/rA");
  assert.deepEqual(stamp.seeds, { g4: "7" });
  assert.deepEqual(stamp.params, { rate: "1e6" });
  assert.equal(stamp.executable.ranFrom, "snapshot");
  assert.equal(stamp.orket.simulator, "g4-study");
  assert.equal(stamp.orket.jobId, "job-1");
  assert.equal(stamp.orket.priority, 5);
  assert.equal(stamp.orket.cpuReservation, 2);
  assert.equal(stamp.orket.idempotencyKey, `${id}/sweep/rA`);
  assert.equal(stamp.orket.case, undefined);

  const subs = submits(o);
  assert.equal(subs.length, 1);
  const job = subs[0].file;
  assert.equal(job.simulator, "g4-study");
  assert.equal(path.resolve(job.working_dir), path.resolve(runDir));
  assert.ok(job.executable_path.includes(`${path.sep}bin${path.sep}`), job.executable_path);
  assert.deepEqual(job.args.positional, ["/c", "echo", "rA", path.join(runDir, "output")]);
  assert.equal(job.priority, 5);
  assert.equal(job.resources.cpu_reservation, 2);
  assert.equal(job.idempotency_key, `${id}/sweep/rA`);
  assert.deepEqual(job.metadata, { study: id, runSet: "sweep", runId: "rA", project: "demo" });
  assert.deepEqual(readJson(path.join(runDir, "orket-job.json")), job);
  assert.equal(readJson(path.join(dir, "study.json")).status, "running");
});

test("submit-run: defaults (next run id, priority 0, orket's cpu reservation); --simulator", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id, dir } = newStudy(fx);
  let r = study(fx, ["submit-run", id, "sweep", ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 0, r.err + r.out);
  r = study(fx, ["submit-run", id, "sweep", "--simulator", "other", ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 0, r.err + r.out);
  const [a, b] = submits(o).map((c) => c.file);
  assert.equal(a.priority, 0);
  assert.equal(a.resources.cpu_reservation, undefined);
  assert.equal(a.metadata.runId, "r001");
  assert.equal(b.metadata.runId, "r002");
  assert.equal(b.simulator, "other");
  assert.equal(readJson(path.join(dir, "runs", "sweep", "r002", "stamp.json")).orket.simulator, "other");
});

test("submit-run: the caller's cwd outside DEV_DIR and STUDIES_ROOT does not matter (the job runs in the run dir)", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id, dir } = newStudy(fx);
  const r = study(fx, ["submit-run", id, "sweep", ...CMD(fx)], { ...o.env, DEV_DIR: tmp("dev-dir-") });
  assert.equal(r.code, 0, r.err + r.out);
  assert.doesNotMatch(r.err, /neither DEV_DIR nor STUDIES_ROOT/);
  assert.equal(path.resolve(submits(o)[0].file.working_dir), path.resolve(dir, "runs", "sweep", "r001"));
});

test("submit-run: arguments naming an input file name its input/ copy (also key=value and --opt=value); argsTemplate keeps them", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id, dir } = newStudy(fx);
  const args = ["/c", "echo", "beam.in", "mac=beam.in", "--macro=beam.in", "{output}"];
  const r = study(fx, ["submit-run", id, "sweep", "--id", "rA", "--", fx.exe, ...args], trusted(fx, o));
  assert.equal(r.code, 0, r.err + r.out);
  const runDir = path.join(dir, "runs", "sweep", "rA");
  const copy = path.join(runDir, "input", "beam.in");
  assert.equal(fs.readFileSync(copy, "utf8"), "/run/beamOn 2\n");
  const job = submits(o)[0].file;
  assert.deepEqual(job.args.positional, ["/c", "echo", copy, `mac=${copy}`, `--macro=${copy}`, path.join(runDir, "output")]);
  assert.equal(path.resolve(job.working_dir), path.resolve(runDir));
  const st = readJson(path.join(runDir, "stamp.json"));
  assert.equal(st.inputs.length, 1, "one copy per file");
  assert.equal(st.inputs[0].arg, "beam.in");
  assert.equal(st.inputs[0].copy, "input/beam.in");
  assert.deepEqual(st.argsTemplate, args);
  const tok = "${STUDIES_ROOT}/demo/" + id + "/runs/sweep/rA/input/beam.in";
  assert.deepEqual(st.commandLine.slice(1, 6), ["/c", "echo", tok, `mac=${tok}`, `--macro=${tok}`]);
});

test("submit-run: two files with one leaf name get distinct copies; two strings naming one file share a copy", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id, dir } = newStudy(fx);
  const a = path.join(fx.proj, "build", "macro", "beam.in");
  const otherDir = path.join(fx.proj, "build", "other");
  fs.mkdirSync(otherDir);
  const b = path.join(otherDir, "beam.in");
  fs.writeFileSync(b, "/run/beamOn 9\n");
  // a (absolute), b (absolute, same leaf), a again as a relative string and as key=value
  const rel = "build/macro/beam.in";
  const r = study(fx, ["submit-run", id, "sweep", "--id", "rA", "--", fx.exe, "/c", "echo", a, b, rel, `mac=${rel}`, "{output}"], trusted(fx, o));
  assert.equal(r.code, 0, r.err + r.out);
  const runDir = path.join(dir, "runs", "sweep", "rA");
  const copyA = path.join(runDir, "input", "beam.in");
  const copyB = path.join(runDir, "input", "beam.2.in");
  assert.equal(fs.readFileSync(copyA, "utf8"), "/run/beamOn 2\n");
  assert.equal(fs.readFileSync(copyB, "utf8"), "/run/beamOn 9\n");
  assert.deepEqual(fs.readdirSync(path.join(runDir, "input")).sort(), ["beam.2.in", "beam.in"]);
  const job = submits(o)[0].file;
  assert.deepEqual(job.args.positional, ["/c", "echo", copyA, copyB, copyA, `mac=${copyA}`, path.join(runDir, "output")]);
  const st = readJson(path.join(runDir, "stamp.json"));
  assert.deepEqual(st.inputs.map((i) => i.copy), ["input/beam.in", "input/beam.2.in"]);
  assert.deepEqual(st.argsTemplate.slice(2, 6), [a, b, rel, `mac=${rel}`]);
});

test("run keeps the caller's cwd and the original arguments", { skip }, () => {
  const fx = makeFixture();
  const { id, dir } = newStudy(fx);
  const r = study(fx, ["run", id, "s", "--", fx.exe, "/c", "rem", "beam.in", "mac=beam.in", "{output}"]);
  assert.equal(r.code, 0, r.err + r.out);
  const st = readJson(path.join(dir, "runs", "s", "r001", "stamp.json"));
  assert.equal(path.resolve(st.cwd), path.resolve(fx.proj));
  assert.equal(st.commandLine[3], "beam.in");
  assert.equal(st.commandLine[4], "mac=beam.in");
  assert.equal(st.inputs.length, 1);
  assert.equal(st.inputs[0].arg, "beam.in");
});

test("submit-run: orket's warnings go to the stamp and stderr", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id, dir } = newStudy(fx);
  let r = study(fx, ["submit-run", id, "sweep", "--id", "rA", ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 0, r.err + r.out);
  const stampPath = (n) => path.join(dir, "runs", "sweep", n, "stamp.json");
  assert.deepEqual(readJson(stampPath("rA")).orket.warnings, []);
  assert.doesNotMatch(r.err, /orket:/);

  fs.writeFileSync(path.join(o.dir, "submit-warnings.json"), JSON.stringify(["launch may fail: no write grant on D:/x", "second"]));
  r = study(fx, ["submit-run", id, "sweep", "--id", "rB", ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 0, r.err + r.out);
  assert.deepEqual(readJson(stampPath("rB")).orket.warnings, ["launch may fail: no write grant on D:/x", "second"]);
  assert.match(r.err, /WARNING: orket: launch may fail: no write grant on D:\/x/);
  assert.match(r.err, /WARNING: orket: second/);
  assert.equal(readJson(stampPath("rB")).orket.jobId, "job-2");
});

test("submit-run --dry-run: prints the job, writes nothing, asks orket with --dry-run --strict", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id, dir } = newStudy(fx);
  const r = study(fx, ["submit-run", id, "sweep", "--priority", "3", "--dry-run", ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 0, r.err + r.out);
  assert.match(r.out, /dry run: would submit sweep\/<next r###> to orket \(simulator g4-study, priority 3\)/);
  assert.match(r.out, /nothing written/);
  assert.match(r.out, /orket: sweep\/r001 is valid, no warnings/);
  assert.ok(r.out.includes("working dir ${STUDIES_ROOT}/demo/" + id + "/runs/sweep/<next r###>"), r.out);
  assert.match(r.out, /input files are read from its input\/ copies/);
  assert.deepEqual(fs.readdirSync(path.join(dir, "runs")), []);
  const calls = o.calls();
  assert.equal(calls.length, 1);
  assert.deepEqual(calls[0].argv.slice(0, 2), ["job", "submit"]);
  for (const flag of ["--dry-run", "--strict", "--json"]) assert.ok(calls[0].argv.includes(flag), flag);
  const job = calls[0].file;
  assert.equal(job.simulator, "g4-study");
  assert.equal(job.priority, 3);
  assert.equal(path.resolve(job.executable_path), path.resolve(fx.exe), "the check names the exe as given");
  assert.equal(path.resolve(job.working_dir), path.join(dir, "runs", "sweep", "r001"), "the would-be run dir");
  assert.deepEqual(job.args.positional.slice(0, 3), ["/c", "echo", "r001"]);
  assert.equal(path.resolve(job.args.positional[3]), path.join(dir, "runs", "sweep", "r001", "output"));
});

test("submit-run --dry-run: fails when orket would warn, and prints the warning", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  fs.writeFileSync(path.join(o.dir, "dry-warnings.json"), JSON.stringify(["the working directory X is not covered by a grant; the launch may fail with CONTAINMENT_GRANT_MISSING"]));
  const { id, dir } = newStudy(fx);
  const r = study(fx, ["submit-run", id, "sweep", "--dry-run", ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 1, r.err + r.out);
  assert.match(r.err, /WARNING: orket: the working directory X is not covered by a grant/);
  assert.match(r.err, /orket would warn about sweep\/r001 \(1 warning\(s\)/);
  assert.deepEqual(fs.readdirSync(path.join(dir, "runs")), []);
});

test("submit-run --dry-run: fails when orket finds the job invalid", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  fs.writeFileSync(path.join(o.dir, "dry-invalid"), "");
  const { id } = newStudy(fx);
  const r = study(fx, ["submit-run", id, "sweep", "--dry-run", ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 1, r.err + r.out);
  assert.match(r.err, /orket would refuse sweep\/r001: \[PATH_NOT_ALLOWED\] working_dir/);
});

test("submit-run --dry-run: still applies the Geant4 policy", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id } = newStudy(fx);
  const r = study(fx, ["submit-run", id, "sweep", "--dry-run", ...CMD(fx)], { ...trusted(fx, o), PATH: BASE_PATH });
  assert.equal(r.code, 1, r.err + r.out);
  assert.match(r.err, /Geant4 install not found/);
});

test("submit-run: refuses more than 64 arguments and bad numbers before writing", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id, dir } = newStudy(fx);
  const many = Array.from({ length: 65 }, (_, i) => `x${i}`);
  let r = study(fx, ["submit-run", id, "sweep", "--", fx.exe, ...many], trusted(fx, o));
  assert.equal(r.code, 1, r.err + r.out);
  assert.match(r.err, /at most 64 arguments \(65 given\)/);
  r = study(fx, ["submit-run", id, "sweep", "--priority", "2000", ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 2, r.err + r.out);
  assert.match(r.err, /--priority expects a whole number from -1000 to 1000/);
  r = study(fx, ["submit-run", id, ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 2, r.err + r.out);
  assert.deepEqual(fs.readdirSync(path.join(dir, "runs")), []);
  assert.equal(o.calls().length, 0);
});

test("submit-run: a failed submit is submit-failed; --rerun retries it but never a submitted run", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id, dir } = newStudy(fx);
  const fail = path.join(o.dir, "fail-submit");
  fs.writeFileSync(fail, "");
  let r = study(fx, ["submit-run", id, "sweep", "--id", "rA", ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 1, r.err + r.out);
  assert.match(r.err, /not approved/);
  const runDir = path.join(dir, "runs", "sweep", "rA");
  assert.equal(readJson(path.join(runDir, "stamp.json")).status, "submit-failed");

  fs.rmSync(fail);
  r = study(fx, ["submit-run", id, "sweep", "--id", "rA", "--rerun", ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 0, r.err + r.out);
  assert.equal(readJson(path.join(runDir, "stamp.json")).status, "submitted");
  assert.ok(fs.readdirSync(path.dirname(runDir)).some((d) => d.startsWith("rA.prev-")));
  // A rerun gets its own idempotency key, or orket would hand back the first attempt's job.
  const keys = o.calls().filter((c) => c.argv[1] === "submit").map((c) => c.file.idempotency_key);
  assert.deepEqual(keys, [`${id}/sweep/rA`, `${id}/sweep/rA#a2`]);
  assert.equal(readJson(path.join(runDir, "stamp.json")).orket.idempotencyKey, `${id}/sweep/rA#a2`);

  r = study(fx, ["submit-run", id, "sweep", "--id", "rA", "--rerun", ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 1, r.err + r.out);
  assert.match(r.err, /submitted to orket and may still be running.*g4-study sync/);
  assert.equal(readJson(path.join(runDir, "stamp.json")).status, "submitted");
});

test("submit-run: sync completes the stamp", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id, dir } = newStudy(fx);
  let r = study(fx, ["submit-run", id, "sweep", ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 0, r.err + r.out);
  const stampPath = path.join(dir, "runs", "sweep", "r001", "stamp.json");
  const jobId = readJson(stampPath).orket.jobId;
  fs.writeFileSync(path.join(o.dir, "jobs", `${jobId}.json`), JSON.stringify({
    job_id: jobId, state: "succeeded", label: "x",
    attempts: [{ number: 1, state: "ended", outcome: "succeeded", exit_code: 0, started_at: "2026-11-22T10:00:00.000Z", ended_at: "2026-11-22T10:00:10.000Z", peak_memory_bytes: 1048576 }],
  }));
  fs.writeFileSync(path.join(o.dir, "logs", `${jobId}.stdout`), "done\n");
  r = study(fx, ["sync", id], trusted(fx, o));
  assert.equal(r.code, 0, r.err + r.out);
  const s = readJson(stampPath);
  assert.equal(s.status, "succeeded");
  assert.equal(s.exitCode, 0);
  assert.equal(s.wallTime_s, 10);
  assert.equal(fs.readFileSync(path.join(dir, "runs", "sweep", "r001", "stdout.log"), "utf8"), "done\n");
});

const sha = (f) => require("crypto").createHash("sha256").update(fs.readFileSync(f)).digest("hex");

test("submit-run: the Binary snapshot carries the Geant4 DLLs (ADR 0005); run's snapshot does not", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id, dir } = newStudy(fx);
  let r = study(fx, ["submit-run", id, "sweep", ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 0, r.err + r.out);
  const ex = readJson(path.join(dir, "runs", "sweep", "r001", "stamp.json")).executable;
  const g4Bin = path.join(fx.g4, "bin");
  assert.equal(path.resolve(ex.geant4Dlls.binDir), path.resolve(g4Bin));
  assert.deepEqual(ex.geant4Dlls.dlls, ["G4global.dll", "G4processes_core.dll"].map((n) => ({ name: n, sha256: sha(path.join(g4Bin, n)) })));
  const snap = path.join(dir, ex.snapshot);
  assert.deepEqual(fs.readdirSync(snap).sort(), ["G4global.dll", "G4processes_core.dll", "cmd.exe", "foo.dll"]);
  assert.equal(sha(path.join(snap, "G4global.dll")), sha(path.join(g4Bin, "G4global.dll")));

  r = study(fx, ["run", id, "local", ...CMD(fx)]);
  assert.equal(r.code, 0, r.err + r.out);
  const runEx = readJson(path.join(dir, "runs", "local", "r001", "stamp.json")).executable;
  assert.notEqual(runEx.snapshot, ex.snapshot);
  assert.equal(runEx.geant4Dlls, undefined);
  assert.deepEqual(fs.readdirSync(path.join(dir, runEx.snapshot)).sort(), ["cmd.exe", "foo.dll"]);
});

test("submit-run --target: the Geant4 DLLs go beside the snapshotted target only", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id, dir } = newStudy(fx);
  const tools = path.join(fx.proj, "tools");
  fs.mkdirSync(tools);
  const inner = path.join(tools, "inner.exe");
  fs.copyFileSync(fx.exe, inner);
  const r = study(fx, ["submit-run", id, "sweep", "--target", inner, "--", fx.exe, "/c", inner, "/c", "echo", "{output}"], trusted(fx, o));
  assert.equal(r.code, 0, r.err + r.out);
  const st = readJson(path.join(dir, "runs", "sweep", "r001", "stamp.json"));
  assert.equal(st.executable.geant4Dlls, undefined);
  assert.deepEqual(st.target.geant4Dlls.dlls.map((d) => d.name), ["G4global.dll", "G4processes_core.dll"]);
  assert.deepEqual(fs.readdirSync(path.join(dir, st.target.snapshot)).sort(), ["G4global.dll", "G4processes_core.dll", "inner.exe"]);
});
