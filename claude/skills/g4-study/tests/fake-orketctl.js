// A stand-in for orketctl in the g4-study tests (never the real orket data directory).
// State lives in FAKE_ORKET_DIR:
//   calls.jsonl         one line per call: { argv, file } (file = the submitted JSON)
//   fail-submit         when present, `job submit` fails with exit 1
//   dry-warnings.json   a JSON array: the warnings `job submit --dry-run` reports
//                       (with --strict the call then exits 1, as orketctl does)
//   dry-invalid         when present, `job submit --dry-run` reports the job not valid
//   submit-warnings.json  when present (a JSON array of strings), `job submit --json` returns them as `warnings`
//   simulators/<name>   when present, `simulator show <name>` succeeds
//   jobs/<id>.json      the JobView `job show <id> --json` prints
//   logs/<id>.stdout / logs/<id>.stderr   what `job logs` prints
"use strict";
const fs = require("fs"), path = require("path");

const dir = process.env.FAKE_ORKET_DIR;
const argv = process.argv.slice(2);
const call = { argv };
const fileAt = argv.indexOf("--file");
if (fileAt >= 0) call.file = JSON.parse(fs.readFileSync(argv[fileAt + 1], "utf8").replace(/^﻿/, ""));
fs.appendFileSync(path.join(dir, "calls.jsonl"), JSON.stringify(call) + "\n");

const [group, verb, name] = argv;
if (group === "simulator" && verb === "show") {
  if (fs.existsSync(path.join(dir, "simulators", name))) { console.log(JSON.stringify({ name })); process.exit(0); }
  console.error(`error: simulator ${name} not found`); process.exit(1);
}
if (group === "job" && verb === "submit" && argv.includes("--dry-run")) {
  const warnFile = path.join(dir, "dry-warnings.json");
  const warnings = fs.existsSync(warnFile) ? JSON.parse(fs.readFileSync(warnFile, "utf8")) : [];
  const valid = !fs.existsSync(path.join(dir, "dry-invalid"));
  const report = valid
    ? { valid, errors: [], warnings, resolved: { executable_path: call.file.executable_path, argv: call.file.args.positional, working_dir: call.file.working_dir } }
    : { valid, errors: [{ code: "PATH_NOT_ALLOWED", field: "working_dir", message: "outside the permitted working_dir roots" }], warnings: [], resolved: null };
  console.log(JSON.stringify(report, null, 2));
  if (argv.includes("--strict") && warnings.length) { console.error(`error: the dry run failed: ${warnings.length} warning(s) under --strict`); process.exit(1); }
  process.exit(0);
}
if (group === "job" && verb === "submit") {
  if (fs.existsSync(path.join(dir, "fail-submit"))) { console.error("error: executable is not approved"); process.exit(1); }
  const n = fs.readFileSync(path.join(dir, "calls.jsonl"), "utf8").split("\n").filter((l) => l.includes('"submit"')).length;
  const wf = path.join(dir, "submit-warnings.json");
  const warnings = fs.existsSync(wf) ? JSON.parse(fs.readFileSync(wf, "utf8")) : [];
  console.log(JSON.stringify({ job_id: `job-${n}`, state: "queued", deduplicated: false, warnings }));
  process.exit(0);
}
if (group === "job" && verb === "show") {
  const f = path.join(dir, "jobs", `${name}.json`);
  if (!fs.existsSync(f)) { console.error(`error: job ${name} not found`); process.exit(1); }
  process.stdout.write(fs.readFileSync(f, "utf8"));
  process.exit(0);
}
if (group === "job" && verb === "logs") {
  const f = path.join(dir, "logs", `${name}.${argv.includes("--stderr") ? "stderr" : "stdout"}`);
  const all = fs.existsSync(f) ? fs.readFileSync(f, "utf8") : "";
  const opt = (k, d) => { const i = argv.indexOf(k); return i >= 0 ? Number(argv[i + 1]) : d; };
  // Pages of --max-bytes (the fake counts characters) and the next-offset hint orketctl gives.
  const from = opt("--offset", 0), max = Math.min(opt("--max-bytes", 65536), Number(process.env.FAKE_ORKET_PAGE || 65536));
  process.stdout.write(all.slice(from, from + max));
  if (from + max < all.length) console.error(`(more output: continue with --offset ${from + max})`);
  process.exit(0);
}
console.error(`fake orketctl: unhandled ${argv.join(" ")}`);
process.exit(2);
