# Set up HOMEREPO on a device

Runbook for an agent (or a person) setting up HOMEREPO on one device, from
`~/dotfiles`. Read `homerepo/README.md` first. The commands are `homerepo setup`,
`homerepo link`, `homerepo add` and `homerepo find` (the `homerepo` Manager in
`bin/`, on PATH after bootstrap; same options on every OS).

The stores live in the Private overlay, a separate private git repo cloned to
`~/dotfiles-private` (or the path in `DOTFILES_PRIVATE`), not in this repo
(ADR 0008). Below, `<overlay>` is that folder.

## Rules

- Run every command that changes something with `--dry-run` first and show the output before the real run.
- Never delete a file. A regular file in the way is moved to `.bak.<timestamp>`;
  tell the user if a dry run reports a backup.
- Don't touch other users' stores or home folders.
- Never guess `DEV_DIR`. If it is needed and unset, tell the user to run
  `machine set` (`bin/machine.cmd` in PowerShell, `bin/machine` in Git Bash or on Linux).
- Don't push without asking.
- Report each step's result.

## Steps

1. **Facts.** Print the OS, `hostname`, the current user (lower-cased; the store
   is `<overlay>/homerepo/<hostname>-<user>/`), and `git status` of `~/dotfiles`.
   If the tree is dirty, stop and tell the user. Otherwise `git pull`, and confirm
   that `homerepo --help` lists `setup`, `link`, `add` and `find`.
2. **Overlay.** If `<overlay>` is missing, ask the user for the URL of their
   private overlay repo and `git clone <url> ~/dotfiles-private` (or, with no
   such repo yet, `git init ~/dotfiles-private` and say it has no remote).
   If it exists, `git -C <overlay> pull`. If `<overlay>/git/.gitconfig.local`
   exists, rerun bootstrap (dry run first) so `~/.gitconfig.local` links to it.
3. **Existing state.** `ls <overlay>/homerepo`. List stores whose name looks like this
   device or user (for example an old `<hostname>` store from before stores
   were keyed by host and user) and the AGENTS.md and CLAUDE.md symlinks in
   candidate folders (`~/projects`; on Windows `%DEV_DIR%`), with their targets.
4. **Ask** which folder is this device's single HOMEREPO folder (any path), and
   whether an existing store should be renamed with `git mv` (in the overlay) to
   `homerepo/<hostname>-<user>` instead of creating a new one. Offer what you
   found as choices. Wait for the answers.
5. **Set up.** `homerepo setup <folder>` with the dry-run option, show it, then
   run it for real. Verify: `ls -l <folder>` shows both links pointing into
   `<overlay>/homerepo/<hostname>-<user>/`, and `cat <folder>/CLAUDE.md`
   prints `@AGENTS.md`.
6. **Store text.** Edit the store's `AGENTS.md` only to fix a title or
   description that names the wrong host, user or path. Don't change the table
   by hand.
7. **Register projects.** `homerepo add --scan`; show the projects it lists as
   missing (it finds repos only when `DEV_DIR` is set). Add the ones the user
   approves with `homerepo add <path> --desc "..." --no-commit`, or
   `--scan --yes --no-commit` for all. For a project that is not found, run
   `homerepo add --no-commit` at its root. `--no-commit` keeps the whole setup
   in the one commit of step 10; without it each run commits and pushes.
8. **Check the shared list.** `homerepo find --list` includes every table row whose
   folder exists, repo or not, also with `DEV_DIR` unset. `homerepo find <name>`
   resolves one registered non-repo project. Where the shell profile is loaded,
   `p <name>` changes to the folder in a new shell.
9. **Tests.** `node --test tests/managers/homerepo-setup.test.js tests/managers/homerepo-link.test.js tests/managers/homerepo-add.test.js tests/managers/proj-find.test.js`
   (Git Bash is fine on Windows). All should pass; report any failure. On
   Windows without Developer Mode the tests that create symlinks are skipped,
   and `homerepo link` itself fails with a clear message. If one fails, show
   the exact error; don't work around it or edit the code without asking.
10. **Commit** only the store, in the overlay repo (`git -C <overlay>`, path
   `homerepo/<hostname>-<user>/`), with a message like
   "chore: set up HOMEREPO store for <hostname>-<user>". Ask before pushing; if
   the push needs credentials or the branch is protected, say so.
