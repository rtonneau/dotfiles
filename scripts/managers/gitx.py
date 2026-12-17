"""Manager "gitx": Git helpers: branch cleanup, quick commit and push, pull requests, gps release.

Usage:
  gitx clean [<project>] [--dry-run] [--force] [--skip-tags] [--remote <name>]
             [--main-branch <name>] [--confirm]
  gitx push [<message>] [--dry-run] [--remote <name>]
  gitx pr open [<project>] [--branch <name>]
               [--commit <message> | --skip-uncommitted] [--title <text>]
               [--body <text>] [--base <branch>] [--draft] [--remote <name>]
               [--dry-run]
  gitx pr list [<project> | --all] [--plain]
  gitx pr status [<project>] [--watch]
  gitx release [<project>] [--version X.Y.Z] [--push] [--publish]
               [--approve-post-bump] [--json] [--dry-run]

gitx clean: make local branches and tags match the remote after PRs are
merged on GitHub (ported from git-clean / git-clean.ps1).

1. Fetches from the remote and prunes stale remote-tracking refs.
2. Fast-forwards every local branch that still exists on the remote.
   Branches that are ahead are reported, never changed. When the checked-out
   branch has diverged, a run in a terminal lists its local commits and asks
   whether to rebase it (Enter skips; --force does not answer). The rebase
   sets uncommitted edits aside, keeps merge commits and is aborted if it
   stops. Other diverged branches are only reported. Nothing is pushed.
3. Makes local tags match the remote: deletes tags the remote doesn't have
   and fetches tags the remote has that are missing locally.
4. Deletes local branches whose remote branch was deleted, but only when
   every commit on them was pushed. Branches with unpushed (or unverifiable)
   commits are skipped unless --force is given.
   A linked worktree that has such a branch checked out is removed first
   (whatever the push check says: the branch keeps any unpushed commits),
   unless it has uncommitted or untracked changes, is locked, is the main
   worktree or is the one gitx clean runs from. Stale entries for worktree
   folders deleted by hand are pruned.

The plan is built from read-only queries before anything changes, so
--dry-run shows exactly what would happen. --confirm asks before each
command. Local branches that were never pushed (no upstream on the remote)
are never touched.

The "were all commits pushed?" check relies on the origin/<branch> refs that
still exist BEFORE pruning. If something else prunes them first (a plain
'git fetch --prune', or fetch.prune=true in your git config), squash-merged
branches can no longer be verified and are skipped unless --force is given.

<project> is a project name (see homerepo find), such as dotfiles; default: the
current folder. Test hook: GITX_ASSUME_TTY=1 lets the rebase question be
answered through a pipe.

gitx push: stage everything, commit and push the current branch in one step
(ported from git-push-quick / git-push-quick.ps1). For small changes pushed
straight to main.

1. git add -A (tracked changes and new files; .gitignore is respected).
2. git commit -m <message>, if anything is staged.
3. git push. A branch with no upstream is pushed with -u <remote>.

It works on the branch you are on and never switches or creates branches. On
a detached HEAD it stops. Nothing to commit but unpushed commits: it only
pushes. Nothing at all: it says so and exits 0.

gitx pr: GitHub pull requests from the command line. Needs the GitHub CLI
(gh, https://cli.github.com), signed in with gh auth login. It never merges,
edits or closes a pull request.

gitx pr open: push the current branch and open its pull request.

1. Checks first, and changes nothing when one fails: gh works here, HEAD is
   not detached, and there are commits (or changes to commit) to propose.
2. On the default branch it needs --branch <name>, which creates that branch
   from the current state. Commits of the local default branch that were
   never pushed stay on it too; it says so.
3. Uncommitted changes: a run in a terminal lists them and asks whether to
   commit them all, skip them or cancel (Enter cancels). Without a terminal it
   stops. --commit <message> (stage and commit everything) and
   --skip-uncommitted (leave them out) answer in advance.
4. git push -u <remote> <branch>, never with force. The remote is --remote,
   else the one the branch already follows, else origin.
5. If the branch has an open pull request, prints its URL and leaves its
   text alone. Else gh pr create --fill: the title and body come from the
   commits; --title and --body replace them. --base: the branch to merge
   into (default: the repo's default branch). --draft: as a draft.
If step 5 fails the branch stays pushed; run the command again.

gitx pr list: one line per open pull request (at most 100 per repo): number,
title, branch, state (draft, approved, ...), checks, URL. --all: those of
every project of the HOMEREPO table that is on GitHub, each repo once, with
the project first. A project that fails is reported and skipped, and the exit
code is 1. --plain: tab-separated, as when piped.

gitx pr status: the pull request of the current branch: state, whether it can
be merged, review, each check with its result, URL. It exits 0 whatever the
checks say, 1 when the branch has no pull request. --watch waits until no
check is pending and exits 1 if one failed or was cancelled. Test hook:
GITX_POLL_SECONDS sets the seconds between two looks (default 10).

gitx release: run the release action of the grill-plan-ship (gps) plugin
from the command line, the same release.js that /gps release runs. It is a
thin pass-through: it asks nothing and checks no flag combination;
release.js does (clean tree, base branch up to date, ...).

1. Finds release.js (skills/gps/scripts/release.js of the installed plugin):
   the installPath of grill-plan-ship@grill-plan-ship in Claude's
   installed_plugins.json (CLAUDE_CONFIG_DIR, default ~/.claude, then
   plugins/), else the highest version folder of Codex's cache
   (CODEX_HOME, default ~/.codex, then
   plugins/cache/grill-plan-ship/grill-plan-ship/<version>/). Neither: [FAIL]
   with the hint "ai plugins install gps", exit 1.
2. Runs node <release.js> <flags> in the project folder and exits with its
   exit code. The flags are forwarded as given:
     (none)               prints the suggested version and Candidates; changes nothing
     --version X.Y.Z      cuts the version: CHANGELOG, version files, commit, tag
     --push               pushes the commit and tag, creates the GitHub Release by policy
     --publish            cuts (the suggested version, or --version) and pushes
     --approve-post-bump  approves the post-bump commands release.js listed
     --json               one JSON object instead of text
   --dry-run prints the command it would run, then runs only the read-only
   preview (no action flag; --json kept).

<project> is a project name (see homerepo find); default: the current folder.

Exit codes: 0 ok, 1 a git command or check failed, 2 bad usage or refused.
gitx release exits with release.js's code (1 failed, 2 usage), or 1 when
release.js or node can't be found or started.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import json
import re

import homerepo
from common import (CommandRefused, add_dry_run, add_plain, can_prompt, is_pretty, paint, program_argv,
                    table, tag, which)
DEFAULT_MESSAGE = "chore: quick update"
SEP = "\x1f"  # ASCII unit separator: can't appear in ref names

_COLORS = {"Cyan": "36", "Yellow": "1;33", "DarkYellow": "33", "Red": "31",
           "DarkGray": "90", "Magenta": "35"}


# ============================================================================
# Output and git helpers
# ============================================================================
def _use_color():
    return sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def say(text, color="Gray", err=False):
    stream = sys.stderr if err else sys.stdout
    code = _COLORS.get(color)
    if code and _use_color():
        text = f"\033[{code}m{text}\033[0m"
    print(text, file=stream, flush=True)


def write_step(text):
    print(flush=True)
    say(f"==> {text}", "Cyan")


def write_info(text, color="Gray"):
    say(f"    {text}", color)


def fail(text):
    say(text, "Red", err=True)
    raise SystemExit(1)


def short(sha):
    return (sha or "")[:7]


def _git(args, **kw):
    return subprocess.run(["git", *args], text=True, encoding="utf-8", errors="replace", **kw)


def git_q(*args):
    """Read-only git query: returns stdout without the trailing newline; aborts on failure."""
    r = _git(args, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL)
    if r.returncode != 0:
        fail(f"git {' '.join(args)} failed (exit {r.returncode}).")
    return r.stdout.rstrip("\n")


def git_t(*args):
    """Read-only yes/no git check (exit code 0 = true)."""
    r = _git(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    return r.returncode == 0


def lines(text):
    return [ln for ln in text.split("\n") if ln]


def _norm(path):
    return os.path.normcase(os.path.normpath(path)) if path else ""


def enter_project(name, command="clean"):
    """cd into the folder of a project name (homerepo find); exit 1 when it can't."""
    try:
        path = homerepo.find_project(name)
    except (homerepo.HomerepoError, OSError, ValueError) as e:
        fail(f"gitx {command}: {e}")
    try:
        os.chdir(path)
    except OSError as e:
        fail(f"gitx {command}: cannot enter {path}: {e.strerror or e}")


