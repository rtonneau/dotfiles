// Tests for `ai codex setup` (scripts/managers/ai/codex.py), run through bin/ai. Merged from
// scripts/linux/tests/codex-setup.test.js and scripts/windows/tests/codex-setup.test.js.
// Every run uses temp dirs via --codex-dir / --dotfiles-dir; the real ~/.codex is never touched.
// Run: node --test tests/managers/ai-codex-setup.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const h = require("./helpers");

test.after(h.cleanup);

const marker = (where) => `<!-- BEGIN dotfiles: COMMON_CLAUDE.md (managed by ${where}, do not edit) -->`;
const BEGIN = marker("ai codex setup");
const LINUX_BEGIN = marker("scripts/linux/codex-setup");
const WIN_BEGIN = marker("scripts/windows/codex-setup.ps1");
const END = "<!-- END dotfiles -->";
const DEAD = "@~/dotfiles/claude/COMMON_CLAUDE.md";

function sandbox({ codex = true, agents = null, common = "# Common\n- rule one\n" } = {}) {
  const root = h.tmpdir("ai-codex-setup-");
  const dotfiles = path.join(root, "dotfiles"), codexDir = path.join(root, "codex"), home = path.join(root, "home");
  fs.mkdirSync(path.join(dotfiles, "claude"), { recursive: true });
  fs.mkdirSync(home);
  fs.writeFileSync(path.join(dotfiles, "claude", "COMMON_CLAUDE.md"), common);
  if (codex) fs.mkdirSync(codexDir);
  if (codex && agents !== null) fs.writeFileSync(path.join(codexDir, "AGENTS.md"), agents);
  return { dotfiles, codexDir, home, agentsPath: path.join(codexDir, "AGENTS.md"),
    commonPath: path.join(dotfiles, "claude", "COMMON_CLAUDE.md") };
}
const run = (sb, ...extra) => h.runManager("ai", ["codex", "setup", "--codex-dir", sb.codexDir, "--dotfiles-dir", sb.dotfiles, ...extra],
  { env: { HOME: sb.home, USERPROFILE: sb.home } });
const read = (p) => fs.readFileSync(p, "utf8").replace(/\r\n/g, "\n");
const block = (body, begin = BEGIN) => `${begin}\n${body.replace(/\n+$/, "")}\n${END}`;
const backups = (sb) => {
  const d = path.join(sb.codexDir, "backups");
  return fs.existsSync(d) ? fs.readdirSync(d) : [];
};

test("creates AGENTS.md with the managed block (CRLF on Windows)", () => {
  const sb = sandbox();
  const r = run(sb);
  assert.equal(r.status, 0, r.out);
  assert.equal(read(sb.agentsPath), block("# Common\n- rule one") + "\n");
  assert.equal(fs.readFileSync(sb.agentsPath, "utf8").includes("\r\n"), h.IS_WIN);
});

test("second run changes nothing", () => {
  const sb = sandbox();
  run(sb);
  const before = fs.readFileSync(sb.agentsPath);
  const r = run(sb);
  assert.equal(r.status, 0);
  assert.match(r.out, /up to date/);
  assert.deepEqual(fs.readFileSync(sb.agentsPath), before);
  assert.deepEqual(backups(sb), []);
});

test("changed source rewrites only the block, outside text kept", () => {
  const sb = sandbox();
  run(sb);
  fs.writeFileSync(sb.agentsPath, "my notes\n\n" + read(sb.agentsPath) + "\ntrailing notes\n");
  fs.writeFileSync(sb.commonPath, "# Common\n- rule two\n");
  const r = run(sb);
  assert.equal(r.status, 0, r.out);
  assert.equal(read(sb.agentsPath), "my notes\n\n" + block("# Common\n- rule two") + "\n\ntrailing notes\n");
});

