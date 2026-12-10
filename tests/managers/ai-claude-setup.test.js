// Tests for `ai claude setup`, `ai claude sync-skills`, `ai claude sync-settings` and `ai bootstrap`
// (scripts/managers/ai/claude.py), run through bin/ai. Moved from scripts/linux/tests/claude-setup.test.js.
// Every run uses temp dirs via --claude-dir / --dotfiles-dir (or --common / --target), HOME is a temp
// dir and the Windows registry PATH is replaced by a JSON file (AI_CLAUDE_PATH_ENV): the real ~/.claude
// and PATH are never touched. Links are junctions on Windows (no Developer Mode needed), symlinks elsewhere.
// Run: node --test tests/managers/ai-claude-setup.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const h = require("./helpers");

test.after(h.cleanup);

const LINK = h.IS_WIN ? "junction" : "symlink";
const COMMON = {
  hooks: {
    SessionStart: [{ matcher: "startup", hooks: [
      { type: "command", command: "~/.claude/hooks/plugins-version.sh" },
      { type: "command", command: "powershell.exe -NoProfile -File \"$HOME/.claude/hooks/check-env.ps1\" -Hook" },
    ] }],
    Stop: [{ hooks: [{ type: "command", command: "node stop.js" }] }],
  },
  permissions: { allow: ["Read"] },
  model: "opus",
};

function sandbox({ settings = null, claudeMd = null, skills = ["alpha", "beta"] } = {}) {
  const root = h.tmpdir("ai-claude-setup-");
  const dotfiles = path.join(root, "dotfiles"), claudeDir = path.join(root, "claude"), home = path.join(root, "home");
  fs.mkdirSync(path.join(dotfiles, "claude", "hooks"), { recursive: true });
  fs.writeFileSync(path.join(dotfiles, "claude", "hooks", "a.js"), "// hook\n");
  fs.writeFileSync(path.join(dotfiles, "claude", "COMMON_CLAUDE.md"), "# Common\n");
  fs.writeFileSync(path.join(dotfiles, "claude", "common_settings.json"), JSON.stringify(COMMON, null, 2));
  for (const s of skills) {
    fs.mkdirSync(path.join(dotfiles, "claude", "skills", s), { recursive: true });
    fs.writeFileSync(path.join(dotfiles, "claude", "skills", s, "SKILL.md"), `# ${s}\n`);
  }
  fs.mkdirSync(path.join(dotfiles, "claude", "skills", "nospec"), { recursive: true });   // no SKILL.md: not a skill
  fs.mkdirSync(claudeDir);
  fs.mkdirSync(home);
  if (settings !== null) fs.writeFileSync(path.join(claudeDir, "settings.json"), typeof settings === "string" ? settings : JSON.stringify(settings));
  if (claudeMd !== null) fs.writeFileSync(path.join(claudeDir, "CLAUDE.md"), claudeMd);
  const pathEnv = path.join(root, "path-env.json");
  return { root, dotfiles, claudeDir, home, pathEnv, settingsPath: path.join(claudeDir, "settings.json"),
    commonPath: path.join(dotfiles, "claude", "common_settings.json") };
}
const env = (sb) => ({ HOME: sb.home, USERPROFILE: sb.home, AI_CLAUDE_PATH_ENV: sb.pathEnv });
const ai = (sb, args) => h.runManager("ai", args, { env: env(sb) });
const dirArgs = (sb) => ["--claude-dir", sb.claudeDir, "--dotfiles-dir", sb.dotfiles];
const readJson = (p) => JSON.parse(fs.readFileSync(p, "utf8"));
const sync = (sb, ...a) => ai(sb, ["claude", "sync-settings", "--common", sb.commonPath, "--target", sb.settingsPath, ...a]);
const skills = (sb, ...a) => ai(sb, ["claude", "sync-skills", ...dirArgs(sb), ...a]);
const setup = (sb, ...a) => ai(sb, ["claude", "setup", ...dirArgs(sb), ...a]);

// ---------------------------------------------------------------- sync-settings
test("sync-settings: missing settings.json is created (the Windows-only hook only on Windows)", () => {
  const sb = sandbox();
  const r = sync(sb, "--yes");
  assert.equal(r.status, 0, r.out);
  const s = readJson(sb.settingsPath);
  if (h.IS_WIN) {
    assert.doesNotMatch(r.out, /Windows-only/);
    assert.deepEqual(s.hooks.SessionStart, COMMON.hooks.SessionStart);
  } else {
    assert.match(r.out, /\[SKIP\] Windows-only hooks\.SessionStart: powershell\.exe/);
    assert.deepEqual(s.hooks.SessionStart[0].hooks.map((x) => x.command), ["~/.claude/hooks/plugins-version.sh"]);
  }
  assert.equal(s.model, "opus");
});

