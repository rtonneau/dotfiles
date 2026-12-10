// Tests for claude/skills/g4-study/scripts/g4-study.ps1 (new, run, analyze, status, close).
// Run (from the dotfiles root): node --test "claude/skills/g4-study/tests/*.test.js"
// Windows only: needs pwsh 7 and git on PATH. Each test builds a throwaway
// STUDIES_ROOT and a throwaway git project; a copy of cmd.exe stands in for sim.exe.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { SYS_CMD, skip, git, makeFixture, study, readJson, newStudy } = require("./fixture.js");

test("STUDIES_ROOT unset: refuses with a pointer to machine set", { skip }, () => {
  const fx = makeFixture();
  const r = study(fx, ["status"], { STUDIES_ROOT: undefined });
  assert.equal(r.code, 1);
  assert.match(r.err, /STUDIES_ROOT is not set/);
  assert.match(r.err, /machine set --studies-root/);
});

test("project without a studies block: refuses", { skip }, () => {
  const fx = makeFixture();
  fs.writeFileSync(path.join(fx.proj, ".claude", ".claude-project.json"), "{}");
  const r = study(fx, ["status"]);
  assert.equal(r.code, 1);
  assert.match(r.err, /no "studies"/);
});

test("new: study.json, README and an index row; duplicate refused", { skip }, () => {
  const fx = makeFixture();
  const { id, dir } = newStudy(fx);
  assert.match(id, /^\d{4}-\d{2}-\d{2}__demo-study$/);
  const s = readJson(path.join(dir, "study.json"));
  assert.equal(s.status, "planned");
  assert.equal(s.question, "Does it work?");
  assert.equal(s.dataPath, `\${STUDIES_ROOT}/demo/${id}`);
  assert.ok(fs.existsSync(path.join(dir, "README.md")));
  const index = fs.readFileSync(path.join(fx.proj, "docs", "studies", "INDEX.md"), "utf8");
  assert.match(index, new RegExp(`\\| ${id} \\| Does it work\\? \\| planned \\|`));
  const again = study(fx, ["new", id, "--question", "x"]);
  assert.equal(again.code, 1);
  assert.match(again.err, /already exists/);
});

test("run: stamp, output, input copy, snapshot, log, exit code", { skip }, () => {
  const fx = makeFixture();
  const { id, dir } = newStudy(fx);
  const r = study(fx, ["run", "demo-study", "sweep", "--seed", "main=12345", "--param", "energy=10keV",
    "--", fx.exe, "/c", "echo hello-from-child&echo out>{output}\\result.txt&rem beam.in"]);
  assert.equal(r.code, 0, r.err + r.out);
  const runDir = path.join(dir, "runs", "sweep", "r001");
  const st = readJson(path.join(runDir, "stamp.json"));
  assert.equal(st.status, "succeeded");
  assert.equal(st.exitCode, 0);
  assert.equal(st.study, id);
  assert.equal(st.runSet, "sweep");
  assert.equal(st.runId, "r001");
  assert.deepEqual(st.seeds, { main: "12345" });
  assert.deepEqual(st.params, { energy: "10keV" });
  assert.equal(typeof st.wallTime_s, "number");
  assert.ok(st.start && st.end);
  // git provenance
  assert.equal(st.git.commit, git(fx.proj, "rev-parse", "HEAD"));
  assert.equal(st.git.branch, "main");
  assert.equal(st.git.dirty, false);
  assert.equal(st.git.diffFile, null);
  // executable snapshot: exe + DLLs of its directory, deduplicated under bin/
  assert.equal(st.executable.name, "cmd.exe");
  assert.match(st.executable.snapshot, /^bin\/[0-9a-f]{16}$/);
  const bin = path.join(dir, st.executable.snapshot);
  assert.ok(fs.existsSync(path.join(bin, "cmd.exe")));
  assert.ok(fs.existsSync(path.join(bin, "foo.dll")));
  assert.deepEqual(st.executable.dlls.map((d) => d.name), ["foo.dll"]);
  // input found through <exeDir>/macro, copied and hashed
  assert.equal(st.inputs.length, 0, "beam.in is inside one cmd argument, not its own argument");
  // output and log
  assert.equal(fs.readFileSync(path.join(runDir, "output", "result.txt"), "utf8").trim(), "out");
  assert.match(fs.readFileSync(path.join(runDir, "stdout.log"), "utf8"), /hello-from-child/);
  assert.match(r.out, /hello-from-child/, "child output is teed to the console");
  // machine
  assert.ok(st.machine.name && st.machine.logicalCores > 0);
  // study moves to running
  assert.equal(readJson(path.join(dir, "study.json")).status, "running");
  // the command line is recorded with the {output} placeholder resolved and tokenized
  assert.ok(st.commandLine.some((a) => a.includes("${STUDIES_ROOT}/demo/")), JSON.stringify(st.commandLine));
  assert.ok(st.argsTemplate.some((a) => a.includes("{output}")));
});

