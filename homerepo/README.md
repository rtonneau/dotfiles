# HOMEREPO stores

HOMEREPO is the top view of every dev project on one machine: an `AGENTS.md`
(the map and shared rules) and a `CLAUDE.md` that imports it, kept in the
user's projects folder (`~/projects` on the Raspberry Pi, `${DEV_DIR}` on
Windows desktops). Each user on each machine has its own store,
`homerepo/<hostname>-<user>/`, because the projects differ per machine and per
user, so several users can share one device. The projects folder itself is not a
Git repo; the files in it are symlinks into this store.

## The private overlay

The stores list per-device paths and notes, so they do not live in this public
repo. They live in the **private overlay**, a separate private Git repo: its root
is `$DOTFILES_PRIVATE`, else `~/dotfiles-private`, and the stores are in its
`homerepo/` folder (`<overlay>/homerepo/<hostname>-<user>/`). See
`docs/adr/0008-public-repo-with-private-overlay.md`.

`homerepo setup`, `link`, `add`, `alias`, `unalias` and `remove` never create the overlay. When it is missing
they exit 1 with a message naming the path. Create it first:

```sh
git clone <url> ~/dotfiles-private     # a device that joins an existing overlay
git init ~/dotfiles-private            # a first overlay (add a remote to let `homerepo add` push)
```

`homerepo find` does not need the overlay: without it the HOMEREPO table is
skipped, and `find` still answers from the `DEV_DIR` scan and from
`scripts/shared/projects.json`.

```sh
homerepo link              # link this user's store into ~/projects (Windows: %DEV_DIR%)
homerepo link --init       # first run on a new machine: create the store, then link
homerepo link --dry-run    # show what would change
homerepo link --user bob   # use the store of another user name
homerepo link --target DIR # link into another folder
```

`<hostname>` is the machine name and `<user>` the login name, both lower-cased
(override with `--host`/`--user`). The options are the same on every OS. A
link left pointing at another store (in the overlay, or an older one in this
repo; for example after a rename or the move to the overlay) is replaced without
a backup. Creating symlinks on Windows needs Developer Mode or an elevated shell. After `--init`, edit the new
`AGENTS.md` to list the machine's projects, then commit it in the overlay repo.

## Setting up a device

A device has one HOMEREPO folder, at any path (`~/projects`, `D:\dev`, ...).
Its `AGENTS.md` is a router: the projects table points an agent at projects
anywhere on the device.

```sh
homerepo setup ~/projects            # create the folder and store, link both files
homerepo setup D:\dev                # same on Windows (--dry-run, --host, --user)
```

## Registering projects

Each project becomes a row (`path`, description, instructions file) in the
store's table. Paths are written as `~/...`, `${DEV_DIR}/...` or absolute.

```sh
cd ~/some/project && homerepo add                 # at a project root
homerepo add ~/some/project --desc "What it is"   # from anywhere; --desc wins over text found in the project
homerepo add --scan                               # list projects homerepo find knows that are not in the table
homerepo add --scan --yes                         # ... and add them
homerepo add ~/some/project --no-commit           # change the table, commit it yourself
```

A change is committed and pushed at once, in the overlay repo: the commit holds
only the store's `AGENTS.md`, with a message like `chore(homerepo): add ~/some/project to
<hostname>-<user>`. If the push fails, the commit stays, the command prints
`next     git push` and exits 1. Without `--desc`, the description is the first
paragraph of the project's `AGENTS.md` or `README.md`, cut to 160 characters.

You can also edit the table by hand; `homerepo add` only appends rows
and, with `--desc`, change the description of the row for that path. To remove
a row, use `homerepo remove` (below); a hand edit is yours to commit.

## Listing, aliases and removing

Aliases are the rows of a second table in the same `AGENTS.md`, headed
`| Alias | Project |`; the project is a name, `parent/name` or a path.

```sh
homerepo list                          # one row per project: name, path, aliases, GitHub URL (a row whose folder is gone ends with "(missing)")
homerepo list gps                      # a name, alias, parent/name or path: its name, path and aliases
homerepo list --plain                  # tab-separated, as when piped (for scripts)
homerepo alias gps grill-plan-ship     # add an alias, or change the target of an existing one
homerepo unalias gps                   # remove an alias
homerepo remove old-project            # remove the project's row and every alias of that folder
```

`alias` creates the table after the projects table when it is missing. A target
that does not resolve to a folder, or that is itself an alias, exits 1 and changes
nothing; an alias named like a repo prints a `warn` line and is still written.
`remove` takes a name (matched against the rows, so a row whose folder is gone can
go too), an alias, `parent/name` or a path, and exits 1 for a project without a row;
the folder itself is not touched. `alias`, `unalias` and `remove` print one line per
action, take `--store`, `--no-commit` and `--dry-run`, and commit and push like `add`
(`chore(homerepo): alias <a> -> <t> in <store>`, `unalias <a> in <store>`, `remove <path> from <store>`).

The projects table has a `GitHub` column: the full URL of the folder'"'"'s `origin` remote
(`https://github.com/owner/repo`), empty when there is none or it is not on github.com.
`homerepo add` fills it. A store with the old three-column header keeps working; the first
`add`, `alias`, `unalias` or `remove` on it adds the column and fills it for every row whose folder exists.

Every `homerepo` command prints Pretty output on a terminal: aligned columns with a
header, labeled fields and colored action verbs with a symbol (`NO_COLOR` turns the
colors off). Piped, or with `--plain`, it prints Plain output, the stable text for
scripts: `homerepo list` gives tab-separated `name`, `path`, aliases joined by `,` and the GitHub URL (empty if none),
`homerepo list <project>` its path then one alias per line, `homerepo find --list`
tab-separated `name` and `path`. `homerepo find <name>` always prints only the path.
Only the two tables change; the rest of the file is kept as it is.

## One list for navigation and the router

`p <name>` and `inp <name> <command>` resolve names through `homerepo find`, which
reads the same table (from the overlay): its list is the git repos under `DEV_DIR`, the `extra` folders of
`scripts/shared/projects.json`, and every row of this device's
table, repo or not (rows whose folder is gone are skipped); its aliases are the rows of the
Aliases table. So one
`homerepo add` makes a project show up in both. `DEV_DIR` is optional: without
it nothing is scanned and the table, `extra` and aliases that do not use
`${DEV_DIR}` still work (as on the Raspberry Pi).

An agent setting up a new device follows `homerepo/SETUP-DEVICE.md`.
