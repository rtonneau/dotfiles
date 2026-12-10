// Tests for `orket-profile` and the plan `submit` of claude/skills/g4-study/scripts/g4-study.ps1
// (Submitted runs, ADR 0004). orketctl is the fake of fake-orketctl.js.
// Run (from the dotfiles root): node --test "claude/skills/g4-study/tests/*.test.js"
// Windows only: needs pwsh 7, node and git on PATH.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { skip, tmp, makeFixture, study, studyIn, readJson, newStudy, fakeOrket } = require("./fixture.js");

function plan() {
  return {
    order: "sequential",
    maxProcesses: 2,
    cases: [
      { case: "base", purpose: "reference", runSet: "baseline", params: { rate: "1e6" }, kernel: "pristine", mode: "parallel x2", reps: 2, estimate: "1 min" },
      { case: "p1", purpose: "fix", runSet: "p1-set", params: { rate: "2e6" }, kernel: "p1", mode: "sequential", reps: 1, estimate: "1 min" },
    ],
  };
}

function withPlan(fx) {
  const s = newStudy(fx);
  const f = path.join(fx.proj, "plan.json");
  fs.writeFileSync(f, JSON.stringify(plan()));
  const r = study(fx, ["plan", s.id, "--file", f]);
  assert.equal(r.code, 0, r.err + r.out);
  return s;
}

const CMD = (fx) => ["--", fx.exe, "/c", "echo", "{case}", "{param:rate}", "{rep}", "{output}"];

test("submit: refuses a Study without a Run plan", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id } = newStudy(fx);
  const r = study(fx, ["submit", id, "--simulator", "demo", ...CMD(fx)], o.env);
  assert.equal(r.code, 1, r.err + r.out);
  assert.match(r.err, /no approved Run plan/);
  assert.equal(o.calls().length, 0);
});

test("submit: one submitted stamp and one orket job per missing rep", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id, dir } = withPlan(fx);
  const r = study(fx, ["submit", id, ...CMD(fx)], o.env);
  assert.equal(r.code, 0, r.err + r.out);
  const subs = o.calls().filter((c) => c.argv[1] === "submit");
  assert.equal(subs.length, 3);

  const stamp = readJson(path.join(dir, "runs", "baseline", "r001", "stamp.json"));
  assert.equal(stamp.status, "submitted");
  assert.equal(stamp.orket.simulator, "g4-study");
  assert.ok(stamp.orket.jobId.startsWith("job-"));
  assert.equal(stamp.orket.case, "base");
  assert.equal(stamp.executable.ranFrom, "snapshot");
  assert.deepEqual(stamp.params, { rate: "1e6" });
  assert.ok(fs.existsSync(path.join(dir, "runs", "baseline", "r002", "stamp.json")));
  assert.ok(fs.existsSync(path.join(dir, "runs", "p1-set", "r001", "stamp.json")));

  const job = subs[0].file;
  const runDir = path.join(dir, "runs", "baseline", "r001");
  assert.equal(job.simulator, "g4-study");
  // The job runs in its run dir, where its input copies are.
  assert.equal(path.resolve(job.working_dir), path.resolve(runDir));
  assert.equal(readJson(path.join(runDir, "stamp.json")).orket.warnings.length, 0);
  assert.ok(job.executable_path.includes(`${path.sep}bin${path.sep}`), job.executable_path);
  assert.deepEqual(job.args.positional, ["/c", "echo", "base", "1e6", "r001", path.join(runDir, "output")]);
  assert.equal(job.resources.allow_concurrent, true);
  assert.equal(job.resources.share_working_dir, true);
  assert.ok(job.resources.cpu_reservation >= 1);
  assert.equal(job.label, `${id}/baseline/r001`);
  assert.equal(job.idempotency_key, `${id}/baseline/r001`);
  assert.deepEqual(job.metadata, { study: id, runSet: "baseline", runId: "r001", project: "demo", case: "base" });
  // Sequential order: the first case outranks the second.
  assert.ok(job.priority > subs[2].file.priority);
  assert.equal(readJson(path.join(dir, "study.json")).status, "running");
});