for (const [who, begin] of [["Windows", WIN_BEGIN], ["Linux", LINUX_BEGIN]]) {
  test(`a block written by the old ${who} script is taken over`, () => {
    const sb = sandbox({ agents: "notes\n\n" + block("# Common\n- rule one", begin) + "\n" });
    const r = run(sb);
    assert.equal(r.status, 0, r.out);
    assert.equal(read(sb.agentsPath), "notes\n\n" + block("# Common\n- rule one") + "\n");
  });
}

test("existing AGENTS.md without a block: backup, dead @ line removed, other text kept", () => {
  const original = `${DEAD}\n\n## My Codex rules\n- be brief\n`;
  const sb = sandbox({ agents: original });
  const r = run(sb);
  assert.equal(r.status, 0, r.out);
  assert.equal(read(sb.agentsPath), block("# Common\n- rule one") + "\n\n## My Codex rules\n- be brief\n");
  const baks = backups(sb);
  assert.equal(baks.length, 1);
  assert.equal(fs.readFileSync(path.join(sb.codexDir, "backups", baks[0]), "utf8"), original);
});

test("AGENTS.md holding only the dead @ line becomes just the block", () => {
  const sb = sandbox({ agents: DEAD + "\n" });
  run(sb);
  assert.equal(read(sb.agentsPath), block("# Common\n- rule one") + "\n");
  assert.equal(backups(sb).length, 1);
});

test("a differently cased dead @ line is removed on Windows only (as the old -notmatch did)", () => {
  const lower = "@~/dotfiles/claude/common_claude.md";
  const sb = sandbox({ agents: `${lower}\n- keep me\n` });
  const r = run(sb);
  assert.equal(r.status, 0, r.out);
  if (h.IS_WIN) assert.equal(read(sb.agentsPath), block("# Common\n- rule one") + "\n\n- keep me\n");
  else assert.equal(read(sb.agentsPath), block("# Common\n- rule one") + `\n\n${lower}\n- keep me\n`);
});

test("other @ lines outside the block are warned about, not changed", () => {
  const sb = sandbox({ agents: "@~/nowhere/missing-file.md\n" });
  const r = run(sb);
  assert.equal(r.status, 0);
  assert.match(r.out, /\[WARN\].*missing-file\.md/);
  assert.match(read(sb.agentsPath), /@~\/nowhere\/missing-file\.md/);
});

test("--dry-run changes nothing", () => {
  const fresh = sandbox();
  const r = run(fresh, "--dry-run");
  assert.equal(r.status, 0);
  assert.match(r.out, /\[DRY-RUN\]/);
  assert.equal(fs.existsSync(fresh.agentsPath), false);

  const original = `${DEAD}\n- keep me\n`;
  const existing = sandbox({ agents: original });
  assert.equal(run(existing, "--dry-run").status, 0);
  assert.equal(read(existing.agentsPath), original);
  assert.deepEqual(backups(existing), []);
});

test("missing ~/.codex: SKIP and nothing created", () => {
  const sb = sandbox({ codex: false });
  const r = run(sb);
  assert.equal(r.status, 0);
  assert.match(r.out, /\[SKIP\]/);
  assert.equal(fs.existsSync(sb.codexDir), false);
});

test("BEGIN marker without END: FAIL and file untouched", () => {
  const original = `${BEGIN}\nhalf a block\n`;
  const sb = sandbox({ agents: original });
  const r = run(sb);
  assert.equal(r.status, 1);
  assert.match(r.out, /\[FAIL\]/);
  assert.equal(read(sb.agentsPath), original);
});

test("CRLF AGENTS.md keeps its line endings", () => {
  const sb = sandbox({ agents: `${DEAD}\r\n- crlf rule\r\n` });
  run(sb);
  const raw = fs.readFileSync(sb.agentsPath, "utf8");
  assert.ok(raw.includes("\r\n"));
  assert.ok(!/(^|[^\r])\n/.test(raw), "bare LF found in a CRLF file");
  assert.match(raw, /- crlf rule/);
});
