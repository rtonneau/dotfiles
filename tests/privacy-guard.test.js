// Privacy guard: no tracked file may carry a personal IP address, tailnet host, personal email or
// absolute user path (docs/adr/0008). The repo is published as a fresh public snapshot, so everything
// tracked must pass. gps sessions from before the switch (see PUBLISHED_ON) are left out of that
// snapshot and skipped here; later sessions are published and scanned like any other file.
// Run: node --test tests/privacy-guard.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { execFileSync } = require("child_process");

const ROOT = path.resolve(__dirname, "..");

// Deliberate examples. Each entry: file (exact repo path), pattern (RegExp tested on the offending
// line), reason. Keep this list small.
const ALLOW = [
  { file: "tests/privacy-guard.test.js", pattern: /./, reason: "the guard's own fixtures and rule descriptions" },
  { file: "git/.gitconfig", pattern: /git@github\.com/, reason: "ssh remote user, not a mailbox" },
];

const OK_EMAIL = [/^r\.tonneau@protonmail\.com$/i, /^(?:git|tok)@github\.com$/i, /@users\.noreply\.github\.com$/i, /^noreply@anthropic\.com$/i,
  /@example\.com$/i, /@example\.org$/i];
const OK_USER = new Set(["you", "me", "<user>", "user", "runner"]);

function okIp(ip) {
  if (/^127\./.test(ip) || ip === "0.0.0.0") return true;
  return /^(192\.0\.2|198\.51\.100|203\.0\.113)\.\d+$/.test(ip);
}

// Returns a list of {kind, text} problems found on one line.
function scanLine(line) {
  const out = [];
  const ipRe = /(?<![\w.])(?<!\.)((?:\d{1,3}\.){3}\d{1,3})(?!\.?\d)(?!\w)/g;
  for (const m of line.matchAll(ipRe)) {
    const before = line[m.index - 1];
    if (before === "v" || before === "V") continue;
    const oct = m[1].split(".").map(Number);
    if (oct.some((o) => o > 255)) continue;
    if (!okIp(m[1])) out.push({ kind: "ip", text: m[1] });
  }
  for (const m of line.matchAll(/[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.ts\.net\b/g)) out.push({ kind: "tailnet", text: m[0] });
  for (const m of line.matchAll(/[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b/g)) {
    if (!OK_EMAIL.some((re) => re.test(m[0]))) out.push({ kind: "email", text: m[0] });
  }
  for (const m of line.matchAll(/(?:[A-Za-z]:[\\/]Users[\\/]|\/home\/|\/Users\/)([^\\/\s"'`:;,)\]}]+)/gi)) {
    if (!OK_USER.has(m[1])) out.push({ kind: "user-path", text: m[0] });
  }
  return out;
}

// gps sessions and scout reports dated up to this day predate the public repo: only the private
// archive holds them. Later ones are published and scanned.
const PUBLISHED_ON = "2026-12-10";

function archivedSession(f) {
  if (!f.startsWith(".work/sessions/")) return false;
  if (f === ".work/sessions/.pending-seeds.json") return true;
  const m = /(\d{4}-\d{2}-\d{2})/.exec(f.slice(".work/sessions/".length));
  return Boolean(m) && m[1] <= PUBLISHED_ON;
}

function trackedFiles() {
  return execFileSync("git", ["ls-files", "-z"], { cwd: ROOT, encoding: "utf8", maxBuffer: 1 << 28 })
    .split("\0").filter(Boolean).filter((f) => !archivedSession(f));
}

function allowed(file, line) {
  return ALLOW.some((a) => a.file === file && a.pattern.test(line));
}

test("scanLine flags personal data and passes placeholders", () => {
  const bad = (s) => scanLine(s).length > 0;
  assert.ok(bad("ssh 10.0.0.5"));
  assert.ok(bad("host.tail1234.ts.net"));
  assert.ok(bad("mail someone@university.edu"));
  assert.ok(bad("C:/Users/alice/dev"));
  assert.ok(bad("C:\\Users\\alice\\dev"));
  assert.ok(bad("/home/alice/dev"));
  assert.ok(bad("/Users/alice/dev"));
  assert.ok(!bad("127.0.0.1 0.0.0.0 192.0.2.7 198.51.100.1 203.0.113.9"));
  assert.ok(!bad("version 1.2.3.4.5 and v1.2.3.4 and 1.2.3.4.5"));
  assert.ok(!bad("r.tonneau@protonmail.com 1+x@users.noreply.github.com noreply@anthropic.com a@example.com b@example.org"));
  assert.ok(!bad("C:/Users/you /home/me /Users/<user> /home/user /home/runner C:\\Users\\you"));
});

test("no tracked file carries personal IPs, hosts, emails or user paths", () => {
  const hits = [];
  for (const file of trackedFiles()) {
    const abs = path.join(ROOT, file);
    if (!fs.existsSync(abs)) continue;
    const buf = fs.readFileSync(abs);
    if (buf.includes(0)) continue; // binary
    buf.toString("utf8").split(/\r?\n/).forEach((line, i) => {
      for (const p of scanLine(line)) {
        if (!allowed(file, line)) hits.push(`${file}:${i + 1}: ${p.kind} ${p.text}`);
      }
    });
  }
  assert.deepEqual(hits, [], `privacy hits:\n${hits.join("\n")}`);
});
