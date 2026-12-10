// Tests for Stamp sync (`sync`) and the Case state of `status`, the Study README and the
// Plan report in claude/skills/g4-study/scripts/g4-study.ps1. orketctl is the fake of
// fake-orketctl.js.
// Run (from the dotfiles root): node --test "claude/skills/g4-study/tests/*.test.js"
// Windows only: needs pwsh 7, node and git on PATH.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { skip, makeFixture, study, readJson, newStudy, fakeOrket } = require("./fixture.js");

// Three cases: a (2 reps), b (1 rep), c (1 rep, never submitted).
function setup() {
  const fx = makeFixture(); const o = fakeOrket();
  const s = newStudy(fx);
  const f = path.join(fx.proj, "plan.json");
  fs.writeFileSync(f, JSON.stringify({
    order: "together", maxProcesses: 4,
    cases: [
      { case: "a", purpose: "x", runSet: "set-a", kernel: "k", mode: "parallel x2", reps: 2, estimate: "1 min" },
      { case: "b", purpose: "x", runSet: "set-b", kernel: "k", mode: "sequential", reps: 1, estimate: "1 min" },
      { case: "c", purpose: "x", runSet: "set-c", kernel: "k", mode: "sequential", reps: 1, estimate: "1 min" },
    ],
  }));
  let r = study(fx, ["plan", s.id, "--file", f]);
  assert.equal(r.code, 0, r.err + r.out);
  for (const c of ["a", "b"]) {
    r = study(fx, ["submit", s.id, "--simulator", "demo", "--case", c, "--", fx.exe, "/c", "echo", "{output}"], o.env);
    assert.equal(r.code, 0, r.err + r.out);
  }
  return { fx, o, ...s };
}

const jobIdOf = (dir, set, run) => readJson(path.join(dir, "runs", set, run, "stamp.json")).orket.jobId;

function setJob(o, id, state, attempt) {
  fs.writeFileSync(path.join(o.dir, "jobs", `${id}.json`), JSON.stringify({
    job_id: id, state, label: "x", attempts: attempt ? [{ number: 1, state: "ended", outcome: state, ...attempt }] : [],
  }));
}

const ENDED = (exit) => ({ exit_code: exit, started_at: "2026-11-19T10:00:00.000Z", ended_at: "2026-11-19T10:01:30.500Z", peak_memory_bytes: 104857600, cpu_time_ms: 9000 });

