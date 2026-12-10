# Setting up dotfiles as a new user

This file has two parts:

- **[Procedure](#procedure)**: the steps, in order, with the commands to copy.
  Follow it top to bottom.
- **[Guide](#guide)**: why each step exists, the choices you have, and how to
  check the result. Read the matching section when a step is unclear.

The full reference (every option, exit codes, backups, undo) is in
[`docs/install.md`](docs/install.md); the [`README.md`](README.md) is the overview. If you are the author and setting up one more of your
own machines, skip to [Another machine of the author](#another-machine-of-the-author).

---

## Quick path: the setup scripts

`setup.sh` (Linux, macOS, Raspberry Pi 5) and `setup.ps1` (Windows) do
procedure steps 1, 2, 3 and 5 for you. They install the missing prerequisites,
clone your fork, create the private overlay with your git identity, and run
bootstrap. They run before the repo exists, so download one, read it, then run it.
Always dry run first.

Linux, macOS, Raspberry Pi:

```bash
curl -fsSLO https://raw.githubusercontent.com/rtonneau/dotfiles/main/setup.sh
opts=(--repo https://github.com/<you>/dotfiles --git-name "Your Name" --git-email you@example.com --dev-dir ~/dev)
bash setup.sh --dry-run "${opts[@]}"     # preview; changes nothing
bash setup.sh "${opts[@]}"               # apply (asks for your sudo password on Linux)
```

Windows (PowerShell; turn on Developer Mode first):

```powershell
Invoke-WebRequest https://raw.githubusercontent.com/rtonneau/dotfiles/main/setup.ps1 -OutFile setup.ps1
powershell -ExecutionPolicy Bypass -File .\setup.ps1 -DryRun -Repo https://github.com/<you>/dotfiles `
    -GitName "Your Name" -GitEmail you@example.com -DevDir C:\DEV
powershell -ExecutionPolicy Bypass -File .\setup.ps1 -Repo https://github.com/<you>/dotfiles `
    -GitName "Your Name" -GitEmail you@example.com -DevDir C:\DEV
```

Then do step 4 (the configs are already linked, so your edits apply right
away), restart your terminal, and continue with step 6. The script is safe to
rerun: anything already in place is skipped. What it does on each platform is in
[Guide: the setup scripts](#the-setup-scripts).

## Procedure

The same steps by hand. Tick each step before going to the next. Every command that changes something
has a dry run: run it first and read the output.

### 1. Prerequisites

- [ ] `git` installed.
- [ ] VS Code installed (optional on a headless machine; see [Guide 1](#1-prerequisites-1)).
- [ ] Python 3.10 or newer (`py --version` on Windows, `python3 --version` elsewhere).
- [ ] Node.js, if you want the Claude Code plugins or to run the tests.
- [ ] **Windows:** Developer Mode on (Settings → System → For developers), or
      plan to run the installer from an admin shell.

### 2. Fork and clone to `~/dotfiles`

- [ ] Fork `https://github.com/rtonneau/dotfiles` on GitHub (recommended), then:

```powershell
git clone https://github.com/<you>/dotfiles "$HOME\dotfiles"      # Windows
```

```bash
git clone https://github.com/<you>/dotfiles ~/dotfiles            # Linux, macOS, Git Bash
git -C ~/dotfiles remote add upstream https://github.com/rtonneau/dotfiles
```

(On Windows run the same `remote add upstream` line in PowerShell.)

### 3. Create your private overlay

- [ ] Create the overlay repo and your git identity in it:

```bash
git init ~/dotfiles-private
mkdir -p ~/dotfiles-private/git
cat > ~/dotfiles-private/git/.gitconfig.local <<'EOF'
[user]
	name = Your Name
	email = you@example.com
EOF
git -C ~/dotfiles-private add git/.gitconfig.local
git -C ~/dotfiles-private commit -m "chore: git identity"
```

- [ ] Optional: create a **private** repo on GitHub for it and push
      (`git -C ~/dotfiles-private remote add origin <url>`, then `git push -u origin main`).

### 4. Make the shared configs yours

- [ ] `.vscode/settings.json`: set `templates.Author`; delete the
      Geant4/CMake/vcpkg block if you do not build Geant4 projects.
- [ ] `ssh/config`: change `IdentityFile` if your key is not `~/.ssh/id_ed25519`.
- [ ] `claude/COMMON_CLAUDE.md`: read it; it becomes your global Claude Code
      instructions. Cut what you don't want.
- [ ] Do **not** put your email in `git/.gitconfig` (see [Guide 4](#4-make-the-shared-configs-yours-1)).
- [ ] Commit: `git -C ~/dotfiles commit -am "chore: make the configs mine"`.

### 5. Preview, then install

Windows (PowerShell):

```powershell
& "$HOME\dotfiles\bootstrap.ps1" -DryRun
& "$HOME\dotfiles\bootstrap.ps1"                # asks for DEV_DIR and G4_ROOT
```

Linux, macOS, Git Bash:

```bash
bash ~/dotfiles/bootstrap.sh --dry-run
bash ~/dotfiles/bootstrap.sh
```

- [ ] The summary line ends in `0 failed`.
- [ ] **Linux, macOS:** set the dev root: `~/dotfiles/bin/machine set --dev-dir <path>`.
- [ ] Restart your terminal and VS Code.

### 6. Check the install

- [ ] `git config user.email` prints **your** email.
- [ ] `machine set --dry-run` reports no FAIL (on Windows without Geant4, only the `G4_ROOT` one; see [Guide 5](#5-install)).
- [ ] `homerepo find --list` runs (empty is fine on a new machine).
- [ ] `ai claude sync-settings --check` reports no difference (only if you use Claude Code).

### 7. Optional parts

Pick what you use; each is independent.

- [ ] Claude Code plugins: `ai plugins install --dry-run`, then `ai plugins install`.
- [ ] Claude Code status line: `ai claude hud`.
- [ ] MCP servers: `ai mcp`, then `ai mcp install <name>`.
- [ ] HOMEREPO (project router): follow [`homerepo/SETUP-DEVICE.md`](homerepo/SETUP-DEVICE.md).
- [ ] Geant4 on Windows: `g4 doctor`, then `g4 build` (see [`docs/geant4.md`](docs/geant4.md)).
- [ ] Simulation studies: `machine set --studies-root <path>`.

### 8. Run the tests (if you will change the repo)

```bash
cd ~/dotfiles
node --test "tests/**/*.test.js"
python -m pytest scripts/managers/tests scripts/shared/tests
```

- [ ] All pass. On Windows without Developer Mode, the symlink tests are skipped.

Done. To undo everything: `bootstrap.ps1 -Restore` or `bash bootstrap.sh --restore`.

---

## Guide

### How the pieces fit

| Piece | Where | Public? | What it holds |
|---|---|---|---|
| dotfiles | `~/dotfiles` (your fork) | yes | configs, the Managers (`bin/`), docs, tests |
| Private overlay | `~/dotfiles-private` (or `$DOTFILES_PRIVATE`) | **no** | your git identity, per-machine git settings, HOMEREPO stores |
| Your profile | `~`, VS Code user folder | — | **links** into the two repos above |

The configs are linked, not copied. Editing `~/.gitconfig` edits
`~/dotfiles/git/.gitconfig`, and a `git pull` in `~/dotfiles` updates your
profile. Everything works without the overlay; it only adds what must stay
private. The design is recorded in
[ADR 0008](docs/adr/0008-public-repo-with-private-overlay.md).

### The setup scripts

| | `setup.sh` | `setup.ps1` |
|---|---|---|
| Runs on | Linux and macOS, x86_64 and arm64 (Raspberry Pi 5 with 64-bit Raspberry Pi OS included) | Windows 10/11, x64 and ARM64, Windows PowerShell 5.1 or PowerShell 7 |
| Package manager | `brew` (macOS; install it first from brew.sh), `apt`, `dnf` or `pacman`, with `sudo` | `winget` |
| Installs, when missing | git, Python 3.10+, Node.js 18+, VS Code | Git, Python 3.12, Node.js LTS, VS Code |
| VS Code | on macOS, and on Linux when a desktop session runs; `--vscode` / `--no-vscode` to choose | unless `-NoVSCode` |
| Without VS Code | adds `core.editor = nano` (or `vi`) to the identity it writes | adds `core.editor = notepad` to the identity it writes |
| After installing | `bootstrap.sh`, then `machine set --dev-dir` | checks Developer Mode, then `bootstrap.ps1 -DevDir -G4Root` |

Each script prints one line per action (`[OK]`, `[SKIP]`, `[RUN]`, `[WOULD]`,
`[WARN]`, `[FAIL]`), never deletes a file, and leaves alone what exists: an
existing `~/dotfiles` is not pulled, an existing overlay or `.gitconfig.local`
is kept. When a step fails, bootstrap is skipped; fix the cause and rerun.
Exit codes: 0 ok, 1 a step failed, 2 refused. `bash setup.sh --help` and the
header of `setup.ps1` list every option.

Notes per platform:

- **Raspberry Pi.** The script reads the board model from
  `/proc/device-tree/model` and prints it. A headless Pi gets no VS Code. A
  32-bit OS gets a WARN: recent Node.js and VS Code builds need arm64.
- **Debian, Ubuntu.** Their `nodejs` can be older than 18; the script warns
  after the install. Install a newer one from nodejs.org or with nvm. VS Code
  needs Microsoft's apt repo first (Raspberry Pi OS ships it), the script says so.
- **macOS.** Install Homebrew first. `bootstrap.sh` has never been run on
  macOS: treat it as untested.
- **Windows.** winget comes with "App Installer" from the Microsoft Store. New
  programs reach the current window through a PATH refresh; if one still is not
  found, open a new PowerShell and rerun. Without Developer Mode (or an admin
  shell) the real run stops before bootstrap.

### 1. Prerequisites

- **git** is required; `bootstrap.sh` refuses to run without it.
- **VS Code** is optional. Without it, `bootstrap.sh` skips the settings link.
  The shared `git/.gitconfig` uses `code --wait` as git's editor, so a machine
  without VS Code needs `core.editor` (for example `nano`) in `.gitconfig.local`,
  or `git commit` fails with `code: not found`. The setup scripts write it for
  you (`nano` or `vi`; `notepad` on Windows) when they create the identity and
  VS Code is skipped or missing, and warn when they did not write the file.
- **Python 3.10+** runs the Managers (`ai`, `machine`, `homerepo`, `g4`,
  `gitx`, `ocr`). Without it, bootstrap still links the configs but skips the
  `machine` and `ai` steps with a WARN; run them later.
- **Node.js** is needed by the Claude Code plugins (`ai bootstrap` checks for
  it) and by the test suite.
- **Symlinks on Windows** need Developer Mode or an admin shell.
  `bootstrap.ps1` checks this first and stops before changing anything.

### 2. Fork and clone

**Why fork.** Because your profile links into the repo, every config change you
make is a change to the repo. A fork gives you somewhere to commit and push
them. A plain clone of the original works too, but you cannot push.

**Why `~/dotfiles`.** The installers refuse to run from any other folder: VS
Code settings and the Manager launchers use `~/dotfiles/...` paths.

**Staying up to date with the original.** `upstream` points at it:

```bash
git -C ~/dotfiles fetch upstream
git -C ~/dotfiles merge upstream/main     # or rebase, your choice
```

### 3. The private overlay

The overlay is a second git repo for what must not be in a public fork. The
public code looks for it at `$DOTFILES_PRIVATE`, else `~/dotfiles-private`,
and reads only these paths:

| Path in the overlay | Used by | Effect |
|---|---|---|
| `git/.gitconfig.local` | `bootstrap` | linked to `~/.gitconfig.local`, which `~/.gitconfig` reads last, so it overrides the shared identity |
| `homerepo/<hostname>-<user>/` | `homerepo setup`, `link`, `add` | your HOMEREPO store (created by `homerepo setup`) |

Nothing creates the overlay for you; `homerepo` exits with a message naming the
path when it is missing. Keep its GitHub repo **private**. To put it somewhere
else, set `DOTFILES_PRIVATE` before running bootstrap.

Things that belong in `.gitconfig.local`: your `user.name` and `user.email`,
`core.editor` on machines without VS Code, `safe.directory` entries, a
work-only `includeIf`. Per-machine SSH keys go in an untracked
`~/.ssh/config.local` instead (not in either repo); `ssh/config` reads it first.

### 4. Make the shared configs yours

`git/.gitconfig` carries the author's name and email. **Override them in the
overlay** (step 3), do not edit them in `git/.gitconfig`: the repo's Privacy
guard test (`tests/privacy-guard.test.js`) fails CI when a tracked file holds
an email other than the allowed ones, a private IP, a `*.ts.net` host or an
absolute home path. Your fork runs that CI on every push. If you do want your
public email in tracked files, add it to `OK_EMAIL` in that test.

The same goes for `templates.Author` in `.vscode/settings.json`: use your name,
or a GitHub noreply address (`<id>+<you>@users.noreply.github.com`).

Other files worth a look before installing:

- `.vscode/settings.json`: its Geant4/CMake/vcpkg settings apply to every
  CMake project. Remove them if you don't build Geant4.
- `claude/COMMON_CLAUDE.md`: imported into `~/.claude/CLAUDE.md` by
  `ai claude setup`, so Claude Code follows it in every project.
- `claude/common_settings.json`: merged into `~/.claude/settings.json`; the
  setup asks before changing it.
- `scripts/shared/plugins.json` and `scripts/shared/mcp-servers.json`: the
  plugins and MCP servers the `ai` Manager installs. Remove the ones you don't
  want before step 7.

### 5. Install

Bootstrap backs up anything in the way (to `~/.dotfiles-backup/<timestamp>/`)
and creates the links. It never deletes a file. Read the dry run: every
`[WOULD BACKUP]` line is a file of yours that will be moved aside.

On a real run, `bootstrap.ps1` also:

- adds `~/dotfiles/bin` to your user `PATH`;
- runs `machine set`, which asks for `DEV_DIR` (your dev root, for example
  `C:\DEV`) and `G4_ROOT` (the Geant4 install folder). Pass them without a
  prompt with `-DevDir <path> -G4Root <path>`. **Known gap:** on Windows
  `G4_ROOT` is required. Without Geant4, `machine set` reports a FAIL for it
  (bootstrap shows a WARN and goes on; `DEV_DIR` is still set), and the Claude
  Code session-start check (`claude/hooks/check-env.ps1`) reports that FAIL at
  every session. It is harmless outside Geant4 work;
- runs `ai claude setup` and `ai codex setup`;
- runs the Geant4 doctor. Its FAILs are informational on a machine without Geant4.

`bootstrap.sh` keeps your `~/.bashrc` and appends one line that sources
`shell/.bashrc`, links the configs, and runs `ai claude setup` and
`ai codex setup`. On Linux and macOS only `DEV_DIR` exists (ADR 0004); set it
with `machine set --dev-dir <path>`. It is stored in
`~/.config/dotfiles/dev-env.sh`.

New environment variables reach **new** shells only, hence the restart.

**Trying it safely first.** `-Home <dir>` / `--home <dir>` installs into a
throwaway folder; see [Try it without touching your profile](docs/install.md#try-it-without-touching-your-profile).

### 6. Check the install

| Check | Expected | If not |
|---|---|---|
| `git config user.email` | your email | `~/.gitconfig.local` is missing: check `~/dotfiles-private/git/.gitconfig.local` exists and rerun bootstrap |
| `machine set --dry-run` | no FAIL (Windows without Geant4: only `G4_ROOT`) | run `machine set` and restart the shell |
| `homerepo find --list` | runs | `bin` is not on `PATH`: restart the terminal |
| `ai claude sync-settings --check` | no difference | run `ai claude sync-settings` |

[`docs/troubleshooting.md`](docs/troubleshooting.md) covers the installer's error messages.

### 7. Optional parts

- **`ai plugins install`** installs the plugins of `scripts/shared/plugins.json`
  in Claude Code and Codex (a missing CLI is skipped). `ai bootstrap` does
  `ai claude setup` plus the Claude plugins in one step.
- **`ai claude hud`** installs the claude-hud status line.
- **`ai mcp`** lists the MCP servers of the manifest; `ai mcp install <name>`
  adds one. Secrets are passed with `--env NAME=VALUE` or a hidden prompt and
  are never written to the repo. `ai mcp install mcp-hub` puts most servers
  behind one hub entry.
- **HOMEREPO** gives each device one folder whose `AGENTS.md` lists all your
  projects, stored in the overlay. [`homerepo/SETUP-DEVICE.md`](homerepo/SETUP-DEVICE.md)
  is the step-by-step runbook. `p <name>` then jumps to any project.
- **Geant4 (Windows)** and **simulation studies** are specific to the author's
  work. Skip them unless you need them.

### 8. Working on the repo

If you plan to change the Managers or docs, read [`AGENTS.md`](AGENTS.md)
first: it maps each capability to its code and lists the rules (dry runs, no
deletes, tests, changelog entries). Before each push, run the tests of step 8,
at least the Privacy guard: `node --test tests/privacy-guard.test.js`.

Private data never goes in `~/dotfiles`, not even in gps session notes, which
are committed. If a feature needs per-machine data, have it read from the
overlay and work without it.

---

## Another machine of the author

1. Run the setup script with both repos, dry run first:
   `bash setup.sh --repo <dotfiles-url> --overlay <overlay-url> --dev-dir <path>`
   (Windows: `setup.ps1 -Repo <dotfiles-url> -Overlay <overlay-url> -DevDir <path> -G4Root <path>`).
   Or by hand: clone both repos to `~/dotfiles` and `~/dotfiles-private`, then
   bootstrap (procedure step 5). `~/.gitconfig.local` is linked from the overlay.
2. Check (step 6), then add the optional parts you use on that machine.
3. Set up HOMEREPO with [`homerepo/SETUP-DEVICE.md`](homerepo/SETUP-DEVICE.md).
