"""Manager "homerepo": HOMEREPO, the per-device router of all projects.

Usage:
  homerepo setup <folder> [--host NAME] [--user NAME] [--dry-run]
  homerepo link [--target DIR] [--host NAME] [--user NAME] [--init] [--dry-run]
  homerepo add [<path>] [--desc TEXT] [--store DIR] [--scan [--yes]] [--no-commit] [--dry-run]
  homerepo find <name> | --list [--refresh]
  homerepo list [<project>] [--store DIR]
  homerepo alias <alias> <target> [--store DIR] [--no-commit] [--dry-run]
  homerepo unalias <alias> [--store DIR] [--no-commit] [--dry-run]
  homerepo remove <project> [--store DIR] [--no-commit] [--dry-run]
Every subcommand also takes --plain.

Output: Pretty output when stdout is a terminal (aligned columns with a header, labeled fields,
colored action verbs with a symbol; NO_COLOR drops the colors), Plain output when it is piped or
with --plain (tab-separated fields, uncolored lines: the stable text for scripts). homerepo find
<name> always prints only the path.

The private overlay: the stores hold per-device data (paths, machine notes), so
they live in a private repo, not in this public one (docs/adr/0008). Its root is
$DOTFILES_PRIVATE, else ~/dotfiles-private; the stores are in its homerepo/
folder. setup, link, add, alias, unalias and remove never create the overlay: when it is missing they exit
1 with a message naming the path and how to make it (git clone <url> <path>, or
git init <path>). find does not need it: without it the HOMEREPO table is skipped
and find answers from the DEV_DIR scan and scripts/shared/projects.json.

homerepo setup: make this device ready for HOMEREPO (ported from homerepo-setup):
create the projects folder if missing, create this user's store and link it into
the folder (homerepo link --init), then say how to register projects. Safe to
run again.

homerepo link: link this user's HOMEREPO store (<overlay>/homerepo/<hostname>-<user>/)
into its projects folder, so AGENTS.md and CLAUDE.md there are symlinks and
edits land in the overlay repo (ported from homerepo-link). The default
folder is ~/projects, on Windows %DEV_DIR%. --init creates the store with a
skeleton AGENTS.md/CLAUDE.md when missing (the skeleton already lists
~/dotfiles). An existing regular file in the folder is never deleted: it is
moved to <name>.bak.<timestamp> first. A link that already points at the store
is left alone; a link into another homerepo/ store is replaced. On Windows,
creating a symlink needs Developer Mode or an elevated shell.

homerepo add: register a project in the projects table of this device's HOMEREPO
store (<overlay>/homerepo/<hostname>-<user>/AGENTS.md), which acts as a router: its rows
point an agent at projects anywhere on the device (ported from homerepo-add).
Run it at a project root, or pass a path. --desc wins over text found in the
project and updates the description of a row that already exists. --scan lists
the projects known to homerepo find that are not in the table; --yes adds them.
Only the rows of the table headed "| Path | What it is | Instructions | GitHub |" are
touched. The GitHub cell is the full URL (https://github.com/owner/repo) of the folder's
origin remote, empty when there is none or it is not on github.com; add fills it for a new row
and refreshes it on an existing one. A store with the old 3-column header still works, and the first
add, alias, unalias or remove on it adds the GitHub column (an "upgrade" line) and fills it for
every row whose folder exists. A row is identified by its path; paths are written as ~/..., as
${DEV_DIR}/... or absolute, always with forward slashes. A description found in
the project is its first paragraph, cut to 160 chars.
A change is committed and pushed in the overlay repo: only the store's AGENTS.md goes into the
commit ("chore(homerepo): add <path> to <store>"), other changes stay as they
are. A store outside a git repo is left uncommitted (exit 0); a detached HEAD
is committed, not pushed. A failed push keeps the commit and exits 1.
Before the table is read, the overlay repo is brought up to its upstream ("pull" line):
fetch, then fast-forward, or rebase local commits (with --autostash) when they diverged.
No upstream or a failed fetch (offline) skips it; a pull that fails is undone and exits 1
before anything is written. --dry-run prints "would: pull <upstream>" and fetches nothing.
--no-commit changes the table only (no pull).

homerepo find: resolve a project name to its folder, so commands can address
local dev projects by name from anywhere (see `p` and `inp` in shell/.bashrc
and the PowerShell profile; ported from proj-find).
  homerepo find <name>         print the project's path (exit 1 if unknown or ambiguous)
  homerepo find <parent/name>  disambiguate by trailing path segments
  homerepo find --list         print every project name and path (Plain: tab-separated;
                               Pretty: NAME and PATH columns)
  homerepo find --refresh ...  rescan before answering
Projects are the git repos under $DEV_DIR (down to "depth" levels, not
descending into a repo; no scan when DEV_DIR is unset), the rows of this host's
HOMEREPO table (<overlay>/homerepo/<hostname>-<user>/AGENTS.md, written by homerepo add),
plus the "extra" folders of scripts/shared/projects.json (Project overrides).
Aliases are the rows of the Aliases table (| Alias | Project |) of the same store AGENTS.md. The scan is kept in scripts/shared/projects/<hostname>.json
(Project cache), one file per machine, with paths written as ${DEV_DIR}/... or
~/... . An alias target is a path if it starts with ~, ${DEV_DIR}, / or a drive
letter; otherwise it is a project name (or parent/name), resolved against the
repos above (never through another alias).

homerepo list: show this device's HOMEREPO table with its aliases (the rows of the
Aliases table that resolve to the same folder).
  homerepo list              one line per table row: name, path, aliases joined by ",", GitHub URL
                             (tab-separated; empty when the project has none; "(missing)" ends a
                             row whose folder is gone); Pretty: NAME, PATH, ALIASES and GITHUB
                             columns, aliases joined by ", "
  homerepo list <project>    a name, alias, parent/name or path: its path, then one alias per line;
                             Pretty: name:, path:, aliases: and github: fields ("-" when none)
Without the overlay or a table, list prints nothing (exit 0). An unknown or ambiguous
project exits 1 with find's message. --store DIR reads another store folder.

homerepo alias: add a row to the Aliases table (| Alias | Project |) of the store AGENTS.md, or
update the target of an existing alias; the table is created after the projects table when
missing. The target is a project name, parent/name or path (as written, forward slashes); it must
resolve to a folder (a name through the repos, never through another alias) and cannot name another
alias, else exit 1 and nothing changes. An alias with the same name as a repo prints a "warn" line
and is still written. homerepo unalias <alias> removes that row (unknown alias: exit 1).
homerepo remove <project> (name, alias, parent/name or path) removes the project's row from the
projects table (a name is matched against the rows, so a row whose folder is gone can be removed)
and every alias row that resolves to that folder; the folder is not touched; no row: exit 1.
All three print one line per action, take --store DIR (a store folder), --no-commit and --dry-run
(nothing written), and need the overlay unless --store is given. Only text of the two tables
changes. They commit and push like add (messages "chore(homerepo): alias <a> -> <t> in <store>",
"unalias <a> in <store>", "remove <path> from <store>"), and pull first like add; a failed
push keeps the commit, exit 1.

Test hooks: DOTFILES_PRIVATE (the overlay root; also a real setting), HOMEREPO_REPO
(the dotfiles repo whose scripts/shared/ is used), PROJ_CONFIG (overrides file), PROJ_CACHE_DIR, PROJ_HOST, PROJ_USER,
PROJ_HOME (home folder for ~, and for the default overlay), PROJ_STORE (the HOMEREPO
table homerepo find reads), MANAGER_ASSUME_TTY=1 (Pretty output on a pipe).

Exit codes: 0 ok, 1 failed, 2 bad usage.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time

import common

IS_WIN = os.name == "nt"
TABLE_HEADER = re.compile(r"^\| *Path *\| *What it is *\| *Instructions *\|")
ALIAS_HEADER = re.compile(r"^\| *Alias *\| *Project *\|")
PRETTY = False  # Pretty output (stdout is a terminal, no --plain); set by main
DEFAULT_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ============================================================================
# Shared helpers
# ============================================================================
class HomerepoError(Exception):
    """A failure that stops a subcommand with exit 1; the message has no prefix."""


def say(text=""):
    print(text, flush=True)


def act(verb, rest=""):
    """One action line: Plain f"{verb:<9}{rest}" (today's text), Pretty with a symbol and color."""
    say(common.action(verb, rest, PRETTY))


def _real(path):
    """Absolute path; symlinks resolved on POSIX (like `pwd -P`), kept on Windows."""
    return os.path.abspath(path) if IS_WIN else os.path.realpath(path)


def repo_dir():
    return _real(os.environ.get("HOMEREPO_REPO") or DEFAULT_REPO)


def shared_dir():
    return os.path.join(repo_dir(), "scripts", "shared")


def host_name():
    """This machine's name, lower-cased (PROJ_HOST overrides it)."""
    name = os.environ.get("PROJ_HOST")
    if not name:
        name = (os.environ.get("COMPUTERNAME") if IS_WIN else None) or socket.gethostname()
    return name.lower()


def user_name():
    """The current user's name, lower-cased (PROJ_USER overrides it)."""
    name = os.environ.get("PROJ_USER")
    if not name:
        if IS_WIN:
            name = os.environ.get("USERNAME", "")
        else:
            import pwd
            name = pwd.getpwuid(os.geteuid()).pw_name
    return name.lower()


def home_dir():
    return os.environ.get("PROJ_HOME") or os.path.expanduser("~")


def fwd(path):
    return path.replace("\\", "/")


def same_path(a, b):
    return a.lower() == b.lower() if IS_WIN else a == b


def starts_path(a, prefix):
    return a.lower().startswith(prefix.lower()) if IS_WIN else a.startswith(prefix)


def ends_path(a, suffix):
    return a.lower().endswith(suffix.lower()) if IS_WIN else a.endswith(suffix)


def native(path):
    """A forward-slash path as this OS prints it."""
    return path.replace("/", "\\") if IS_WIN else path


def overlay_dir():
    """The private overlay repo: $DOTFILES_PRIVATE, else ~/dotfiles-private."""
    return _real(os.environ.get("DOTFILES_PRIVATE") or os.path.join(home_dir(), "dotfiles-private"))


def require_overlay():
    """The overlay folder; raises HomerepoError naming it and how to create it when missing."""
    overlay = overlay_dir()
    if not os.path.isdir(overlay):
        raise HomerepoError(
            f"the private overlay {overlay} does not exist. Create it with "
            f"`git clone <url> {overlay}` (or `git init {overlay}` for a new one), "
            "or point DOTFILES_PRIVATE at it.")
    return overlay


def store_path(host=None, user=None):
    """<overlay>/homerepo/<host>-<user>/ (no check that the overlay exists)."""
    host = host_name() if host is None else host
    user = user_name() if user is None else user
    return os.path.join(overlay_dir(), "homerepo", f"{host}-{user}")


def default_store():
    return store_path()


def table_index(lines, header=TABLE_HEADER):
    """Index of the table header (default: the projects table) in lines, or -1."""
    for i, line in enumerate(lines):
        if header.match(line):
            return i
    return -1


def table_cells(lines, header):
    """(index, path cell) for each row of the table whose header is at `header`."""
    i = header + 2
    while i < len(lines) and lines[i].startswith("|"):
        parts = lines[i].split("|")
        yield i, (parts[1].strip().replace("`", "") if len(parts) > 1 else "")
        i += 1


_GITHUB_REMOTE = re.compile(
    r"^(?:https?://(?:[^@/\s]+@)?|ssh://(?:[^@/\s]+@)?|[^@/\s]+@)github\.com[/:]"
    r"(?P<owner>[^/\s]+)/(?P<repo>[^/\s]+?)(?:\.git)?/?$")


def github_url(folder):
    """https://github.com/owner/repo from the folder's origin remote, or "" (no remote, no git,
    or a host other than github.com)."""
    try:
        r = subprocess.run(common.program_argv("git", ["-C", folder, "remote", "get-url", "origin"]),
                           text=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.SubprocessError, common.CommandRefused):
        return ""
    m = _GITHUB_REMOTE.match(r.stdout.strip()) if r.returncode == 0 else None
    return f"https://github.com/{m['owner']}/{m['repo']}" if m else ""


def row_cells(line):
    """The cells of a table row, stripped, backticks kept."""
    parts = line.split("|")
    return [c.strip() for c in (parts[1:-1] if line.rstrip().endswith("|") else parts[1:])]


def with_github(line, url):
    """The projects row with its 4th cell (GitHub) set to url; the other cells are kept as written."""
    parts = line.split("|")
    cells = parts[1:-1] if line.rstrip().endswith("|") else parts[1:]
    cells = (cells + [" "] * 3)[:3] if len(cells) < 3 else cells[:3]
    return "|" + "|".join(cells) + "| " + url + " |" if url else "|" + "|".join(cells) + "| |"


def table_end(lines, header):
    """Index just after the last row of the table whose header is at `header`."""
    i = header + 2
    while i < len(lines) and lines[i].startswith("|"):
        i += 1
    return i


def alias_rows(lines):
    """(alias, target) for each row of the Aliases table, backticks stripped."""
    header = table_index(lines, ALIAS_HEADER)
    if header < 0:
        return []
    out = []
    for i, cell in table_cells(lines, header):
        parts = lines[i].split("|")
        target = parts[2].strip().replace("`", "") if len(parts) > 2 else ""
        if cell and target:
            out.append((cell, target))
    return out


# ============================================================================
# homerepo find
# ============================================================================
def _strip(path):
    return fwd(path).rstrip("/")


def _glob_re(glob):
    r = re.escape(fwd(glob))
    r = r.replace(r"\*\*/", "(.*/)?").replace(r"\*\*", ".*").replace(r"\*", "[^/]*").replace(r"\?", "[^/]")
    return re.compile(f"^{r}$", re.IGNORECASE if IS_WIN else 0)


_IS_PATH = re.compile(r"^(~$|~[/\\]|\$\{DEV_DIR\}|[/\\]|[A-Za-z]:[/\\])")


class Finder:
    """The projects homerepo find knows about: scan of DEV_DIR, HOMEREPO table, overrides."""

    def __init__(self, refresh=False, store_agents=None):
        self.store_agents = store_agents
        dev = os.environ.get("DEV_DIR", "")
        # DEV_DIR is optional: without it nothing is scanned, and ${DEV_DIR}/... entries are skipped.
        self.dev_dir = _strip(os.path.abspath(dev)) if dev else None
        self.home = _strip(os.path.abspath(home_dir()))
        self.config_path = os.environ.get("PROJ_CONFIG") or os.path.join(shared_dir(), "projects.json")
        cache_dir = os.environ.get("PROJ_CACHE_DIR") or os.path.join(shared_dir(), "projects")
        self.host = host_name()
        cache_path = os.path.join(cache_dir, f"{self.host}.json")
        config = {}
        if os.path.exists(self.config_path):
            with open(self.config_path, encoding="utf-8") as f:
                config = json.load(f)
        self.depth = config.get("depth") or 4
        self.ignore = [_glob_re(g) for g in (config.get("ignore") or []) if g]

        if not self.dev_dir:
            scanned = []   # no scan root: the extra folders and the HOMEREPO table are the list
        elif refresh or not os.path.exists(cache_path):
            found = []
            self._scan(self.dev_dir, "", 1, found)
            found.sort(key=str.lower)
            scanned = [{"name": os.path.basename(p), "path": self._compress(p)} for p in found]
            os.makedirs(cache_dir, exist_ok=True)
            with open(cache_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps({"projects": scanned}, indent=2, ensure_ascii=False) + "\n")
        else:
            with open(cache_path, encoding="utf-8") as f:
                scanned = json.load(f).get("projects") or []

        # Repos (extra folders, the table, then the scan); aliases resolve against these only,
        # so they never chain.
        self.repos = []
        for e in (config.get("extra") or []):
            p = self._expand(e) if e else None
            if p:
                self.repos.append((os.path.basename(p), p))
        self.repos.extend(self._table_repos())
        for s in scanned:
            p = self._expand(s.get("path", ""))
            if p:
                self.repos.append((s.get("name", ""), p))
        self.aliases = [(n, *self._resolve_alias(n, v)) for n, v in alias_rows(self._store_lines())]

    def _expand(self, p):
        """Absolute forward-slash path of a ${DEV_DIR}/..., ~/... or plain path; None without DEV_DIR."""
        if p.startswith("${DEV_DIR}"):
            if not self.dev_dir:
                return None
            p = self.dev_dir + p[10:]
        elif p == "~" or p.startswith("~/"):
            p = self.home + p[1:]
        return _strip(os.path.abspath(p))

    def _compress(self, p):
        d, h = self.dev_dir, self.home
        if d and (same_path(p, d) or starts_path(p, d + "/")):
            return "${DEV_DIR}" + p[len(d):]
        if same_path(p, h) or starts_path(p, h + "/"):
            return "~" + p[len(h):]
        return p

    def _scan(self, folder, rel, level, out):
        try:
            entries = sorted(os.scandir(folder), key=lambda e: e.name)
        except OSError:
            return
        for k in entries:
            try:
                if not k.is_dir(follow_symlinks=False) or k.name.startswith("."):
                    continue
            except OSError:
                continue
            child_rel = f"{rel}/{k.name}" if rel else k.name
            if any(r.match(child_rel) for r in self.ignore):
                continue
            full = f"{folder}/{k.name}"
            if os.path.exists(f"{full}/.git"):
                out.append(full)
            elif level < self.depth:
                self._scan(full, child_rel, level + 1, out)

    def _store_lines(self):
        """Lines of the store AGENTS.md (PROJ_STORE, else this host's); [] when there is none."""
        # Without the overlay (or without this host's store in it) the tables are skipped silently.
        store = self.store_agents or os.environ.get("PROJ_STORE") or os.path.join(store_path(self.host), "AGENTS.md")
        if not os.path.isfile(store):
            return []
        with open(store, encoding="utf-8") as f:
            return f.read().splitlines()

    def _table_repos(self):
        """Rows of this host's HOMEREPO table whose folder exists, repo or not."""
        lines = self._store_lines()
        header = table_index(lines)
        if header < 0:
            return []
        out = []
        for _, cell in table_cells(lines, header):
            p = self._expand(cell) if cell else None
            if p and os.path.exists(p):
                out.append((os.path.basename(p), p))
        return out

    def lookup(self, query):
        """Repos matching a name, or parent/name on trailing path segments; one per path."""
        q = fwd(query).strip("/")
        if "/" in q:
            hits = [r for r in self.repos if ends_path("/" + r[1], "/" + q)]
        else:
            hits = [r for r in self.repos if same_path(r[0], q)]
        by_path = {}
        for h in hits:
            by_path[h[1].lower() if IS_WIN else h[1]] = h
        return list(by_path.values())

    def _resolve_alias(self, n, v):
        """(path, error) of an alias; a path value is expanded, a name is looked up."""
        if _IS_PATH.match(v):
            p = self._expand(v)
            return (p, None) if p else (None, f"alias '{n}' -> '{v}' needs DEV_DIR, which is not set.")
        hits = self.lookup(v)
        if not hits:
            return None, f"alias '{n}' -> '{v}': no project named '{v}' (try --refresh, or fix the Aliases table of the store AGENTS.md)."
        if len(hits) > 1:
            return None, f"alias '{n}' -> '{v}' is ambiguous; use parent/name:\n" + "\n".join(f"  {native(h[1])}" for h in hits)
        return hits[0][1], None

    def all(self):
        """(name, path) of every project; aliases that do not resolve are skipped."""
        seen, out = set(), []
        for name, p in [(n, p) for n, p, err in self.aliases if not err] + self.repos:
            key = f"{name}\t{p}".lower()
            if key not in seen:
                seen.add(key)
                out.append((name, p))
        out.sort(key=lambda r: (r[0].casefold(), r[0], r[1].casefold(), r[1]))
        return [(n, native(p)) for n, p in out]

    def resolve(self, name):
        """The folder of a project name; raises HomerepoError when unknown or ambiguous."""
        q = fwd(name).strip("/")
        for n, p, err in self.aliases:
            if same_path(n, q):
                if err:
                    raise HomerepoError(err)
                return native(p)
        hits = self.lookup(name)
        if not hits:
            raise HomerepoError(
                f"no project named '{name}' (try --refresh, add it to {self.config_path}, or register it "
                "with homerepo add)." + ("" if self.dev_dir else " DEV_DIR is not set, so no folder was scanned."))
        if len(hits) > 1:
            raise HomerepoError(f"'{name}' is ambiguous; use parent/name or an alias:\n"
                                + "\n".join(f"  {native(h[1])}" for h in hits))
        return native(hits[0][1])


def find_project(name, refresh=False):
    """Resolve a project name to its folder (raises HomerepoError). Used by other managers."""
    return Finder(refresh).resolve(name)


def table_projects():
    """(name, path) of every row of this host's HOMEREPO table whose folder exists. Used by other managers."""
    return [(name, native(p)) for name, p in Finder()._table_repos()]


def list_projects(refresh=False):
    """(name, path) of every project homerepo find knows."""
    return Finder(refresh).all()


def cmd_find(args):
    if args.list:
        for line in common.table(list_projects(args.refresh), ("NAME", "PATH"), PRETTY):
            say(line)
        return 0
    if not args.name:
        raise HomerepoError("usage: homerepo find <name> | --list [--refresh]")
    say(find_project(args.name, args.refresh))
    return 0


# ============================================================================
# homerepo list
# ============================================================================
def cmd_list(args):
    finder = Finder(store_agents=os.path.join(args.store, "AGENTS.md") if args.store else None)

    def aliases_of(path):
        return [n for n, p, err in finder.aliases if not err and same_path(p, _strip(path))]

    def github_of(path):
        """The GitHub cell of the table row for path, "" when there is none."""
        lines = finder._store_lines()
        header = table_index(lines)
        for i, cell in (table_cells(lines, header) if header >= 0 else []):
            if cell and same_path(_strip(finder._expand(cell) or ""), _strip(path)):
                cells = row_cells(lines[i])
                return cells[3] if len(cells) > 3 else ""
        return ""

    if args.project:
        # shortcut: a path is not checked against the table; any folder path is accepted.
        if _IS_PATH.match(args.project) or args.project.startswith("."):
            path = finder._expand(args.project)
            if not path:
                raise HomerepoError(f"'{args.project}' needs DEV_DIR, which is not set.")
            path = native(path)
        else:
            path = finder.resolve(args.project)
        if PRETTY:
            fields = [("name", os.path.basename(path)), ("path", path),
                      ("aliases", ", ".join(aliases_of(path)) or "-"), ("github", github_of(path) or "-")]
            for line in common.fields(fields):
                say(line)
            return 0
        say(path)
        for alias in aliases_of(path):
            say(alias)
        return 0
    lines = finder._store_lines()
    header = table_index(lines)
    if header < 0:
        return 0
    rows = []
    for i, cell in table_cells(lines, header):
        p = finder._expand(cell) if cell else None
        if not p:
            continue
        cells = row_cells(lines[i])
        row = [os.path.basename(p), native(p), (", " if PRETTY else ",").join(aliases_of(p)),
               cells[3] if len(cells) > 3 else ""]
        rows.append(row if os.path.exists(p) else row + [("(missing)", "red")])
    for line in common.table(rows, ("NAME", "PATH", "ALIASES", "GITHUB"), PRETTY):
        say(line)
    return 0


# ============================================================================
# homerepo link
# ============================================================================
def skeleton(user, host):
    return f"""# HOMEREPO: top view of all projects of {user} on {host}

This directory is the root for the dev projects of {user} on this machine. It is not a
Git repository; this file is a symlink into the private overlay repo
(`homerepo/{host}-{user}/`).

## Projects

| Path | What it is | Instructions | GitHub |
| --- | --- | --- | --- |
| `~/dotfiles` | Personal config and tooling for several machines (Windows, Linux, Raspberry Pi) | `~/dotfiles/AGENTS.md` | |

## Aliases

| Alias | Project |
| --- | --- |

Add a row when a project is created. Read a project's own `AGENTS.md` before
working in it; its rules win over this file.
"""


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _symlink(src, dst):
    try:
        os.symlink(src, dst)
    except OSError as e:
        hint = " (on Windows: turn on Developer Mode or use an elevated shell)" if IS_WIN else ""
        raise HomerepoError(f"cannot create the symlink {dst}: {e.strerror or e}{hint}") from None


def _link_target(path):
    """Where the symlink at path points, or None when path is not a symlink.

    On Windows a link made by mklink or New-Item reads back as \\\\?\\C:\\...; the
    prefix is dropped so it compares equal to a plain path."""
    if not os.path.islink(path):
        return None
    target = os.readlink(path)
    if IS_WIN:
        if target.startswith("\\\\?\\UNC\\"):
            target = "\\\\" + target[8:]
        elif target.startswith("\\\\?\\"):
            target = target[4:]
        target = os.path.normpath(target)
    return target


def default_target():
    if not IS_WIN:
        return os.path.join(home_dir(), "projects")
    dev = os.environ.get("DEV_DIR", "").strip()
    if not dev:
        raise HomerepoError("DEV_DIR is not set. Run `machine set` (~/dotfiles/bin/machine.cmd from PowerShell) "
                            "and restart your shell, or pass --target.")
    return dev


def link(target, host, user, init, dry_run):
    require_overlay()
    host = host_name() if host is None else host
    user = user_name() if user is None else user
    store = store_path(host, user)
    target = target or default_target()

    def would(text):
        act("would:", text)

    if not os.path.isdir(store):
        if not init:
            raise HomerepoError(f"no store at {store} (use --init to create it)")
        act("creating", f"store {store}")
        if dry_run:
            would(f"mkdir -p {store}")
        else:
            os.makedirs(store)
            _write(os.path.join(store, "AGENTS.md"), skeleton(user, host))
            _write(os.path.join(store, "CLAUDE.md"), "@AGENTS.md\n")

    if not os.path.isdir(target):
        raise HomerepoError(f"target {target} is not a directory")

    # Links into the overlay's stores or into the older stores in the dotfiles repo are managed.
    homerepo_prefixes = [os.path.join(overlay_dir(), "homerepo") + os.sep,
                         os.path.join(repo_dir(), "homerepo") + os.sep]
    for name in ("AGENTS.md", "CLAUDE.md"):
        src = os.path.join(store, name)
        dst = os.path.join(target, name)
        if not dry_run and not os.path.isfile(src):
            raise HomerepoError(f"missing {src}")
        current = _link_target(dst)
        if current is not None and same_path(current, src):
            act("ok", dst)
            continue
        if current is not None and any(starts_path(current, pre) for pre in homerepo_prefixes):
            act("relink", f"{dst} (was {current})")
            if dry_run:
                would(f"rm {dst}")
            else:
                os.remove(dst)
        elif os.path.lexists(dst):
            bak = f"{dst}.bak.{time.strftime('%Y%m%dT%H%M%S')}"
            n = 2
            while os.path.lexists(bak):
                bak = f"{dst}.bak.{time.strftime('%Y%m%dT%H%M%S')}-{n}"
                n += 1
            act("backup", f"{dst} -> {bak}")
            if dry_run:
                would(f"mv {dst} {bak}")
            else:
                shutil.move(dst, bak)
        act("link", f"{dst} -> {src}")
        if dry_run:
            would(f"ln -s {src} {dst}")
        else:
            _symlink(src, dst)
    return 0


def cmd_link(args):
    return link(args.target, args.host, args.user, args.init, args.dry_run)


# ============================================================================
# homerepo setup
# ============================================================================
def cmd_setup(args):
    require_overlay()
    folder = args.folder
    if not os.path.isdir(folder):
        act("mkdir", folder)
        if args.dry_run:
            act("would:", f"mkdir -p {folder}")
            act("would:", f"homerepo link --init --target {folder}")
            return 0
        os.makedirs(folder, exist_ok=True)
    link(folder, args.host, args.user, True, args.dry_run)
    say()
    say("next: run 'homerepo add' at the root of each project (or 'homerepo add --scan'),")
    say("      then commit the store in the private overlay repo.")
    return 0


# ============================================================================
# homerepo add
# ============================================================================
_PROSE_START = re.compile(r"^\s*[^\s#|`<>*@-]")
_BLOCK_START = re.compile(r"^\s*([#|><]|```|[-*+]\s|[0-9]+[.)]\s)")


def first_prose(path):
    """First prose paragraph of a file: its lines joined by spaces, no pipes, cut to 160 chars.

    It ends at a blank line or at a line that starts a block (heading, table, quote,
    fence, list item, HTML)."""
    if not os.path.isfile(path):
        return ""
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    parts = []
    for line in lines:
        if not parts:
            if _PROSE_START.match(line):
                parts.append(line.strip())
            continue
        if not line.strip() or _BLOCK_START.match(line):
            break
        parts.append(line.strip())
    return " ".join(parts).replace("|", "").rstrip()[:160]


def _git(store, *args, capture=True):
    """Run git in the store folder; `capture` keeps stdout and hides stderr."""
    return subprocess.run(["git", "-C", store, *args], text=True, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE if capture else None,
                          stderr=subprocess.DEVNULL if capture else None)


def sync_store(store, dry_run):
    """Bring the store's repo up to its upstream before the table is read, so the push that
    follows is not rejected. Fast-forward when only behind; rebase local commits (autostash)
    when diverged. No git repo, no upstream or a failed fetch: nothing to do (a note for the
    fetch). A failed fast-forward or rebase is undone and stops with HomerepoError."""
    if not os.path.isdir(store) or _git(store, "rev-parse", "--show-toplevel").returncode != 0:
        return
    up = _git(store, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    upstream = up.stdout.strip()
    if up.returncode != 0 or not upstream:
        return
    if dry_run:
        act("would:", f"pull {upstream}")
        return
    if _git(store, "fetch", "-q").returncode != 0:
        act("note", "fetch failed; working from the local table")
        return
    counts = _git(store, "rev-list", "--left-right", "--count", "HEAD...@{u}").stdout.split()
    ahead, behind = (int(n) for n in counts) if len(counts) == 2 else (0, 0)
    if behind == 0:
        return
    if ahead == 0:
        ok = _git(store, "merge", "-q", "--ff-only", "@{u}").returncode == 0
    else:
        ok = _git(store, "rebase", "-q", "--autostash", "@{u}").returncode == 0
        if not ok:
            _git(store, "rebase", "--abort")
    if not ok:
        top = _git(store, "rev-parse", "--show-toplevel").stdout.strip()
        raise HomerepoError(f"could not pull {upstream} into {top}; nothing changed "
                            f"(run git pull there, then rerun)")
    act("pull", f"{behind} commit(s) from {upstream}" + (f", {ahead} local rebased" if ahead else ""))


class Adder:
    always_final_eol = True   # add ends the file with a newline; Editor keeps the file's own end

    def __init__(self, store, dry_run):
        self.store = store
        self.dry_run = dry_run
        self.agents = os.path.join(store, "AGENTS.md")
        if not os.path.isfile(self.agents):
            raise HomerepoError(f"no store at {store} (run homerepo setup first)")
        with open(self.agents, encoding="utf-8", newline="") as f:
            text = f.read()
        self.eol = "\r\n" if "\r\n" in text else "\n"
        self.had_final_eol = text.endswith("\n")
        self.lines = text.replace("\r\n", "\n").split("\n")
        if self.lines and self.lines[-1] == "":
            self.lines.pop()
        self.header = table_index(self.lines)
        if self.header < 0:
            raise HomerepoError(f"no projects table in {self.agents} (header: | Path | What it is | Instructions | GitHub |)")
        self.home = fwd(_real(home_dir())).rstrip("/")
        dev = os.environ.get("DEV_DIR", "")
        self.dev = fwd(dev).rstrip("/") if dev else ""
        self.changed = False
        self.upgraded = False   # the table got its GitHub column in this run
        self.done = []   # "<verb> <portable path>" per row added or updated

    def portable(self, abs_path):
        """~/..., ${DEV_DIR}/... or the absolute path, with forward slashes."""
        p = fwd(abs_path).rstrip("/") or "/"
        if same_path(p, self.home):
            return "~"
        if starts_path(p, self.home + "/"):
            return "~" + p[len(self.home):]
        if self.dev and starts_path(p, self.dev + "/"):
            return "${DEV_DIR}" + p[len(self.dev):]
        return p

    def expand(self, cell):
        if cell == "~":
            return self.home
        if cell.startswith("~/"):
            return self.home + cell[1:]
        if cell.startswith("${DEV_DIR}/"):
            return self.dev + cell[10:] if self.dev else None
        return cell

    def find_row(self, abs_path):
        """Index in self.lines of the row for abs_path, or -1."""
        want = fwd(abs_path).rstrip("/")
        for i, cell in table_cells(self.lines, self.header):
            p = self.expand(cell)
            if p is not None and same_path(fwd(p).rstrip("/"), want):
                return i
        return -1

    def describe(self, abs_path):
        return first_prose(os.path.join(abs_path, "AGENTS.md")) or first_prose(os.path.join(abs_path, "README.md"))

    def register(self, folder, over):
        if not os.path.isdir(folder):
            raise HomerepoError(f"{folder} is not a directory")
        abs_path = _real(folder)
        port = self.portable(abs_path)
        n = self.find_row(abs_path)
        if n >= 0:
            gh = github_url(abs_path)
            cells = row_cells(self.lines[n])
            if gh != (cells[3] if len(cells) > 3 else ""):
                act("update", f"{port} github")
                self.done.append(f"update {port}")
                if not self.dry_run:
                    self.lines[n] = with_github(self.lines[n], gh)
                    self.changed = True
                else:
                    act("would:", f"set github of row {n + 1} to: {gh or '(none)'}")
            if not over:
                if gh == (cells[3] if len(cells) > 3 else ""):
                    act("ok", port)
                return
            over = over.replace("|", "")
            act("update", port)
            self.done.append(f"update {port}")
            if self.dry_run:
                act("would:", f"set description of row {n + 1} to: {over}")
                return
            c = self.lines[n].split("|")
            self.lines[n] = "|" + c[1] + "| " + over + " |" + "|".join(c[3:])
            self.changed = True
            return
        d = over.replace("|", "") if over else ""
        d = d or self.describe(abs_path)
        if not d:
            d = "TODO: describe"
            act("note", f"no description found for {port}; edit the row")
        if os.path.isfile(os.path.join(abs_path, "AGENTS.md")):
            instr = f"`{port}/AGENTS.md`"
        elif os.path.isfile(os.path.join(abs_path, "CLAUDE.md")):
            instr = f"`{port}/CLAUDE.md`"
        else:
            instr = "none"
        gh = github_url(abs_path)
        row = f"| `{port}` | {d} | {instr} |" + (f" {gh} |" if gh else " |")
        act("add", port)
        self.done.append(f"add {port}")
        if self.dry_run:
            act("would:", f"append {row}")
            return
        self.lines.insert(table_end(self.lines, self.header), row)
        self.changed = True

    def scan(self, yes):
        try:
            found = list_projects()
        except (OSError, ValueError, HomerepoError) as e:
            raise HomerepoError(f"homerepo find failed ({e}); no scan done") from None
        missing = 0
        for _, folder in found:
            if not os.path.isdir(folder):
                continue
            abs_path = _real(folder)
            if self.find_row(abs_path) >= 0:
                continue
            missing += 1
            if yes:
                self.register(abs_path, "")
            else:
                act("missing", f"{self.portable(abs_path)}  {self.describe(abs_path) or 'TODO: describe'}")
        if not yes:
            if missing == 0:
                act("scan:", "every known project is in the table")
            else:
                act("scan:", f"{missing} project(s) not in the table; rerun with --yes to add them")

    def upgrade(self):
        """Give an old 3-column projects table its GitHub column, filled for every row whose folder exists."""
        if "github" in self.lines[self.header].lower():
            return
        act("upgrade", "projects table: add GitHub column")
        self.upgraded = True
        if self.dry_run:
            return
        self.changed = True
        self.lines[self.header] = self.lines[self.header].rstrip() + " GitHub |"
        sep = self.lines[self.header + 1]
        self.lines[self.header + 1] = sep.rstrip() + " --- |" if sep.rstrip().endswith("|") else sep
        for i, cell in list(table_cells(self.lines, self.header)):
            p = self.expand(cell) if cell else None
            self.lines[i] = with_github(self.lines[i], github_url(p) if p and os.path.isdir(p) else "")

    def upgrade_msg(self):
        return f"chore(homerepo): add GitHub column to {os.path.basename(_real(self.store))}"

    def save(self):
        self.upgrade()
        if self.changed:
            text = self.eol.join(self.lines) + (self.eol if self.always_final_eol or self.had_final_eol else "")
            # Writing in place keeps a symlinked AGENTS.md intact.
            with open(self.agents, "w", encoding="utf-8", newline="") as f:
                f.write(text)

    def commit_push(self, commit):
        """Commit only the store's AGENTS.md, then push the branch. Returns the exit code."""
        if not self.done:
            return self.commit(commit, self.upgrade_msg()) if self.upgraded else 0
        name = os.path.basename(_real(self.store))
        body = ""
        if len(self.done) == 1:
            verb, what = self.done[0].split(" ", 1)
            msg = f"chore(homerepo): add {what} to {name}" if verb == "add" else f"chore(homerepo): update {what} in {name}"
        else:
            msg = f"chore(homerepo): add {len(self.done)} projects to {name}"
            body = "\n".join(f"- {d}" for d in self.done)
        return self.commit(commit, msg, body)

    def commit(self, commit, msg, body=""):
        """Commit the store's AGENTS.md with `msg`, then push the branch (shared by every writer)."""
        store = self.store
        if not commit:
            if self.changed:
                act("next", f"commit {store}")
            return 0

        def git(*args, capture=True):
            return _git(store, *args, capture=capture)

        if git("rev-parse", "--show-toplevel").returncode != 0:
            act("note", f"{store} is not in a git repo; not committed")
            return 0
        if self.dry_run:
            act("would:", f"commit {msg}")
            act("would:", "push")
            return 0
        if git("add", "--", "AGENTS.md", capture=False).returncode != 0:
            raise HomerepoError("git add failed; the table is changed but not committed")
        if not git("status", "--porcelain", "--", "AGENTS.md").stdout.strip():
            act("note", "nothing to commit")
            return 0
        msg_args = ["-m", msg] + (["-m", body] if body else [])
        if git("commit", "-q", *msg_args, "--", "AGENTS.md", capture=False).returncode != 0:
            raise HomerepoError("git commit failed; the table is changed but not committed")
        act("commit", msg)
        r = git("symbolic-ref", "-q", "--short", "HEAD")
        branch = r.stdout.strip()
        if r.returncode != 0 or not branch:
            act("note", "detached HEAD; not pushed")
            return 0
        if git("push", "-q", capture=False).returncode == 0:
            act("push", branch)
            return 0
        act("next", "git push")
        return 1


class Editor(Adder):
    """Alias, unalias and remove: edit rows of the two tables, text elsewhere is kept as is."""
    always_final_eol = False

    def __init__(self, store, dry_run):
        super().__init__(store, dry_run)
        self.finder = Finder(store_agents=self.agents)
        self.name = os.path.basename(_real(store))
        self.msg = self.body = ""

    def alias_row(self, alias):
        """Index of the Aliases row of `alias`, or -1."""
        header = table_index(self.lines, ALIAS_HEADER)
        if header < 0:
            return -1
        return next((i for i, cell in table_cells(self.lines, header) if same_path(cell, alias)), -1)

    def alias(self, alias, target):
        if not re.fullmatch(r"[^\s|`]+", alias):
            raise HomerepoError(f"'{alias}' is not an alias name (no spaces, | or ` allowed)")
        if re.search(r"[|`]", target):
            raise HomerepoError(f"'{target}' is not a project (no | or ` allowed)")
        if _IS_PATH.match(target):
            target = fwd(target)
        elif any(same_path(n, target) for n, _ in alias_rows(self.lines)):
            raise HomerepoError(f"'{target}' is an alias; an alias names a project, not another alias")
        path, err = self.finder._resolve_alias(alias, target)
        if err:
            raise HomerepoError(err)
        if not os.path.isdir(path):
            raise HomerepoError(f"alias '{alias}' -> '{target}': {native(path)} is not a folder")
        if self.finder.lookup(alias):
            act("warn", f"alias '{alias}' has the same name as a project")
        old = self.alias_row(alias)
        if old >= 0 and self.lines[old].split("|")[2].strip().replace("`", "") == target:
            act("ok", f"alias {alias} -> {target}")
            return
        act("update" if old >= 0 else "add", f"alias {alias} -> {target}")
        self.msg = f"chore(homerepo): alias {alias} -> {target} in {self.name}"
        self.changed = not self.dry_run
        row = f"| {alias} | `{target}` |"
        header = table_index(self.lines, ALIAS_HEADER)
        if old >= 0:
            self.lines[old] = row
        elif header >= 0:
            self.lines.insert(table_end(self.lines, header), row)
        else:
            at = table_end(self.lines, self.header)
            new = ["", "| Alias | Project |", "| --- | --- |", row]
            if at < len(self.lines) and self.lines[at].strip():
                new.append("")
            self.lines[at:at] = new

    def unalias(self, alias):
        header = table_index(self.lines, ALIAS_HEADER)
        rows = [i for i, cell in table_cells(self.lines, header) if same_path(cell, alias)] if header >= 0 else []
        if not rows:
            raise HomerepoError(f"no alias '{alias}' in {self.agents}")
        act("unalias", alias)
        self.msg = f"chore(homerepo): unalias {alias} in {self.name}"
        self.changed = not self.dry_run
        for i in reversed(rows):
            del self.lines[i]

    def remove(self, query):
        finder = self.finder
        rows = [(i, finder._expand(cell), cell) for i, cell in table_cells(self.lines, self.header) if cell]
        rows = [r for r in rows if r[1]]
        q = fwd(query).strip("/")
        want = None
        if _IS_PATH.match(query) or query.startswith("."):
            want = finder._expand(query)
            if not want:
                raise HomerepoError(f"'{query}' needs DEV_DIR, which is not set.")
        else:
            for n, p, err in finder.aliases:
                if same_path(n, q):
                    if err:
                        raise HomerepoError(err)
                    want = p
        hits = [r for r in rows if same_path(r[1], want)] if want else [r for r in rows if ends_path("/" + r[1], "/" + q)]
        if not hits:
            raise HomerepoError(f"no row for '{query}' in the projects table of {self.agents}")
        if len({r[1].lower() if IS_WIN else r[1] for r in hits}) > 1:
            raise HomerepoError(f"'{query}' is ambiguous; use parent/name, an alias or a path:\n"
                                + "\n".join(f"  {native(r[1])}" for r in hits))
        path, cell = hits[0][1], hits[0][2]
        header = table_index(self.lines, ALIAS_HEADER)
        names = [n for n, p, err in finder.aliases if not err and same_path(p, path)]
        gone = [(i, a) for i, a in table_cells(self.lines, header) if any(same_path(a, n) for n in names)] if header >= 0 else []
        act("remove", cell)
        for _, a in gone:
            act("unalias", a)
        self.msg = f"chore(homerepo): remove {cell} from {self.name}"
        self.body = "\n".join(f"- unalias {a}" for _, a in gone)
        self.changed = not self.dry_run
        for i in sorted([r[0] for r in hits] + [i for i, _ in gone], reverse=True):
            del self.lines[i]

    def finish(self, commit):
        self.save()
        if self.msg:
            return self.commit(commit, self.msg, self.body)
        return self.commit(commit, self.upgrade_msg()) if self.upgraded else 0


def cmd_add(args):
    if args.scan and (args.path or args.desc):
        print("homerepo add: --scan takes neither a path nor --desc", file=sys.stderr)
        return 2
    if args.yes and not args.scan:
        print("homerepo add: --yes only goes with --scan", file=sys.stderr)
        return 2
    if not args.store:
        require_overlay()
    store = args.store or default_store()
    if not args.no_commit:
        sync_store(store, args.dry_run)
    adder = Adder(store, args.dry_run)
    if args.scan:
        adder.scan(args.yes)
    else:
        adder.register(args.path or ".", args.desc or "")
    adder.save()
    return adder.commit_push(not args.no_commit)


def _editor(args):
    if not args.store:
        require_overlay()
    store = args.store or default_store()
    if not args.no_commit:
        sync_store(store, args.dry_run)
    return Editor(store, args.dry_run)


def cmd_alias(args):
    editor = _editor(args)
    editor.alias(args.alias, args.target)
    return editor.finish(not args.no_commit)


def cmd_unalias(args):
    editor = _editor(args)
    editor.unalias(args.alias)
    return editor.finish(not args.no_commit)


def cmd_remove(args):
    editor = _editor(args)
    editor.remove(args.project)
    return editor.finish(not args.no_commit)


# ============================================================================
# CLI
# ============================================================================
def _dry_run(parser):
    parser.add_argument("--dry-run", action="store_true", dest="dry_run",
                        help="print what would happen, change nothing")


def _store_options(parser):
    parser.add_argument("--store", help="store folder (default: <overlay>/homerepo/<hostname>-<user>)")
    parser.add_argument("--no-commit", action="store_true", dest="no_commit",
                        help="change the table only; leave the commit to you")
    _dry_run(parser)


def build_parser():
    raw = argparse.RawDescriptionHelpFormatter
    parser = argparse.ArgumentParser(allow_abbrev=False, prog="homerepo", formatter_class=raw,
                                     description="HOMEREPO, the per-device router of all projects.")
    sub = parser.add_subparsers(dest="command", required=True, metavar="{setup,link,add,find,list,alias,unalias,remove}")

    setup = sub.add_parser("setup", allow_abbrev=False, formatter_class=raw,
        help="make this device ready for HOMEREPO",
        description="Creates the projects folder if missing, creates this user's store and links\n"
                    "it into the folder (homerepo link --init), then says how to register\n"
                    "projects. Safe to run again.")
    setup.add_argument("folder", help="the device's HOMEREPO folder (any path; one per device)")
    setup.add_argument("--host", help="host part of the store name (passed to homerepo link)")
    setup.add_argument("--user", help="user part of the store name (passed to homerepo link)")
    _dry_run(setup)
    common.add_plain(setup)
    setup.set_defaults(func=cmd_setup)

    link_p = sub.add_parser("link", allow_abbrev=False, formatter_class=raw,
        help="link this user's store into its projects folder",
        description="Links AGENTS.md and CLAUDE.md of this user's store (<overlay>/homerepo/<hostname>-<user>/\n"
                    "in the private overlay repo) into its projects folder, so edits land there. An\n"
                    "existing file is moved to <name>.bak.<timestamp> first; a link that already\n"
                    "points at the store is left alone. On Windows, symlinks need Developer Mode\n"
                    "or an elevated shell.")
    link_p.add_argument("--target", help="projects folder to link into (default: ~/projects; Windows: %%DEV_DIR%%)")
    link_p.add_argument("--host", help="host part of the store name (default: this machine's name, lower-cased)")
    link_p.add_argument("--user", help="user part of the store name (default: the current user, lower-cased)")
    link_p.add_argument("--init", action="store_true",
                        help="create the store with a skeleton AGENTS.md/CLAUDE.md when missing")
    _dry_run(link_p)
    common.add_plain(link_p)
    link_p.set_defaults(func=cmd_link)

    add = sub.add_parser("add", allow_abbrev=False, formatter_class=raw,
        help="register a project in this device's HOMEREPO table",
        description="Registers a project in the projects table of this device's HOMEREPO store\n"
                    "(<overlay>/homerepo/<hostname>-<user>/AGENTS.md), then commits and pushes only\n"
                    "that file in the overlay repo. Run it at a project root, or pass a path.",
        epilog="examples:\n  homerepo add\n  homerepo add ~/some/project --desc \"What it is\"\n"
               "  homerepo add --scan\n  homerepo add --scan --yes\n  homerepo add --no-commit")
    add.add_argument("path", nargs="?", help="project folder (default: current directory)")
    add.add_argument("--desc", help="description for the row; wins over text found in the project, "
                                    "and updates the description of a row that already exists")
    add.add_argument("--store", help="store folder (default: <overlay>/homerepo/<hostname>-<user>)")
    add.add_argument("--scan", action="store_true", help="list projects known to homerepo find that are not in the table")
    add.add_argument("--yes", action="store_true", help="with --scan, add them")
    add.add_argument("--no-commit", action="store_true", dest="no_commit",
                     help="change the table only; leave the commit to you")
    _dry_run(add)
    common.add_plain(add)
    add.set_defaults(func=cmd_add)

    find = sub.add_parser("find", allow_abbrev=False, formatter_class=raw,
        help="resolve a project name to its folder",
        description="Resolves a project name (or parent/name, or an alias) to its folder: the git\n"
                    "repos under $DEV_DIR, the rows of this host's HOMEREPO table and the extra\n"
                    "folders of scripts/shared/projects.json; aliases are rows of the store's Aliases table.",
        epilog="examples:\n  homerepo find dotfiles\n  homerepo find B/alpha\n  homerepo find --list\n"
               "  homerepo find --refresh newrepo")
    find.add_argument("name", nargs="?", help="project name or parent/name")
    find.add_argument("--list", action="store_true", help="print every project name and path (tab-separated when piped or --plain)")
    find.add_argument("--refresh", action="store_true", help="rescan $DEV_DIR before answering")
    common.add_plain(find)
    find.set_defaults(func=cmd_find)

    list_p = sub.add_parser("list", allow_abbrev=False, formatter_class=raw,
        help="show this device's HOMEREPO table with its aliases",
        description="Prints one line per row of this device's HOMEREPO table: name, path and the aliases\n"
                    "that resolve to it; a row whose folder is gone ends with (missing). With a project\n"
                    "(name, alias, parent/name or path): its name, path and aliases. On a terminal the\n"
                    "output is aligned columns with a header; piped or with --plain it is tab-separated\n"
                    "(aliases joined by ','), and with a project: its path, then one alias per line.",
        epilog="examples:\n  homerepo list\n  homerepo list dotfiles")
    list_p.add_argument("project", nargs="?", help="name, alias, parent/name or path")
    list_p.add_argument("--store", help="store folder (default: <overlay>/homerepo/<hostname>-<user>)")
    common.add_plain(list_p)
    list_p.set_defaults(func=cmd_list)

    alias = sub.add_parser("alias", allow_abbrev=False, formatter_class=raw,
        help="add or update an alias in this device's Aliases table",
        description="Adds a row to the Aliases table of this device's HOMEREPO store, or updates the target\n"
                    "of an existing alias, then commits and pushes only that file in the overlay repo.\n"
                    "The target is a project name, parent/name or path; it must resolve and cannot be\n"
                    "another alias.",
        epilog="examples:\n  homerepo alias gps grill-plan-ship\n  homerepo alias notes ~/Documents/notes --dry-run")
    alias.add_argument("alias", help="the alias")
    alias.add_argument("target", help="project name, parent/name or path")
    _store_options(alias)
    common.add_plain(alias)
    alias.set_defaults(func=cmd_alias)

    unalias = sub.add_parser("unalias", allow_abbrev=False, formatter_class=raw,
        help="remove an alias from this device's Aliases table",
        description="Removes the row of an alias from the Aliases table, then commits and pushes only\n"
                    "the store's AGENTS.md in the overlay repo. An unknown alias exits 1.",
        epilog="example:\n  homerepo unalias gps")
    unalias.add_argument("alias", help="the alias")
    _store_options(unalias)
    common.add_plain(unalias)
    unalias.set_defaults(func=cmd_unalias)

    remove = sub.add_parser("remove", allow_abbrev=False, formatter_class=raw,
        help="remove a project and its aliases from this device's tables",
        description="Removes the row of a project from the projects table and every alias row that\n"
                    "resolves to that folder, then commits and pushes only the store's AGENTS.md in\n"
                    "the overlay repo. The folder itself is not touched. A project without a row exits 1.",
        epilog="examples:\n  homerepo remove dotfiles\n  homerepo remove ~/old/project --dry-run")
    remove.add_argument("project", help="name, alias, parent/name or path")
    _store_options(remove)
    common.add_plain(remove)
    remove.set_defaults(func=cmd_remove)
    return parser


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace", newline="\n")
    args = build_parser().parse_args(argv)
    global PRETTY
    PRETTY = common.is_pretty(args.plain)
    try:
        return args.func(args)
    except HomerepoError as e:
        print(f"homerepo {args.command}: {e}", file=sys.stderr, flush=True)
        return 1