test("run: a macro argument is captured from <exeDir>/macro", { skip }, () => {
  const fx = makeFixture();
  const { dir } = newStudy(fx);
  const r = study(fx, ["run", "demo-study", "s", "--", fx.exe, "/c", "rem", "beam.in", "{output}"]);
  assert.equal(r.code, 0, r.err + r.out);
  const runDir = path.join(dir, "runs", "s", "r001");
  const st = readJson(path.join(runDir, "stamp.json"));
  assert.equal(st.inputs.length, 1);
  assert.equal(st.inputs[0].arg, "beam.in");
  assert.equal(st.inputs[0].copy, "input/beam.in");
  assert.match(st.inputs[0].sha256, /^[0-9a-f]{64}$/);
  assert.equal(fs.readFileSync(path.join(runDir, "input", "beam.in"), "utf8"), "/run/beamOn 2\n");
});

test("run: failure propagates the exit code; rerun rules", { skip }, () => {
  const fx = makeFixture();
  const { dir } = newStudy(fx);
  const fail = study(fx, ["run", "demo-study", "s", "--id", "a", "--", fx.exe, "/c", "exit 3"]);
  assert.equal(fail.code, 3);
  const runDir = path.join(dir, "runs", "s", "a");
  assert.equal(readJson(path.join(runDir, "stamp.json")).status, "failed");
  // same id without --rerun: refused, nothing run
  const refused = study(fx, ["run", "demo-study", "s", "--id", "a", "--", fx.exe, "/c", "exit 0"]);
  assert.equal(refused.code, 1);
  assert.match(refused.err, /--rerun/);
  // --rerun keeps the failed attempt aside
  const again = study(fx, ["run", "demo-study", "s", "--id", "a", "--rerun", "--", fx.exe, "/c", "exit 0"]);
  assert.equal(again.code, 0, again.err);
  assert.equal(readJson(path.join(runDir, "stamp.json")).status, "succeeded");
  assert.ok(fs.readdirSync(path.join(dir, "runs", "s")).some((d) => d.startsWith("a.prev-")));
  // a succeeded run is never replaced, even with --rerun
  const never = study(fx, ["run", "demo-study", "s", "--id", "a", "--rerun", "--", fx.exe, "/c", "exit 0"]);
  assert.equal(never.code, 1);
  assert.match(never.err, /already succeeded/);
  // automatic ids continue after existing runs
  const next = study(fx, ["run", "demo-study", "s", "--", fx.exe, "/c", "exit 0"]);
  assert.equal(next.code, 0, next.err);
  assert.ok(fs.existsSync(path.join(dir, "runs", "s", "r001", "stamp.json")));
});

test("run: dirty tree writes git.diff and copies untracked files", { skip }, () => {
  const fx = makeFixture();
  const { dir } = newStudy(fx);
  fs.writeFileSync(path.join(fx.proj, "README.md"), "demo, patched\n");
  fs.writeFileSync(path.join(fx.proj, "notes.txt"), "untracked\n");
  const r = study(fx, ["run", "demo-study", "s", "--", fx.exe, "/c", "exit 0"]);
  assert.equal(r.code, 0, r.err);
  const runDir = path.join(dir, "runs", "s", "r001");
  const st = readJson(path.join(runDir, "stamp.json"));
  assert.equal(st.git.dirty, true);
  assert.equal(st.git.diffFile, "git.diff");
  assert.match(fs.readFileSync(path.join(runDir, "git.diff"), "utf8"), /\+demo, patched/);
  assert.ok(st.git.untracked.includes("notes.txt"));
  assert.equal(st.git.untrackedCopied, true);
  assert.ok(fs.existsSync(path.join(runDir, "git-untracked", "notes.txt")));
});

