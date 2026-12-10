// Shared helpers for the tests under tests/ (managers, hooks, mcp; not a test file: node --test only runs
// *.test.js). Fake CLIs are node scripts put first on PATH.
"use strict";
const assert = require("node:assert/strict");
const fs = require("fs"), os = require("os"), path = require("path");
const { spawnSync } = require("child_process");

const REPO_DIR = path.join(__dirname, "..", "..");
const BIN_DIR = path.join(REPO_DIR, "bin");
const MANAGERS_DIR = path.join(REPO_DIR, "scripts", "managers");
const MANAGERS = ["ai", "homerepo", "machine", "g4", "gitx", "ocr"];
const IS_WIN = process.platform === "win32";

// On Windows, a bare `bash` may resolve to the WSL stub; use Git for Windows' bash.
function findBash() {
  if (!IS_WIN) return "bash";
  const r = spawnSync("git", ["--exec-path"], { encoding: "utf8" });
  if (r.status === 0) {
    const candidate = path.resolve(r.stdout.trim(), "..", "..", "..", "bin", "bash.exe");
    if (fs.existsSync(candidate)) return candidate;
  }
  return "bash";
}
const BASH = findBash();

const roots = [];
function tmpdir(prefix) {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), prefix));
  roots.push(d);
  return d;
}
function cleanup() {
  for (const r of roots.splice(0)) {
    try { fs.rmSync(r, { recursive: true, force: true, maxRetries: 3 }); } catch { /* best effort */ }
  }
}

// The system part of an isolated PATH: every command of the current PATH except the names in
// `hidden` (built per call). The fake CLIs a test needs go in its own <bin> in front of it.
// POSIX: a folder of symlinks. Windows (symlinks need Developer Mode, and a program is found
// through PATHEXT): the PATH folders that hold none of the hidden names, as a PATH list.
function isolatedBinDir(hidden = ["claude", "codex", "npx"]) {
  const hide = new Set(hidden);
  if (IS_WIN) {
    const exts = (process.env.PATHEXT || ".COM;.EXE;.BAT;.CMD").toLowerCase().split(";").filter(Boolean);
    const banned = new Set([...hide].flatMap((h) => [h.toLowerCase(), ...exts.map((e) => (h + e).toLowerCase())]));
    const keep = [];
    for (const d of (process.env.PATH || "").split(path.delimiter)) {
      let names;
      try { names = fs.readdirSync(d); } catch { continue; }
      if (!names.some((n) => banned.has(n.toLowerCase())) && !keep.includes(d)) keep.push(d);
    }
    return keep.join(path.delimiter);
  }
  const dir = tmpdir("system-bin-");
  const dirs = [path.dirname(process.execPath), ...(process.env.PATH || "").split(path.delimiter)];
  for (const d of dirs) {
    let names;
    try { names = fs.readdirSync(d); } catch { continue; }
    for (const n of names) {
      const dest = path.join(dir, n);
      if (hide.has(n) || fs.existsSync(dest)) continue;
      try { fs.accessSync(path.join(d, n), fs.constants.X_OK); fs.symlinkSync(path.join(d, n), dest); } catch { /* skip */ }
    }
  }
  return dir;
}
function isolatedPath(bin, system = isolatedBinDir()) {
  return [bin, system].join(path.delimiter);
}

// Writes an executable node script <bin>/<name> running `body`; on Windows also <name>.cmd,
// the shim a Windows program (Python's subprocess) runs, since it cannot run the bare file.
function nodeCli(bin, name, body) {
  fs.mkdirSync(bin, { recursive: true });
  const file = path.join(bin, name);
  // A shebang path with a space ("Program Files") cannot run: use env then.
  const shebang = process.execPath.includes(" ") ? "/usr/bin/env node" : process.execPath;
  fs.writeFileSync(file, `#!${shebang}\n${body}`);
  fs.chmodSync(file, 0o755);
  if (IS_WIN) fs.writeFileSync(path.join(bin, `${name}.cmd`), `@"${process.execPath}" "%~dp0${name}" %*\r\n`);
}

// Writes an executable fake CLI that logs "<name> <args>" to <dir>/calls.log, prints
// outputs[<args joined by space>] when present and exits 3 when the args start with failOn.
function fakeCli(bin, name, { outputs = {}, failOn = null } = {}) {
  nodeCli(bin, name, `const fs = require("fs"), path = require("path");
const a = process.argv.slice(2).join(" ");
fs.appendFileSync(path.join(__dirname, "..", "calls.log"), ${JSON.stringify(name)} + " " + a + "\\n");
const outputs = ${JSON.stringify(outputs)};
if (a in outputs) process.stdout.write(outputs[a]);
process.exit(${JSON.stringify(failOn)} !== null && a.startsWith(${JSON.stringify(failOn)}) ? 3 : 0);
`);
}

function calls(dir) {
  const log = path.join(dir, "calls.log");
  return fs.existsSync(log) ? fs.readFileSync(log, "utf8").split("\n").filter(Boolean) : [];
}

// Runs bin/<manager> through bash (any OS); stdin is not a terminal.
function runManager(manager, args = [], { env = {}, input = "" } = {}) {
  const base = { ...process.env, NO_COLOR: "1" };
  // Windows env names ignore case: drop "Path" when the test sets PATH, or both would be passed.
  if (IS_WIN) for (const k of Object.keys(base)) if (Object.keys(env).some((e) => e.toUpperCase() === k.toUpperCase())) delete base[k];
  const r = spawnSync(BASH, [path.join(BIN_DIR, manager), ...args], { encoding: "utf8", input, env: { ...base, ...env } });
  assert.equal(r.error, undefined, String(r.error));
  return { status: r.status, out: r.stdout + r.stderr, stdout: r.stdout, stderr: r.stderr };
}

module.exports = {
  BASH, REPO_DIR, BIN_DIR, MANAGERS_DIR, MANAGERS, IS_WIN,
  tmpdir, cleanup, isolatedBinDir, isolatedPath, nodeCli, fakeCli, calls, runManager,
};
