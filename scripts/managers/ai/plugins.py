"""ai plugins install / update: install the Claude Code and Codex plugins listed in
scripts/shared/plugins.json, then the unslop skill (ported from install-plugins,
claude-install-plugins and codex-install-plugins, Linux and Windows), or install or update one
Claude Code plugin.

ai plugins install (no <plugin>):
  1. claude  marketplaces (`claude plugin marketplace add <source>`), the migration (uninstalls the
             old mattpocock-skills@claude-plugins-official copy), plugins (`claude plugin install <id>`)
  2. codex   marketplaces (`codex plugin marketplace add <source>`), plugins
             (`codex plugin add <plugin@marketplace>`); --update upgrades the manifest marketplaces
  3. skills  unslop, `npx -y skills add theclaymethod/unslop -g -y` (installed when skills.unslop
             is in ~/.agents/.skill-lock.json)

A manifest entry applies to a client when its `clients` is absent or names that client.
With --client all, a client whose CLI is not on the PATH is a [SKIP]; a named client missing is a
[FAIL]. A missing `npx` only fails the unslop step. A failing step does not stop the others.
Installed items are skipped, updated with --update, or asked about ([s]kip/[u]pdate) when stdin is
a terminal and neither --yes nor --dry-run is given.

ai plugins install <plugin> (claude only; --client defaults to claude, codex or all is refused):
installs one plugin (plugin@marketplace, any marketplace; a bare name is passed to claude as is).
When its marketplace is not added, the source is taken from plugins.json and added first; a
marketplace in neither is a [FAIL]. An installed plugin is skipped, updated or asked about as
above. No unslop step; plugins.json is not changed.

ai plugins update <plugin_name> (claude only): `claude plugin update <id>` for the installed plugin
whose id is <plugin_name> or starts with <plugin_name>@ ("superpowers" matches
superpowers@superpowers-marketplace). Not installed, or installed from several marketplaces, is a
[FAIL]; give the full id then. Plugins synced from claude.ai (scope "synced") are not installed ones.

Aliases: a plugins.json plugin entry may have an "alias" (gps = grill-plan-ship@grill-plan-ship).
`install <plugin>` and `update <plugin_name>` replace an alias by the full id first. A duplicate
alias, or one equal to another entry's plugin name, is a [FAIL].

Test hook: AI_PLUGINS_MANIFEST (a plugins.json used instead of the repo's).
Exit codes: 0 ok, 1 a step failed, 2 bad usage.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

from common import CommandRefused, add_dry_run, can_prompt, program_argv, tag, which

IS_WIN = os.name == "nt"
REPO_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
UNSLOP_PKG = "theclaymethod/unslop"
OLD_MATTPOCOCK = "mattpocock-skills@claude-plugins-official"
INSTALL_HINT = {
    "claude": "Install Claude Code (https://claude.com/claude-code)",
    "codex": "Install Codex (https://developers.openai.com/codex)",
}
# Re-running `codex plugin add` on installed plugins after a marketplace upgrade has not been
# checked to be safe with this Codex version, so --update only upgrades the marketplaces.
# Set to True once `codex plugin add` on an installed plugin is known to succeed and be harmless.
RE_ADD_AFTER_UPGRADE = False


class Installer:
    def __init__(self, args):
        self.args = args
        self.failed = False

    # ------------------------------------------------------------ output
    def fail(self, message):
        tag("FAIL", message)
        self.failed = True

    def step(self, cmd):
        """Run a command (unless --dry-run); a non-zero exit is a [FAIL] and the run goes on."""
        label = " ".join(cmd)
        if self.args.dry_run:
            tag("DRY-RUN", f"would run: {label}")
            return
        sys.stdout.flush()
        try:
            rc = subprocess.run(program_argv(cmd[0], cmd[1:])).returncode
        except CommandRefused as e:
            self.fail(str(e))
            return
        except OSError as e:
            self.fail(f"{label} ({e})")
            return
        if rc != 0:
            self.fail(f"{label} (exit code {rc})")
        else:
            tag("OK", label)

    def confirm_update(self, prompt):
        """True to update an installed item: --update, or the user's answer."""
        if self.args.update:
            return True
        if self.args.yes or self.args.dry_run or not can_prompt():
            return False
        while True:
            try:
                a = input(f"  {prompt} - [s]kip/[u]pdate ").strip().lower()
            except EOFError:
                return False
            if a in ("", "s", "skip"):
                return False
            if a in ("u", "update"):
                return True

    # ------------------------------------------------------------ inputs
    def manifest_for(self, client):
        """(marketplaces [{name, source}], plugin ids) of the manifest that apply to a client."""
        path = os.environ.get("AI_PLUGINS_MANIFEST") or os.path.join(REPO_DIR, "scripts", "shared", "plugins.json")
        with open(path, encoding="utf-8") as f:
            m = json.load(f)

        def pick(entries):
            out = []
            for e in entries or []:
                c = e.get("clients")
                if c is None or client in ([c] if isinstance(c, str) else c):
                    out.append(e)
            return out
        return pick(m.get("marketplaces")), [p["id"] for p in pick(m.get("plugins"))]

    def resolve_alias(self, name):
        """The full id of the manifest plugin whose "alias" is name, else name; None after a [FAIL]."""
        try:
            path = os.environ.get("AI_PLUGINS_MANIFEST") or os.path.join(REPO_DIR, "scripts", "shared", "plugins.json")
            with open(path, encoding="utf-8") as f:
                every = json.load(f).get("plugins") or []
            aliases = {}
            for p in [p for p in every if p.get("alias")]:
                if p["alias"] in aliases:
                    self.fail(f"alias {p['alias']} is used by {aliases[p['alias']]} and {p['id']} in plugins.json")
                    return None
                aliases[p["alias"]] = p["id"]
            for alias in aliases:
                clash = [p["id"] for p in every if p.get("alias") != alias and p["id"].split("@", 1)[0] == alias]
                if clash:
                    self.fail(f"alias {alias} is also the plugin name of {clash[0]} in plugins.json")
                    return None
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            self.fail(f"could not read the plugins manifest ({e})")
            return None
        return aliases.get(name, name)

    def read_json(self, cli, args):
        """The JSON a `<cli> <args>` command prints; raises ValueError when it fails or is not JSON."""
        try:
            r = subprocess.run(program_argv(cli, args), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               stdin=subprocess.DEVNULL)
        except (CommandRefused, OSError) as e:
            raise ValueError(str(e)) from e
        if r.returncode != 0:
            raise ValueError(f"exit code {r.returncode}")
        return json.loads(r.stdout.decode("utf-8", "replace") or "null")

    # ------------------------------------------------------------ clients
    def worker(self, client):
        print(f"== {client}", flush=True)
        if not which(client):
            if self.args.client == "all":
                tag("SKIP", f"{client} not found on PATH, {client} plugins not installed")
            else:
                self.fail(f"{client} not found on PATH. {INSTALL_HINT[client]}, reopen the shell, then rerun.")
            return
        try:
            marketplaces, plugins = self.manifest_for(client)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            self.fail(f"could not read the plugins manifest ({e})")
            return
        (self.claude if client == "claude" else self.codex)(marketplaces, plugins)

    def claude_lists(self):
        """{"known": marketplace names, "installed": plugin ids} of claude, or None after a [FAIL]."""
        print("  -- preflight", flush=True)
        lists = {}
        for key, field, args in (("known", "name", ["plugin", "marketplace", "list", "--json"]),
                                 ("installed", "id", ["plugin", "list", "--json"])):
            try:
                data = self.read_json("claude", args)
                items = data if isinstance(data, list) else [data]
                # scope "synced": a claude.ai plugin listed but not installed on this machine
                lists[key] = {e[field] for e in items
                              if isinstance(e, dict) and e.get(field) and e.get("scope") != "synced"}
            except ValueError as e:
                self.fail(f"could not read 'claude {' '.join(args)}': {e}")
                return None
        return lists

    def claude(self, marketplaces, plugins):
        lists = self.claude_lists()
        if lists is None:
            return
        print("  -- marketplaces", flush=True)
        for m in marketplaces:
            if m["name"] in lists["known"]:
                tag("SKIP", f"marketplace {m['name']} already added")
            else:
                self.step(["claude", "plugin", "marketplace", "add", m["source"]])
        print("  -- migration", flush=True)
        if OLD_MATTPOCOCK in lists["installed"]:
            self.step(["claude", "plugin", "uninstall", OLD_MATTPOCOCK])
        print("  -- plugins", flush=True)
        for pid in plugins:
            self.install_or_update(pid, lists["installed"])

    def install_or_update(self, pid, installed):
        """Install a claude plugin, or update it when installed and the user (or --update) says so."""
        if pid not in installed:
            self.step(["claude", "plugin", "install", pid])
        elif self.confirm_update(f"{pid} is installed"):
            self.step(["claude", "plugin", "update", pid])
        else:
            tag("SKIP", f"plugin {pid} already installed")

    # ------------------------------------------------------------ one claude plugin
    def claude_ready(self):
        """The claude lists, or None after a [FAIL] (claude not on the PATH, a list not readable)."""
        print("== claude", flush=True)
        if not which("claude"):
            self.fail(f"claude not found on PATH. {INSTALL_HINT['claude']}, reopen the shell, then rerun.")
            return None
        return self.claude_lists()

    def install_one(self, pid):
        """ai plugins install <plugin>: its marketplace (from the manifest) when not added, then the plugin."""
        pid = self.resolve_alias(pid)
        if pid is None:
            return
        lists = self.claude_ready()
        if lists is None:
            return
        if "@" in pid:
            market = pid.split("@", 1)[1]
            if market not in lists["known"]:
                try:
                    marketplaces, _ = self.manifest_for("claude")
                except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
                    self.fail(f"could not read the plugins manifest ({e})")
                    return
                source = next((m["source"] for m in marketplaces if m.get("name") == market), None)
                if source is None:
                    self.fail(f"marketplace {market} is not added and not in plugins.json: run "
                              f"'claude plugin marketplace add <source>' first, then rerun.")
                    return
                self.step(["claude", "plugin", "marketplace", "add", source])
                if self.failed:
                    return
        print("  -- plugin", flush=True)
        self.install_or_update(pid, lists["installed"])

    def codex(self, marketplaces, plugins):
        print("  -- preflight", flush=True)
        raw = {}
        for key, args in (("known", ["plugin", "marketplace", "list", "--json"]),
                          ("installed", ["plugin", "list", "--json"])):
            try:
                raw[key] = self.read_json("codex", args)
            except ValueError as e:
                self.fail(f"could not read 'codex {' '.join(args)}': {e}")
                return
        # `codex plugin marketplace list --json` -> {"marketplaces": [{"name", "root", ...}]}
        # `codex plugin list --json` -> {"installed": [{"pluginId", "installed", ...}], "available": [...]}
        try:
            known = {m["name"] for m in raw["known"].get("marketplaces") or [] if m}
            installed = {p["pluginId"] for p in raw["installed"].get("installed") or []
                         if p and p.get("installed") is True}
        except (AttributeError, KeyError, TypeError) as e:
            self.fail(f"could not parse the codex plugin lists: {e}")
            return
        print("  -- marketplaces", flush=True)
        for m in marketplaces:
            if m["name"] in known:
                tag("SKIP", f"marketplace {m['name']} already added")
            else:
                self.step(["codex", "plugin", "marketplace", "add", m["source"]])
        print("  -- plugins", flush=True)
        already = []
        for pid in plugins:
            if pid in installed:
                already.append(pid)
            else:
                self.step(["codex", "plugin", "add", pid])
        if not already:
            return
        if self.confirm_update(f"{len(already)} manifest plugin(s) installed"):
            print("  -- update", flush=True)
            for m in marketplaces:
                self.step(["codex", "plugin", "marketplace", "upgrade", m["name"]])
            if RE_ADD_AFTER_UPGRADE:
                for pid in already:
                    self.step(["codex", "plugin", "add", pid])
            else:
                tag("WARN", "installed plugins were not re-added after the marketplace upgrade (re-adding is not "
                            "verified safe with this Codex version); run 'codex plugin add <plugin@marketplace>' "
                            "by hand if a plugin must be refreshed")
        else:
            for pid in already:
                tag("SKIP", f"plugin {pid} already installed")

    # ------------------------------------------------------------ unslop
    def skills(self):
        print("== skills", flush=True)
        if not which("npx"):
            hint = "winget install -e --id OpenJS.NodeJS.LTS" if IS_WIN else "your package manager, or https://nodejs.org"
            self.fail(f"npx not found on PATH, unslop skill not installed. Install Node.js ({hint}), "
                      "reopen the shell, then rerun.")
            return
        lock = os.path.join(os.path.expanduser("~"), ".agents", ".skill-lock.json")
        installed = False
        if os.path.isfile(lock):
            try:
                with open(lock, encoding="utf-8-sig") as f:
                    j = json.load(f)
                installed = bool(isinstance(j, dict) and isinstance(j.get("skills"), dict) and j["skills"].get("unslop"))
            except (OSError, ValueError) as e:
                tag("WARN", f"could not parse {lock} ({e}): treating unslop as not installed")
        if not installed:
            self.step(["npx", "-y", "skills", "add", UNSLOP_PKG, "-g", "-y"])
        elif self.confirm_update("unslop is installed"):
            self.step(["npx", "-y", "skills", "update", "unslop", "-g", "-y"])
        else:
            tag("SKIP", "skill unslop already installed")

    def update_one(self, name):
        """ai plugins update <plugin_name>: `claude plugin update` on the one installed match."""
        name = self.resolve_alias(name)
        if name is None:
            return
        lists = self.claude_ready()
        if lists is None:
            return
        found =sorted(i for i in lists["installed"] if i == name or ("@" not in name and i.split("@", 1)[0] == name))
        print("  -- plugin", flush=True)
        if not found:
            self.fail(f"plugin {name} is not installed (see 'claude plugin list'); "
                      f"install it with 'ai plugins install <plugin@marketplace>'")
        elif len(found) > 1:
            self.fail(f"plugin {name} matches several installed plugins: {', '.join(found)}; give the full id")
        else:
            self.step(["claude", "plugin", "update", found[0]])

    def run(self):
        if getattr(self.args, "command", None) == "update":
            self.update_one(self.args.plugin)
            return 1 if self.failed else 0
        if getattr(self.args, "plugin", None):
            self.install_one(self.args.plugin)
            return 1 if self.failed else 0
        for client in ("claude", "codex"):
            if self.args.client in ("all", client):
                self.worker(client)
        self.skills()
        return 1 if self.failed else 0


