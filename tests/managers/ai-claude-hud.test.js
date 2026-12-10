// Tests for `ai claude hud` (scripts/managers/ai/claude.py), run through bin/ai against a fake `claude`
// CLI (the real one is hidden from PATH) and a fake plugin cache holding a fake installer:
// Windows: <version>/scripts/setup.mjs (inspect/install --shell gitbash, launcher + statusline.cmd);
// elsewhere: <version>/hud.mjs (doctor/install --shell posix), as the old scripts used them.
// Moved from scripts/linux/tests/claude-install-hud.test.js. Run: node --test tests/managers/ai-claude-hud.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const h = require("./helpers");

test.after(h.cleanup);

const SOURCE = '{"hud":"dotfiles"}\n';
const SYSTEM = h.isolatedBinDir(["claude", "codex", "npx"]);
const INSTALL = h.IS_WIN ? "setup install --shell gitbash" : "setup install --shell posix";
const REPLACE = h.IS_WIN ? INSTALL : `${INSTALL} --replace`;

// opts: { marketplace, plugin, existing: none|claude-hud|other, config: null|string, launcher: bool, noClaude }
function run(args, opts = {}) {
  const dir = h.tmpdir("ai-claude-hud-");
  const bin = path.join(dir, "bin"), claudeDir = path.join(dir, "claude"), dot = path.join(dir, "dot");
  fs.mkdirSync(bin);
  // Windows: node's folder also holds npx, so the isolated PATH hides it; put node back.
  if (h.IS_WIN) fs.writeFileSync(path.join(bin, "node.cmd"), `@"${process.execPath}" %*\r\n`);
  fs.mkdirSync(path.join(dot, "claude"), { recursive: true });
  fs.writeFileSync(path.join(dot, "claude", "claude-hud-config.json"), SOURCE);
  if (!opts.noClaude) {
    h.fakeCli(bin, "claude", { outputs: {
      "plugin marketplace list --json": JSON.stringify(opts.marketplace ? [{ name: "claude-hud" }] : []),
      "plugin list --json": JSON.stringify(opts.plugin ? [{ id: "claude-hud@claude-hud" }] : []),
    } });
  }
  const hudDir = path.join(claudeDir, "plugins", "claude-hud");
  if (opts.plugin) {
    const versionDir = path.join(claudeDir, "plugins", "cache", "claude-hud", "claude-hud", "1.2.3");
    const existing = JSON.stringify(opts.existing || "none");
    const report = h.IS_WIN
      ? `{ existing: ${existing}, existingPreview: "other-cmd", settingsPath: "settings.json" }`
      : `{ statusLine: { kind: ${existing}, command: "other-cmd" } }`;
    const helper = h.IS_WIN ? path.join(versionDir, "scripts", "setup.mjs") : path.join(versionDir, "hud.mjs");
    fs.mkdirSync(path.dirname(helper), { recursive: true });
    fs.writeFileSync(helper, `
import fs from "node:fs";
const [action] = process.argv.slice(2);
fs.appendFileSync(${JSON.stringify(path.join(dir, "calls.log"))}, "setup " + process.argv.slice(2).join(" ") + "\\n");
if (action === ${JSON.stringify(h.IS_WIN ? "inspect" : "doctor")}) console.log(JSON.stringify(${report}));
`);
  }
  if (opts.launcher) {
    fs.mkdirSync(hudDir, { recursive: true });
    fs.writeFileSync(path.join(hudDir, "statusline.mjs"), "");
    if (h.IS_WIN) fs.writeFileSync(path.join(hudDir, "statusline.cmd"), "");
  }
  if (opts.config != null) { fs.mkdirSync(hudDir, { recursive: true }); fs.writeFileSync(path.join(hudDir, "config.json"), opts.config); }
  const r = h.runManager("ai", ["claude", "hud", "--claude-dir", claudeDir, "--dotfiles-dir", dot, ...args],
    { env: { PATH: h.isolatedPath(bin, SYSTEM), HOME: dir, USERPROFILE: dir } });
  return { ...r, calls: h.calls(dir), hudConfig: path.join(hudDir, "config.json") };
}

