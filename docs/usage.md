[← Back to the README](../README.md)

# Daily use

## Day-to-day use

- **Change a setting:** edit it in VS Code or in your profile as usual. The
  link writes straight into this repo; review with `git diff` and commit.
- **Get updates on another machine:** `machine sync --dry-run`, then
  `machine sync`. It pulls `~/dotfiles` and the private overlay (fast-forward
  only; it stops if either has uncommitted changes), then re-runs bootstrap (new
  links), `ai bootstrap` and `homerepo link`. Restart VS Code and your shell.
- **Add a new config file:** put it in the repo and add one line to the link
  list in each installer. In `bootstrap.ps1` that's the `$Links` array; in
  `bootstrap.sh`, the `link_one` calls. Run a dry run, then apply.
- **Never commit secrets.** Because the configs are linked, tools that write
  to your global config write into this repo. Examples: `git config --global`,
  credential helpers, `gh auth setup-git`. Check `git diff` before every commit.

## Projects by name

Act on a local dev project from anywhere, by name:

```powershell
p dotfiles                       # cd to the project
inp dotfiles gitx clean --dry-run   # run a command there, then come back (Windows also: in)
gitx clean dotfiles               # gitx clean takes the project name directly
homerepo find --refresh          # rescan after adding a repo
```

Project names tab-complete. `homerepo find` scans `${DEV_DIR}` for git repos (depth 4, not inside a repo), plus the `extra` folders and `aliases` of `scripts/shared/projects.json` (`ignore` globs skip folders). The scan is kept per machine in `scripts/shared/projects/<hostname>.json`, which is gitignored (local only). A name that matches two repos is an error: type `parent/name` or add an alias. `in` is PowerShell only, since it is a bash keyword.

`gpq` is a shell alias for `gitx push` (stage all, commit, push the current branch): `gpq "fix: typo"`, or `gpq` for the default message.

`gitx pr open [<project>]` pushes the current branch and opens its GitHub pull request, with the title and description taken from the commits (`--title`, `--body`, `--base` and `--draft` change that). On the default branch, name a new one: `gitx pr open --branch feat/x`. With uncommitted changes it asks whether to commit them all or skip them; in a script, use `--commit "<message>"` or `--skip-uncommitted`. `gitx pr status` shows that pull request and its checks; `--watch` waits for the checks and exits 1 if one failed. `gitx pr list [<project>]` lists the open pull requests, and `gitx pr list --all` those of every GitHub project in the HOMEREPO table. All three need the GitHub CLI (`gh auth login`).

`gitx release [<project>]` runs the release of the grill-plan-ship (gps) plugin without an agent: it finds the installed `release.js` (Claude Code's install, else Codex's) and passes the flags through. With no flag it prints the suggested version; then `gitx release --version X.Y.Z` cuts it (CHANGELOG, commit, tag) and `gitx release --push` pushes it, or `gitx release --publish` does both. It asks nothing; `--dry-run` shows the command and runs only the preview.

Aliases are short extra names, edited by hand in the `aliases` map of `scripts/shared/projects.json`. A value is either a project name (or `parent/name`), looked up in the scan so it works on every machine, or a path (`~/...`, `${DEV_DIR}/...`, absolute):

```json
"aliases": { "gps": "grill-plan-ship", "notes": "~/notes" }
```

`p gps` then goes to grill-plan-ship. An alias wins over a repo of the same name, never points at another alias, and fails with an error if its target is unknown or ambiguous. Aliases tab-complete like project names.
