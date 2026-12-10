// Tests for claude/hooks/check-env, the Linux port of check-env.ps1 (DEV_DIR only).
// Lives here, not in claude/hooks/tests/, so CI runs it with the other tests.
// Run: node --test tests/hooks/check-env.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { spawnSync } = require("child_process");
const { BASH, tmpdir, cleanup } = require("../managers/helpers");

const SCRIPT = path.join(__dirname, "..", "..", "claude", "hooks", "check-env");
const skip = process.platform === "win32" ? "Linux/macOS only (no-op on Windows)" : false;

test.after(cleanup);

function run(env, args = []) {
  const childEnv = { ...process.env, ...env };
  for (const [k, v] of Object.entries(env)) if (v === undefined) delete childEnv[k];
  const r = spawnSync(BASH, [SCRIPT, ...args], { env: childEnv, encoding: "utf8" });
  return { code: r.status, out: r.stdout || "", err: r.stderr || "" };
}

test("DEV_DIR unset: WARN, exit 0, points to machine set", { skip }, () => {
  const r = run({ DEV_DIR: undefined });
  assert.equal(r.code, 0);
  assert.match(r.out, /\[WARN\] DEV_DIR is not set/);
  assert.match(r.out, /machine set --dev-dir <path>/);
});

test("DEV_DIR not a directory: FAIL, exit 1", { skip }, () => {
  const missing = path.join(tmpdir("check-env-"), "missing");
  const r = run({ DEV_DIR: missing });
  assert.equal(r.code, 1);
  assert.match(r.out, /\[FAIL\] DEV_DIR='.*missing' is not an existing directory/);
});

test("DEV_DIR an existing directory: OK, exit 0, no Geant4 markers needed", { skip }, () => {
  const dir = tmpdir("check-env-");
  const r = run({ DEV_DIR: dir });
  assert.equal(r.code, 0);
  assert.equal(r.out.trim(), `[OK] DEV_DIR = ${dir}`);
});

test("--hook: silent when fine", { skip }, () => {
  const r = run({ DEV_DIR: tmpdir("check-env-") }, ["--hook"]);
  assert.equal(r.code, 0);
  assert.equal(r.out, "");
});

test("--hook: valid JSON systemMessage on a problem, exit 0", { skip }, () => {
  const odd = path.join(tmpdir("check-env-"), 'has "quote" and \\ slash');
  const r = run({ DEV_DIR: odd }, ["--hook"]);
  assert.equal(r.code, 0);
  const msg = JSON.parse(r.out).systemMessage;
  assert.ok(msg.startsWith("Environment check: "), msg);
  assert.ok(msg.includes(odd), msg);
});

test("Windows (uname MINGW): no output, exit 0", { skip }, () => {
  const bin = tmpdir("check-env-bin-");
  fs.writeFileSync(path.join(bin, "uname"), "#!/bin/sh\necho MINGW64_NT-10.0\n", { mode: 0o755 });
  const r = run({ DEV_DIR: undefined, PATH: `${bin}${path.delimiter}${process.env.PATH}` }, ["--hook"]);
  assert.equal(r.code, 0);
  assert.equal(r.out, "");
  const r2 = run({ DEV_DIR: undefined, PATH: `${bin}${path.delimiter}${process.env.PATH}` });
  assert.equal(r2.code, 0);
  assert.equal(r2.out, "");
});

test("unknown option: exit 2", { skip }, () => {
  assert.equal(run({}, ["--bogus"]).code, 2);
});
