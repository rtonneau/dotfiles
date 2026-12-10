// Black-box tests of the "ocr" manager (scripts/managers/ocr.py): it dispatches to the
// scripts in scripts/shared/ and never calls the Mistral API here (help and trim only).
// Run: node --test tests/managers/ocr.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const h = require("./helpers");

test.after(h.cleanup);

test("ocr --help: manager usage, then mistral-ocr.py's options", () => {
  const r = h.runManager("ocr", ["--help"]);
  assert.equal(r.status, 0, r.out);
  assert.match(r.stdout, /^usage: ocr /);
  assert.match(r.stdout, /ocr transcribe/);
  assert.ok(r.stdout.indexOf("Manager \"ocr\"") < r.stdout.indexOf("--from-json"), "manager help comes first");
});

test("ocr with no argument: usage on stderr, exit 2", () => {
  const r = h.runManager("ocr", []);
  assert.equal(r.status, 2, r.out);
  assert.match(r.stderr, /^usage: ocr /);
});

test("ocr transcribe --help runs mistral-transcribe.py", () => {
  const r = h.runManager("ocr", ["transcribe", "--help"]);
  assert.equal(r.status, 0, r.out);
  assert.match(r.stdout, /audio/);
});

test("ocr trim writes <name>_lite.md and leaves the original", () => {
  const dir = h.tmpdir("ocr-trim-");
  const md = path.join(dir, "paper.md");
  const text = "# Title\n\nBody text.\n\n## References\n\n1. Someone, 2020.\n";
  fs.writeFileSync(md, text);
  const r = h.runManager("ocr", ["trim", md]);
  assert.equal(r.status, 0, r.out);
  assert.equal(fs.readFileSync(md, "utf8"), text);
  assert.ok(fs.existsSync(path.join(dir, "paper_lite.md")));
  assert.match(r.stdout, /paper\.md: \d+ -> \d+/);
});

test("ocr trim without a file: usage, exit 2", () => {
  const r = h.runManager("ocr", ["trim"]);
  assert.equal(r.status, 2, r.out);
  assert.match(r.stdout, /usage: ocr trim/);
});