test("submit: each run's job runs in its run dir on its own input copies", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id, dir } = withPlan(fx);
  const r = study(fx, ["submit", id, "--case", "base", "--", fx.exe, "/c", "echo", "{rep}", "beam.in", "mac=beam.in", "{output}"], o.env);
  assert.equal(r.code, 0, r.err + r.out);
  const subs = o.calls().filter((c) => c.argv[1] === "submit");
  assert.equal(subs.length, 2);
  subs.forEach((s, i) => {
    const runDir = path.join(dir, "runs", "baseline", `r00${i + 1}`);
    const copy = path.join(runDir, "input", "beam.in");
    assert.equal(fs.readFileSync(copy, "utf8"), "/run/beamOn 2\n");
    assert.equal(path.resolve(s.file.working_dir), path.resolve(runDir));
    assert.deepEqual(s.file.args.positional, ["/c", "echo", `r00${i + 1}`, copy, `mac=${copy}`, path.join(runDir, "output")]);
    assert.equal(readJson(path.join(runDir, "stamp.json")).argsTemplate[3], "beam.in");
  });
});

test("submit: a second submit skips reps already submitted; --case limits it", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id, dir } = withPlan(fx);
  let r = study(fx, ["submit", id, "--simulator", "demo", "--case", "base", ...CMD(fx)], o.env);
  assert.equal(r.code, 0, r.err + r.out);
  assert.equal(o.calls().filter((c) => c.argv[1] === "submit").length, 2);
  assert.ok(!fs.existsSync(path.join(dir, "runs", "p1-set")));
  r = study(fx, ["submit", id, "--simulator", "demo", ...CMD(fx)], o.env);
  assert.equal(r.code, 0, r.err + r.out);
  assert.match(r.out, /case base: 2 of 2 runs already submitted/);
  assert.equal(o.calls().filter((c) => c.argv[1] === "submit").length, 3);
});

test("submit --dry-run: writes nothing, asks orket once per case with --dry-run --strict", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id, dir } = withPlan(fx);
  const r = study(fx, ["submit", id, "--simulator", "demo", "--dry-run", ...CMD(fx)], o.env);
  assert.equal(r.code, 0, r.err + r.out);
  assert.match(r.out, /dry run: 3 run\(s\) would be submitted/);
  assert.match(r.out, /orket: case .* is valid, no warnings/);
  assert.deepEqual(fs.readdirSync(path.join(dir, "runs")), []);
  const calls = o.calls();
  const cases = (r.out.match(/would submit \d+ run\(s\)/g) || []).length;
  assert.equal(calls.length, cases, "one orket check per case");
  for (const c of calls) {
    for (const flag of ["--dry-run", "--strict", "--json"]) assert.ok(c.argv.includes(flag), flag);
    assert.equal(c.file.simulator, "demo");
  }
});

test("submit --dry-run: fails when orket would warn about a case", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  fs.writeFileSync(path.join(o.dir, "dry-warnings.json"), JSON.stringify(["an input is not covered; the launch may fail with CONTAINMENT_GRANT_MISSING"]));
  const { id, dir } = withPlan(fx);
  const r = study(fx, ["submit", id, "--simulator", "demo", "--dry-run", ...CMD(fx)], o.env);
  assert.equal(r.code, 1, r.err + r.out);
  assert.match(r.err, /WARNING: orket: an input is not covered/);
  assert.match(r.err, /orket would warn about case /);
  assert.deepEqual(fs.readdirSync(path.join(dir, "runs")), []);
});

test("submit: a failed orketctl call leaves the stamp submit-failed and exits 1", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  fs.writeFileSync(path.join(o.dir, "fail-submit"), "");
  const { id, dir } = withPlan(fx);
  const r = study(fx, ["submit", id, "--simulator", "demo", ...CMD(fx)], o.env);
  assert.equal(r.code, 1, r.err + r.out);
  assert.match(r.err, /not approved/);
  const stamp = readJson(path.join(dir, "runs", "baseline", "r001", "stamp.json"));
  assert.equal(stamp.status, "submit-failed");
  assert.equal(stamp.orket.jobId, null);
});

