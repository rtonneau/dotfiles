// Black-box tests of setup.sh (platform detection, dry run, clone and overlay in a throwaway HOME)
// and setup.ps1 (parses, refuses bad arguments). Package installs and bootstrap are not run: the
// tests pass --dry-run, or --skip-packages --skip-bootstrap.
// Run: node --test tests/setup.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const { spawnSync } = require("child_process");
const { BASH, REPO_DIR, IS_WIN, tmpdir, cleanup, isolatedPath, isolatedBinDir } = require("./managers/helpers");

const SETUP_SH = path.join(REPO_DIR, "setup.sh");
const SETUP_PS1 = path.join(REPO_DIR, "setup.ps1");

test.after(cleanup);

function setupSh(args, env = {}) {
  const home = env.HOME || tmpdir("setup-home-");
  const r = spawnSync(BASH, [SETUP_SH, ...args], {
    encoding: "utf8",
    env: { ...process.env, HOME: home, DISPLAY: "", WAYLAND_DISPLAY: "", DOTFILES_PRIVATE: "",
      SETUP_MODEL_FILE: path.join(home, "no-model"), ...env },
  });
  return { ...r, home, out: r.stdout + r.stderr };
}

function piModel() {
  const f = path.join(tmpdir("setup-model-"), "model");
  fs.writeFileSync(f, "Raspberry Pi 5 Model B Rev 1.0\0");
  return f;
}

// A one-commit repo to clone, faster than the real one.
function tinyRepo() {
  const d = tmpdir("setup-src-");
  const git = (...a) => spawnSync("git", a, { cwd: d, encoding: "utf8" });
  git("init", "-q");
  fs.writeFileSync(path.join(d, "README.md"), "x\n");
  git("add", "README.md");
  git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "init");
  return d;
}

test("setup.sh detects a Raspberry Pi 5 on arm64 and skips VS Code without a desktop", () => {
  const r = setupSh(["--dry-run", "--skip-packages"],
    { SETUP_UNAME_S: "Linux", SETUP_UNAME_M: "aarch64", SETUP_MODEL_FILE: piModel(), SETUP_PKG: "apt" });
  assert.equal(r.status, 0, r.out);
  assert.match(r.out, /\[OK\] linux arm64 \(Raspberry Pi 5 Model B Rev 1\.0\)/);
  assert.match(r.out, /\[SKIP\] VS Code: no desktop session/);
  assert.match(r.out, /Dry run done/);
});

test("setup.sh dry run lists the apt packages of the missing tools and changes nothing", () => {
  const home = tmpdir("setup-home-");
  const r = setupSh(["--dry-run", "--git-name", "A B", "--git-email", "a@example.com"], {
    HOME: home, SETUP_UNAME_S: "Linux", SETUP_UNAME_M: "x86_64", SETUP_PKG: "apt",
    PATH: isolatedPath(tmpdir("setup-bin-"), isolatedBinDir(["python3", "node", "code", "apt-cache"])),
  });
  assert.equal(r.status, 0, r.out);
  assert.match(r.out, /\[WOULD\] (sudo )?apt-get install -y .*python3 python3-venv python3-pip/);
  assert.match(r.out, /\[WOULD\] git clone https:\/\/github\.com\/rtonneau\/dotfiles /);
  assert.doesNotMatch(r.out, /remote add upstream/, "no upstream remote when cloning the original");
  assert.match(r.out, /\[WOULD\] write .*\.gitconfig\.local/);
  assert.deepEqual(fs.readdirSync(home), [], "the dry run wrote into HOME");
});

test("setup.sh uses brew on macOS", () => {
  const r = setupSh(["--dry-run", "--skip-packages"],
    { SETUP_UNAME_S: "Darwin", SETUP_UNAME_M: "arm64", SETUP_PKG: "brew" });
  assert.equal(r.status, 0, r.out);
  assert.match(r.out, /\[OK\] mac arm64/);
});

test("setup.sh warns on 32-bit ARM", () => {
  const r = setupSh(["--dry-run", "--skip-packages"],
    { SETUP_UNAME_S: "Linux", SETUP_UNAME_M: "armv7l", SETUP_PKG: "apt" });
  assert.equal(r.status, 0, r.out);
  assert.match(r.out, /\[WARN\] 32-bit ARM/);
});

for (const [name, args, env, pattern] of [
  ["Windows", [], { SETUP_UNAME_S: "MINGW64_NT-10.0" }, /run setup\.ps1/],
  ["an unknown argument", ["--nope"], {}, /unknown argument: --nope/],
  ["--git-name without --git-email", ["--git-name", "A"], {}, /go together/],
  ["--overlay with --git-name", ["--overlay", "u", "--git-name", "A", "--git-email", "a@example.com"], {}, /cannot be combined/],
]) {
  test(`setup.sh refuses ${name} with exit 2`, () => {
    const r = setupSh(args, { SETUP_UNAME_S: "Linux", SETUP_UNAME_M: "x86_64", ...env });
    assert.equal(r.status, 2, r.out);
    assert.match(r.out, pattern);
  });
}