test("sync-settings: --check reports drift with exit 1 and writes nothing", () => {
  const original = JSON.stringify({ model: "sonnet", permissions: { allow: ["Bash"] } });
  const sb = sandbox({ settings: original });
  const r = sync(sb, "--check");
  assert.equal(r.status, 1, r.out);
  assert.match(r.out, /\+ permissions\.allow \+= "Read"/);
  assert.match(r.out, /~ model/);
  assert.match(r.out, /\+ hooks/);
  assert.equal(fs.readFileSync(sb.settingsPath, "utf8"), original);
  assert.equal(sync(sb, "--dry-run").status, 1);   // --dry-run is --check
  assert.equal(fs.readFileSync(sb.settingsPath, "utf8"), original);
});

test("sync-settings: no terminal and no --yes behaves like --check", () => {
  const sb = sandbox({ settings: { model: "opus" } });
  assert.equal(sync(sb).status, 1);
});

test("sync-settings: --yes adds missing items, keeps conflicts, backs up; --overwrite takes common", () => {
  const sb = sandbox({ settings: { model: "sonnet", local: true,
    hooks: { SessionStart: [{ matcher: "startup", hooks: [{ type: "command", command: "mine" }] }] } } });
  const r = sync(sb, "--yes");
  assert.equal(r.status, 0, r.out);
  const s = readJson(sb.settingsPath);
  assert.equal(s.model, "sonnet");
  assert.equal(s.local, true);
  assert.deepEqual(s.permissions.allow, ["Read"]);
  const want = COMMON.hooks.SessionStart[0].hooks.map((x) => x.command).filter((c) => h.IS_WIN || !c.startsWith("powershell"));
  assert.deepEqual(s.hooks.SessionStart[0].hooks.map((x) => x.command), ["mine", ...want]);
  assert.deepEqual(s.hooks.Stop, COMMON.hooks.Stop);
  assert.equal(fs.readdirSync(path.join(sb.claudeDir, "backups")).length, 1);
  assert.equal(sync(sb, "--check").status, 1);   // the model conflict is still there

  const o = sync(sb, "--yes", "--overwrite");
  assert.equal(o.status, 0, o.out);
  assert.equal(readJson(sb.settingsPath).model, "opus");
  const again = sync(sb, "--check");
  assert.equal(again.status, 0, again.out);
  assert.match(again.out, /in sync/);
});

test("sync-settings: answers decide per item", () => {
  const sb = sandbox({ settings: { model: "sonnet" } });
  const r = sync(sb, "--answers", "y,n");
  assert.equal(r.status, 0, r.out);
  const s = readJson(sb.settingsPath);
  assert.equal(s.model, "sonnet");
  assert.deepEqual(s.permissions.allow, ["Read"]);
});

test("sync-settings: invalid JSON is an error (exit 2) and is left untouched", () => {
  const bad = '{ "model": "opus", }';
  const sb = sandbox({ settings: bad });
  const r = sync(sb, "--yes");
  assert.equal(r.status, 2, r.out);
  assert.match(r.out, /not strict JSON/);
  assert.equal(fs.readFileSync(sb.settingsPath, "utf8"), bad);
});

// ---------------------------------------------------------------- sync-skills
test("sync-skills: --yes links each skill, skips folders without SKILL.md; rerun is a no-op", () => {
  const sb = sandbox();
  const r = skills(sb, "--yes");
  assert.equal(r.status, 0, r.out);
  for (const s of ["alpha", "beta"]) {
    const link = path.join(sb.claudeDir, "skills", s);
    assert.ok(fs.lstatSync(link).isSymbolicLink());
    assert.equal(fs.realpathSync(link), fs.realpathSync(path.join(sb.dotfiles, "claude", "skills", s)));
  }
  assert.equal(fs.existsSync(path.join(sb.claudeDir, "skills", "nospec")), false);
  const again = skills(sb, "--yes");
  assert.equal(again.status, 0);
  assert.match(again.out, /\[SKIP\] skill alpha installed/);
});