def build_parser():
    raw = argparse.RawDescriptionHelpFormatter
    parser = argparse.ArgumentParser(allow_abbrev=False, prog="ai plugins", formatter_class=raw,
                                     description="Claude Code and Codex plugins, and the unslop skill.")
    sub = parser.add_subparsers(dest="command", required=True, metavar="{install,update}")
    i = sub.add_parser("install", allow_abbrev=False, formatter_class=raw,
                       help="install the plugins of scripts/shared/plugins.json and the unslop skill",
                       description=__doc__.split("\n\n", 1)[1].rsplit("\n\nTest hook", 1)[0],
                       epilog="examples:\n  ai plugins install                 all clients, asks about installed items\n"
                              "  ai plugins install --client codex  one client; its CLI missing is a failure\n"
                              "  ai plugins install --yes           never ask: installed items are skipped\n"
                              "  ai plugins install --update        update every installed plugin and unslop\n"
                              "  ai plugins install --dry-run       show what would run\n"
                              "  ai plugins install superpowers@superpowers-marketplace --client claude\n"
                              "                                     one claude plugin (and its marketplace)")
    i.add_argument("plugin", nargs="?", metavar="<plugin>",
                   help="install only this claude plugin (plugin@marketplace); no unslop step")
    i.add_argument("--client", choices=("all", "claude", "codex"), default=None,
                   help="clients to act on (default all; with <plugin> only claude, the default)")
    i.add_argument("--yes", action="store_true", help="never ask: installed items are skipped")
    i.add_argument("--update", action="store_true", help="update every installed plugin and the unslop skill")
    add_dry_run(i)
    u = sub.add_parser("update", allow_abbrev=False, formatter_class=raw,
                       help="update one installed Claude Code plugin",
                       description="Run `claude plugin update <id>` for the installed plugin whose id is "
                                   "<plugin_name> or starts with <plugin_name>@. Not installed, or installed from "
                                   "several marketplaces, is a [FAIL]. Claude only.",
                       epilog="examples:\n  ai plugins update superpowers --client claude\n"
                              "  ai plugins update superpowers@superpowers-marketplace --dry-run")
    u.add_argument("plugin", metavar="<plugin_name>", help="plugin name (superpowers) or full id (plugin@marketplace)")
    u.add_argument("--client", choices=("claude",), default="claude", help="client (claude only, the default)")
    add_dry_run(u)
    return parser


def main(argv):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "install":
        if args.plugin and args.client not in (None, "claude"):
            parser.error(f"ai plugins install <plugin> works for claude only, not --client {args.client}")
        args.client = args.client or ("claude" if args.plugin else "all")
    return Installer(args).run()