test("missing claude exits 1 before doing anything", () => {
  const r = run([], { noClaude: true });
  assert.equal(r.status, 1);
  assert.match(r.out, /not found on PATH: claude/);
});

test("fresh machine: adds marketplace, installs plugin, writes config", () => {
  const r = run(["--yes"], {});
  assert.deepEqual(r.calls.filter((l) => !l.includes(" list ")), [
    "claude plugin marketplace add jarrodwatts/claude-hud",
    "claude plugin install claude-hud@claude-hud",
  ]);
  assert.match(r.out, /\[FAIL\] claude-hud setup helper not found/); // fake claude installs nothing
  assert.equal(r.status, 1);
  assert.equal(fs.readFileSync(r.hudConfig, "utf8"), SOURCE);
});

test("installed, no statusLine: runs the plugin's installer", () => {
  const r = run(["--yes"], { marketplace: true, plugin: true, config: SOURCE });
  assert.equal(r.status, 0, r.out);
  assert.ok(r.calls.includes(INSTALL), r.calls.join("\n"));
  assert.match(r.out, /config.json already matches/);
});

test("statusLine already claude-hud with launcher: skipped", () => {
  const r = run(["--yes"], { marketplace: true, plugin: true, existing: "claude-hud", launcher: true, config: SOURCE });
  assert.equal(r.status, 0, r.out);
  assert.ok(!r.calls.includes(INSTALL));
  assert.match(r.out, /statusLine already runs claude-hud/);
});

test("statusLine claude-hud without its launcher: the installer restores it", () => {
  const r = run(["--yes"], { marketplace: true, plugin: true, existing: "claude-hud", config: SOURCE });
  assert.equal(r.status, 0, r.out);
  assert.ok(r.calls.includes(INSTALL), r.calls.join("\n"));
});

test("foreign statusLine: kept with --yes, replaced with --overwrite", () => {
  const kept = run(["--yes"], { marketplace: true, plugin: true, existing: "other", config: SOURCE });
  assert.ok(!kept.calls.includes(INSTALL));
  assert.match(kept.out, /kept the existing statusLine/);
  const replaced = run(["--overwrite"], { marketplace: true, plugin: true, existing: "other", config: SOURCE });
  assert.ok(replaced.calls.includes(REPLACE), replaced.calls.join("\n"));
});

test("differing config: kept with --yes, replaced with backup on --overwrite", () => {
  const kept = run(["--yes"], { marketplace: true, plugin: true, existing: "claude-hud", launcher: true, config: "old\n" });
  assert.equal(fs.readFileSync(kept.hudConfig, "utf8"), "old\n");
  const over = run(["--overwrite"], { marketplace: true, plugin: true, existing: "claude-hud", launcher: true, config: "old\n" });
  assert.equal(fs.readFileSync(over.hudConfig, "utf8"), SOURCE);
  const baks = fs.readdirSync(path.dirname(over.hudConfig)).filter((n) => /^config\.json\.bak\.\d{8}-\d{6}$/.test(n));
  assert.equal(baks.length, 1, baks.join(","));   // timestamped, so an earlier backup is never overwritten
  assert.equal(fs.readFileSync(path.join(path.dirname(over.hudConfig), baks[0]), "utf8"), "old\n");
});

test("--update updates an installed plugin; --dry-run changes nothing", () => {
  const up = run(["--yes", "--update"], { marketplace: true, plugin: true, existing: "claude-hud", launcher: true, config: SOURCE });
  assert.ok(up.calls.includes("claude plugin update claude-hud@claude-hud"));
  const dry = run(["--dry-run"], {});
  assert.ok(!dry.calls.some((l) => l.includes(" add ") || l.includes(" install ")));
  assert.match(dry.out, /\[DRY-RUN\] would run: claude plugin install claude-hud@claude-hud/);
  assert.ok(!fs.existsSync(dry.hudConfig));
  assert.equal(dry.status, 0, dry.out);
});