test("sync-skills: answers install/skip, then uninstall removes only the link", () => {
  const sb = sandbox();
  skills(sb, "--skill-answers", "y,n");
  assert.ok(fs.existsSync(path.join(sb.claudeDir, "skills", "alpha")));
  assert.equal(fs.existsSync(path.join(sb.claudeDir, "skills", "beta")), false);
  const r = skills(sb, "--skill-answers", "y,n");   // alpha: uninstall; beta: skip
  assert.equal(r.status, 0, r.out);
  assert.equal(fs.existsSync(path.join(sb.claudeDir, "skills", "alpha")), false);
  assert.ok(fs.existsSync(path.join(sb.dotfiles, "claude", "skills", "alpha", "SKILL.md")));
});

test("sync-skills: a real folder in the way is a FAIL and is left alone; no terminal only warns", () => {
  const sb = sandbox();
  fs.mkdirSync(path.join(sb.claudeDir, "skills", "alpha"), { recursive: true });
  const r = skills(sb);
  assert.equal(r.status, 1, r.out);
  assert.match(r.out, /\[FAIL\].*alpha already exists as a real directory/);
  assert.match(r.out, /\[WARN\] skill beta not installed/);
  assert.equal(fs.lstatSync(path.join(sb.claudeDir, "skills", "alpha")).isSymbolicLink(), false);
});

test("sync-skills: --dry-run shows the links and creates nothing", () => {
  const sb = sandbox();
  const r = skills(sb, "--dry-run");
  assert.equal(r.status, 0, r.out);
  assert.match(r.out, new RegExp(`\\[DRY-RUN\\] would create ${LINK} .*alpha`));
  assert.equal(fs.existsSync(path.join(sb.claudeDir, "skills")), false);
});

// ---------------------------------------------------------------- setup
test("setup --yes: hooks link, skills, CLAUDE.md import inserted at the top, settings synced", () => {
  const sb = sandbox({ claudeMd: "my rules\n" });
  const r = setup(sb, "--yes");
  assert.equal(r.status, 0, r.out);
  assert.equal(fs.realpathSync(path.join(sb.claudeDir, "hooks")), fs.realpathSync(path.join(sb.dotfiles, "claude", "hooks")));
  assert.ok(fs.lstatSync(path.join(sb.claudeDir, "skills", "alpha")).isSymbolicLink());
  const md = fs.readFileSync(path.join(sb.claudeDir, "CLAUDE.md"), "utf8");
  assert.match(md, /^@\S*COMMON_CLAUDE\.md\n\nmy rules\n$/);
  assert.equal(readJson(sb.settingsPath).model, "opus");

  const again = setup(sb, "--yes");
  assert.equal(again.status, 0, again.out);
  assert.match(again.out, /already links to/);
  assert.match(again.out, /already imports/);
  assert.equal(fs.readFileSync(path.join(sb.claudeDir, "CLAUDE.md"), "utf8"), md);
});

