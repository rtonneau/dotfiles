#!/usr/bin/env node
"use strict";
// idea CLI: the deterministic steps of the /idea skill.
//   resolve [--global] [--json]
//   find <slug> [--json]
//   save <slug> --action <capture|grill|plan|review|promote|drop> [--global] [--body-file <f>]
//        [--event "<text>"] [--promoted-to "<repo>:<session-id>"] [--create-work-dir] [--json]
//   list [--all] [--json]
//   promote-check <session-id> [--json]
// Exit codes: 0 ok, 1 refused or failed, 2 usage error. gps state is read-only here.

const fs = require("node:fs");
const path = require("node:path");
const { validateSlug, parseIdea, serializeIdea, checkBody, nextStatus } = require("./lib/idea-file");
const { findDotfilesRoot, repoRoot, currentBranch, resolveScope, listIdeaSlugs } = require("./lib/scope");
const { commitPaths } = require("./lib/git");

const ACTIONS = ["capture", "grill", "plan", "review", "promote", "drop"];
const BODY_REQUIRED = ["grill", "plan", "review"];
const ACTIVE_STATUSES = ["captured", "grilled", "planned"];
const ALL_STATUSES = [...ACTIVE_STATUSES, "promoted", "dropped"];
const GRILL_PHASE = "grill";

const USAGE = {
  resolve: "idea.js resolve [--global] [--json]",
  find: "idea.js find <slug> [--json]",
  save:
    "idea.js save <slug> --action <capture|grill|plan|review|promote|drop> [--global] [--body-file <f>] " +
    '[--event "<text>"] [--promoted-to "<repo>:<session-id>"] [--create-work-dir] [--json]',
  list: "idea.js list [--all] [--json]",
  "promote-check": "idea.js promote-check <session-id> [--json]",
};

// Flags per subcommand: true = takes a value, false = boolean.
const FLAGS = {
  resolve: { global: false, json: false },
  find: { json: false },
  save: {
    action: true,
    global: false,
    "body-file": true,
    event: true,
    "promoted-to": true,
    "create-work-dir": false,
    json: false,
  },
  list: { all: false, json: false },
  "promote-check": { json: false },
};
const POSITIONALS = { resolve: 0, find: 1, save: 1, list: 0, "promote-check": 1 };

class CliError extends Error {
  constructor(message, code) {
    super(message);
    this.code = code;
  }
}
const usageError = (msg) => new CliError(msg, 2);
const fail = (msg) => new CliError(msg, 1);

function parseArgs(cmd, argv) {
  const spec = FLAGS[cmd];
  const flags = {};
  const positionals = [];
  for (let i = 0; i < argv.length; i++) {
    const tok = argv[i];
    if (!tok.startsWith("--")) {
      positionals.push(tok);
      continue;
    }
    const eq = tok.indexOf("=");
    const name = eq === -1 ? tok.slice(2) : tok.slice(2, eq);
    if (!Object.prototype.hasOwnProperty.call(spec, name)) throw usageError(`unknown flag --${name}`);
    if (Object.prototype.hasOwnProperty.call(flags, name)) throw usageError(`--${name} given twice`);
    if (spec[name]) {
      let value;
      if (eq !== -1) value = tok.slice(eq + 1);
      else if (i + 1 < argv.length) value = argv[++i];
      else throw usageError(`--${name} needs a value`);
      flags[name] = value;
    } else {
      if (eq !== -1) throw usageError(`--${name} takes no value`);
      flags[name] = true;
    }
  }
  if (positionals.length !== POSITIONALS[cmd]) {
    throw usageError(`expected ${POSITIONALS[cmd]} argument(s), got ${positionals.length}`);
  }
  return { flags, positionals };
}

function today() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function dotfilesRootOrNull() {
  try {
    return findDotfilesRoot(__dirname);
  } catch {
    return null;
  }
}

function dotfilesRootOrFail() {
  try {
    return findDotfilesRoot(__dirname);
  } catch (e) {
    throw fail(`cannot find the dotfiles root: ${e.message}`);
  }
}

function checkSlug(slug) {
  try {
    validateSlug(slug);
  } catch (e) {
    throw fail(e.message);
  }
}

