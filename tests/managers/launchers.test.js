// Black-box tests of the bin/<manager> launchers: each answers --help, forwards the
// arguments, and fails with one clear line when no Python 3.10+ is on PATH.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { spawnSync } = require("child_process");
const h = require("./helpers");

test.after(h.cleanup);

for (const m of h.MANAGERS) {
  test(`${m}: launcher files exist, bash one has a shebang`, () => {
    const sh = fs.readFileSync(path.join(h.BIN_DIR, m), "utf8");
    assert.match(sh, /^#!\/usr\/bin\/env bash\n/);
    assert.ok(fs.existsSync(path.join(h.BIN_DIR, `${m}.cmd`)));
  });

  test(`${m}: --help prints a usage line`, () => {
    const r = h.runManager(m, ["--help"]);
    assert.equal(r.status, 0, r.out);
    assert.match(r.stdout, new RegExp(`^usage: ${m} `));
  });
}

test("run.py works under python -I and lists the managers", () => {
  const r = spawnSync("python", ["-I", path.join(h.MANAGERS_DIR, "run.py"), "--help"], { encoding: "utf8" });
  assert.equal(r.status, 0, r.stderr);
  for (const m of h.MANAGERS) assert.ok(r.stdout.includes(m));
});

test("run.py refuses an unknown manager with exit code 2", () => {
  const r = spawnSync("python", ["-I", path.join(h.MANAGERS_DIR, "run.py"), "nope"], { encoding: "utf8" });
  assert.equal(r.status, 2);
  assert.match(r.stderr, /unknown manager 'nope'/);
});

test("launcher forwards its arguments to the manager", () => {
  const r = h.runManager("ocr", ["trim", "--help"]);
  assert.equal(r.status, 0, r.out);
  assert.match(r.stdout, /usage: ocr trim/);
});

test("launcher fails with one line when only a Python older than 3.10 is on PATH", () => {
  const bin = h.tmpdir("fake-bin-");
  for (const name of ["python3", "python"]) {
    const file = path.join(bin, name);
    fs.writeFileSync(file, "#!/bin/sh\necho 'Python 3.8.0'\nexit 1\n");
    fs.chmodSync(file, 0o755);
  }
  // PATH holds the fake old python and the minimum the launcher needs (bash tools), no real python.
  const system = h.isolatedBinDir(["python", "python3", "py", "claude", "codex", "npx"]);
  const r = h.runManager("gitx", ["--help"], { env: { PATH: h.isolatedPath(bin, system) } });
  assert.equal(r.status, 2, r.out);
  const lines = r.stderr.trim().split("\n");
  assert.equal(lines.length, 1, r.stderr);
  assert.match(lines[0], /^gitx: Python 3\.10\+ not found/);
});

test("bash launchers are written with LF endings", () => {
  for (const m of h.MANAGERS) {
    assert.ok(!fs.readFileSync(path.join(h.BIN_DIR, m), "utf8").includes("\r"), m);
  }
});

test("Windows launcher: --help works, and no Python 3.10+ gives one line", { skip: !h.IS_WIN }, () => {
  const ok = spawnSync("cmd", ["/c", path.join(h.BIN_DIR, "gitx.cmd"), "--help"], { encoding: "utf8" });
  assert.equal(ok.status, 0, ok.stderr);
  assert.match(ok.stdout, /^usage: gitx /);
  const empty = h.tmpdir("empty-bin-");
  const sys32 = path.join(process.env.SystemRoot || "C:\\Windows", "System32");
  const r = spawnSync(path.join(sys32, "cmd.exe"), ["/c", path.join(h.BIN_DIR, "gitx.cmd"), "--help"],
    { encoding: "utf8", env: { ...process.env, PATH: `${empty};${sys32}` } });
  assert.equal(r.status, 2, r.stdout + r.stderr);
  assert.equal(r.stderr.trim().split("\n").length, 1, r.stderr);
  assert.match(r.stderr, /Python 3\.10\+ not found/);
});
