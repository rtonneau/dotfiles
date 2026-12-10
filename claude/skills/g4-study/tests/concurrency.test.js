// Concurrency test for claude/skills/g4-study/scripts/g4-study.ps1: parallel
// `run` starts of one Study must not collide (run ids, bin/ snapshot, study.json).
// Run (from the dotfiles root): node --test "claude/skills/g4-study/tests/*.test.js"
// Windows only: needs pwsh 7 and git on PATH.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { spawn } = require("child_process");
const { SCRIPT, skip, makeFixture, envFor, readJson, newStudy } = require("./fixture.js");

function studyAsync(fx, args) {
  return new Promise((resolve) => {
    const env = envFor(fx);
    const c = spawn("pwsh", ["-NoProfile", "-NonInteractive", "-File", SCRIPT, ...args], { cwd: fx.proj, env });
    let out = "", err = "";
    c.stdout.on("data", (d) => { out += d; });
    c.stderr.on("data", (d) => { err += d; });
    c.on("close", (code) => resolve({ code, out, err }));
  });
}

test("6 concurrent runs of one Study: distinct run dirs, one snapshot, one running entry", { skip, timeout: 240000 }, async () => {
  const fx = makeFixture();
  const s = newStudy(fx);
  const child = ["--", fx.exe, "/c", "ping -n 2 127.0.0.1 >nul"];
  const starts = [];
  for (let i = 0; i < 3; i++) starts.push(["run", "demo-study", "par", ...child]);
  for (const id of ["x1", "x2", "x3"]) starts.push(["run", "demo-study", "par", "--id", id, ...child]);
  const results = await Promise.all(starts.map((a) => studyAsync(fx, a)));
  for (const r of results) assert.equal(r.code, 0, r.err + r.out);

  const setDir = path.join(s.dir, "runs", "par");
  const runs = fs.readdirSync(setDir).sort();
  assert.deepEqual(runs, ["r001", "r002", "r003", "x1", "x2", "x3"]);
  for (const r of runs) assert.equal(readJson(path.join(setDir, r, "stamp.json")).status, "succeeded", r);

  const bin = fs.readdirSync(path.join(s.dir, "bin"));
  assert.equal(bin.length, 1, `one snapshot, got ${bin.join(", ")}`);
  assert.ok(!bin.some((b) => b.includes(".tmp")));

  const sj = readJson(path.join(s.dir, "study.json"));
  assert.equal(sj.status, "running");
  assert.equal(sj.history.filter((h) => h.status === "running").length, 1);

  const index = fs.readFileSync(path.join(fx.proj, "docs", "studies", "INDEX.md"), "utf8");
  const rows = index.split(/\r?\n/).filter((l) => l.includes(s.id));
  assert.equal(rows.length, 1, index);
  assert.match(rows[0], /running/);
});