test("sync: completes finished jobs, leaves running ones; status shows each Case state", { skip }, () => {
  const { fx, o, id, dir } = setup();
  const [a1, a2, b1] = [jobIdOf(dir, "set-a", "r001"), jobIdOf(dir, "set-a", "r002"), jobIdOf(dir, "set-b", "r001")];

  const before = o.calls().length;
  let r = study(fx, ["status", id], o.env);
  assert.equal(r.code, 0, r.err + r.out);
  assert.match(r.out, /a \[set-a\] submitted: 0\/2 ok, 2 submitted/);
  assert.match(r.out, /c \[set-c\] planned/);
  assert.match(r.out, /3 run\(s\) waiting for sync/);
  assert.equal(o.calls().slice(before).length, 0, "status never asks orket");

  setJob(o, a1, "succeeded", ENDED(0));
  setJob(o, a2, "running", { state: "running", exit_code: null, started_at: "2026-11-19T10:00:00.000Z" });
  setJob(o, b1, "failed", ENDED(3));
  fs.writeFileSync(path.join(o.dir, "logs", `${a1}.stdout`), "line one\nline two\n".repeat(20));
  fs.writeFileSync(path.join(o.dir, "logs", `${a1}.stderr`), "warn\n");

  r = study(fx, ["sync", id, "--dry-run"], o.env);
  assert.equal(r.code, 0, r.err + r.out);
  assert.match(r.out, /would be synced as succeeded/);
  assert.equal(readJson(path.join(dir, "runs", "set-a", "r001", "stamp.json")).status, "submitted");

  r = study(fx, ["sync", id], { ...o.env, FAKE_ORKET_PAGE: "50" });
  assert.equal(r.code, 0, r.err + r.out);
  assert.match(r.out, /runs\/set-a\/r002: job \S+ running, left as submitted/);
  assert.match(r.out, /2 run\(s\) synced, 1 still pending/);

  const ok = readJson(path.join(dir, "runs", "set-a", "r001", "stamp.json"));
  assert.equal(ok.status, "succeeded");
  assert.equal(ok.exitCode, 0);
  assert.equal(ok.start, "2026-11-19T10:00:00Z");
  assert.equal(ok.wallTime_s, 90.5);
  assert.equal(ok.peakWorkingSet_MB, 100);
  assert.equal(ok.orket.state, "succeeded");
  // Paged in 50-character pages, joined exactly; stderr after stdout.
  assert.equal(fs.readFileSync(path.join(dir, "runs", "set-a", "r001", "stdout.log"), "utf8"), "line one\nline two\n".repeat(20) + "warn\n");
  const bad = readJson(path.join(dir, "runs", "set-b", "r001", "stamp.json"));
  assert.equal(bad.status, "failed");
  assert.equal(bad.exitCode, 3);
  assert.equal(readJson(path.join(dir, "runs", "set-a", "r002", "stamp.json")).status, "submitted");

  r = study(fx, ["status", id, "--json"], o.env);
  const js = JSON.parse(r.out);
  const state = Object.fromEntries(js.plan.cases.map((c) => [c.case, c.state]));
  assert.deepEqual(state, { a: "submitted", b: "failed", c: "planned" });
  assert.equal(js.waitingForSync, 1);

  const readme = fs.readFileSync(path.join(dir, "README.md"), "utf8");
  assert.match(readme, /\| a \| set-a \| submitted \| 1 \| 1 \| 0 \| 2 \|/);
  assert.match(readme, /\| b \| set-b \| failed \|/);
  assert.ok(readme.indexOf("<!-- g4-study:cases -->") < readme.indexOf("## Notes"));
  assert.equal(readme.split("<!-- g4-study:cases -->").length, 2, "one Case block, rewritten in place");
});

test("Case state: ran once every rep succeeded, analyzed after an analysis reads it; close counts synced runs", { skip }, () => {
  const { fx, o, id, dir } = setup();
  for (const [set, run] of [["set-a", "r001"], ["set-a", "r002"]]) setJob(o, jobIdOf(dir, set, run), "succeeded", ENDED(0));
  let r = study(fx, ["sync", id], o.env);
  assert.equal(r.code, 0, r.err + r.out);
  r = study(fx, ["status", id, "--json"], o.env);
  assert.equal(JSON.parse(r.out).plan.cases[0].state, "ran");

  r = study(fx, ["analyze", id, "fig1", "--from", "set-a", "--", fx.exe, "/c", "echo", "{output}"], o.env);
  assert.equal(r.code, 0, r.err + r.out);
  r = study(fx, ["status", id], o.env);
  assert.match(r.out, /a \[set-a\] analyzed: 2\/2 ok/);

  r = study(fx, ["close", id, "--status", "done"], o.env);
  assert.equal(r.code, 0, r.err + r.out);
  const report = fs.readFileSync(path.join(dir, "plan-report.md"), "utf8");
  // Case a: 2 reps, 2 succeeded, 0 failed, 0 missing, wall total 181 s = 3.0 min.
  assert.match(report, /\| a \| 2 \| 2 \| 0 \| 0 \| 3\.0 min \| 1\.5 min \|/);
});

test("sync: a job cancelled before any attempt fails the stamp", { skip }, () => {
  const { fx, o, id, dir } = setup();
  setJob(o, jobIdOf(dir, "set-b", "r001"), "cancelled", null);
  const r = study(fx, ["sync", id], o.env);
  assert.equal(r.code, 0, r.err + r.out);
  const s = readJson(path.join(dir, "runs", "set-b", "r001", "stamp.json"));
  assert.equal(s.status, "failed");
  assert.match(s.launchError, /cancelled before any attempt/);
});