test("run: an executable outside the project is snapshotted too (its PATH folder's DLLs are not)", { skip }, () => {
  const fx = makeFixture();
  const { dir } = newStudy(fx);
  const r = study(fx, ["run", "demo-study", "s", "--", SYS_CMD, "/c", "exit 0"]);
  assert.equal(r.code, 0, r.err);
  const st = readJson(path.join(dir, "runs", "s", "r001", "stamp.json"));
  assert.match(st.executable.snapshot, /^bin\/[0-9a-f]{16}$/);
  assert.equal(st.executable.ranFrom, "snapshot");
  assert.match(st.executable.dllsSkipped, /PATH/);
  assert.deepEqual(st.executable.dlls, []);
  assert.deepEqual(fs.readdirSync(path.join(dir, st.executable.snapshot)), ["cmd.exe"]);
  // analyze keeps running an out-of-project tool in place, hashed only
  const a = study(fx, ["analyze", "demo-study", "plots", "--", SYS_CMD, "/c", "exit 0"]);
  assert.equal(a.code, 0, a.err);
  const sa = readJson(path.join(dir, "analysis", "plots", "stamp.json"));
  assert.equal(sa.executable.snapshot, null);
  assert.match(sa.executable.snapshotSkipped, /outside the project/);
  assert.equal(sa.executable.ranFrom, "path");
});

test("run: the child is launched from the Binary snapshot, not the build folder", { skip }, () => {
  const fx = makeFixture();
  const { dir } = newStudy(fx);
  // A running exe cannot be deleted on Windows: the child deletes the build-folder
  // (unquoted: .NET would escape the quotes as \" and cmd does not read that)
  // exe, which only works when it is not the one running.
  const r = study(fx, ["run", "demo-study", "s", "--", fx.exe, "/c", `echo %CMDCMDLINE%&del ${fx.exe}`]);
  assert.equal(r.code, 0, r.err + r.out);
  const st = readJson(path.join(dir, "runs", "s", "r001", "stamp.json"));
  assert.equal(st.executable.ranFrom, "snapshot");
  const snapExe = path.join(dir, st.executable.snapshot, "cmd.exe");
  assert.ok(r.out.toLowerCase().includes(snapExe.toLowerCase()), r.out);
  assert.ok(!fs.existsSync(fx.exe), "the build-folder exe was not locked by the child");
  assert.match(st.commandLine[0], /^\$\{STUDIES_ROOT\}\/demo\/.*\/bin\/[0-9a-f]{16}\/cmd\.exe$/);
});

test("run --target: the launched program is snapshotted, named arguments rewritten, lookups from its folder", { skip }, () => {
  const fx = makeFixture();
  const { dir } = newStudy(fx);
  const tools = path.join(fx.proj, "tools");
  fs.mkdirSync(path.join(tools, "macro"), { recursive: true });
  const inner = path.join(tools, "inner.exe");
  fs.copyFileSync(SYS_CMD, inner);
  fs.writeFileSync(path.join(tools, "bar.dll"), "inner dll\n");
  fs.writeFileSync(path.join(tools, "G4global.dll"), "fake geant4\n");
  fs.writeFileSync(path.join(tools, "macro", "t.in"), "/run/beamOn 1\n");
  // the launcher (cmd.exe) runs the target given as an argument
  const r = study(fx, ["run", "demo-study", "s", "--target", inner, "--allow-unmarked", "--",
    fx.exe, "/c", inner, "/c", "echo inner-ran", "t.in"]);
  assert.equal(r.code, 0, r.err + r.out);
  assert.match(r.out, /inner-ran/);
  const st = readJson(path.join(dir, "runs", "s", "r001", "stamp.json"));
  assert.equal(st.target.name, "inner.exe");
  assert.equal(st.target.ranFrom, "snapshot");
  assert.match(st.target.snapshot, /^bin\/[0-9a-f]{16}$/);
  assert.notEqual(st.target.snapshot, st.executable.snapshot);
  assert.deepEqual(st.target.dlls.map((d) => d.name), ["bar.dll", "G4global.dll"]);
  assert.ok(fs.existsSync(path.join(dir, st.target.snapshot, "inner.exe")));
  assert.match(st.commandLine[2], new RegExp(`/${st.target.snapshot}/inner\\.exe$`));
  assert.equal(st.argsTemplate[1], inner);
  // Geant4 and input lookups start from the target's folder (an unmarked fake there)
  assert.match(st.geant4.binDir, /\/tools$/);
  assert.equal(st.allowUnmarked, true);
  assert.equal(st.inputs.length, 1);
  assert.equal(st.inputs[0].arg, "t.in");
  // key=value and --opt=value forms are rewritten too (relative: pwsh -File splits
  // a "-x:y" argument at the colon of C:); a target not named warns
  const kv = study(fx, ["run", "demo-study", "s", "--target", inner, "--allow-unmarked", "--", fx.exe, "/c", "rem", `exe=${inner}`, "--prog=tools/inner.exe"]);
  assert.equal(kv.code, 0, kv.err);
  const sk = readJson(path.join(dir, "runs", "s", "r002", "stamp.json"));
  assert.match(sk.commandLine[3], /^exe=.*\/bin\/[0-9a-f]{16}\/inner\.exe$/);
  assert.match(sk.commandLine[4], /^--prog=.*\/bin\/[0-9a-f]{16}\/inner\.exe$/);
  const none = study(fx, ["run", "demo-study", "s", "--target", inner, "--allow-unmarked", "--", fx.exe, "/c", "exit 0"]);
  assert.equal(none.code, 0, none.err);
  assert.match(none.err, /--target .* is not named in any argument/);
  // a missing target is refused; analyze has no --target
  const missing = study(fx, ["run", "demo-study", "s", "--target", "nope.exe", "--", fx.exe, "/c", "exit 0"]);
  assert.equal(missing.code, 1);
  assert.match(missing.err, /target 'nope\.exe' not found/);
  assert.equal(study(fx, ["analyze", "demo-study", "p", "--target", inner, "--", fx.exe, "/c", "exit 0"]).code, 2);
});