function readIdea(file) {
  if (!fs.existsSync(file)) return null;
  try {
    return parseIdea(fs.readFileSync(file, "utf8"));
  } catch (e) {
    throw fail(`cannot parse ${file}: ${e.message}`);
  }
}

function ideaFile(ideaDir, slug) {
  return path.join(ideaDir, `${slug}.md`);
}

function locate(ideaDir, slug) {
  if (!ideaDir) return null;
  const file = ideaFile(ideaDir, slug);
  const idea = readIdea(file);
  return idea ? { status: idea.meta.status, path: file } : null;
}

// ---- resolve ----

function cmdResolve({ flags }) {
  const dotfilesRoot = flags.global ? dotfilesRootOrFail() : dotfilesRootOrNull();
  const s = resolveScope({ cwd: process.cwd(), global: !!flags.global, dotfilesRoot: dotfilesRoot || undefined });
  if (flags.json) return s;
  return [
    `scope: ${s.scope}`,
    `ideaDir: ${s.ideaDir}`,
    `gitRoot: ${s.gitRoot === null ? "(none)" : s.gitRoot}`,
    `workDirExists: ${s.workDirExists}`,
    `branch: ${s.branch === null ? "(none)" : s.branch}`,
    `defaultBranch: ${s.defaultBranch === null ? "(none)" : s.defaultBranch}`,
    `offDefaultBranch: ${s.offDefaultBranch}`,
    `globalDir: ${s.globalDir === null ? "(none)" : s.globalDir}`,
  ];
}

// ---- find ----

function cmdFind({ flags, positionals }) {
  const slug = positionals[0];
  checkSlug(slug);
  const dotfilesRoot = dotfilesRootOrNull();
  const project = resolveScope({ cwd: process.cwd(), global: false, dotfilesRoot: dotfilesRoot || undefined });
  const result = { project: locate(project.ideaDir, slug), global: locate(project.globalDir, slug) };
  if (flags.json) return result;
  const line = (name, hit) => `${name}: ${hit ? `${hit.status} ${hit.path}` : "none"}`;
  return [line("project", result.project), line("global", result.global)];
}

// ---- save ----

function originText(cwd) {
  const root = repoRoot(cwd);
  if (!root) return "(no repo)";
  const branch = currentBranch(root);
  return `(${path.basename(root)} @ ${branch === null ? "detached HEAD" : branch})`;
}

