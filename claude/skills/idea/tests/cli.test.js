// End-to-end tests for idea.js. Run: node --test claude/skills/idea/tests/*.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { execFileSync, spawnSync } = require("node:child_process");
const { makeRepo, makeFakeDotfiles, git, tmpDir } = require("./helpers");
const { parseIdea } = require("../scripts/lib/idea-file");

const SCRIPT = path.join(__dirname, "..", "scripts", "idea.js");

function env(dotfiles) {
  return { ...process.env, IDEA_DOTFILES_ROOT: dotfiles };
}

// Runs idea.js and returns stdout; throws on a non-zero exit.
function run(cwd, dotfiles, args) {
  return execFileSync(process.execPath, [SCRIPT, ...args], {
    cwd,
    env: env(dotfiles),
    encoding: "utf8",
    stdio: ["ignore", "pipe", "pipe"],
  });
}

function runJson(cwd, dotfiles, args) {
  return JSON.parse(run(cwd, dotfiles, [...args, "--json"]));
}

// Runs idea.js and returns { status, stdout, stderr } whatever the exit code.
function runRaw(cwd, dotfiles, args) {
  const r = spawnSync(process.execPath, [SCRIPT, ...args], { cwd, env: env(dotfiles), encoding: "utf8" });
  return { status: r.status, stdout: r.stdout, stderr: r.stderr };
}

function bodyFile(text) {
  const file = path.join(tmpDir("idea-body-"), "body.md");
  fs.writeFileSync(file, text);
  return file;
}

function today() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function setup() {
  const dotfiles = makeFakeDotfiles();
  fs.mkdirSync(path.join(dotfiles, ".work"));
  const repo = makeRepo();
  fs.mkdirSync(path.join(repo, ".work"));
  return { dotfiles, repo };
}

function subjects(repo) {
  return git(repo, ["log", "--format=%s"]).trim().split("\n");
}

test("save: capture → grill → plan → review → promote", () => {
  const { dotfiles, repo } = setup();
  const file = path.join(repo, ".work", "idea", "fast-io.md");

  const cap = runJson(repo, dotfiles, ["save", "fast-io", "--action", "capture", "--event", "speed up output"]);
  assert.equal(cap.path, file);
  assert.equal(cap.status, "captured");
  assert.match(cap.sha, /^[0-9a-f]{40}$/);
  let idea = parseIdea(fs.readFileSync(file, "utf8"));
  assert.equal(idea.body, "## Problem\n\nspeed up output");
  assert.deepEqual(idea.meta, { status: "captured", scope: "project", created: today(), reviews: 0, promoted_to: null });
  assert.equal(idea.changelog[0].text, `capture — speed up output (${path.basename(repo)} @ main)`);

  run(repo, dotfiles, ["save", "fast-io", "--action", "grill", "--body-file", bodyFile("## Problem\n\ngrilled\n")]);
  run(repo, dotfiles, ["save", "fast-io", "--action", "plan", "--body-file", bodyFile("## Problem\n\nplanned\n")]);
  const rev = runJson(repo, dotfiles, [
    "save", "fast-io", "--action", "review", "--body-file", bodyFile("## Problem\n\nreviewed\n"), "--event", "still valid",
  ]);
  assert.equal(rev.reviews, 1);
  const out = run(repo, dotfiles, ["save", "fast-io", "--action", "promote", "--promoted-to", "proj:2026-10-05__fast-io"]);
  assert.match(out, new RegExp(`^${file.replace(/[\\^$.*+?()[\]{}|]/g, "\\$&")}$`, "m"));
  assert.match(out, /^committed [0-9a-f]{40}/m);

  idea = parseIdea(fs.readFileSync(file, "utf8"));
  assert.equal(idea.meta.status, "promoted");
  assert.equal(idea.meta.reviews, 1);
  assert.equal(idea.meta.promoted_to, "proj:2026-10-05__fast-io");
  assert.equal(idea.body, "## Problem\n\nreviewed");
  assert.deepEqual(
    idea.changelog.map((e) => e.text),
    [`capture — speed up output (${path.basename(repo)} @ main)`, "grill", "plan", "review — still valid", "promote"],
  );
  assert.ok(idea.changelog.every((e) => e.date === today()));
  assert.deepEqual(subjects(repo).slice(0, 5), [
    "idea(fast-io): promote",
    "idea(fast-io): review 1",
    "idea(fast-io): plan",
    "idea(fast-io): grill",
    "idea(fast-io): capture",
  ]);
  assert.equal(subjects(repo).length, 6);
  assert.equal(git(repo, ["status", "--porcelain"]).trim(), "");
});

test("save: a captured slug can be grilled", () => {
  const { dotfiles, repo } = setup();
  run(repo, dotfiles, ["save", "x", "--action", "capture"]);
  const r = runJson(repo, dotfiles, ["save", "x", "--action", "grill", "--body-file", bodyFile("## Problem\n\np\n")]);
  assert.equal(r.status, "grilled");
});

