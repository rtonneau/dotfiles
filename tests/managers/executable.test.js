// Checks that every bin/<manager> bash launcher and every extension-less script under claude/hooks/
// starts with a shebang and is stored in git as executable (mode 100755). Reads the git index, so it
// also catches a staged script that would be committed without the executable bit.
// Run: node --test tests/managers/executable.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { spawnSync } = require("child_process");

const REPO = path.join(__dirname, "..", "..");

// Indexed files directly in bin/ or claude/hooks/ with no extension.
function indexedScripts() {
  const r = spawnSync("git", ["ls-files", "-s", "--", "bin", "claude/hooks"], { cwd: REPO, encoding: "utf8" });
  assert.equal(r.status, 0, r.stderr);
  return r.stdout.split("\n").filter(Boolean).map((line) => {
    // "<mode> <sha> <stage>\t<path relative to the repo>"
    const [meta, file] = line.split("\t");
    return { mode: meta.split(" ")[0], file };
  }).filter(({ file }) => {
    const parts = file.split("/");
    return parts.length === (parts[0] === "bin" ? 2 : 3) && !path.basename(file).includes(".");
  });
}

test("bin/ and claude/hooks/ have scripts", () => {
  const files = indexedScripts().map((s) => s.file);
  assert.ok(files.some((f) => f.startsWith("bin/")), "no bin/ launcher found; is the git index readable?");
  assert.ok(files.some((f) => f.startsWith("claude/hooks/")), "no claude/hooks/ script found");
});

for (const { mode, file } of indexedScripts()) {
  test(`${file} starts with a shebang`, () => {
    const head = fs.readFileSync(path.join(REPO, file), "utf8").slice(0, 2);
    assert.equal(head, "#!", `${file} must start with a shebang such as #!/usr/bin/env bash`);
  });

  test(`${file} is stored as executable`, () => {
    assert.equal(mode, "100755", `${file} is stored as ${mode}. Fix: git update-index --chmod=+x ${file}`);
  });
}
