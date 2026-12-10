#!/usr/bin/env bash
# Show the installed version of selected plugins at session start, coloured by
# freshness: green = up to date, orange = newer version available, plain = unknown
# (node instead of jq: jq is not installed on this machine)

# systemMessage is shown to the user, not injected into Claude's context
node - <<'EOF'
const fs = require("fs"), path = require("path"), os = require("os");

const GREEN = "\x1b[32m", ORANGE = "\x1b[38;5;208m", RESET = "\x1b[0m";
const pluginsDir = path.join(os.homedir(), ".claude", "plugins");

// [label, plugin-name prefix in installed_plugins.json (matched as "<name>@...")]
const wanted = [
  ["gps", "grill-plan-ship"],
  ["superpowers", "superpowers"],
  ["mattpocock-skills", "mattpocock-skills"],
  ["planning-with-files", "planning-with-files"],
  ["unslop", "unslop"],
];

const readJson = file => {
  try { return JSON.parse(fs.readFileSync(file, "utf8")); } catch (e) { return null; }
};

const installed = readJson(path.join(pluginsDir, "installed_plugins.json"));
const plugins = installed ? (installed.plugins || installed) : {};

// Standalone skills (not plugins): version read from the SKILL.md frontmatter
// (metadata.version) in ~/.claude/skills/<name>/
const skillVersion = name => {
  try {
    const file = path.join(os.homedir(), ".claude", "skills", name, "SKILL.md");
    const front = (fs.readFileSync(file, "utf8").match(/^---\r?\n([\s\S]*?)\r?\n---/) || [])[1] || "";
    const m = front.match(/^\s*version:\s*["']?([^"'\r\n]+?)["']?\s*$/m);
    return m ? m[1] : "unknown";
  } catch (e) {
    return null;
  }
};

// Standalone skills: GitHub repo whose root SKILL.md carries the latest version
const skillRepos = { unslop: "theclaymethod/unslop" };

const remoteSkillVersion = async repo => {
  try {
    const res = await fetch("https://raw.githubusercontent.com/" + repo + "/HEAD/SKILL.md", { signal: AbortSignal.timeout(6000) });
    if (!res.ok) return null;
    const m = (await res.text()).match(/^\s*version:\s*["']?([^"'\r\n]+?)["']?\s*$/m);
    return m ? m[1] : null;
  } catch (e) {
    return null;
  }
};

// "owner/repo" from a GitHub https or ssh URL (null for anything else)
const githubRepo = url => {
  const m = /^(?:https:\/\/github\.com\/|git@github\.com:)([^\/]+\/[^\/]+?)(?:\.git)?\/?$/.exec(url || "");
  return m ? m[1] : null;
};

// Version in a plugin's .claude-plugin/plugin.json at a git ref (null on any failure/timeout)
const remotePluginVersion = async (repo, ref, subdir) => {
  try {
    const parts = [repo, ref, subdir, ".claude-plugin/plugin.json"].filter(Boolean);
    const res = await fetch("https://raw.githubusercontent.com/" + parts.join("/"), { signal: AbortSignal.timeout(6000) });
    if (!res.ok) return null;
    const v = (await res.json()).version;
    return typeof v === "string" ? v : null;
  } catch (e) {
    return null;
  }
};

// Latest version, read where `claude plugin update` would install from: the
// marketplace entry's repo (pinned sha, else HEAD), or for a marketplace-relative
// source ("./x") the marketplace's own repo. Version, not sha: `update` compares
// version strings, so newer commits under an unchanged version can't be installed.
const latestVersionFor = async key => {
  const [name, marketplace] = key.split("@");
  const known = readJson(path.join(pluginsDir, "known_marketplaces.json")) || {};
  const src = (known[marketplace] || {}).source || {};
  const mp = readJson(path.join(pluginsDir, "marketplaces", marketplace, ".claude-plugin", "marketplace.json"));
  const entry = mp && (mp.plugins || []).find(p => p.name === name);
  const psrc = entry && entry.source;

  if (psrc && typeof psrc === "object") {
    const repo = psrc.source === "github" ? psrc.repo : githubRepo(psrc.url);
    return repo ? remotePluginVersion(repo, psrc.sha || "HEAD", (psrc.path || "").replace(/^\.?\//, "")) : null;
  }
  const repo = src.source === "github" ? src.repo : githubRepo(src.url);
  if (!repo) return null;
  return remotePluginVersion(repo, "HEAD", (typeof psrc === "string" ? psrc : "").replace(/^\.\/?/, "").replace(/\/$/, ""));
};

// a > b, comparing numeric dot parts ("1.10.0" > "1.9.0"); non-numeric parts count as 0
const semverGt = (a, b) => {
  const pa = String(a).split("."), pb = String(b).split(".");
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const x = parseInt(pa[i], 10) || 0, y = parseInt(pb[i], 10) || 0;
    if (x !== y) return x > y;
  }
  return false;
};

(async () => {
  const lines = await Promise.all(wanted.map(async ([label, name]) => {
    const key = Object.keys(plugins).find(k => k.startsWith(name + "@"));
    if (!key) {
      const v = skillVersion(name);
      if (!v) return label + ": not installed";
      const latest = skillRepos[name] ? await remoteSkillVersion(skillRepos[name]) : null;
      const text = v + " (skill)";
      return label + ": " + (!latest ? text : (latest === v ? GREEN : ORANGE) + text + RESET);
    }
    const e = Array.isArray(plugins[key]) ? plugins[key][0] : plugins[key];
    const sha = e.gitCommitSha || "";
    const text = (e.version || "unknown") + (sha ? " (" + sha.slice(0, 7) + ")" : "");
    const latest = await latestVersionFor(key);
    if (!latest) return label + ": " + text;
    return label + ": " + (semverGt(latest, e.version) ? ORANGE : GREEN) + text + RESET;
  }));
  console.log(JSON.stringify({ systemMessage: lines.join(" | ") }));
})();
EOF