test("save: a planned slug refuses capture and grill, writing nothing", () => {
  const { dotfiles, repo } = setup();
  const file = path.join(repo, ".work", "idea", "x.md");
  run(repo, dotfiles, ["save", "x", "--action", "grill", "--body-file", bodyFile("b\n")]);
  run(repo, dotfiles, ["save", "x", "--action", "plan", "--body-file", bodyFile("b\n")]);
  const before = fs.readFileSync(file, "utf8");
  for (const args of [["--action", "capture"], ["--action", "grill", "--body-file", bodyFile("c\n")]]) {
    const r = runRaw(repo, dotfiles, ["save", "x", ...args]);
    assert.equal(r.status, 1);
    assert.match(r.stderr, /^❌ /);
    assert.match(r.stderr, /planned/);
    assert.ok(r.stderr.includes(file));
  }
  assert.equal(fs.readFileSync(file, "utf8"), before);
  assert.equal(subjects(repo).length, 3);
});

test("save: invalid transition and missing body file exit 1", () => {
  const { dotfiles, repo } = setup();
  let r = runRaw(repo, dotfiles, ["save", "x", "--action", "plan", "--body-file", bodyFile("b\n")]);
  assert.equal(r.status, 1);
  assert.match(r.stderr, /❌ cannot plan a none Idea/);
  for (const action of ["grill", "plan", "review"]) {
    r = runRaw(repo, dotfiles, ["save", "x", "--action", action]);
    assert.equal(r.status, 1);
    assert.match(r.stderr, /--body-file is required/);
  }
  assert.equal(fs.existsSync(path.join(repo, ".work", "idea")), false);
});

test("save: usage errors exit 2", () => {
  const { dotfiles, repo } = setup();
  assert.equal(runRaw(repo, dotfiles, ["save", "x"]).status, 2);
  assert.equal(runRaw(repo, dotfiles, ["save", "x", "--action", "bogus"]).status, 2);
  assert.equal(runRaw(repo, dotfiles, ["save", "x", "--action", "capture", "--nope"]).status, 2);
  assert.equal(runRaw(repo, dotfiles, ["save", "x", "--action", "promote"]).status, 2);
  assert.equal(runRaw(repo, dotfiles, ["bogus"]).status, 2);
  assert.equal(runRaw(repo, dotfiles, ["find"]).status, 2);
  assert.equal(runRaw(repo, dotfiles, ["save", "global", "--action", "capture"]).status, 1);
});

test("save: missing .work/ is refused, then --create-work-dir succeeds", () => {
  const dotfiles = makeFakeDotfiles();
  const repo = makeRepo();
  const r = runRaw(repo, dotfiles, ["save", "x", "--action", "capture", "--event", "n"]);
  assert.equal(r.status, 1);
  assert.match(r.stderr, /^❌ \.work\/ is missing/);
  assert.match(r.stderr, /--create-work-dir/);
  assert.match(r.stderr, /--global/);
  assert.equal(fs.existsSync(path.join(repo, ".work")), false);

  const ok = runJson(repo, dotfiles, ["save", "x", "--action", "capture", "--event", "n", "--create-work-dir"]);
  assert.equal(ok.path, path.join(repo, ".work", "idea", "x.md"));
  assert.ok(fs.existsSync(ok.path));
  assert.equal(subjects(repo)[0], "idea(x): capture");
});

test("save --global from an unrelated repo writes under the fake dotfiles", () => {
  const { dotfiles, repo } = setup();
  const r = runJson(repo, dotfiles, ["save", "g-idea", "--action", "capture", "--global", "--event", "global note"]);
  const file = path.join(dotfiles, ".work", "idea", "global", "g-idea.md");
  assert.equal(r.path, file);
  const idea = parseIdea(fs.readFileSync(file, "utf8"));
  assert.equal(idea.meta.scope, "global");
  assert.equal(idea.changelog[0].text, `capture — global note (${path.basename(repo)} @ main)`);
  assert.equal(subjects(dotfiles)[0], "idea(g-idea): capture");
  assert.equal(subjects(repo).length, 1);
  assert.equal(fs.existsSync(path.join(repo, ".work", "idea")), false);

  const found = runJson(repo, dotfiles, ["find", "g-idea"]);
  assert.deepEqual(found, { project: null, global: { status: "captured", path: file } });
});

test("save: capture outside a repo records (no repo) and skips the commit", () => {
  const dotfiles = makeFakeDotfiles();
  const dir = tmpDir();
  const r = runJson(dir, dotfiles, ["save", "x", "--action", "capture", "--create-work-dir"]);
  assert.equal(r.sha, null);
  assert.ok(r.skipped);
  assert.equal(parseIdea(fs.readFileSync(r.path, "utf8")).changelog[0].text, "capture (no repo)");
});

