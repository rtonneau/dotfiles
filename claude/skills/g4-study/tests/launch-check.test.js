// Tests of the launch check of claude/skills/g4-study/scripts/g4-study.ps1: after a
// submit, submit-run (and submit, for its first job) watches the new orket job for
// --launch-check-s seconds and exits 1 when it fails at launch. orketctl is the fake of
// fake-orketctl.js.
// Run (from the dotfiles root): node --test "claude/skills/g4-study/tests/*.test.js"
// Windows only: needs pwsh 7, node and git on PATH.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { skip, makeFixture, study, readJson, newStudy, fakeOrket } = require("./fixture.js");

const CMD = (fx) => ["--", fx.exe, "/c", "echo", "{rep}", "{output}"];
const verbs = (o) => o.calls().map((c) => c.argv.slice(0, 2).join(" "));
const trusted = (fx, o) => ({ ...o.env, DEV_DIR: fx.proj });

function setJob(o, id, state, outcome) {
  fs.writeFileSync(path.join(o.dir, "jobs", `${id}.json`), JSON.stringify({
    job_id: id, state, label: "x", attempts: outcome ? [{ number: 1, state: "finished", outcome }] : [],
  }));
}

const LAUNCH_FAILED = { kind: "launch_failed", reason: "CONTAINMENT_GRANT_MISSING: C:\\x lacks write grant" };

test("launch check: a job that fails at launch exits 1 with the reason; the stamp stays submitted", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id, dir } = newStudy(fx);
  setJob(o, "job-1", "failed", LAUNCH_FAILED);
  const r = study(fx, ["submit-run", id, "sweep", "--id", "rF", ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 1, r.err + r.out);
  assert.match(r.err, /orket job job-1 \(sweep\/rF\) failed at launch: launch_failed: CONTAINMENT_GRANT_MISSING/);
  assert.match(r.err, /g4-study sync/);
  const stamp = readJson(path.join(dir, "runs", "sweep", "rF", "stamp.json"));
  assert.equal(stamp.status, "submitted");
  assert.equal(stamp.orket.jobId, "job-1");
});

test("launch check: started and still-queued jobs pass; --launch-check-s 0 skips it", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id } = newStudy(fx);
  setJob(o, "job-1", "running");
  let r = study(fx, ["submit-run", id, "sweep", ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 0, r.err + r.out);
  assert.match(r.out, /launch check: orket job job-1 started \(running\)/);

  setJob(o, "job-2", "queued");
  r = study(fx, ["submit-run", id, "sweep", "--launch-check-s", "1", ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 0, r.err + r.out);
  assert.match(r.out, /launch check: orket job job-2 still queued after 1 s/);

  setJob(o, "job-3", "failed", LAUNCH_FAILED);
  const shows = verbs(o).filter((v) => v === "job show").length;
  r = study(fx, ["submit-run", id, "sweep", "--launch-check-s", "0", ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 0, r.err + r.out);
  assert.equal(verbs(o).filter((v) => v === "job show").length, shows, "no launch check");
});

test("submit: a launch failure of the first job stops the rest from being queued", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id, dir } = newStudy(fx);
  const f = path.join(fx.proj, "plan.json");
  fs.writeFileSync(f, JSON.stringify({ order: "together", maxProcesses: 2, cases: [
    { case: "a", purpose: "x", runSet: "set-a", params: {}, kernel: "k", mode: "sequential", reps: 3, estimate: "1 min" }] }));
  let r = study(fx, ["plan", id, "--file", f]);
  assert.equal(r.code, 0, r.err + r.out);
  setJob(o, "job-1", "failed", LAUNCH_FAILED);
  r = study(fx, ["submit", id, ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 1, r.err + r.out);
  assert.match(r.err, /failed at launch/);
  assert.equal(verbs(o).filter((v) => v === "job submit").length, 1);
  assert.deepEqual(fs.readdirSync(path.join(dir, "runs", "set-a")).filter((d) => !d.includes(".")), ["r001"]);
});

test("submit: only the first job is launch-checked", { skip }, () => {
  const fx = makeFixture(); const o = fakeOrket();
  const { id } = newStudy(fx);
  const f = path.join(fx.proj, "plan.json");
  fs.writeFileSync(f, JSON.stringify({ order: "together", maxProcesses: 2, cases: [
    { case: "a", purpose: "x", runSet: "set-a", params: {}, kernel: "k", mode: "sequential", reps: 3, estimate: "1 min" }] }));
  let r = study(fx, ["plan", id, "--file", f]);
  assert.equal(r.code, 0, r.err + r.out);
  setJob(o, "job-1", "running");
  r = study(fx, ["submit", id, ...CMD(fx)], trusted(fx, o));
  assert.equal(r.code, 0, r.err + r.out);
  assert.equal(verbs(o).filter((v) => v === "job submit").length, 3);
  assert.deepEqual(o.calls().filter((c) => c.argv[1] === "show" && c.argv[0] === "job").map((c) => c.argv[2]), ["job-1"]);
});