test("setup.sh clones a fork, adds upstream, creates the overlay identity, and a rerun keeps it", () => {
  const home = tmpdir("setup-home-");
  const env = { HOME: home, SETUP_UNAME_S: "Linux", SETUP_UNAME_M: "x86_64" };
  const args = ["--skip-packages", "--skip-bootstrap", "--repo", tinyRepo(),
    "--git-name", "A B", "--git-email", "a@example.com"];
  const r = setupSh(args, env);
  assert.equal(r.status, 0, r.out);
  assert.ok(fs.existsSync(path.join(home, "dotfiles", "README.md")), r.out);
  const remotes = spawnSync("git", ["-C", path.join(home, "dotfiles"), "remote"], { encoding: "utf8" }).stdout;
  assert.match(remotes, /upstream/);
  const ident = path.join(home, "dotfiles-private", "git", ".gitconfig.local");
  // A [core] editor block follows when this machine has no VS Code (tested on its own below).
  assert.ok(fs.readFileSync(ident, "utf8").startsWith("[user]\n\tname = A B\n\temail = a@example.com\n"));
  const log = spawnSync("git", ["-C", path.join(home, "dotfiles-private"), "log", "--oneline"], { encoding: "utf8" });
  assert.match(log.stdout, /chore: git identity/);

  fs.writeFileSync(ident, "kept\n");
  const again = setupSh(args, env);
  assert.equal(again.status, 0, again.out);
  assert.match(again.out, /\[SKIP\] .*dotfiles already exists/);
  assert.equal(fs.readFileSync(ident, "utf8"), "kept\n", "the rerun overwrote the identity");
});

test("setup.sh sets a git editor in the new identity when VS Code is skipped and missing", () => {
  const home = tmpdir("setup-home-");
  const r = setupSh(["--skip-packages", "--skip-bootstrap", "--no-vscode", "--repo", tinyRepo(),
    "--git-name", "A B", "--git-email", "a@example.com"], {
    HOME: home, SETUP_UNAME_S: "Linux", SETUP_UNAME_M: "x86_64",
    PATH: isolatedPath(tmpdir("setup-bin-"), isolatedBinDir(["code"])),
  });
  assert.equal(r.status, 0, r.out);
  const text = fs.readFileSync(path.join(home, "dotfiles-private", "git", ".gitconfig.local"), "utf8");
  assert.match(text, /^\[user\]\n\tname = A B\n\temail = a@example\.com\n\[core\]\n\teditor = (nano|vi)\n$/);
  assert.match(r.out, /core\.editor = (nano|vi) \(no VS Code\)/);
});

test("setup.sh only warns about the editor when it did not write the identity", () => {
  const home = tmpdir("setup-home-");
  const r = setupSh(["--dry-run", "--skip-packages", "--skip-bootstrap", "--no-vscode"], {
    HOME: home, SETUP_UNAME_S: "Linux", SETUP_UNAME_M: "x86_64",
    PATH: isolatedPath(tmpdir("setup-bin-"), isolatedBinDir(["code"])),
  });
  assert.equal(r.status, 0, r.out);
  assert.match(r.out, /\[WARN\] no VS Code, and git's editor is 'code --wait'/);
  assert.deepEqual(fs.readdirSync(home), [], "the dry run wrote into HOME");
});

test("setup.sh fails when ~/dotfiles exists but is not a repo, and skips bootstrap", () => {
  const home = tmpdir("setup-home-");
  fs.mkdirSync(path.join(home, "dotfiles"));
  const r = setupSh(["--skip-packages"], { HOME: home, SETUP_UNAME_S: "Linux", SETUP_UNAME_M: "x86_64" });
  assert.equal(r.status, 1, r.out);
  assert.match(r.out, /\[FAIL\] .*not a git repo/);
  assert.match(r.out, /\[SKIP\] bootstrap: an earlier step failed/);
});

// setup.ps1: needs a PowerShell (Windows PowerShell on Windows, pwsh elsewhere when installed).
function findPwsh() {
  for (const exe of IS_WIN ? ["powershell", "pwsh"] : ["pwsh"]) {
    if (spawnSync(exe, ["-NoProfile", "-Command", "exit 0"]).status === 0) return exe;
  }
  return null;
}
const PWSH = findPwsh();

test("setup.ps1 parses", { skip: !PWSH && "no PowerShell" }, () => {
  const cmd = "$e = $null; [System.Management.Automation.Language.Parser]::ParseFile($args[0], [ref]$null, [ref]$e) | Out-Null; " +
    "if ($e.Count) { $e | ForEach-Object { $_.ToString() }; exit 1 }";
  const r = spawnSync(PWSH, ["-NoProfile", "-Command", `& { ${cmd} } '${SETUP_PS1}'`], { encoding: "utf8" });
  assert.equal(r.status, 0, r.stdout + r.stderr);
});

test("setup.ps1 refuses -GitName without -GitEmail with exit 2", { skip: !PWSH && "no PowerShell" }, () => {
  const r = spawnSync(PWSH, ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", SETUP_PS1, "-GitName", "A"],
    { encoding: "utf8" });
  assert.equal(r.status, 2, r.stdout + r.stderr);
  assert.match(r.stdout, /go together/);
});
