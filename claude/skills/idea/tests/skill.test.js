// Checks that SKILL.md and references/ agree with the files on disk and with idea.js's real interface.
// Run: node --test claude/skills/idea/tests/*.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { spawnSync } = require("node:child_process");

const SKILL_DIR = path.join(__dirname, "..");
const SKILL_MD = path.join(SKILL_DIR, "SKILL.md");
const REFS_DIR = path.join(SKILL_DIR, "references");
const SCRIPT = path.join(SKILL_DIR, "scripts", "idea.js");

const COMMANDS = ["capture", "start", "plan", "review", "promote", "drop", "list"];
const SUBCOMMANDS = ["resolve", "find", "save", "list", "promote-check"];

function read(file) {
  return fs.readFileSync(file, "utf8").replace(/\r\n/g, "\n");
}

function frontmatter(text) {
  const m = /^---\n([\s\S]*?)\n---\n/.exec(text);
  assert.ok(m, "SKILL.md has frontmatter");
  return m[1];
}

// Rows of the Commands table: { command, ref } for every row naming a references file.
function commandTable(text) {
  const rows = [];
  for (const line of text.split("\n")) {
    if (!line.startsWith("|")) continue;
    const cmd = /`\/idea ([a-z-]+)/.exec(line);
    const ref = /`references\/([a-z-]+\.md)`/.exec(line);
    if (cmd && ref) rows.push({ command: cmd[1], ref: ref[1] });
  }
  return rows;
}

function docFiles() {
  const refs = fs.readdirSync(REFS_DIR).filter((f) => f.endsWith(".md")).map((f) => path.join(REFS_DIR, f));
  return [SKILL_MD, ...refs];
}

// Flags per subcommand, parsed from the usage idea.js prints when called with no subcommand.
function usageFlags() {
  const r = spawnSync(process.execPath, [SCRIPT], { encoding: "utf8" });
  assert.equal(r.status, 2, "idea.js with no subcommand exits 2 and prints usage");
  const flags = {};
  for (const line of r.stderr.split("\n")) {
    const m = /^\s*idea\.js ([a-z-]+)(.*)$/.exec(line);
    if (m) flags[m[1]] = new Set([...m[2].matchAll(/--([a-z-]+)/g)].map((f) => f[1]));
  }
  return flags;
}

// Every `idea.js <word> ...` call inside an inline code span: { file, word, flags }.
function ideaCalls() {
  const calls = [];
  for (const file of docFiles()) {
    for (const span of read(file).matchAll(/`([^`\n]*)`/g)) {
      for (const m of span[1].matchAll(/idea\.js\s+([a-z][a-z-]*)([^`]*)/g)) {
        const flags = [...m[2].matchAll(/--([a-z-]+)/g)].map((f) => f[1]);
        calls.push({ file: path.basename(file), word: m[1], flags });
      }
    }
  }
  return calls;
}

test("SKILL.md frontmatter names the skill, its argument hint and the pre-approved script", () => {
  const fm = frontmatter(read(SKILL_MD));
  assert.match(fm, /^name: idea$/m);
  assert.match(fm, /^description: .+/m);
  assert.match(fm, /^argument-hint: "<capture\|start\|plan\|review\|promote\|drop\|list> \[args\]"$/m);
  assert.ok(fm.includes("Bash(node ${CLAUDE_SKILL_DIR}/scripts/idea.js *)"), "allowed-tools pre-approves idea.js");
});

test("the SKILL.md command table lists every command once, each with an existing references file", () => {
  const rows = commandTable(read(SKILL_MD));
  assert.deepEqual(rows.map((r) => r.command).sort(), [...COMMANDS].sort());
  for (const { command, ref } of rows) {
    assert.equal(ref, `${command}.md`, `/idea ${command} points at references/${command}.md`);
    assert.ok(fs.existsSync(path.join(REFS_DIR, ref)), `references/${ref} exists`);
  }
});

test("every references file belongs to a command in the table", () => {
  const listed = new Set(commandTable(read(SKILL_MD)).map((r) => r.ref));
  for (const f of fs.readdirSync(REFS_DIR).filter((n) => n.endsWith(".md"))) {
    assert.ok(listed.has(f), `references/${f} is in the SKILL.md table`);
  }
});

test("every idea.js call in SKILL.md and references/ uses a real subcommand", () => {
  const calls = ideaCalls();
  assert.ok(calls.length > 0, "the docs contain idea.js calls");
  for (const { file, word } of calls) {
    assert.ok(SUBCOMMANDS.includes(word), `${file}: idea.js ${word} is one of ${SUBCOMMANDS.join("|")}`);
  }
});

test("every flag on an idea.js call is one that subcommand accepts", () => {
  const known = usageFlags();
  assert.deepEqual(Object.keys(known).sort(), [...SUBCOMMANDS].sort(), "usage lists exactly the subcommands");
  for (const { file, word, flags } of ideaCalls()) {
    for (const flag of flags) {
      assert.ok(known[word].has(flag), `${file}: idea.js ${word} accepts --${flag}`);
    }
  }
});

test("each command's references file gives at least one idea.js call", () => {
  const byFile = new Set(ideaCalls().map((c) => c.file));
  for (const command of COMMANDS) assert.ok(byFile.has(`${command}.md`), `references/${command}.md calls idea.js`);
});
