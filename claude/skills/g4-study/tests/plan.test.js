// Tests for the Run plan of claude/skills/g4-study/scripts/g4-study.ps1:
// `plan` (validation, table, revisions), the plan-aware `run` and `status`, and the
// Plan report written by `close`.
// Run (from the dotfiles root): node --test "claude/skills/g4-study/tests/*.test.js"
// Windows only: needs pwsh 7 and git on PATH.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { skip, makeFixture, study, readJson, newStudy } = require("./fixture.js");

// A valid two-case plan; override(plan) may change it.
function basePlan() {
  return {
    order: "sequential",
    maxProcesses: 4,
    cases: [
      { case: "base", purpose: "reference", runSet: "baseline", params: { rate: "1e6" }, kernel: "pristine", mode: "parallel x4", reps: 3, estimate: "20 min" },
      { case: "p1", purpose: "finder fix", runSet: "p1-set", params: "rate=1e6", kernel: "p1", mode: "sequential", reps: 2, estimate: "unknown" },
    ],
  };
}

function writePlan(fx, plan, name = "plan.json") {
  const p = path.join(fx.proj, name);
  fs.writeFileSync(p, JSON.stringify(plan, null, 2));
  return p;
}

test("plan --dry-run: prints the table, saves nothing", { skip }, () => {
  const fx = makeFixture();
  const { id, dir } = newStudy(fx);
  const r = study(fx, ["plan", id, "--file", writePlan(fx, basePlan()), "--dry-run"]);
  assert.equal(r.code, 0, r.err + r.out);
  assert.match(r.out, /^Order: sequential\r?\nMax processes: 4\r?\n/m);
  assert.match(r.out, /\| # \| Case \| Purpose \| Run set \| Params \| Kernel \| Mode \| Reps \| Est\. \|/);
  assert.match(r.out, /\| 1 \| base \| reference \| baseline \| rate=1e6 \| pristine \| parallel x4 \| 3 \| 20 min \|/);
  assert.match(r.out, /\| 2 \| p1 \| finder fix \| p1-set \| rate=1e6 \| p1 \| sequential \| 2 \| unknown \|/);
  assert.match(r.out, /Total: 5 runs in 2 cases/);
  assert.match(r.out, /Dry run: nothing saved/);
  assert.ok(!fs.existsSync(path.join(dir, "plan")), "no plan directory");
  assert.equal(readJson(path.join(dir, "study.json")).plan, undefined);
});

test("plan: invalid plan exits 2 and lists every problem", { skip }, () => {
  const fx = makeFixture();
  const { id, dir } = newStudy(fx);
  const plan = {
    order: "random",
    maxProcesses: 0,
    cases: [
      { case: "a", purpose: "", runSet: "s", kernel: "k", mode: "parallel", reps: 0, estimate: "1 h" },
      { case: "a", purpose: "dup", runSet: "s", kernel: "k", mode: "sequential", reps: 1.5, estimate: "", repeats: 3 },
      { case: "bad name", purpose: "x", runSet: "ok", kernel: "k", mode: "sequential", reps: 1, estimate: "1 h" },
    ],
  };
  const r = study(fx, ["plan", id, "--file", writePlan(fx, plan), "--dry-run"]);
  assert.equal(r.code, 2, r.out + r.err);
  for (const re of [/order must be 'sequential' or 'together'/, /maxProcesses must be a whole number >= 1/,
    /case 'a': purpose is required/, /case 'a': mode must be 'sequential' or 'parallel xN'/,
    /case 'a': reps must be a whole number >= 1 \(got '0'\)/, /case 'a': duplicate case name/,
    /run set 's' is already used by case 'a'/, /reps must be a whole number >= 1 \(got '1.5'\)/,
    /estimate is required/, /unknown key 'repeats'/, /case 'bad name': case 'bad name' must use letters/]) {
    assert.match(r.err, re);
  }
  assert.ok(!fs.existsSync(path.join(dir, "plan")));
  const empty = study(fx, ["plan", id, "--file", writePlan(fx, { order: "together", maxProcesses: 2, cases: [] }), "--dry-run"]);
  assert.equal(empty.code, 2);
  assert.match(empty.err, /the plan has no cases/);
});

test("plan: parallel width above maxProcesses refused, long purpose only warned", { skip }, () => {
  const fx = makeFixture();
  const { id } = newStudy(fx);
  const wide = basePlan();
  wide.cases[0].mode = "parallel x8";
  let r = study(fx, ["plan", id, "--file", writePlan(fx, wide), "--dry-run"]);
  assert.equal(r.code, 2);
  assert.match(r.err, /mode 'parallel x8' exceeds maxProcesses 4/);
  const wordy = basePlan();
  wordy.cases[0].purpose = "a very long purpose that says far too much about it";
  r = study(fx, ["plan", id, "--file", writePlan(fx, wordy), "--dry-run"]);
  assert.equal(r.code, 0, r.err);
  assert.match(r.err, /case 'base': purpose has 11 words/);
});

test("plan: saves r1, then r2 with its changes; identical plan refused", { skip }, () => {
  const fx = makeFixture();
  const { id, dir } = newStudy(fx);
  // A one-case plan: arrays must survive the JSON round trips.
  const one = basePlan();
  one.cases = [one.cases[0]];
  let r = study(fx, ["plan", id, "--file", writePlan(fx, one)]);
  assert.equal(r.code, 0, r.err + r.out);
  assert.match(r.out, /Plan r1 saved: 1 cases, 3 runs/);
  const r1 = path.join(dir, "plan", "r1.json");
  const r1Text = fs.readFileSync(r1, "utf8");
  assert.ok(Array.isArray(readJson(r1).cases));
  let s = readJson(path.join(dir, "study.json"));
  assert.equal(s.plan.current, 1);
  assert.equal(s.plan.revisions.length, 1);
  assert.deepEqual(s.plan.revisions[0].changes, []);
  assert.equal(s.plan.revisions[0].file, "plan/r1.json");
  assert.equal(s.plan.revisions[0].runs, 3);

  r = study(fx, ["plan", id, "--file", writePlan(fx, one)]);
  assert.equal(r.code, 1);
  assert.match(r.err, /same as r1/);
  r = study(fx, ["plan", id, "--file", writePlan(fx, one), "--dry-run"]);
  assert.equal(r.code, 1);

  const two = basePlan();
  two.cases[0].reps = 5;
  two.maxProcesses = 6;
  r = study(fx, ["plan", id, "--file", writePlan(fx, two), "--dry-run"]);
  assert.equal(r.code, 0, r.err);
  assert.match(r.out, /Changes vs r1:/);
  assert.match(r.out, /- max processes: 4 -> 6/);
  assert.match(r.out, /- case base: reps 3 -> 5/);
  assert.match(r.out, /- case p1 added \(2 reps, run set p1-set\)/);
  r = study(fx, ["plan", id, "--file", writePlan(fx, two)]);
  assert.equal(r.code, 0, r.err);
  assert.match(r.out, /Plan r2 saved: 2 cases, 7 runs/);
  s = readJson(path.join(dir, "study.json"));
  assert.equal(s.plan.current, 2);
  assert.equal(s.plan.revisions.length, 2);
  assert.ok(s.plan.revisions[1].changes.some((c) => c === "case base: reps 3 -> 5"));
  assert.equal(fs.readFileSync(r1, "utf8"), r1Text, "r1 untouched");
  assert.ok(fs.existsSync(path.join(dir, "plan", "r2.json")));
});

test("plan: usage and missing file", { skip }, () => {
  const fx = makeFixture();
  const { id } = newStudy(fx);
  assert.equal(study(fx, ["plan", id]).code, 2);
  const r = study(fx, ["plan", id, "--file", path.join(fx.proj, "nope.json")]);
  assert.equal(r.code, 1);
  assert.match(r.err, /not found/);
  fs.writeFileSync(path.join(fx.proj, "bad.json"), "{ not json");
  assert.equal(study(fx, ["plan", id, "--file", path.join(fx.proj, "bad.json")]).code, 2);
});

// Runs one quick run in `set` (cmd /c exit <code>).
const runIn = (fx, id, set, code = 0) => study(fx, ["run", id, set, "--quiet", "--", fx.exe, "/c", `exit ${code}`]);

test("run: warns without a plan and outside it, never for analyze", { skip }, () => {
  const fx = makeFixture();
  const { id } = newStudy(fx);
  let r = runIn(fx, id, "baseline");
  assert.equal(r.code, 0, r.err);
  assert.ok(r.err.includes(`Study ${id} has no approved Run plan (g4-study plan)`), r.err);
  assert.equal(study(fx, ["plan", id, "--file", writePlan(fx, basePlan())]).code, 0);
  r = runIn(fx, id, "baseline");
  assert.equal(r.code, 0, r.err);
  assert.doesNotMatch(r.err, /Run plan|in no case/);
  r = runIn(fx, id, "extra");
  assert.equal(r.code, 0, r.err);
  assert.match(r.err, /run set extra is in no case of plan r1/);
  r = study(fx, ["analyze", id, "fit", "--", fx.exe, "/c", "exit 0"]);
  assert.equal(r.code, 0, r.err);
  assert.doesNotMatch(r.err, /Run plan|in no case/);
});

test("status: per-case progress, unplanned sets, --json plan", { skip }, () => {
  const fx = makeFixture();
  const { id } = newStudy(fx);
  const before = study(fx, ["status", id]);
  assert.doesNotMatch(before.out, /plan r/);
  assert.equal(JSON.parse(study(fx, ["status", id, "--json"]).out).plan, null);

  assert.equal(study(fx, ["plan", id, "--file", writePlan(fx, basePlan())]).code, 0);
  runIn(fx, id, "baseline");
  runIn(fx, id, "baseline");
  runIn(fx, id, "baseline", 3);
  runIn(fx, id, "stray");
  const s = study(fx, ["status", id]);
  assert.equal(s.code, 0, s.err);
  assert.match(s.out, /^  plan r1 \(approved \d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\): sequential, max 4 processes$/m);
  assert.match(s.out, /^  base \[baseline] failed: 2\/3 ok, 1 failed$/m);
  assert.match(s.out, /^  p1 \[p1-set] planned: 0\/2 ok$/m);
  assert.match(s.out, /^  unplanned: runs\/stray$/m);
  const j = JSON.parse(study(fx, ["status", id, "--json"]).out);
  assert.equal(j.plan.revision, 1);
  assert.match(j.plan.approvedAt, /Z$/);
  assert.equal(j.plan.order, "sequential");
  assert.equal(j.plan.maxProcesses, 4);
  assert.deepEqual(j.plan.cases[0], { case: "base", runSet: "baseline", reps: 3, succeeded: 2, failed: 1, running: 0, incomplete: 0, submitted: 0, state: "failed" });
  assert.equal(j.plan.cases[1].succeeded, 0);
  assert.deepEqual(j.plan.unplanned, ["stray"]);
});

test("close: writes plan-report.md, keeps the old one, links it once from the README", { skip }, () => {
  const fx = makeFixture();
  const { id, dir } = newStudy(fx);
  const report = path.join(dir, "plan-report.md");
  const p1 = basePlan();
  assert.equal(study(fx, ["plan", id, "--file", writePlan(fx, p1)]).code, 0);
  p1.cases[0].reps = 2;
  assert.equal(study(fx, ["plan", id, "--file", writePlan(fx, p1)]).code, 0);
  runIn(fx, id, "baseline");
  runIn(fx, id, "baseline", 3);
  runIn(fx, id, "stray");
  let r = study(fx, ["close", id, "--status", "done"]);
  assert.equal(r.code, 0, r.err);
  assert.match(r.out, /Study .*: done/);
  assert.match(r.out, /Plan report: \$\{STUDIES_ROOT\}\/demo\/.*\/plan-report\.md/);
  const text = fs.readFileSync(report, "utf8");
  assert.match(text, new RegExp(`^# Plan report: ${id}`));
  assert.match(text, /\*\*Question:\*\* Does it work\?/);
  assert.match(text, /## Plan \(r2\)/);
  assert.match(text, /\| 1 \| base \| reference \| baseline \| rate=1e6 \| pristine \| parallel x4 \| 2 \| 20 min \|/);
  assert.match(text, /\| Case \| Reps \| Succeeded \| Failed \| Missing \| Wall total \| Wall mean \| Est\. \| Patch set \|/);
  assert.match(text, /\| base \| 2 \| 1 \| 1 \| 1 \| [\d.]+ s \| [\d.]+ s \| 20 min \| pristine \|/);
  assert.match(text, /\| p1 \| 2 \| 0 \| 0 \| 2 \| - \| - \| unknown \| - \|/);
  assert.match(text, /\| r1 \| \d{4}-\d\d-\d\dT[\d:]+Z \| 2 \| 5 \| first revision \|/);
  assert.match(text, /\| r2 \| .* \| 2 \| 4 \| case base: reps 3 -> 2 \|/);
  assert.match(text, /## Unplanned runs\r?\n\r?\n- runs\/stray: succeeded 1/);
  const readme = () => fs.readFileSync(path.join(dir, "README.md"), "utf8");
  assert.equal(readme().split("[plan-report.md](plan-report.md)").length, 2);
  assert.ok(readme().indexOf("plan-report.md") < readme().indexOf("## Notes"), "link before the notes");

  r = study(fx, ["close", id, "--status", "done"]);
  assert.equal(r.code, 0, r.err);
  assert.match(r.out, /Previous plan report kept as .*plan-report\.md\.bak\.\d{8}T\d{6}Z/);
  const baks = fs.readdirSync(dir).filter((f) => f.startsWith("plan-report.md.bak."));
  assert.equal(baks.length, 1);
  assert.equal(fs.readFileSync(path.join(dir, baks[0]), "utf8"), text);
  assert.equal(readme().split("[plan-report.md](plan-report.md)").length, 2, "link added once");
});

test("close: no plan, no report", { skip }, () => {
  const fx = makeFixture();
  const { id, dir } = newStudy(fx);
  const readmeBefore = fs.readFileSync(path.join(dir, "README.md"), "utf8");
  const r = study(fx, ["close", id, "--status", "abandoned"]);
  assert.equal(r.code, 0, r.err);
  assert.equal(r.out.trim(), `Study ${id}: abandoned`);
  assert.ok(!fs.existsSync(path.join(dir, "plan-report.md")));
  assert.equal(fs.readFileSync(path.join(dir, "README.md"), "utf8"), readmeBefore);
});