test("orket-profile: one machine profile, 64 optional strings, trust roots, register hint", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const dev = tmp("dev-dir-");
  const env = { ...o.env, DEV_DIR: dev };
  let r = study(fx, ["orket-profile"], env);
  assert.equal(r.code, 0, r.err + r.out);
  const file = path.join(fx.root, "orket", "g4-study.profile.json");
  const prof = readJson(file);
  assert.equal(prof.command.layout, "positional_first");
  assert.equal(prof.command.positional.length, 64);
  assert.equal(prof.command.positional[0].name, "a1");
  assert.equal(prof.command.positional[63].name, "a64");
  assert.ok(prof.command.positional.every((a) => a.required === false && a.kind.type === "string" && a.kind.allow_leading_dash === true));
  assert.deepEqual(prof.command.options, []);
  assert.deepEqual(prof.trust.executable_roots.map((d) => path.resolve(d)), [path.resolve(fx.root)]);
  assert.deepEqual(prof.trust.working_dir_roots.map((d) => path.resolve(d)), [path.resolve(dev), path.resolve(fx.root)]);
  assert.equal(prof.trust.auto_approve_executables, true);
  assert.match(r.out, /orketctl simulator register --name g4-study --kind geant4/);
  // The studies root as a runs root of the kind profile, and the approve step.
  assert.match(r.out, /^\s*\[\[write\]\]\s*$/m);
  assert.ok(r.out.includes(`path = '${path.resolve(fx.root)}'`), r.out);
  assert.match(r.out, /orketctl contain approve /);
  // Known simulator: update; the old profile is kept aside, never deleted.
  fs.writeFileSync(path.join(o.dir, "simulators", "g4-study"), "");
  r = study(fx, ["orket-profile"], env);
  assert.equal(r.code, 0, r.err + r.out);
  assert.match(r.out, /orketctl simulator update --profile .* g4-study/);
  assert.ok(fs.readdirSync(path.dirname(file)).some((f) => f.startsWith("g4-study.profile.json.bak.")));
  // --simulator names another profile file.
  r = study(fx, ["orket-profile", "--simulator", "other"], env);
  assert.equal(r.code, 0, r.err + r.out);
  assert.ok(fs.existsSync(path.join(fx.root, "orket", "other.profile.json")));
});

test("orket-profile: refuses a command and an unset DEV_DIR", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  let r = study(fx, ["orket-profile", "--", fx.exe, "/c"], { ...o.env, DEV_DIR: tmp("dev-dir-") });
  assert.equal(r.code, 2, r.err + r.out);
  assert.match(r.err, /one profile per machine/);
  r = study(fx, ["orket-profile"], { ...o.env, DEV_DIR: undefined });
  assert.equal(r.code, 1, r.err + r.out);
  assert.match(r.err, /DEV_DIR is not set.*machine set/);
  assert.ok(!fs.existsSync(path.join(fx.root, "orket")));
});

test("submit: an input named with {case} and {rep} is copied to input/ for each run", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id, dir } = withPlan(fx);
  fs.mkdirSync(path.join(fx.proj, "macros"));
  for (const n of ["base_r001", "base_r002", "p1_r001"]) fs.writeFileSync(path.join(fx.proj, "macros", `${n}.in`), `# ${n}
`);
  const r = study(fx, ["submit", id, "--", fx.exe, "/c", "type", path.join(fx.proj, "macros", "{case}_{rep}.in"), "{output}"], o.env);
  assert.equal(r.code, 0, r.err + r.out);
  for (const [set, run, name] of [["baseline", "r001", "base_r001"], ["baseline", "r002", "base_r002"], ["p1-set", "r001", "p1_r001"]]) {
    const runDir = path.join(dir, "runs", set, run);
    const st = readJson(path.join(runDir, "stamp.json"));
    assert.equal(st.inputs.length, 1, `${set}/${run}: ${JSON.stringify(st.inputs)}`);
    assert.equal(st.inputs[0].copy, `input/${name}.in`);
    assert.equal(fs.readFileSync(path.join(runDir, "input", `${name}.in`), "utf8"), `# ${name}
`);
  }
});

test("submit: from the Study folder, the project is found from the executable", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id, dir } = withPlan(fx);
  const r = studyIn(fx, dir, ["submit", id, ...CMD(fx)], o.env);
  assert.equal(r.code, 0, r.err + r.out);
  const job = o.calls().filter((c) => c.argv[1] === "submit")[0].file;
  assert.equal(path.resolve(job.working_dir), path.join(dir, "runs", "baseline", "r001"), "the run dir (ADR 0006)");
  assert.equal(readJson(path.join(dir, "runs", "baseline", "r001", "stamp.json")).status, "submitted");
});

test("status: outside every project without --project-root still names the fix", { skip }, () => {
  const fx = makeFixture();
  const r = studyIn(fx, tmp("no-proj-"), ["status"]);
  assert.equal(r.code, 1, r.err + r.out);
  assert.match(r.err, /--project-root/);
});
