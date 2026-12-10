// Tests for claude/hooks/check-env.ps1: the optional STUDIES_ROOT check.
// Run: node --test claude/hooks/tests/check-env.test.js
// Windows only (runs the script with Windows PowerShell 5.1, like the hook).
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), os = require("os"), path = require("path");
const { spawnSync } = require("child_process");

const SCRIPT = path.join(__dirname, "..", "check-env.ps1");
const skip = process.platform !== "win32" ? "Windows only" : false;

function run(env, args = []) {
  const childEnv = { ...process.env, ...env };
  for (const [k, v] of Object.entries(env)) if (v === undefined) delete childEnv[k];
  const r = spawnSync("powershell.exe",
    ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", SCRIPT, ...args],
    { env: childEnv, encoding: "utf8" });
  return { code: r.status, out: (r.stdout || "") + (r.stderr || "") };
}

function studiesLine(out) {
  return out.split(/\r?\n/).find((l) => l.includes("STUDIES_ROOT")) || "";
}

test("STUDIES_ROOT unset: WARN, never FAIL", { skip }, () => {
  const r = run({ STUDIES_ROOT: undefined });
  const line = studiesLine(r.out);
  assert.match(line, /\[WARN\]/);
  assert.doesNotMatch(line, /\[FAIL\]/);
});

test("STUDIES_ROOT set to a missing directory: WARN", { skip }, () => {
  const missing = path.join(os.tmpdir(), `studies-missing-${process.pid}-${Date.now()}`);
  const r = run({ STUDIES_ROOT: missing });
  const line = studiesLine(r.out);
  assert.match(line, /\[WARN\]/);
  assert.match(line, /not an existing directory/);
});

test("STUDIES_ROOT set to an existing directory: OK with the path", { skip }, () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "studies-ok-"));
  const r = run({ STUDIES_ROOT: dir });
  const line = studiesLine(r.out);
  assert.match(line, /\[OK\] STUDIES_ROOT = /);
  assert.ok(line.includes(dir), line);
});

test("STUDIES_ROOT problems do not change the exit code (WARN only)", { skip }, () => {
  const ok = fs.mkdtempSync(path.join(os.tmpdir(), "studies-ok-"));
  const missing = path.join(os.tmpdir(), `studies-missing-${process.pid}-${Date.now()}`);
  assert.equal(run({ STUDIES_ROOT: missing }).code, run({ STUDIES_ROOT: ok }).code);
});

test("-Hook mode reports the STUDIES_ROOT warning in systemMessage", { skip }, () => {
  const missing = path.join(os.tmpdir(), `studies-missing-${process.pid}-${Date.now()}`);
  const r = run({ STUDIES_ROOT: missing }, ["-Hook"]);
  assert.equal(r.code, 0);
  assert.match(r.out, /systemMessage/);
  assert.match(r.out, /STUDIES_ROOT/);
});
