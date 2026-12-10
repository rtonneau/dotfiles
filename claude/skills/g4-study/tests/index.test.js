// Tests for the Study index consistency of claude/skills/g4-study/scripts/g4-study.ps1:
// `status` flags INDEX MISMATCH rows, `check` exits 1 on them, `close` repairs them.
// Run (from the dotfiles root): node --test "claude/skills/g4-study/tests/*.test.js"
// Windows only: needs pwsh 7 and git on PATH.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { skip, makeFixture, study, readJson, newStudy } = require("./fixture.js");

const indexPath = (fx) => path.join(fx.proj, "docs", "studies", "INDEX.md");
const readIndex = (fx) => fs.readFileSync(indexPath(fx), "utf8");
// Rewrites the row of Study `id` with fn(cells) (cells without the outer pipes).
function editRow(fx, id, fn) {
  const lines = readIndex(fx).split(/\r?\n/).map((l) => {
    if (!l.startsWith(`| ${id} |`)) return l;
    const cells = l.slice(2, -2).split(" | ");
    return `| ${fn(cells).join(" | ")} |`;
  });
  fs.writeFileSync(indexPath(fx), lines.join("\n"));
}

test("check: consistent index after new and close", { skip }, () => {
  const fx = makeFixture();
  const { id } = newStudy(fx);
  let r = study(fx, ["check"]);
  assert.equal(r.code, 0, r.err + r.out);
  assert.match(r.out, /index consistent \(1 studies\)/);
  assert.equal(study(fx, ["close", id, "--status", "done", "--report", "docs/r.md"]).code, 0);
  r = study(fx, ["check"]);
  assert.equal(r.code, 0, r.err + r.out);
  const j = JSON.parse(study(fx, ["status", id, "--json"]).out);
  assert.deepEqual(j.indexMismatch, []);
});

test("hand-edited status cell: status flags it, check fails, close repairs it", { skip }, () => {
  const fx = makeFixture();
  const { id } = newStudy(fx);
  editRow(fx, id, (c) => { c[2] = "done"; return c; });
  const list = study(fx, ["status"]);
  assert.equal(list.code, 0, list.err);
  assert.match(list.out, new RegExp(`${id}\\s+\\[planned\\].*INDEX MISMATCH: status is 'done' in docs/studies/INDEX.md, 'planned' in study.json`));
  const one = study(fx, ["status", id]);
  assert.match(one.out, /INDEX MISMATCH: status is 'done'/);
  const j = JSON.parse(study(fx, ["status", "--json"]).out);
  assert.equal(j[0].indexMismatch.length, 1);
  const c = study(fx, ["check"]);
  assert.equal(c.code, 1, c.out);
  assert.match(c.out, new RegExp(`INDEX MISMATCH: ${id}: status is 'done'`));
  assert.match(c.err, /close <study>/);
  assert.equal(study(fx, ["close", id, "--status", "done"]).code, 0);
  assert.equal(study(fx, ["check"]).code, 0);
});

test("report cell differs from study.json: flagged", { skip }, () => {
  const fx = makeFixture();
  const { id } = newStudy(fx);
  assert.equal(study(fx, ["close", id, "--status", "done", "--report", "docs/a.md"]).code, 0);
  editRow(fx, id, (c) => { c[5] = "[docs/b.md](../b.md)"; return c; });
  const c = study(fx, ["check"]);
  assert.equal(c.code, 1, c.out);
  assert.match(c.out, /report is 'docs\/b\.md' in docs\/studies\/INDEX\.md, 'docs\/a\.md' in study\.json/);
});

test("deleted row: flagged, close puts it back", { skip }, () => {
  const fx = makeFixture();
  const { id } = newStudy(fx);
  fs.writeFileSync(indexPath(fx), readIndex(fx).split(/\r?\n/).filter((l) => !l.startsWith(`| ${id} |`)).join("\n"));
  const c = study(fx, ["check"]);
  assert.equal(c.code, 1, c.out);
  assert.match(c.out, new RegExp(`${id}: no row in docs/studies/INDEX.md`));
  assert.match(study(fx, ["status"]).out, /INDEX MISMATCH: no row/);
  assert.equal(study(fx, ["close", id, "--status", "planned"]).code, 0);
  assert.equal(study(fx, ["check"]).code, 0);
});

test("extra row: flagged for this machine, ignored for another machine", { skip }, () => {
  const fx = makeFixture();
  const { dir } = newStudy(fx);
  const machine = readJson(path.join(dir, "study.json")).machine;
  const row = (id, m) => `| ${id} | Q a \\| b? | done | ${m} | \`\${STUDIES_ROOT}/demo/${id}\` |  |`;
  fs.appendFileSync(indexPath(fx), `${row("2020-01-01__elsewhere", "OTHER-PC")}\n`);
  let c = study(fx, ["check"]);
  assert.equal(c.code, 0, c.out + c.err);
  fs.appendFileSync(indexPath(fx), `${row("2020-01-02__gone", machine)}\n`);
  c = study(fx, ["check"]);
  assert.equal(c.code, 1, c.out);
  assert.match(c.out, /INDEX MISMATCH: 2020-01-02__gone: row in docs\/studies\/INDEX\.md has no study\.json/);
  assert.doesNotMatch(c.out, /elsewhere/);
  const list = study(fx, ["status"]);
  assert.match(list.out, /INDEX MISMATCH: 2020-01-02__gone/);
  const j = JSON.parse(study(fx, ["status", "--json"]).out);
  const orphan = j.find((e) => e.id === "2020-01-02__gone");
  assert.ok(orphan && orphan.indexOnly, JSON.stringify(j));
});

test("check: no studies.index is a note, exit 0", { skip }, () => {
  const fx = makeFixture();
  fs.writeFileSync(path.join(fx.proj, ".claude", ".claude-project.json"), JSON.stringify({ studies: { project: "demo" } }));
  const c = study(fx, ["check"]);
  assert.equal(c.code, 0, c.err);
  assert.match(c.out, /No studies.index/);
});