test("run: identical binaries share one snapshot", { skip }, () => {
  const fx = makeFixture();
  const { dir } = newStudy(fx);
  for (let i = 0; i < 2; i++) assert.equal(study(fx, ["run", "demo-study", "s", "--", fx.exe, "/c", "exit 0"]).code, 0);
  assert.equal(fs.readdirSync(path.join(dir, "bin")).length, 1);
});

test("run: usage errors exit 2", { skip }, () => {
  const fx = makeFixture();
  newStudy(fx);
  assert.equal(study(fx, ["run", "demo-study", "s"]).code, 2, "no command after --");
  assert.equal(study(fx, ["run", "demo-study", "bad/set", "--", fx.exe]).code, 2, "bad run-set name");
  assert.equal(study(fx, ["run", "demo-study", "s", "--seed", "noequals", "--", fx.exe]).code, 2);
  assert.equal(study(fx, ["frobnicate"]).code, 2);
});

test("analyze: stamp of kind analysis under analysis/<name>", { skip }, () => {
  const fx = makeFixture();
  const { dir } = newStudy(fx);
  const r = study(fx, ["analyze", "demo-study", "gvalues", "--from", "sweep",
    "--", fx.exe, "/c", "echo fig>{output}\\fig.txt"]);
  assert.equal(r.code, 0, r.err);
  const aDir = path.join(dir, "analysis", "gvalues");
  const st = readJson(path.join(aDir, "stamp.json"));
  assert.equal(st.kind, "analysis");
  assert.deepEqual(st.analysis.fromRunSets, ["sweep"]);
  assert.ok(fs.existsSync(path.join(aDir, "output", "fig.txt")));
});

test("status and close: summary, JSON, index status cell", { skip }, () => {
  const fx = makeFixture();
  const { id } = newStudy(fx);
  study(fx, ["run", "demo-study", "s", "--", fx.exe, "/c", "exit 0"]);
  study(fx, ["run", "demo-study", "s", "--", fx.exe, "/c", "exit 4"]);
  const list = study(fx, ["status"]);
  assert.equal(list.code, 0, list.err);
  assert.match(list.out, new RegExp(`${id}\\s+\\[running\\].*runs ok 1, failed 1`));
  const one = study(fx, ["status", "demo-study", "--json"]);
  assert.equal(one.code, 0, one.err);
  const j = JSON.parse(one.out);
  assert.equal(j.runSets.s.succeeded, 1);
  assert.equal(j.runSets.s.failed, 1);
  const c = study(fx, ["close", "demo-study", "--status", "done", "--report", "docs/report.md"]);
  assert.equal(c.code, 0, c.err);
  const index = fs.readFileSync(path.join(fx.proj, "docs", "studies", "INDEX.md"), "utf8");
  const rows = index.split(/\r?\n/).filter((l) => l.startsWith(`| ${id} |`));
  assert.equal(rows.length, 1, "the row is updated in place");
  assert.match(rows[0], /\| done \|/);
  assert.match(rows[0], /\[docs\/report\.md\]\(\.\.\/report\.md\)/);
  const s = readJson(path.join(fx.root, "demo", id, "study.json"));
  assert.deepEqual(s.history.map((h) => h.status), ["planned", "running", "done"]);
});

test("unknown or ambiguous study reference", { skip }, () => {
  const fx = makeFixture();
  newStudy(fx, "alpha");
  assert.equal(study(fx, ["status", "nope"]).code, 1);
  fs.mkdirSync(path.join(fx.root, "demo", "2020-01-01__alpha"));
  fs.writeFileSync(path.join(fx.root, "demo", "2020-01-01__alpha", "study.json"), JSON.stringify({ id: "2020-01-01__alpha" }));
  const r = study(fx, ["status", "alpha"]);
  assert.equal(r.code, 1);
  assert.match(r.err, /ambiguous/);
});