function cmdSave({ flags, positionals }) {
  const slug = positionals[0];
  const action = flags.action;
  if (action === undefined) throw usageError("--action is required");
  if (!ACTIONS.includes(action)) throw usageError(`unknown action "${action}" (expected ${ACTIONS.join("|")})`);
  if (flags["promoted-to"] !== undefined && action !== "promote") {
    throw usageError("--promoted-to is only valid with --action promote");
  }
  if (action === "promote" && !flags["promoted-to"]) {
    throw usageError('--action promote needs --promoted-to "<repo>:<session-id>"');
  }
  checkSlug(slug);
  if (BODY_REQUIRED.includes(action) && flags["body-file"] === undefined) {
    throw fail(`--body-file is required for ${action}`);
  }

  // Everything below up to the write only reads: a refusal leaves the disk untouched.
  let body = null;
  if (flags["body-file"] !== undefined) {
    const bodyFile = path.resolve(flags["body-file"]);
    try {
      body = fs.readFileSync(bodyFile, "utf8").replace(/\r\n/g, "\n");
    } catch (e) {
      throw fail(`cannot read body file ${bodyFile}: ${e.message}`);
    }
    try {
      checkBody(body);
    } catch (e) {
      throw fail(e.message);
    }
  }

  const cwd = process.cwd();
  const global = !!flags.global;
  const dotfilesRoot = global ? dotfilesRootOrFail() : dotfilesRootOrNull();
  const scope = resolveScope({ cwd, global, dotfilesRoot: dotfilesRoot || undefined });
  if (!scope.workDirExists && !flags["create-work-dir"]) {
    const workDir = path.join(global ? dotfilesRoot : scope.gitRoot || path.resolve(cwd), ".work");
    const choices = global
      ? "pass --create-work-dir to create it"
      : "pass --create-work-dir to create it, or use --global to save in the Global Backlog";
    throw fail(`.work/ is missing at ${workDir}: ${choices}`);
  }

  const file = ideaFile(scope.ideaDir, slug);
  const existing = readIdea(file);
  const current = existing ? existing.meta.status : null;
  if ((action === "capture" || action === "grill") && existing && current !== "captured") {
    throw fail(`Idea "${slug}" already exists with status ${current}: ${file}`);
  }
  let status;
  try {
    status = nextStatus(current, action);
  } catch (e) {
    throw fail(`${e.message}${existing ? ` (${file})` : ""}`);
  }

  const event = flags.event;
  const idea = existing || {
    meta: { status: null, scope: scope.scope, created: today(), reviews: 0, promoted_to: null },
    body: "",
    changelog: [],
  };
  idea.meta.status = status;
  if (body !== null) idea.body = body;
  else if (!existing && action === "capture") idea.body = `## Problem\n\n${event === undefined ? "" : event}\n`;
  if (action === "review") idea.meta.reviews = (Number(idea.meta.reviews) || 0) + 1;
  if (action === "promote") idea.meta.promoted_to = flags["promoted-to"];

  let text = action;
  if (event !== undefined && event !== "") text += ` — ${event}`;
  if (action === "capture") text += ` ${originText(cwd)}`;
  idea.changelog.push({ date: today(), text });

  fs.mkdirSync(scope.ideaDir, { recursive: true });
  fs.writeFileSync(file, serializeIdea(idea), "utf8");

  const message = action === "review" ? `idea(${slug}): review ${idea.meta.reviews}` : `idea(${slug}): ${action}`;
  let commit;
  if (!scope.gitRoot) {
    commit = { sha: null, skipped: "not in a git repository" };
  } else {
    const rel = path.relative(scope.gitRoot, file).split(path.sep).join("/");
    try {
      commit = commitPaths(scope.gitRoot, [rel], message);
    } catch (e) {
      throw fail(`saved ${file} but the commit failed: ${(e.stderr || e.message).toString().trim()}`);
    }
  }

  if (flags.json) {
    return { path: file, status, reviews: idea.meta.reviews, sha: commit.sha, skipped: commit.skipped || null };
  }
  return [file, commit.sha ? `committed ${commit.sha} ${message}` : `not committed: ${commit.skipped}`];
}

// ---- list ----

function readSessions(gitRoot) {
  if (!gitRoot) return [];
  const dir = path.join(gitRoot, ".work", "sessions");
  let entries;
  try {
    entries = fs.readdirSync(dir, { withFileTypes: true });
  } catch {
    return [];
  }
  const sessions = [];
  for (const e of entries) {
    if (!e.isDirectory()) continue;
    const cfg = readSessionConfig(path.join(dir, e.name, ".session-config.json"));
    if (cfg) sessions.push({ id: e.name, featureName: cfg.featureName });
  }
  return sessions.sort((a, b) => a.id.localeCompare(b.id));
}

// Only the stable gps fields: feature_name and current_phase.
function readSessionConfig(file) {
  let raw;
  try {
    raw = JSON.parse(fs.readFileSync(file, "utf8"));
  } catch {
    return null;
  }
  if (raw === null || typeof raw !== "object") return null;
  return {
    featureName: typeof raw.feature_name === "string" ? raw.feature_name : null,
    currentPhase: typeof raw.current_phase === "string" ? raw.current_phase : null,
  };
}

function listScope(ideaDir, all, sessions, warnings) {
  if (!ideaDir) return [];
  const statuses = all ? ALL_STATUSES : ACTIVE_STATUSES;
  const entries = [];
  for (const slug of listIdeaSlugs(ideaDir)) {
    const file = ideaFile(ideaDir, slug);
    let idea;
    try {
      idea = parseIdea(fs.readFileSync(file, "utf8"));
    } catch (e) {
      warnings.push(`skipped ${file}: ${e.message}`);
      continue;
    }
    const { status, created, reviews } = idea.meta;
    if (!statuses.includes(status)) continue;
    let gpsMatch = null;
    if (status !== "promoted") {
      const matches = sessions.filter((s) => s.featureName === slug);
      if (matches.length > 0) gpsMatch = matches[matches.length - 1].id;
    }
    entries.push({ slug, status, created: created === undefined ? null : created, reviews, path: file, gpsMatch });
  }
  return entries.sort((a, b) => statuses.indexOf(a.status) - statuses.indexOf(b.status) || a.slug.localeCompare(b.slug));
}