test("setup: an import inside a code fence does not count", () => {
  const sb = sandbox({ claudeMd: "```\n@~/dotfiles/claude/COMMON_CLAUDE.md\n```\n" });
  setup(sb, "--yes");
  assert.match(fs.readFileSync(path.join(sb.claudeDir, "CLAUDE.md"), "utf8"), /^@\S*COMMON_CLAUDE\.md\n\n```/);
});

test("setup: a real hooks folder holding only identical files is replaced by the link; foreign files block it", () => {
  const sb = sandbox();
  fs.mkdirSync(path.join(sb.claudeDir, "hooks"));
  fs.writeFileSync(path.join(sb.claudeDir, "hooks", "a.js"), "// hook\n");
  fs.writeFileSync(path.join(sb.claudeDir, "hooks", "mine.js"), "// mine\n");
  const blocked = setup(sb, "--yes");
  assert.equal(blocked.status, 1, blocked.out);
  assert.match(blocked.out, /entries dotfiles does not hold.*mine\.js/);
  assert.ok(fs.existsSync(path.join(sb.claudeDir, "hooks", "mine.js")));

  fs.rmSync(path.join(sb.claudeDir, "hooks", "mine.js"));
  const r = setup(sb, "--yes");
  assert.equal(r.status, 0, r.out);
  assert.ok(fs.lstatSync(path.join(sb.claudeDir, "hooks")).isSymbolicLink());
  // The old folder is moved aside, never deleted.
  const baks = fs.readdirSync(sb.claudeDir).filter((n) => n.startsWith("hooks.bak."));
  assert.equal(baks.length, 1, r.out);
  assert.equal(fs.readFileSync(path.join(sb.claudeDir, baks[0], "a.js"), "utf8"), "// hook\n");
});

test("setup --dry-run changes nothing", () => {
  const sb = sandbox({ claudeMd: "my rules\n" });
  const r = setup(sb, "--dry-run");
  assert.equal(r.status, 0, r.out);
  assert.match(r.out, new RegExp(`\\[DRY-RUN\\] would create ${LINK}`));
  assert.deepEqual(fs.readdirSync(sb.claudeDir).sort(), ["CLAUDE.md"]);
  assert.equal(fs.readFileSync(path.join(sb.claudeDir, "CLAUDE.md"), "utf8"), "my rules\n");
  assert.equal(fs.existsSync(sb.pathEnv), false);
});

test("setup: a link pointing elsewhere is a FAIL and is left alone", () => {
  const sb = sandbox();
  const other = path.join(sb.root, "other");
  fs.mkdirSync(other);
  fs.symlinkSync(other, path.join(sb.claudeDir, "hooks"), "junction");   // a junction on Windows, a symlink elsewhere
  const r = setup(sb, "--yes");
  assert.equal(r.status, 1, r.out);
  assert.match(r.out, /\[FAIL\] .*hooks is a (symlink|junction) to .*other.*left alone/);
  assert.equal(fs.realpathSync(path.join(sb.claudeDir, "hooks")), fs.realpathSync(other));
});

test("setup (Windows): sh.exe step appends Git\\bin to the User PATH once", { skip: !h.IS_WIN && "Windows-only step (sh.exe on the registry PATH)" }, () => {
  const sb = sandbox();
  fs.writeFileSync(sb.pathEnv, JSON.stringify({ Machine: "C:\\Windows\\System32", User: "C:\\nowhere" }));
  const dry = setup(sb, "--yes", "--dry-run");
  assert.match(dry.out, /\[DRY-RUN\] would append .*bin to the User PATH/);
  assert.equal(readJson(sb.pathEnv).User, "C:\\nowhere");
  const r = setup(sb, "--yes");
  assert.equal(r.status, 0, r.out);
  assert.match(r.out, /\[OK\] appended .*bin to the User PATH/);
  const user = readJson(sb.pathEnv).User.split(";");
  assert.equal(user[0], "C:\\nowhere");
  assert.ok(fs.existsSync(path.join(user[1], "sh.exe")), user[1]);
  assert.match(setup(sb, "--yes").out, /\[SKIP\] sh\.exe already on PATH/);
});

test("setup: --claude-dir naming a file is a FAIL line and exit 1, not a traceback", () => {
  const sb = sandbox();
  const file = path.join(sb.root, "afile");
  fs.writeFileSync(file, "x");
  const r = ai(sb, ["claude", "setup", "--claude-dir", file, "--dotfiles-dir", sb.dotfiles, "--yes"]);
  assert.equal(r.status, 1, r.out);
  assert.match(r.out, /\[FAIL\]/);
  assert.doesNotMatch(r.out, /Traceback/);
  assert.equal(fs.readFileSync(file, "utf8"), "x");
  const k = ai(sb, ["claude", "sync-skills", "--claude-dir", file, "--dotfiles-dir", sb.dotfiles, "--yes"]);
  assert.equal(k.status, 1, k.out);
  assert.doesNotMatch(k.out, /Traceback/);
});

test("setup: a differently cased import counts on Windows only (as the old -match did)", () => {
  const sb = sandbox({ claudeMd: "@~/dotfiles/claude/common_claude.md\nmy rules\n" });
  const r = setup(sb, "--yes");
  const md = fs.readFileSync(path.join(sb.claudeDir, "CLAUDE.md"), "utf8");
  const imports = md.split("\n").filter((l) => /COMMON_CLAUDE\.md/i.test(l));
  if (h.IS_WIN) {
    assert.equal(imports.length, 1, md);
    assert.match(r.out, /imports @~\/dotfiles\/claude\/common_claude\.md/);
  } else {
    assert.equal(imports.length, 2, md);
    assert.match(md, /^@\S*COMMON_CLAUDE\.md\n\n@~\/dotfiles\/claude\/common_claude\.md/);
  }
});

// ---------------------------------------------------------------- bootstrap
test("bootstrap: a repo that is not at ~/dotfiles fails the checks and changes nothing", () => {
  const sb = sandbox();
  const r = ai(sb, ["bootstrap", "--yes", "--skip-plugins"]);
  assert.equal(r.status, 1, r.out);
  assert.match(r.out, /\[FAIL\] repo is at .*, expected .*dotfiles/);
  assert.match(r.out, /Nothing was changed/);
  assert.deepEqual(fs.readdirSync(sb.home), []);
});