test("find: searches both scopes", () => {
  const { dotfiles, repo } = setup();
  assert.deepEqual(runJson(repo, dotfiles, ["find", "x"]), { project: null, global: null });
  run(repo, dotfiles, ["save", "x", "--action", "capture"]);
  run(repo, dotfiles, ["save", "x", "--action", "capture", "--global"]);
  assert.deepEqual(runJson(repo, dotfiles, ["find", "x"]), {
    project: { status: "captured", path: path.join(repo, ".work", "idea", "x.md") },
    global: { status: "captured", path: path.join(dotfiles, ".work", "idea", "global", "x.md") },
  });
  assert.match(run(repo, dotfiles, ["find", "x"]), /^project: captured /m);
});

test("list: groups by status, gpsMatch from a gps session, --all adds closed Ideas", () => {
  const { dotfiles, repo } = setup();
  const sessionDir = path.join(repo, ".work", "sessions", "2026-10-05__x");
  fs.mkdirSync(sessionDir, { recursive: true });
  fs.writeFileSync(
    path.join(sessionDir, ".session-config.json"),
    JSON.stringify({ session_id: "2026-10-05__x", feature_name: "x", current_phase: "ship" }),
  );
  run(repo, dotfiles, ["save", "x", "--action", "grill", "--body-file", bodyFile("b\n")]);
  run(repo, dotfiles, ["save", "a", "--action", "capture"]);
  run(repo, dotfiles, ["save", "d", "--action", "capture"]);
  run(repo, dotfiles, ["save", "d", "--action", "drop", "--event", "not needed"]);
  run(repo, dotfiles, ["save", "g", "--action", "capture", "--global"]);

  const l = runJson(repo, dotfiles, ["list"]);
  assert.deepEqual(
    l.project.map((e) => [e.slug, e.status, e.gpsMatch]),
    [["a", "captured", null], ["x", "grilled", "2026-10-05__x"]],
  );
  assert.deepEqual(Object.keys(l.project[0]).sort(), ["created", "gpsMatch", "path", "reviews", "slug", "status"]);
  assert.equal(l.project[0].created, today());
  assert.equal(l.project[0].reviews, 0);
  assert.equal(l.project[0].path, path.join(repo, ".work", "idea", "a.md"));
  assert.deepEqual(l.global.map((e) => e.slug), ["g"]);

  const all = runJson(repo, dotfiles, ["list", "--all"]);
  assert.deepEqual(all.project.map((e) => [e.slug, e.status]), [["a", "captured"], ["x", "grilled"], ["d", "dropped"]]);

  run(repo, dotfiles, ["save", "x", "--action", "promote", "--promoted-to", "repo:2026-10-05__x"]);
  const after = runJson(repo, dotfiles, ["list", "--all"]);
  const x = after.project.find((e) => e.slug === "x");
  assert.equal(x.status, "promoted");
  assert.equal(x.gpsMatch, null);

  const human = run(repo, dotfiles, ["list"]);
  assert.match(human, /^Project /m);
  assert.match(human, /^Global /m);
});

test("promote-check: reads feature_name and current_phase", () => {
  const { dotfiles, repo } = setup();
  const sessionDir = path.join(repo, ".work", "sessions", "2026-10-05__x");
  fs.mkdirSync(sessionDir, { recursive: true });
  const cfg = path.join(sessionDir, ".session-config.json");
  fs.writeFileSync(cfg, JSON.stringify({ feature_name: "x", current_phase: "grill" }));
  const before = fs.readFileSync(cfg, "utf8");
  assert.deepEqual(runJson(repo, dotfiles, ["promote-check", "2026-10-05__x"]), {
    exists: true, featureName: "x", currentPhase: "grill", grillSaved: false,
  });
  assert.equal(fs.readFileSync(cfg, "utf8"), before);
  fs.writeFileSync(cfg, JSON.stringify({ feature_name: "x", current_phase: "plan-not-started" }));
  assert.deepEqual(runJson(repo, dotfiles, ["promote-check", "2026-10-05__x"]), {
    exists: true, featureName: "x", currentPhase: "plan-not-started", grillSaved: true,
  });
  assert.match(run(repo, dotfiles, ["promote-check", "2026-10-05__x"]), /grill saved/);
  assert.deepEqual(runJson(repo, dotfiles, ["promote-check", "nope"]), {
    exists: false, featureName: null, currentPhase: null, grillSaved: false,
  });
  assert.deepEqual(fs.readdirSync(sessionDir), [".session-config.json"]);
});

test("resolve: prints the scope object", () => {
  const { dotfiles, repo } = setup();
  const p = runJson(repo, dotfiles, ["resolve"]);
  assert.equal(p.scope, "project");
  assert.equal(p.ideaDir, path.join(repo, ".work", "idea"));
  assert.equal(p.workDirExists, true);
  assert.equal(p.globalDir, path.join(dotfiles, ".work", "idea", "global"));
  const g = runJson(repo, dotfiles, ["resolve", "--global"]);
  assert.equal(g.scope, "global");
  assert.equal(g.gitRoot, dotfiles);
  assert.match(run(repo, dotfiles, ["resolve"]), /^scope: project$/m);
});