function cmdList({ flags }) {
  const cwd = process.cwd();
  const dotfilesRoot = dotfilesRootOrNull();
  const project = resolveScope({ cwd, global: false, dotfilesRoot: dotfilesRoot || undefined });
  const sessions = readSessions(project.gitRoot);
  const warnings = [];
  const all = !!flags.all;
  const result = {
    project: listScope(project.ideaDir, all, sessions, warnings),
    global: listScope(project.globalDir, all, sessions, warnings),
  };
  for (const w of warnings) process.stderr.write(`⚠️ ${w}\n`);
  if (flags.json) return result;

  const lines = [];
  const section = (title, dir, entries) => {
    lines.push(`${title} (${dir || "unavailable"}):`);
    if (entries.length === 0) lines.push("  (none)");
    for (const e of entries) {
      let line = `  ${e.status.padEnd(8)} ${e.slug}  created ${e.created}, reviews ${e.reviews}`;
      if (e.gpsMatch) line += `  [gps session ${e.gpsMatch}]`;
      lines.push(line);
    }
  };
  section("Project", project.ideaDir, result.project);
  section("Global", project.globalDir, result.global);
  return lines;
}

// ---- promote-check ----

function cmdPromoteCheck({ flags, positionals }) {
  const id = positionals[0];
  if (id === "" || id === "." || id === ".." || /[\\/]/.test(id)) throw fail(`invalid session id: ${id}`);
  const cwd = process.cwd();
  const root = repoRoot(cwd) || path.resolve(cwd);
  const file = path.join(root, ".work", "sessions", id, ".session-config.json");
  let result;
  if (!fs.existsSync(file)) {
    result = { exists: false, featureName: null, currentPhase: null, grillSaved: false };
  } else {
    const cfg = readSessionConfig(file);
    if (!cfg) throw fail(`cannot parse ${file}`);
    result = {
      exists: true,
      featureName: cfg.featureName,
      currentPhase: cfg.currentPhase,
      grillSaved: cfg.currentPhase !== null && cfg.currentPhase !== GRILL_PHASE,
    };
  }
  if (flags.json) return result;
  if (!result.exists) return [`session ${id}: not found at ${file}`];
  return [
    `session ${id}: feature_name ${result.featureName}, current_phase ${result.currentPhase}`,
    result.grillSaved ? "grill saved" : "grill not saved yet",
  ];
}

// ---- main ----

const COMMANDS = {
  resolve: cmdResolve,
  find: cmdFind,
  save: cmdSave,
  list: cmdList,
  "promote-check": cmdPromoteCheck,
};

function main(argv) {
  const cmd = argv[0];
  if (!Object.prototype.hasOwnProperty.call(COMMANDS, cmd)) {
    process.stderr.write(`❌ ${cmd === undefined ? "missing subcommand" : `unknown subcommand "${cmd}"`}\n`);
    process.stderr.write(`usage:\n${Object.values(USAGE).map((u) => `  ${u}`).join("\n")}\n`);
    return 2;
  }
  try {
    const out = COMMANDS[cmd](parseArgs(cmd, argv.slice(1)));
    if (Array.isArray(out)) process.stdout.write(out.join("\n") + "\n");
    else process.stdout.write(JSON.stringify(out, null, 2) + "\n");
    return 0;
  } catch (e) {
    if (e instanceof CliError) {
      process.stderr.write(`❌ ${e.message}\n`);
      if (e.code === 2) process.stderr.write(`usage: ${USAGE[cmd]}\n`);
      return e.code;
    }
    process.stderr.write(`❌ ${cmd} failed: ${e.message}\n`);
    return 1;
  }
}

process.exitCode = main(process.argv.slice(2));
