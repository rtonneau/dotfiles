[← Back to the README](../README.md)

# Set up dotfiles with a coding agent

A runbook for a coding agent (Claude Code, Codex, or any agent with a shell). The user
pastes the prompt from the [README](../README.md#set-it-up-with-a-coding-agent); the agent
reads this file and follows it. A human can follow it too: [`SETUP.md`](../SETUP.md)
explains each step in more detail.

## Rules for the agent

- Do the steps in order. After each one, run its **Check** and stop if it fails: show
  the output and ask the user what to do.
- **Ask before** every step marked 🔐: it acts on the user's GitHub account or
  changes their machine. Show the exact command first.
- Run every command that has a dry run with it first, show the summary, then apply.
- Never put secrets, keys or tokens in a file of `~/dotfiles`: it is public. Personal
  data (git identity, per-device notes) goes in the private overlay.
- Use PowerShell on Windows and bash elsewhere. `<you>` is the user's GitHub login.

## 0. Ask the user

Ask once, up front:

1. The GitHub login (`<you>`), and whether they already have a fork of
   `rtonneau/dotfiles` and a `dotfiles-private` repo (a later machine has both).
2. Git name and email for commits.
3. The dev root (`DEV_DIR`), e.g. `C:\DEV` or `~/dev`. Windows with Geant4: its install
   directory (`G4_ROOT`).
4. Which optional parts they want: Claude Code plugins, status line, MCP servers,
   HOMEREPO, Geant4 (Windows).

**A later machine** (fork and overlay already exist): do steps 1, 3 (with the existing
overlay URL), 5, 6, 7, 8, and skip 2 and 4.

## 1. Prerequisites

- Windows: Developer Mode on (Settings → System → For developers), or an admin shell.
- `gh auth status` works, or the user agrees to do the GitHub steps in the browser.

The setup script installs the rest (git, Python 3.10+, Node.js, VS Code).

**Check:** `gh auth status` exits 0, or the user chose the browser route.

## 2. 🔐 Fork the public repo

```bash
gh repo fork rtonneau/dotfiles --clone=false
```

No `gh`: the user forks `https://github.com/rtonneau/dotfiles` in the browser.

**Check:** `gh repo view <you>/dotfiles` succeeds.

## 3. 🔐 Run the setup script (clone, overlay, links)

Download it, read it, preview, then apply. Windows (PowerShell):

```powershell
Invoke-WebRequest https://raw.githubusercontent.com/rtonneau/dotfiles/main/setup.ps1 -OutFile setup.ps1
powershell -ExecutionPolicy Bypass -File .\setup.ps1 -DryRun `
    -Repo https://github.com/<you>/dotfiles `
    -GitName "<name>" -GitEmail <email> -DevDir <DEV_DIR>
# then the same command without -DryRun
```

Linux, Raspberry Pi, macOS:

```bash
curl -fsSLO https://raw.githubusercontent.com/rtonneau/dotfiles/main/setup.sh
bash setup.sh --dry-run \
  --repo https://github.com/<you>/dotfiles \
  --git-name "<name>" --git-email <email> --dev-dir <DEV_DIR>
# then the same command without --dry-run (it asks for sudo)
```

Add `-G4Root <path>` on Windows with Geant4. **A later machine:** replace the git name
and email options with `--overlay https://github.com/<you>/dotfiles-private`
(`-Overlay` on Windows), so the existing overlay is cloned.

The script clones the fork to `~/dotfiles`, creates the private overlay
`~/dotfiles-private` with `git/.gitconfig.local` (the git identity), and runs bootstrap.

**Check:** the bootstrap summary ends in `0 failed`; `~/dotfiles-private/git/.gitconfig.local` exists.

## 4. 🔐 Publish the private overlay

The overlay holds personal data: it must be a **private** repo.

```bash
gh repo create <you>/dotfiles-private --private --source ~/dotfiles-private --push
```

No `gh`: the user creates an empty **private** repo `dotfiles-private` in the browser,
then:

```bash
git -C ~/dotfiles-private remote add origin https://github.com/<you>/dotfiles-private
git -C ~/dotfiles-private push -u origin HEAD
```

**Check:** `gh repo view <you>/dotfiles-private --json visibility` prints `PRIVATE`.

## 5. Dev environment variables

Ask the user to restart the shell, then:

```bash
machine set --dry-run
machine set            # Linux/macOS: machine set --dev-dir <DEV_DIR> if not set yet
```

**Check:** no `[FAIL]` (on Windows without Geant4, only the `G4_ROOT` one is expected).

## 6. Claude Code and Codex

```bash
ai bootstrap --dry-run
ai bootstrap
```

Optional, if the user asked: `ai claude hud` (status line), `ai mcp` then
`ai mcp install <name>` (MCP servers). See [Claude Code and Codex](claude-code.md).

**Check:** `ai claude sync-settings --check` reports no difference.

## 7. HOMEREPO (optional)

```bash
homerepo setup <projects-folder> --dry-run
homerepo setup <projects-folder>
homerepo add <path-of-a-project>        # for each project to register
git -C ~/dotfiles-private push          # the store lives in the overlay
```

The projects folder defaults to `%DEV_DIR%` on Windows and `~/projects` elsewhere. See
[`homerepo/SETUP-DEVICE.md`](../homerepo/SETUP-DEVICE.md).

**Check:** `homerepo list` shows the projects; `p dotfiles` changes to `~/dotfiles`.

## 8. Verify and report

- `git config user.email` prints the user's email.
- `homerepo find --list` runs.
- Windows with Geant4: `g4 doctor`.

Tell the user to restart the terminal and VS Code, and summarize what was done and
what was skipped.

## Later: keep machines in sync

After changes were pushed from another machine:

```bash
machine sync --dry-run
machine sync
```

It pulls `~/dotfiles` and the private overlay (fast-forward only; it stops if either has
uncommitted changes), then re-runs bootstrap, `ai bootstrap` and `homerepo link`. See
[Daily use](usage.md).

## Undo

`bash ~/dotfiles/bootstrap.sh --restore` (Windows: `bootstrap.ps1 -Restore`) puts the
backed-up files back. See [Install, undo and try](install.md).