# ============================================================================
# gitx clean
# ============================================================================
class Cleaner:
    def __init__(self, args):
        self.dry_run = args.dry_run
        self.force = args.force
        self.skip_tags = args.skip_tags
        self.confirm = args.confirm
        self.remote = args.remote
        self.main_branch = args.main_branch or ""
        self.current = ""
        self.other_worktrees = []

    # ---- helpers ----------------------------------------------------------
    def run_git(self, *args, allow_failure=False):
        """Mutating git command: printed in dry-run, confirmed with --confirm, run otherwise.
        Returns True if it ran (or would run), False if skipped or failed."""
        cmd = "git " + " ".join(args)
        if self.dry_run:
            write_info(f"[dry-run] would run: {cmd}", "Yellow")
            return True
        if self.confirm:
            print(f"    Run: {cmd} ? [y/N] ", end="", flush=True)
            answer = sys.stdin.readline().strip()
            if answer not in ("y", "Y", "yes", "Yes", "YES"):
                write_info(f"skipped: {cmd}", "DarkYellow")
                return False
        write_info(f"> {cmd}", "DarkGray")
        r = _git(args)
        if r.returncode != 0:
            if allow_failure:
                write_info(f"failed: {cmd}", "Red")
                return False
            fail(f"Command failed: {cmd}")
        return True

    def will_delete(self, status):
        return status == "safe" or (self.force and status in ("unpushed", "unverifiable"))

    @staticmethod
    def can_ask():
        return os.environ.get("GITX_ASSUME_TTY") == "1" or sys.stdin.isatty()

    @staticmethod
    def rebase_in_progress():
        for d in ("rebase-merge", "rebase-apply"):
            if os.path.isdir(git_q("rev-parse", "--git-path", d)):
                return True
        return False

    # ---- plan (read-only) ---------------------------------------------------
    def read_remote(self):
        write_step(f"Querying '{self.remote}' (read-only)")
        self.remote_heads = {}
        for ln in lines(git_q("ls-remote", "--heads", self.remote)):
            sha, _, ref = ln.partition("\t")
            if ref.startswith("refs/heads/"):
                self.remote_heads[ref[len("refs/heads/"):]] = sha
        write_info(f"{len(self.remote_heads)} branch(es) on {self.remote}.")

        self.remote_tags = {}
        if not self.skip_tags:
            for ln in lines(git_q("ls-remote", "--tags", self.remote)):
                sha, _, ref = ln.partition("\t")
                if ref.startswith("refs/tags/") and not ref.endswith("^{}"):
                    self.remote_tags[ref[len("refs/tags/"):]] = sha
            write_info(f"{len(self.remote_tags)} tag(s) on {self.remote}.")

        if not self.main_branch:
            for ln in lines(git_q("ls-remote", "--symref", self.remote, "HEAD")):
                if ln.startswith("ref: refs/heads/") and ln.endswith("\tHEAD"):
                    self.main_branch = ln[len("ref: refs/heads/"):-len("\tHEAD")]
                    break
            if not self.main_branch:
                fail("Could not detect the default branch; pass --main-branch.")
        write_info(f"Default branch: {self.main_branch}")

    def read_worktrees(self):
        """worktrees: branch -> (path, kind) for every worktree other than the one gitx runs from.
        kind: main | locked | linked. Entries whose folder is gone are left out: step 1 prunes them."""
        self.toplevel = git_q("rev-parse", "--show-toplevel")
        self.worktrees = {}
        self.prunable_wts = []
        self.current_is_main = True
        first = True
        for block in git_q("worktree", "list", "--porcelain").split("\n\n"):
            wt_path = wt_branch = ""
            locked = prunable = False
            for ln in block.split("\n"):
                if ln.startswith("worktree "):
                    wt_path = ln[len("worktree "):]
                elif ln.startswith("branch refs/heads/"):
                    wt_branch = ln[len("branch refs/heads/"):]
                elif ln == "locked" or ln.startswith("locked "):
                    locked = True
                elif ln == "prunable" or ln.startswith("prunable "):
                    prunable = True
            if not wt_path:
                continue
            top = ""
            if os.path.isdir(wt_path):
                r = _git(["-C", wt_path, "rev-parse", "--show-toplevel"], stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
                top = r.stdout.strip() if r.returncode == 0 else ""
            same = _norm(top) == _norm(self.toplevel)
            kind = "linked"
            if first:
                kind = "main"
                if not same:
                    self.current_is_main = False
            elif locked:
                kind = "locked"
            elif prunable or not top:
                kind = ""
                self.prunable_wts.append(wt_path)
            if kind and wt_branch and not same:
                self.worktrees[wt_branch] = (wt_path, kind)
            first = False
        self.other_worktrees = list(self.worktrees)

    def classify_branches(self):
        """live: [(name, sha, rname)], gone: [(name, sha, rname, status, reason)], no_upstream: [name]."""
        self.live, gone, self.no_upstream = [], [], []
        fmt = "--format=%(refname:lstrip=2)%1f%(objectname)%1f%(upstream:remotename)%1f%(upstream:remoteref)"
        for ln in lines(git_q("for-each-ref", fmt, "refs/heads")):
            name, sha, up_remote, up_ref = (ln.split(SEP) + ["", "", "", ""])[:4]
            rname = up_ref[len("refs/heads/"):] if up_ref.startswith("refs/heads/") else up_ref
            if name == self.main_branch:
                self.live.append((name, sha, self.main_branch))
            elif up_remote != self.remote:
                self.no_upstream.append(name)
            elif rname in self.remote_heads:
                self.live.append((name, sha, rname))
            else:
                gone.append((name, sha, rname))

        # For gone branches: were all their commits pushed? Must run BEFORE pruning, while
        # refs/remotes/<remote>/<branch> still exists locally. A gone branch checked out in a
        # clean linked worktree: that worktree is removed first (wt_remove: name -> path), then
        # the branch follows the usual rules. Any other worktree keeps its branch ('worktree').
        self.gone, self.wt_remove = [], {}
        for name, sha, rname in gone:
            tracking = f"refs/remotes/{self.remote}/{rname}"
            status = reason = ""
            if name in self.worktrees:
                wt_p, kind = self.worktrees[name]
                if kind == "main":
                    status, reason = "worktree", f"checked out in the main worktree {wt_p}"
                elif kind == "locked":
                    status, reason = "worktree", f"checked out in locked worktree {wt_p}"
                else:
                    r = _git(["-C", wt_p, "status", "--porcelain", "--untracked-files=normal"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
                    if r.returncode != 0:
                        status = "worktree"
                        reason = f"checked out in worktree {wt_p}, whose status can't be read"
                    elif r.stdout.strip():
                        status = "worktree"
                        reason = f"checked out in worktree {wt_p}, which has uncommitted or untracked changes"
                    else:
                        self.wt_remove[name] = wt_p
            elif name == self.current and not self.current_is_main:
                status = "worktree"
                reason = "checked out in this linked worktree; run gitx clean from the main worktree to remove it"
            if status:
                pass
            elif git_t("rev-parse", "--verify", "--quiet", tracking):
                if git_t("merge-base", "--is-ancestor", sha, tracking):
                    status, reason = "safe", f"all commits were pushed to {self.remote}/{rname}"
                else:
                    status, reason = "unpushed", f"has commits that were never pushed to {self.remote}/{rname}"
            elif git_q("for-each-ref", "--contains", sha, f"refs/remotes/{self.remote}"):
                status, reason = "safe", f"tip is contained in a branch on {self.remote}"
            else:
                status = "unverifiable"
                reason = (f"{self.remote}/{rname} was already pruned, so pushed commits can't be "
                          "verified (normal for squash merges)")
            self.gone.append((name, sha, rname, status, reason))

    def read_stale_and_tags(self):
        # Remote-tracking refs that 'fetch --prune' will remove
        self.stale = []
        for ref in lines(git_q("for-each-ref", "--format=%(refname:lstrip=2)", f"refs/remotes/{self.remote}")):
            short_ref = ref[len(self.remote) + 1:] if ref.startswith(self.remote + "/") else ref
            if short_ref in ("HEAD", self.remote):
                continue
            if short_ref not in self.remote_heads:
                self.stale.append(ref)

        self.local_tags = {}
        if not self.skip_tags:
            for ln in lines(git_q("for-each-ref", "--format=%(refname:lstrip=2)%1f%(objectname)", "refs/tags")):
                t, _, sha = ln.partition(SEP)
                self.local_tags[t] = sha
        self.tags_to_delete = sorted(t for t in self.local_tags if t not in self.remote_tags)
        self.tags_missing = sorted(t for t in self.remote_tags if t not in self.local_tags)
        self.tags_differ = sorted(t for t, sha in self.local_tags.items()
                                  if t in self.remote_tags and self.remote_tags[t] != sha)

    # ---- steps --------------------------------------------------------------
    def step_fetch(self):
        write_step(f"Fetch from '{self.remote}' and prune stale remote-tracking refs")
        if self.stale:
            for ref in self.stale:
                write_info(f"will prune: {ref}")
        else:
            write_info("No stale remote-tracking refs.")
        self.run_git("fetch", "--prune", self.remote)
        if self.prunable_wts:
            for p in self.prunable_wts:
                write_info(f"will prune worktree entry (folder is gone): {p}")
            self.run_git("worktree", "prune", allow_failure=True)

    def step_leave_current(self):
        current_status = ""
        for name, _, _, status, _ in self.gone:
            if name and name == self.current:
                current_status = status
                break
        if current_status and self.will_delete(current_status):
            write_step(f"You are on '{self.current}', which will be deleted: switch to '{self.main_branch}'")
            if self.dirty:
                write_info("Working tree has uncommitted changes; cannot switch safely.", "Red")
                write_info("Commit or stash them, then re-run.", "Red")
                if not self.dry_run:
                    raise SystemExit(1)
                write_info("(A real run would stop here.)", "Yellow")
            if self.run_git("switch", self.main_branch):
                self.current = self.main_branch

    def resolve_diverged(self, label, name, remote_sha, rname):
        """Offers to rebase the checked-out branch. Returns True only when it was rebased."""
        left = f"{label} diverged from {self.remote}; left as is"
        if name != self.current:
            if name in self.other_worktrees:
                write_info(f"{left} (run gitx clean in its worktree to rebase it)", "DarkYellow")
            else:
                write_info(f"{left} (switch to {name} and re-run to rebase it)", "DarkYellow")
            return False
        if not self.dry_run and not self.can_ask():
            write_info(left, "DarkYellow")
            return False

        n_local = int(git_q("rev-list", "--count", f"{remote_sha}..HEAD"))
        n_remote = git_q("rev-list", "--count", f"HEAD..{remote_sha}")
        write_info(f"{label} diverged ({n_local} local commit(s), {n_remote} on {self.remote})", "DarkYellow")
        for c in lines(git_q("log", "--max-count=20", "--no-decorate", "--format=%h %s", f"{remote_sha}..HEAD")):
            write_info(f"  {c}")
        if n_local > 20:
            write_info(f"  ... and {n_local - 20} more")
        if self.dry_run:
            write_info(f"{label} a real run asks whether to rebase onto {self.remote}/{rname}", "Yellow")
            return False

        print(f"    Rebase onto {self.remote}/{rname}? [r]ebase / [S]kip: ", end="", flush=True)
        answer = sys.stdin.readline().strip()
        # End the prompt line when the answer didn't come from the keyboard.
        if not sys.stdin.isatty():
            print(flush=True)
        if answer.lower() not in ("r", "rebase"):
            write_info(left, "DarkYellow")
            return False

        # updateRefs=false: a rebase must not move any other branch.
        ran = self.run_git("-c", "rebase.updateRefs=false", "rebase", "--autostash", "--rebase-merges",
                           remote_sha, allow_failure=True)
        if self.rebase_in_progress():
            if not self.run_git("rebase", "--abort", allow_failure=True) or self.rebase_in_progress():
                fail("The rebase is still in progress. Run 'git rebase --abort' to undo it.")
            write_info(f"{label} rebase stopped (see git's message above); aborted, branch left as it was", "Red")
            return False
        if not ran:
            write_info(f"{label} rebase did not run; left as is", "DarkYellow")
            return False

        n_local = git_q("rev-list", "--count", f"{remote_sha}..HEAD")
        write_info(f"{label} rebased; {n_local} commit(s) ahead of {self.remote}/{rname} (not pushed)")
        # git exits 0 when only restoring the autostash conflicts.
        conflicts = lines(git_q("diff", "--name-only", "--diff-filter=U"))
        if conflicts:
            write_info(f"{label} rebased, but restoring your uncommitted edits conflicted in:", "Red")
            for f in conflicts:
                write_info(f"  {f}", "Red")
            write_info("Your edits are still saved in 'git stash list'. "
                       "Resolve these files, then drop that stash entry.", "Red")
        return True

    def step_sync(self):
        self.still_diverged = []
        write_step(f"Sync local branches that still exist on '{self.remote}'")
        for name, sha, rname in self.live:
            label = f"{name} -> {self.remote}/{rname}:"
            remote_sha = self.remote_heads.get(rname)
            if remote_sha is None:
                write_info(f"{label} not on {self.remote}; skipped", "DarkYellow")
                continue
            if sha == remote_sha:
                write_info(f"{label} up to date")
                continue
            if not git_t("cat-file", "-e", f"{remote_sha}^{{commit}}"):
                # Only possible in dry-run: the new commits haven't been fetched yet.
                write_info(f"{label} {self.remote} has new commits ({short(sha)} -> {short(remote_sha)}); "
                           "a real run fast-forwards if the local branch has no commits of its own", "Yellow")
                continue
            if git_t("merge-base", "--is-ancestor", sha, remote_sha):
                n = git_q("rev-list", "--count", f"{sha}..{remote_sha}")
                if name in self.other_worktrees:
                    write_info(f"{label} behind by {n}, but checked out in another worktree; skipped", "DarkYellow")
                    continue
                write_info(f"{label} behind by {n}, fast-forward {short(sha)} -> {short(remote_sha)}")
                if name == self.current:
                    self.run_git("merge", "--ff-only", remote_sha, allow_failure=True)
                else:
                    # update-ref with the old value: fails safely if the branch moved meanwhile
                    self.run_git("update-ref", f"refs/heads/{name}", remote_sha, sha, allow_failure=True)
            elif git_t("merge-base", "--is-ancestor", remote_sha, sha):
                n = git_q("rev-list", "--count", f"{remote_sha}..{sha}")
                write_info(f"{label} {n} unpushed commit(s); left as is (push them if wanted)", "DarkYellow")
            elif not self.resolve_diverged(label, name, remote_sha, rname):
                self.still_diverged.append(name)

    def step_tags(self):
        self.deleted_tags = []
        if self.skip_tags:
            return
        write_step(f"Make local tags match '{self.remote}'")
        if not (self.tags_to_delete or self.tags_missing or self.tags_differ):
            write_info("Tags already match.")

        for t in self.tags_to_delete:
            write_info(f"delete local-only tag: {t} [{short(self.local_tags.get(t))}]")
            if self.run_git("tag", "-d", t, allow_failure=True):
                self.deleted_tags.append(t)

        # The fetch in step 1 auto-follows some tags; only fetch what is still missing.
        missing = self.tags_missing
        if not self.dry_run:
            missing = [t for t in missing if not git_t("rev-parse", "--verify", "--quiet", f"refs/tags/{t}")]
        if missing:
            specs = []
            for t in missing:
                write_info(f"fetch missing tag: {t}")
                specs.append(f"refs/tags/{t}:refs/tags/{t}")
            self.run_git("fetch", self.remote, *specs, allow_failure=True)

        for t in self.tags_differ:
            lsha, rsha = self.local_tags[t], self.remote_tags[t]
            if self.force:
                write_info(f"overwrite tag {t} [{short(lsha)} -> {short(rsha)}]", "DarkYellow")
                self.run_git("fetch", self.remote, f"+refs/tags/{t}:refs/tags/{t}", allow_failure=True)
            else:
                write_info(f"tag {t} differs from {self.remote} [{short(lsha)} vs {short(rsha)}]; "
                           "left as is (use --force to overwrite)", "DarkYellow")

    def step_worktrees(self):
        write_step(f"Remove worktrees whose branch no longer exists on '{self.remote}'")
        self.wt_removed = {}
        if not self.wt_remove:
            write_info("No worktrees to remove.")
        for name, p in self.wt_remove.items():
            write_info(f"{p}  [{name}]")
            if self.run_git("worktree", "remove", p, allow_failure=True):
                self.wt_removed[name] = p

    def step_branches(self):
        write_step(f"Delete local branches whose remote branch no longer exists on '{self.remote}'")
        self.deleted, self.skipped = [], []
        if not self.gone:
            write_info("Nothing to delete.")
        for name, sha, _, status, reason in self.gone:
            if name in self.wt_remove and name not in self.wt_removed:
                status = "worktree"
                reason = f"worktree {self.wt_remove[name]} was not removed"
            r = _git(["log", "-1", "--format=%s", sha], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                     stdin=subprocess.DEVNULL)
            line = f"{name}  [{short(sha)}]  {r.stdout.strip()}"
            if self.will_delete(status):
                write_info(line, "Gray" if status == "safe" else "Magenta")
                write_info(f"  ({reason})", "DarkGray")
                if self.run_git("branch", "-D", name, allow_failure=True):
                    self.deleted.append((name, sha))
            else:
                write_info(f"SKIP {line}", "DarkYellow")
                hint = "" if status == "worktree" else "; use --force to delete anyway"
                write_info(f"  ({reason}{hint})", "DarkYellow")
                self.skipped.append(name)

    def summary(self):
        write_step("Summary")
        n_deleted, n_tags, n_wt = len(self.deleted), len(self.deleted_tags), len(self.wt_removed)
        write_info(f"Worktrees removed: {n_wt}")
        write_info(f"Branches deleted : {n_deleted}")
        write_info(f"Branches skipped : {len(self.skipped)}")
        if self.no_upstream:
            write_info(f"Not touched      : {len(self.no_upstream)} branch(es) with no upstream on "
                       f"{self.remote} (never pushed?):")
            for name in self.no_upstream:
                write_info(f"                   {name}")
        if not self.skip_tags:
            write_info(f"Tags deleted     : {n_tags}")
        if self.still_diverged:
            write_info(f"Still diverged   : {len(self.still_diverged)} branch(es):", "DarkYellow")
            for name in self.still_diverged:
                write_info(f"                   {name}", "DarkYellow")

        if n_deleted or n_tags or n_wt:
            print(flush=True)
            write_info("To restore (works until git garbage-collects, typically 2+ weeks):", "DarkGray")
            for name, sha in self.deleted:
                write_info(f"  git branch {name} {sha}", "DarkGray")
            for name, p in self.wt_removed.items():
                write_info(f'  git worktree add "{p}" {name}', "DarkGray")
            for t in self.deleted_tags:
                write_info(f"  git tag {t} {self.local_tags.get(t, '')}", "DarkGray")
        if self.dry_run:
            print(flush=True)
            say("Dry run complete. Re-run without --dry-run to apply.", "Yellow")

    def run(self):
        if self.dry_run:
            say("DRY RUN - nothing will be changed.", "Yellow")
        git_q("rev-parse", "--is-inside-work-tree")
        git_q("remote", "get-url", self.remote)
        self.read_remote()
        self.current = git_q("branch", "--show-current")
        self.dirty = bool(git_q("status", "--porcelain"))
        self.read_worktrees()
        self.classify_branches()
        self.read_stale_and_tags()
        self.step_fetch()
        self.step_leave_current()
        self.step_sync()
        self.step_tags()
        self.step_worktrees()
        self.step_branches()
        self.summary()
        return 0


def cmd_clean(args):
    if args.project:
        enter_project(args.project)
    return Cleaner(args).run()


# ============================================================================
# gitx push
# ============================================================================
def cmd_push(args):
    dry_run = args.dry_run
    message = args.message or DEFAULT_MESSAGE

    def stop(text):
        print(text, file=sys.stderr, flush=True)
        raise SystemExit(1)

    def run(*git_args):
        """Mutating git command: printed in dry-run, executed otherwise."""
        if dry_run:
            print("[dry-run] git " + " ".join(git_args), flush=True)
            return
        print("git " + " ".join(git_args), flush=True)
        if _git(git_args).returncode != 0:
            stop(f"git {' '.join(git_args)} failed.")

    if not git_t("rev-parse", "--is-inside-work-tree"):
        stop("Not inside a git repository.")
    r = _git(["symbolic-ref", "--short", "-q", "HEAD"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    branch = r.stdout.strip()
    if r.returncode != 0 or not branch:
        stop("Detached HEAD: check out a branch first.")

    run("add", "-A")

    # In dry-run nothing was staged, so look at the working tree instead.
    if dry_run:
        dirty = bool(git_q("status", "--porcelain"))
    else:
        dirty = not git_t("diff", "--cached", "--quiet")

    if dirty:
        run("commit", "-m", message)
    else:
        print("Nothing to commit.", flush=True)

    if git_t("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"):
        # Upstream known: skip the push when nothing is ahead (unless we just committed).
        r = _git(["rev-list", "--count", "@{u}..HEAD"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        ahead = int(r.stdout.strip() or 0) if r.returncode == 0 else 0
        if not dirty and ahead == 0:
            print("Nothing to push.", flush=True)
            return 0
        run("push")
    else:
        run("push", "-u", args.remote, branch)
    return 0


# ============================================================================
# gitx pr
# ============================================================================
class GhError(Exception):
    """gh is missing, could not run or exited with an error; the text is for the user."""


def gh(*args, cwd=None):
    """Run gh without prompts and return its stdout; raises GhError."""
    if not which("gh"):
        raise GhError("gh not found on PATH; gitx pr needs the GitHub CLI (https://cli.github.com)")
    try:
        r = subprocess.run(program_argv("gh", list(args)), cwd=cwd, text=True, encoding="utf-8",
                           errors="replace", stdin=subprocess.DEVNULL, capture_output=True,
                           env={**os.environ, "GH_PROMPT_DISABLED": "1"})
    except (OSError, CommandRefused) as e:
        raise GhError(f"cannot run gh {' '.join(args[:2])}: {e}") from e
    if r.returncode != 0:
        raise GhError(r.stderr.strip() or f"gh {' '.join(args[:2])} failed (exit {r.returncode}).")
    return r.stdout


def gh_json(*args, cwd=None):
    out = gh(*args, cwd=cwd)
    try:
        return json.loads(out)
    except ValueError as e:
        raise GhError(f"gh {' '.join(args[:2])} did not print JSON") from e


def current_pr(fields):
    """The pull request of the checked-out branch (a dict of fields), or None when it has none."""
    try:
        return gh_json("pr", "view", "--json", fields)
    except GhError as e:
        if "no pull requests found" in str(e).lower():
            return None
        raise


def _ask_uncommitted(changes, title):
    """Ask what to do with the uncommitted changes: a commit message, or None to skip them."""
    print(f"{len(changes)} uncommitted change(s):", flush=True)
    for ln in changes:
        print(f"  {ln}", flush=True)
    try:
        answer = input("Commit them all, skip them or cancel? [a/s/C] ").strip().lower()
        if answer in ("s", "skip"):
            return None
        if answer in ("a", "all"):
            default = title or DEFAULT_MESSAGE
            return input(f'Commit message (Enter: "{default}"): ').strip() or default
    except (EOFError, KeyboardInterrupt):
        print(flush=True)
    fail("Cancelled; nothing was changed.")


def cmd_pr_open(args):
    if args.project:
        enter_project(args.project, "pr open")

    def run(*git_args):
        """Mutating git command: printed in dry-run, executed otherwise."""
        print(("[dry-run] " if args.dry_run else "") + "git " + " ".join(git_args), flush=True)
        if not args.dry_run and _git(git_args).returncode != 0:
            fail(f"git {' '.join(git_args)} failed.")

    # ---- checks: nothing is changed before they all pass ----
    if not git_t("rev-parse", "--is-inside-work-tree"):
        fail("Not inside a git repository.")
    start = git_q("branch", "--show-current")
    if not start:
        fail("Detached HEAD: check out a branch first.")
    configured = _git(["config", f"branch.{start}.remote"], stdout=subprocess.PIPE).stdout.strip()
    remote = args.remote or (configured if configured not in ("", ".") else "origin")
    if not git_t("remote", "get-url", remote):
        fail(f"No remote named '{remote}'.")
    try:
        default = (gh_json("repo", "view", "--json", "defaultBranchRef").get("defaultBranchRef") or {}).get("name")
    except GhError as e:
        fail(str(e))
    base = args.base or default
    if not base:
        fail("The GitHub repo has no default branch yet: push one first.")

    branch = args.branch or start
    if branch in (default, base):
        fail(f"'{branch}' is the branch to merge into: name a new one with --branch <name>.")
    create = branch != start
    if create:
        if start != default:
            fail(f"--branch creates a branch from '{default}', but '{start}' is checked out.")
        if not git_t("check-ref-format", "--branch", branch):
            fail(f"'{branch}' is not a valid branch name.")
        if git_t("show-ref", "--verify", "--quiet", f"refs/heads/{branch}"):
            fail(f"The branch '{branch}' already exists: check it out first.")

    message = args.commit
    changes = lines(git_q("status", "--porcelain"))
    if changes and message is None and not args.skip_uncommitted:
        if not (os.environ.get("GITX_ASSUME_TTY") == "1" or can_prompt()):
            fail("Uncommitted changes:\n" + "\n".join(f"  {ln}" for ln in changes)
                 + '\nCommit them all with --commit "<message>", or leave them out with --skip-uncommitted.')
        message = _ask_uncommitted(changes, args.title)
    commit = bool(changes) and message is not None

    base_ref = f"refs/remotes/{remote}/{base}"
    if not commit and git_t("rev-parse", "--verify", "--quiet", base_ref) \
            and git_q("rev-list", "--count", f"{base_ref}..HEAD") == "0":
        fail(f"Nothing to propose: '{start}' has no commits that {remote}/{base} lacks.")

    # ---- changes ----
    if create:
        start_ref = f"refs/remotes/{remote}/{start}"
        if git_t("rev-parse", "--verify", "--quiet", start_ref):
            ahead = int(git_q("rev-list", "--count", f"{start_ref}..HEAD"))
            if ahead:
                print(f"Note: the {ahead} unpushed commit(s) of '{start}' go into the pull request and "
                      f"also stay on your local '{start}'.", flush=True)
        run("switch", "--no-track", "-c", branch)
    if commit:
        run("add", "-A")
        run("commit", "-m", message)
    elif changes:
        print(f"Left out: {len(changes)} uncommitted change(s).", flush=True)
    run("push", "-u", remote, branch)

    create_args = ["pr", "create", "--fill", "--base", base]
    if args.title:
        create_args += ["--title", args.title]
    if args.body is not None:
        create_args += ["--body", args.body]
    if args.draft:
        create_args.append("--draft")
    try:
        # A branch created in a dry run does not exist, so it can't have a pull request.
        pr = None if args.dry_run and create else current_pr("number,state,url")
        if pr and pr.get("state") == "OPEN":
            print(f"Pull request #{pr['number']} is already open: {pr['url']}", flush=True)
            return 0
        print(("[dry-run] " if args.dry_run else "") + "gh " + " ".join(create_args), flush=True)
        if not args.dry_run:
            print(gh(*create_args).strip(), flush=True)
    except GhError as e:
        fail(str(e) + ("" if args.dry_run else f"\n'{branch}' is pushed; run gitx pr open again to retry."))
    return 0


PR_LIMIT = 100
LIST_FIELDS = "number,title,headRefName,isDraft,reviewDecision,statusCheckRollup,url"
STATUS_FIELDS = "number,title,url,state,isDraft,mergeable,reviewDecision,headRefName,baseRefName"
REVIEWS = {"APPROVED": "approved", "CHANGES_REQUESTED": "changes requested", "REVIEW_REQUIRED": "review required"}
BUCKET_COLORS = {"fail": "red", "cancel": "red", "pending": "yellow", "pass": "green"}


def check_bucket(check):
    """pass, fail, pending, skipping or cancel for an entry of statusCheckRollup, as gh pr checks has it."""
    # A CheckRun has status and conclusion; a StatusContext (older CI services) has only state.
    result = check.get("state") or check.get("conclusion") or "PENDING"
    if check.get("status") not in (None, "COMPLETED"):
        return "pending"
    if result == "SUCCESS":
        return "pass"
    if result in ("SKIPPED", "NEUTRAL"):
        return "skipping"
    if result == "CANCELLED":
        return "cancel"
    return "pending" if result in ("PENDING", "EXPECTED", "STALE") else "fail"


def checks_cell(buckets):
    """(text, color) that sums up the checks: "1 failed, 2 passed"; the worst result gives the color."""
    words = (("fail", "failed"), ("cancel", "cancelled"), ("pending", "pending"), ("pass", "passed"))
    found = [(b, f"{buckets.count(b)} {word}") for b, word in words if b in buckets]
    if not found:
        return ("skipped" if buckets else "no checks", None)
    return (", ".join(text for _, text in found), BUCKET_COLORS[found[0][0]])


def pr_row(pr):
    state = "draft" if pr.get("isDraft") else REVIEWS.get(pr.get("reviewDecision"), "open")
    buckets = [check_bucket(c) for c in pr.get("statusCheckRollup") or []]
    return [f"#{pr['number']}", pr["title"], pr["headRefName"], state, checks_cell(buckets), pr["url"]]


def open_prs(cwd=None):
    return gh_json("pr", "list", "--state", "open", "--limit", str(PR_LIMIT), "--json", LIST_FIELDS, cwd=cwd)


def github_projects():
    """(name, path) of the HOMEREPO projects on GitHub, one per repo."""
    projects = homerepo.table_projects()
    with ThreadPoolExecutor(max_workers=8) as pool:
        urls = list(pool.map(lambda p: homerepo.github_url(p[1]), projects))
    repos = {}
    for project, url in zip(projects, urls):
        if url:
            repos.setdefault(url.lower(), project)
    return sorted(repos.values(), key=lambda p: p[0].casefold())


def cmd_pr_list(args):
    if args.all:
        try:
            projects = github_projects()
        except (homerepo.HomerepoError, OSError, ValueError) as e:
            fail(f"gitx pr list: {e}")
        if not projects:
            print("No GitHub project in the HOMEREPO table (see homerepo list).", file=sys.stderr, flush=True)
            return 0
    else:
        if args.project:
            enter_project(args.project, "pr list")
        projects = [(None, None)]

    def fetch(project):
        try:
            return open_prs(project[1]), None
        except GhError as e:
            return [], str(e)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(fetch, projects))
    rows, failed = [], False
    for (name, _), (prs, error) in zip(projects, results):
        where = f"{name}: " if name else ""
        if error:
            say(f"{where}{error}", "Red", err=True)
            failed = True
        if len(prs) >= PR_LIMIT:
            say(f"{where}only the first {PR_LIMIT} pull requests are shown.", "Yellow", err=True)
        rows += [([name] if name else []) + pr_row(pr) for pr in prs]
    header = (["PROJECT"] if args.all else []) + ["PR", "TITLE", "BRANCH", "STATE", "CHECKS", "URL"]
    if rows:
        for line in table(rows, header, is_pretty(args.plain)):
            print(line, flush=True)
    elif not failed:
        print("No open pull request.", file=sys.stderr, flush=True)
    return 1 if failed else 0


def pr_checks(number):
    """The checks of a pull request: dicts with name, workflow, bucket and link."""
    try:
        return gh_json("pr", "checks", str(number), "--json", "name,workflow,bucket,link")
    except GhError as e:
        if "no checks reported" in str(e).lower():
            return []
        raise


def watch_checks(number):
    """The checks once none is pending. GitHub lists them some seconds after a push, so an empty
    list is looked at three times; so is a gh call that fails (a network hiccup)."""
    seconds = float(os.environ.get("GITX_POLL_SECONDS") or 10)
    empty = errors = 0
    shown = None
    while True:
        try:
            checks = pr_checks(number)
            errors = 0
        except GhError:
            errors += 1
            if errors >= 3:
                raise
        else:
            pending = sum(c["bucket"] == "pending" for c in checks)
            empty += not checks
            if (checks and not pending) or empty >= 3:
                return checks
            if pending != shown:
                print(f"Waiting for {pending} check(s)..." if checks else "Waiting for checks to start...", flush=True)
                shown = pending
        time.sleep(seconds)


def cmd_pr_status(args):
    if args.project:
        enter_project(args.project, "pr status")
    try:
        pr = current_pr(STATUS_FIELDS)
        if not pr:
            fail("The current branch has no pull request; open one with gitx pr open.")
        if args.watch:
            checks = watch_checks(pr["number"])
            pr = current_pr(STATUS_FIELDS) or pr
        else:
            checks = pr_checks(pr["number"])
    except GhError as e:
        fail(str(e))
    except KeyboardInterrupt:
        fail("Stopped waiting.")

    pretty = is_pretty()
    print(paint(f"#{pr['number']} {pr['title']}", "bold" if pretty else None), flush=True)
    facts = [("branch", f"{pr['headRefName']} -> {pr['baseRefName']}"),
             ("state", pr["state"].lower() + (" (draft)" if pr.get("isDraft") else ""))]
    if pr["state"] == "OPEN":
        facts += [("merge", {"MERGEABLE": "no conflicts", "CONFLICTING": "conflicts with the base branch"}.get(
                      pr.get("mergeable"), "not known yet (GitHub is checking)")),
                  ("review", REVIEWS.get(pr.get("reviewDecision"), "none required"))]
    facts += [("url", pr["url"]), ("checks", checks_cell([c["bucket"] for c in checks])[0])]
    for label, value in facts:
        print(f"{label + ':':<8} {value}", flush=True)
    rows = [["  " + c["bucket"], " / ".join(x for x in (c.get("workflow"), c["name"]) if x), c.get("link") or ""]
            for c in checks]
    for row, c in zip(rows, checks):
        row[0] = (row[0], BUCKET_COLORS.get(c["bucket"]))
    for line in table(rows, pretty=pretty):
        print(line, flush=True)
    return 1 if args.watch and any(c["bucket"] in ("fail", "cancel") for c in checks) else 0


# ============================================================================
# gitx release
# ============================================================================
GPS_ID = "grill-plan-ship@grill-plan-ship"
RELEASE_JS = os.path.join("skills", "gps", "scripts", "release.js")


def claude_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def codex_dir():
    return os.environ.get("CODEX_HOME") or os.path.join(os.path.expanduser("~"), ".codex")


def _claude_release_js():
    """release.js of the gps plugin Claude Code installed, or None."""
    manifest = os.path.join(claude_dir(), "plugins", "installed_plugins.json")
    try:
        with open(manifest, encoding="utf-8") as f:
            entries = json.load(f).get("plugins", {}).get(GPS_ID, [])
    except (OSError, ValueError, AttributeError):
        return None
    if isinstance(entries, dict):
        entries = [entries]
    for entry in entries if isinstance(entries, list) else []:
        install = entry.get("installPath") if isinstance(entry, dict) else None
        if isinstance(install, str) and install:
            candidate = os.path.join(install, RELEASE_JS)
            if os.path.isfile(candidate):
                return candidate
    return None


def _version_key(name):
    """(4, 10, 0) for "4.10.0"; None for a folder name that is not a version."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", name)
    return tuple(int(n) for n in m.group(1).split(".")) if m else None


def _codex_release_js():
    """release.js of the highest gps version in Codex's plugin cache, or None."""
    cache = os.path.join(codex_dir(), "plugins", "cache", "grill-plan-ship", "grill-plan-ship")
    try:
        names = os.listdir(cache)
    except OSError:
        return None
    versions = sorted(((k, n) for n in names if (k := _version_key(n)) is not None), reverse=True)
    for _, name in versions:
        candidate = os.path.join(cache, name, RELEASE_JS)
        if os.path.isfile(candidate):
            return candidate
    return None


def find_release_js():
    return _claude_release_js() or _codex_release_js()


def release_flags(args, preview=False):
    """The release.js flags given on the command line; preview keeps only --json."""
    flags = []
    if not preview:
        if args.version:
            flags += ["--version", args.version]
        if args.push:
            flags.append("--push")
        if args.publish:
            flags.append("--publish")
        if args.approve_post_bump:
            flags.append("--approve-post-bump")
    if args.json:
        flags.append("--json")
    return flags


def cmd_release(args):
    if args.project:
        enter_project(args.project, "release")
    script = find_release_js()
    if not script:
        tag("FAIL", f"gps release.js not found: no {GPS_ID} in "
                    f"{os.path.join(claude_dir(), 'plugins', 'installed_plugins.json')}, nor in "
                    f"{os.path.join(codex_dir(), 'plugins', 'cache', 'grill-plan-ship', 'grill-plan-ship')}. "
                    "Install it: ai plugins install gps")
        return 1
    if not which("node"):
        tag("FAIL", "node not found on PATH; release.js needs Node.js (https://nodejs.org)")
        return 1
    if args.dry_run:
        tag("DRY-RUN", "would run: " + " ".join(["node", script, *release_flags(args)]))
    flags = release_flags(args, preview=args.dry_run)
    sys.stdout.flush()
    try:
        return subprocess.run(program_argv("node", [script, *flags])).returncode
    except (OSError, CommandRefused) as e:
        tag("FAIL", f"cannot run node {script}: {e}")
        return 1


# ============================================================================
# CLI
# ============================================================================
def _nonempty(text):
    if not text:
        raise argparse.ArgumentTypeError("needs a value")
    return text


def build_parser():
    raw = argparse.RawDescriptionHelpFormatter
    parser = argparse.ArgumentParser(allow_abbrev=False, prog="gitx",
                                     description="Git helpers: branch cleanup, quick commit and push, pull requests, gps release.")
    sub = parser.add_subparsers(dest="command", required=True, metavar="{clean,push,pr,release}")

    clean = sub.add_parser("clean", allow_abbrev=False, formatter_class=raw,
        help="make local branches and tags match the remote after merged PRs",
        description="Makes local branches and tags match the remote after PRs are merged.\n"
                    "Clean linked worktrees whose branch is gone on the remote are removed.\n"
                    "If the checked-out branch has diverged, asks whether to rebase it (in a\n"
                    "terminal only; never pushes).\n\n"
                    "<project> is a project name (see homerepo find), such as dotfiles; default: the\n"
                    "current folder.",
        epilog="examples:\n  gitx clean dotfiles --dry-run\n  gitx clean --dry-run\n"
               "  gitx clean --confirm\n  gitx clean --force")
    clean.add_argument("project", nargs="?", help="project name to clean instead of the current folder")
    add_dry_run(clean)
    clean.add_argument("--force", action="store_true",
                       help="also delete branches with unpushed or unverifiable commits, and overwrite "
                            "local tags whose target differs from the remote; never removes a worktree "
                            "with uncommitted changes")
    clean.add_argument("--skip-tags", action="store_true", dest="skip_tags", help="leave tags alone")
    clean.add_argument("--remote", default="origin", type=_nonempty, help="remote to compare against (default: origin)")
    clean.add_argument("--main-branch", dest="main_branch", type=_nonempty,
                       help="default branch name (auto-detected from the remote's HEAD if omitted)")
    clean.add_argument("--confirm", action="store_true", help="ask (y/N) before each command")
    clean.set_defaults(func=cmd_clean)

    push = sub.add_parser("push", allow_abbrev=False, formatter_class=raw,
        help="stage everything, commit and push the current branch",
        description="Stages everything, commits and pushes the current branch.\n\n"
                    f'<message> is the commit message; default: "{DEFAULT_MESSAGE}".',
        epilog='examples:\n  gitx push\n  gitx push "fix: typo in README"\n  gitx push --dry-run')
    push.add_argument("message", nargs="?", help="commit message")
    add_dry_run(push)
    push.add_argument("--remote", default="origin", type=_nonempty, help="remote to push to (default: origin)")
    push.set_defaults(func=cmd_push)

    project_help = ("<project> is a project name (see homerepo find), such as dotfiles; default: the\n"
                    "current folder.")
    pr = sub.add_parser("pr", allow_abbrev=False, formatter_class=raw,
        help="open, list and follow GitHub pull requests (needs gh)",
        description="GitHub pull requests, through the GitHub CLI (gh).")
    pr.set_defaults(func=lambda args: pr.print_help() or 0)
    pr_sub = pr.add_subparsers(dest="pr_command", metavar="{open,list,status}")

    pr_open = pr_sub.add_parser("open", allow_abbrev=False, formatter_class=raw,
        help="push the current branch and open its pull request",
        description="Pushes the current branch and opens its pull request, or prints the URL of\n"
                    "the one already open. With uncommitted changes it asks what to do.\n\n" + project_help,
        epilog='examples:\n  gitx pr open\n  gitx pr open --branch feat/x --commit "feat: add x"\n'
               '  gitx pr open dotfiles --draft --title "feat: x"\n  gitx pr open --dry-run')
    pr_open.add_argument("project", nargs="?", help="project name to use instead of the current folder")
    pr_open.add_argument("--branch", type=_nonempty, metavar="NAME",
                         help="create this branch first (when on the default branch)")
    uncommitted = pr_open.add_mutually_exclusive_group()
    uncommitted.add_argument("--commit", type=_nonempty, metavar="MESSAGE",
                             help="commit all uncommitted changes with this message")
    uncommitted.add_argument("--skip-uncommitted", action="store_true", dest="skip_uncommitted",
                             help="leave uncommitted changes out of the pull request")
    pr_open.add_argument("--title", type=_nonempty, help="title (default: from the commits)")
    pr_open.add_argument("--body", help="description (default: from the commits)")
    pr_open.add_argument("--base", type=_nonempty, metavar="BRANCH",
                         help="branch to merge into (default: the repo's default branch)")
    pr_open.add_argument("--draft", action="store_true", help="open it as a draft")
    pr_open.add_argument("--remote", type=_nonempty,
                         help="remote to push to (default: the one the branch follows, else origin)")
    add_dry_run(pr_open)
    pr_open.set_defaults(func=cmd_pr_open)

    pr_list = pr_sub.add_parser("list", allow_abbrev=False, formatter_class=raw,
        help="list the open pull requests of a project, or of all",
        description="Lists the open pull requests with their state and checks.\n\n" + project_help,
        epilog="examples:\n  gitx pr list\n  gitx pr list dotfiles\n  gitx pr list --all")
    which_repos = pr_list.add_mutually_exclusive_group()
    which_repos.add_argument("project", nargs="?", help="project name to use instead of the current folder")
    which_repos.add_argument("--all", action="store_true", help="every GitHub project of the HOMEREPO table")
    add_plain(pr_list)
    pr_list.set_defaults(func=cmd_pr_list)

    pr_status = pr_sub.add_parser("status", allow_abbrev=False, formatter_class=raw,
        help="show the current branch's pull request and its checks",
        description="Shows the pull request of the current branch and its checks.\n\n" + project_help,
        epilog="examples:\n  gitx pr status\n  gitx pr status --watch")
    pr_status.add_argument("project", nargs="?", help="project name to use instead of the current folder")
    pr_status.add_argument("--watch", action="store_true",
                           help="wait until the checks finish; exit 1 if one failed")
    pr_status.set_defaults(func=cmd_pr_status)

    release = sub.add_parser("release", allow_abbrev=False, formatter_class=raw,
        help="run the gps plugin's release (release.js) from the command line",
        description="Runs release.js of the installed grill-plan-ship (gps) plugin, the release\n"
                    "that /gps release runs, with the flags given. Without an action flag it\n"
                    "prints the suggested version and changes nothing.\n\n"
                    "<project> is a project name (see homerepo find), such as dotfiles; default: the\n"
                    "current folder.",
        epilog="examples:\n  gitx release\n  gitx release --version 2.1.0\n  gitx release --push\n"
               "  gitx release dotfiles --publish")
    release.add_argument("project", nargs="?", help="project name to release instead of the current folder")
    release.add_argument("--version", type=_nonempty, metavar="X.Y.Z",
                         help="cut this version (CHANGELOG, version files, commit, tag)")
    release.add_argument("--push", action="store_true", help="push the release commit and tag, publish by policy")
    release.add_argument("--publish", action="store_true",
                         help="cut (the suggested version, or --version) and push in one run")
    release.add_argument("--approve-post-bump", action="store_true", dest="approve_post_bump",
                         help="approve the post-bump commands release.js listed")
    release.add_argument("--json", action="store_true", help="print one JSON object (release.js --json)")
    add_dry_run(release)
    release.set_defaults(func=cmd_release)
    return parser


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace", newline="\n")
    args = build_parser().parse_args(argv)
    return args.func(args)
