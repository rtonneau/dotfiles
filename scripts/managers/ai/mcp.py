"""ai mcp: list, install, update and remove the MCP servers of the MCP manifest
(scripts/shared/mcp-servers.json) in Claude Code (user scope, via `claude mcp`) and Codex
(~/.codex/config.toml, edited in place, backed up to config.toml.bak first). Ported from
mcp-manage (Linux) and mcp-manage.ps1 (Windows).

A Managed server is one whose name is in the manifest; any other configured server is
Unmanaged: `list` shows it, nothing else touches it. A server's version is pinned in each
client's config (`pkg==1.2.3` for uvx, `pkg@1.2.3` for npx), never in the repo; it is fetched
(uvx / npm cache) before it is written, so the first start is fast. local and command servers
have no version. A server with live/headless args (a desktop app) is registered headless.

A secret env var (manifest `secrets`) comes from --env, else the existing config of either client,
else a hidden prompt when interactive; it is never written to the repo.

MCP hub: `install mcp-hub` registers the hub and moves the servers it serves (all but the Direct
servers, "direct": true) behind it: their registrations are removed and their Pins go to the Hub
state file (MCP_HUB_STATE, default ~/.config/mcp-hub/state.json, backed up to
state.json.bak.<UTC stamp> before a change), which install, update and remove then edit.
`remove mcp-hub` undoes it; install the servers again to register them directly.
See mcp/mcp-hub/README.md.

Restart Claude Code / Codex after a change.

Test hooks: MCP_MANAGE_OFFLINE=1 skips the registry lookup; MCP_MANAGE_LATEST='{"<package>":
"<version>"}' replaces it; MCP_MANAGE_MANIFEST=<file> reads another manifest; CODEX_HOME.
Exit codes: 0 ok, 1 a step failed, 2 bad usage.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request

from common import CommandRefused, add_dry_run, can_prompt, program_argv, tag, which

IS_WIN = os.name == "nt"
OS_KEY = "windows" if IS_WIN else "linux"
REPO_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
HUB = "mcp-hub"
COMMANDS = ("list", "install", "update", "remove")
ENV_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.S)


class UsageError(Exception):
    """A refusal printed as one [FAIL] line, exit 2."""


def _same_path(a, b):
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


# ============================================================================
# Codex config.toml (edited as text: other keys and sub-tables are kept)
# ============================================================================

def _table_rx(table):
    return re.compile(r"^\[" + re.escape(table) + r"\][ \t]*\r?\n[\s\S]*?(?=^\[|\Z)", re.M)


def from_toml_string(s):
    s = s.strip()
    if s.startswith("'"):
        return s[1:-1]
    if s.startswith('"'):
        return s[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return s


def from_toml_array(body):
    return [from_toml_string(m) for m in re.findall(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"", body)]


def to_toml_string(s):
    if "\\" in s and "'" not in s:
        return f"'{s}'"
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _toml_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def read_codex_servers(text):
    """{name: {command, args, env}} of the [mcp_servers.<name>] tables (and their .env tables)."""
    out = {}
    for h in re.finditer(r"^\[mcp_servers\.([A-Za-z0-9_-]+)\][ \t]*\r?$", text, re.M):
        name = h.group(1)
        m = _table_rx(f"mcp_servers.{name}").search(text)
        main = m.group(0) if m else ""
        cm = re.search(r"^command\s*=\s*(.+?)\s*$", main, re.M)
        am = re.search(r"^args\s*=\s*\[([\s\S]*?)\]", main, re.M)
        em = _table_rx(f"mcp_servers.{name}.env").search(text)
        env = {}
        for k, v in re.findall(r"^([A-Za-z0-9_]+)[ \t]*=[ \t]*(.+?)\s*$", em.group(0) if em else "", re.M):
            env[k] = from_toml_string(v)
        out[name] = {"command": from_toml_string(cm.group(1)) if cm else None,
                     "args": from_toml_array(am.group(1)) if am else [], "env": env}
    return out


def set_toml_key(table, key, value, only_if_missing=False):
    """Replace the `key = ...` line of a table body, or add it at the end of the table."""
    rx = re.compile(r"^args\s*=\s*\[[\s\S]*?\][^\r\n]*" if key == "args" else r"^" + re.escape(key) + r"\s*=[^\r\n]*", re.M)
    if rx.search(table):
        return table if only_if_missing else rx.sub(lambda _m: f"{key} = {value}", table, count=1)
    nl = "\r\n" if "\r\n" in table else "\n"
    body = table.rstrip()
    return body + nl + f"{key} = {value}" + table[len(body):]


def set_codex_server(text, srv, spec, env):
    nl = "\r\n" if "\r\n" in text else "\n"
    name = srv["name"]
    args_toml = "[" + ", ".join(to_toml_string(a) for a in spec["args"]) + "]"
    keys = sorted(env)
    env_block = nl.join([f"[mcp_servers.{name}.env]"] + [f"{k} = {to_toml_string(env[k])}" for k in keys]) if keys else None
    codex = srv.get("codex") or {}
    main = _table_rx(f"mcp_servers.{name}").search(text)
    if main:
        t = set_toml_key(main.group(0), "command", to_toml_string(spec["command"]))
        t = set_toml_key(t, "args", args_toml)
        for k, v in codex.items():
            t = set_toml_key(t, k, _toml_value(v), only_if_missing=True)
        text = text[:main.start()] + t + text[main.end():]
        env_m = _table_rx(f"mcp_servers.{name}.env").search(text)
        if env_m:
            text = text[:env_m.start()] + (env_block + nl + nl if env_block else "") + text[env_m.end():]
        elif env_block:
            at = main.start() + len(t)
            text = text[:at] + env_block + nl + nl + text[at:]
    else:
        lines = [f"[mcp_servers.{name}]", f"command = {to_toml_string(spec['command'])}", f"args = {args_toml}"]
        lines += [f"{k} = {_toml_value(v)}" for k, v in codex.items()]
        if env_block:
            lines += ["", env_block]
        text = text.rstrip() + nl + nl + nl.join(lines) + nl
    return re.sub("(?:" + re.escape(nl) + "){3,}", nl + nl, text)


def remove_codex_server(text, name):
    rx = r"^\[mcp_servers\." + re.escape(name) + r"(?:\.[^\]\r\n]*)?\][ \t]*\r?\n[\s\S]*?(?=^\[|\Z)"
    return re.sub(rx, "", text, flags=re.M)


# ============================================================================
# The run
# ============================================================================

class Manager:
    def __init__(self, opt):
        self.opt = opt
        self.failed = False
        self.changed = False
        manifest_file = os.environ.get("MCP_MANAGE_MANIFEST") or os.path.join(REPO_DIR, "scripts", "shared", "mcp-servers.json")
        with open(manifest_file, encoding="utf-8-sig") as f:
            self.manifest = json.load(f)["servers"]
        home = os.path.expanduser("~")
        self.claude_json = os.path.join(home, ".claude.json")
        self.codex_toml = os.path.join(os.environ.get("CODEX_HOME") or os.path.join(home, ".codex"), "config.toml")
        self.state_file = os.environ.get("MCP_HUB_STATE") or os.path.join(home, ".config", "mcp-hub", "state.json")
        self.codex_backed_up = False
        self.state_backed_up = False
        self.hub_state = None
        self.latest_cache = {}
        self.prefetched = {}
        self.has_cache = {}

    # ------------------------------------------------------------ output
    def ok(self, m):
        tag("OK", m)

    def skip(self, m):
        tag("SKIP", m)

    def info(self, m):
        tag("INFO", m)

    def warn(self, m):
        tag("WARN", m)

    def fail(self, m):
        tag("FAIL", m)
        self.failed = True

    def dry(self, m):
        tag("DRY-RUN", f"would {m}")

    # ------------------------------------------------------------ processes
    def has(self, cmd):
        if cmd not in self.has_cache:
            self.has_cache[cmd] = which(cmd) is not None
        return self.has_cache[cmd]

    def run(self, cmd, args):
        """Run a program found on PATH, output hidden; returns its exit code (127: not found).
        On Windows a .cmd shim never gets an argument cmd.exe would reinterpret (a secret in
        `claude mcp add -e`): see common.program_argv; a refusal is a [FAIL] and exit code 1."""
        if not which(cmd):
            return 127
        sys.stdout.flush()
        try:
            return subprocess.run(program_argv(cmd, args), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL).returncode
        except CommandRefused as e:
            self.fail(str(e))
            return 1
        except OSError:
            return 1

    def interactive(self):
        return not self.opt.yes and can_prompt()

    def ask(self, prompt, hidden):
        try:
            return getpass.getpass(prompt) if hidden else input(prompt)
        except (EOFError, KeyboardInterrupt):
            return ""

    # ------------------------------------------------------------ manifest
    @staticmethod
    def for_client(srv, c):
        return not srv.get("clients") or c in srv["clients"]

    @staticmethod
    def served(srv):
        return srv.get("name") != HUB and not srv.get("direct")

    def candidates(self, srv):
        cmd = srv.get("command")
        if isinstance(cmd, dict):
            cmd = cmd.get(OS_KEY)
        return [cmd] if isinstance(cmd, str) else list(cmd or [])

    def local_command(self, srv):
        """The first command candidate that exists; the first one when none does."""
        cands = self.candidates(srv)
        return next((c for c in cands if self.has(c)), cands[0] if cands else "")

    def local_path(self, srv):
        return os.path.normpath(os.path.join(REPO_DIR, srv["path"]))

    @staticmethod
    def direct_args(srv):
        """The args a client registration gets: headless ones for a desktop app."""
        a = srv.get("headless") if srv.get("headless") is not None else srv.get("args")
        return [x for x in (a or []) if x]

    @staticmethod
    def unversioned(srv):
        return srv.get("kind") in ("local", "command")

    def launch_spec(self, srv, ver):
        extra = self.direct_args(srv)
        kind = srv["kind"]
        if kind == "uvx":
            spec = f"{srv['package']}=={ver}"
            return {"command": "uvx", "args": (["--from", spec, srv["entry"]] if srv.get("entry") else [spec]) + extra}
        if kind == "npx":
            pkg = ["-y", f"{srv['package']}@{ver}"]
            if IS_WIN:
                return {"command": "cmd", "args": ["/c", "npx"] + pkg + extra}
            return {"command": "npx", "args": pkg + extra}
        if kind == "command":
            return {"command": self.local_command(srv), "args": extra}
        return {"command": self.local_command(srv), "args": [self.local_path(srv)] + extra}

    def command_label(self, srv):
        return " ".join([self.local_command(srv)] + self.direct_args(srv))

    def label_of(self, srv, ver):
        if srv["kind"] == "local":
            return self.local_path(srv)
        if srv["kind"] == "command":
            return self.command_label(srv)
        return f"{srv['package']}=={ver}"

    def pin_of(self, srv, cfg):
        """'1.2.3' (pinned), 'latest' (unpinned), 'local' (the repo copy), 'other-path' (a local
        server elsewhere), 'command' (the manifest's program and args), 'other-command'."""
        args = cfg.get("args") or []
        if srv["kind"] == "command":
            want, have = self.local_command(srv), cfg.get("command") or ""
            same_cmd = want.lower() == have.lower() if IS_WIN else want == have
            return "command" if same_cmd and list(args) == self.direct_args(srv) else "other-command"
        if srv["kind"] == "local":
            return "local" if any(a and _same_path(os.path.abspath(a), self.local_path(srv)) for a in args) else "other-path"
        pkg = re.escape(srv["package"])
        for a in args:
            m = re.match(r"^" + pkg + r"(==|@)([0-9]\S*)$", a)
            if m:
                return m.group(2)
            if re.match(r"^" + pkg + r"(@latest)?$", a):
                return "latest"
        return "latest"

    @staticmethod
    def sortable(v):
        return [int(n) if n.isdigit() else 0 for n in re.sub(r"[^0-9.].*$", "", v).split(".")]

    def cmp_ver(self, a, b):
        x, y = self.sortable(a), self.sortable(b)
        n = max(len(x), len(y))
        x, y = x + [0] * (n - len(x)), y + [0] * (n - len(y))
        return (x > y) - (x < y)

    def latest_version(self, srv):
        if self.unversioned(srv):
            return None
        pkg = srv["package"]
        if pkg in self.latest_cache:
            return self.latest_cache[pkg]
        v = None
        if os.environ.get("MCP_MANAGE_LATEST"):
            v = json.loads(os.environ["MCP_MANAGE_LATEST"]).get(pkg) or None
        elif not os.environ.get("MCP_MANAGE_OFFLINE"):
            url = f"https://pypi.org/pypi/{pkg}/json" if srv["kind"] == "uvx" else f"https://registry.npmjs.org/{pkg}/latest"
            try:
                with urllib.request.urlopen(url, timeout=20) as r:
                    j = json.loads(r.read().decode("utf-8"))
                v = j["info"]["version"] if srv["kind"] == "uvx" else j["version"]
            except Exception as e:  # any network or format error: no version, a [WARN]
                self.warn(f"registry lookup failed for {pkg}: {e}")
        self.latest_cache[pkg] = v
        return v

    # ------------------------------------------------------------ client configs
    def read_claude_servers(self):
        if not os.path.exists(self.claude_json):
            return {}
        with open(self.claude_json, encoding="utf-8-sig") as f:
            j = json.load(f)
        out = {}
        for k, s in (j.get("mcpServers") or {}).items():
            out[k] = {"command": s.get("command"), "args": s.get("args") or [], "env": s.get("env") or {}}
        return out

    def read_codex_text(self):
        with open(self.codex_toml, encoding="utf-8", newline="") as f:
            return f.read()

    def write_codex(self, text):
        if not self.codex_backed_up:
            shutil.copyfile(self.codex_toml, self.codex_toml + ".bak")
            self.codex_backed_up = True
        with open(self.codex_toml, "w", encoding="utf-8", newline="") as f:
            f.write(text)

    def client_state(self):
        state = {}
        client = self.opt.client
        if client in ("all", "claude"):
            if self.has("claude"):
                state["claude"] = self.read_claude_servers()
            elif client == "all":
                self.skip("claude CLI not found on PATH")
            else:
                self.fail("claude CLI not found on PATH")
        if client in ("all", "codex"):
            if os.path.exists(self.codex_toml):
                state["codex"] = read_codex_servers(self.read_codex_text())
            elif client == "all":
                self.skip(f"codex config not found ({self.codex_toml})")
            else:
                self.fail(f"codex config not found ({self.codex_toml})")
        return state

    def target_clients(self, srv, state):
        return [c for c in state if self.for_client(srv, c)]

    # ------------------------------------------------------------ MCP hub
    @staticmethod
    def hub_in(state, c):
        return bool(state.get(c)) and HUB in state[c]

    def hub_on(self, state):
        return any(self.hub_in(state, c) for c in state)

    def read_hub_state(self):
        if self.hub_state is None:
            st = {}
            if os.path.exists(self.state_file):
                with open(self.state_file, encoding="utf-8-sig") as f:
                    st = json.load(f) or {}
            st["pins"] = st.get("pins") or {}
            st["servers"] = st.get("servers") or []
            self.hub_state = st
        return self.hub_state

    def write_hub_state(self):
        if not self.state_backed_up and os.path.exists(self.state_file):
            stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            shutil.copyfile(self.state_file, f"{self.state_file}.bak.{stamp}")
        self.state_backed_up = True
        os.makedirs(os.path.dirname(os.path.abspath(self.state_file)), exist_ok=True)
        with open(self.state_file, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(self.hub_state, indent=2, ensure_ascii=False) + "\n")

    def set_hub_pin(self, srv, ver):
        label = f"{srv['package']}=={ver}"
        if self.opt.dry_run:
            self.dry(f"configure {HUB}/{srv['name']}: {label}")
            return
        st = self.read_hub_state()
        if st["pins"].get(srv["name"]) != ver:
            st["pins"][srv["name"]] = ver
            self.write_hub_state()
            self.changed = True
        self.ok(f"{HUB}: {srv['name']} -> {label}")

    def drop_hub_pin(self, srv):
        st = self.read_hub_state()
        if srv["name"] not in st["pins"]:
            self.skip(f"{HUB}: {srv['name']} not pinned")
            return
        if self.opt.dry_run:
            self.dry(f"remove the {HUB} pin of {srv['name']}")
            return
        del st["pins"][srv["name"]]
        self.write_hub_state()
        self.ok(f"{HUB}: removed the pin of {srv['name']}")
        self.changed = True

    def secret_from(self, configs, name, s):
        return next((c[name]["env"][s] for c in configs if name in c and c[name]["env"].get(s)), None)

    def hub_env(self, all_configs):
        """The hub registration's env: what it has, plus the secrets of the servers it serves.
        A missing secret is a [WARN]: only that server fails, behind the hub."""
        env = {}
        for cfgs in all_configs:
            if HUB in cfgs:
                env.update(cfgs[HUB]["env"])
        for srv in [s for s in self.manifest + self.read_hub_state()["servers"] if s and self.served(s)]:
            for s in srv.get("secrets") or []:
                if env.get(s) or self.opt.env.get(s):
                    continue
                v = self.secret_from(all_configs, srv.get("name"), s)
                if not v and self.opt.dry_run:
                    v = "<secret>"
                if not v and self.interactive():
                    v = self.ask(f"  {s} for {srv.get('name')} (through {HUB}): ", True)
                if not v:
                    self.warn(f"{srv.get('name')}: no value for {s}; pass it with: ai mcp install {HUB} --env {s}=<value>")
                    continue
                env[s] = v
        env.update(self.opt.env)
        return env

    def unregister(self, state, c, name, note=""):
        """Remove a server's registration from one client; True when done (or dry-run)."""
        if self.opt.dry_run:
            self.dry(f"remove {c}/{name}{note}")
            return True
        if c == "claude":
            if self.run("claude", ["mcp", "remove", "-s", "user", name]) != 0:
                self.fail(f"claude: could not remove '{name}'")
                return False
        else:
            self.write_codex(remove_codex_server(self.read_codex_text(), name))
        del state[c][name]
        self.ok(f"{c}: removed {name}{note}")
        self.changed = True
        return True

    # ------------------------------------------------------------ list
    def registered_line(self, srv, cfg, mark=""):
        pin = self.pin_of(srv, cfg)
        n = f"{srv['name']}: {mark}"
        if pin == "local":
            return self.ok(f"{n}local ({self.local_path(srv)})")
        if pin == "other-path":
            return self.info(f"{n}points outside the repo -> run update to repoint")
        if pin == "command":
            return self.ok(f"{n}{self.command_label(srv)}")
        if pin == "other-command":
            return self.info(f"{n}configured differently from the manifest -> run update to re-apply")
        latest = self.latest_version(srv)
        shown = latest or "?"
        if pin == "latest":
            self.info(f"{n}unpinned (latest {shown}) -> run update to pin")
        elif latest and pin != latest:
            self.info(f"{n}{pin} -> {latest} available (run update)")
        else:
            self.ok(f"{n}{pin} (latest {shown})")

    def hub_line(self, srv):
        n = f"{srv['name']}: hub, "
        if self.unversioned(srv):
            if srv["kind"] == "local":
                return self.ok(f"{n}local ({self.local_path(srv)})")
            if not self.has(self.local_command(srv)):
                hint = f"; install it first: {srv['install']}" if srv.get("install") else ""
                return self.info(f"{n}{' or '.join(self.candidates(srv))} not found{hint}")
            return self.ok(f"{n}{self.command_label(srv)}")
        pin = self.read_hub_state()["pins"].get(srv["name"])
        latest = self.latest_version(srv)
        shown = latest or "?"
        if not pin:
            self.info(f"{n}unpinned (latest {shown}) -> run install {srv['name']} to pin")
        elif latest and pin != latest:
            self.info(f"{n}{pin} -> {latest} available (run update)")
        else:
            self.ok(f"{n}{pin} (latest {shown})")

    def do_list(self, state):
        managed = [s["name"] for s in self.manifest]
        for c, servers in state.items():
            print(f"== {c}", flush=True)
            hub = self.hub_in(state, c)
            # The hub serves every Hub-served server, whatever its 'clients'.
            for srv in [s for s in self.manifest if self.for_client(s, c) or (hub and self.served(s))]:
                cfg = servers.get(srv["name"])
                if hub and self.served(srv):
                    if cfg:
                        self.info(f"{srv['name']}: registered directly too -> run install {srv['name']} to reach it through {HUB} only")
                    else:
                        self.hub_line(srv)
                    continue
                if not cfg:
                    self.info(f"{srv['name']}: not installed")
                    continue
                self.registered_line(srv, cfg, "direct, " if hub and srv["name"] != HUB else "")
            if hub:
                for o in self.read_hub_state()["servers"]:
                    if o and o.get("name") not in managed:
                        d = f" ({o['description']})" if o.get("description") else ""
                        print(f"  [OVERLAY] {o.get('name')}: hub, this machine only{d}", flush=True)
            for n in sorted(k for k in servers if k not in managed):
                print(f"  [UNMANAGED] {n}", flush=True)

    # ------------------------------------------------------------ writers
    def resolve_env(self, srv, configs):
        """Manifest env, then the secrets (--env, existing config, prompt), then --env overrides.
        None (after a [FAIL]) when a secret is missing."""
        env = {k: str(v) for k, v in (srv.get("env") or {}).items()}
        for s in srv.get("secrets") or []:
            v = self.opt.env.get(s) or self.secret_from(configs, srv["name"], s)
            if not v and self.opt.dry_run:
                v = "<secret>"
            if not v and self.interactive():
                v = self.ask(f"  {s} for {srv['name']}: ", True)
            if not v:
                self.fail(f"{srv['name']}: no value for {s}; pass --env {s}=<value>")
                return None
            env[s] = v
        for k, v in self.opt.env.items():
            if k in env:
                env[k] = v
        return env

    def prefetch(self, srv, ver):
        """Check the launcher works and cache the pinned version, so the first start is fast."""
        key = f"{srv['name']}={ver}"
        if key in self.prefetched:
            return self.prefetched[key]
        good = True
        kind = srv["kind"]
        if self.opt.dry_run:
            pass
        elif kind == "local":
            if not os.path.exists(self.local_path(srv)):
                self.fail(f"{srv['name']}: {self.local_path(srv)} not found")
                good = False
            elif not self.has(self.local_command(srv)):
                self.fail(f"{srv['name']}: {self.local_command(srv)} not found on PATH")
                good = False
        elif kind == "command":
            if not self.has(self.local_command(srv)):
                hint = f"; install it first: {srv['install']}" if srv.get("install") else ""
                self.fail(f"{srv['name']}: {' or '.join(self.candidates(srv))} not found{hint}")
                good = False
        elif kind == "uvx":
            if not self.has("uvx") and IS_WIN:
                self.install_uv()
            if not self.has("uvx"):
                hint = "winget install astral-sh.uv" if IS_WIN else "install uv: https://docs.astral.sh/uv/getting-started/installation/"
                self.fail(f"uvx not found ({hint})")
                good = False
            elif self.run("uvx", ["--from", f"{srv['package']}=={ver}", "python", "-c", "pass"]) != 0:
                self.fail(f"uvx could not fetch {srv['package']}=={ver}")
                good = False
            else:
                self.ok(f"cached {srv['package']}=={ver}")
        elif self.run("npm", ["cache", "add", f"{srv['package']}@{ver}"]) != 0:
            self.fail(f"npm could not fetch {srv['package']}@{ver}")
            good = False
        else:
            self.ok(f"cached {srv['package']}@{ver}")
        self.prefetched[key] = good
        return good

    def install_uv(self):
        """Windows: install uv with winget, then reload PATH from the User and Machine scopes."""
        if not self.has("winget"):
            return
        self.info("uvx not found; installing uv with winget")
        self.run("winget", ["install", "astral-sh.uv", "--scope", "user", "--silent",
                            "--accept-package-agreements", "--accept-source-agreements"])
        try:
            import winreg
            parts = []
            for root, sub in ((winreg.HKEY_CURRENT_USER, "Environment"),
                              (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
                try:
                    with winreg.OpenKey(root, sub) as k:
                        parts.append(winreg.ExpandEnvironmentStrings(winreg.QueryValueEx(k, "Path")[0]))
                except OSError:
                    pass
            if parts:
                os.environ["PATH"] = ";".join(parts)
        except ImportError:
            pass
        self.has_cache.clear()

    def write_server(self, srv, ver, clients, state, all_configs, env=None):
        label = self.label_of(srv, ver)
        if env is None:
            env = self.resolve_env(srv, all_configs)
        if env is None or not self.prefetch(srv, ver):
            return
        spec = self.launch_spec(srv, ver)
        for c in clients:
            if self.opt.dry_run:
                self.dry(f"configure {c}/{srv['name']}: {label}")
                state[c][srv["name"]] = dict(spec, env=env)
                continue
            if c == "claude":
                # `mcp add` with -e flags, not add-json: a JSON argument loses its quotes through a claude.cmd shim.
                args = ["mcp", "add", "-s", "user", "-t", "stdio", srv["name"]]
                for k, v in env.items():
                    args += ["-e", f"{k}={v}"]
                args += ["--", spec["command"]] + spec["args"]
                if srv["name"] in state["claude"]:
                    self.run("claude", ["mcp", "remove", "-s", "user", srv["name"]])
                if self.run("claude", args) != 0:
                    self.fail(f"claude: could not write '{srv['name']}'")
                    continue
            else:
                self.write_codex(set_codex_server(self.read_codex_text(), srv, spec, env))
            state[c][srv["name"]] = dict(spec, env=env)
            self.ok(f"{c}: {srv['name']} -> {label}")
            self.changed = True

    def install_hub(self, hub_srv, clients, state, all_configs):
        """Register the hub, move the Pins of the servers it serves into the Hub state file and
        unregister them; Direct servers keep their own registration."""
        self.write_server(hub_srv, None, clients, state, all_configs, self.hub_env(all_configs))
        hub_clients = [c for c in clients if self.hub_in(state, c)]
        pins = {}
        for c in hub_clients:
            for srv in self.manifest:
                if self.served(srv) and not self.unversioned(srv) and srv["name"] in state[c]:
                    p = self.pin_of(srv, state[c][srv["name"]])
                    if p != "latest" and (not pins.get(srv["name"]) or self.cmp_ver(p, pins[srv["name"]]) > 0):
                        pins[srv["name"]] = p
        st = self.read_hub_state()
        for srv in [s for s in self.manifest if s["name"] in pins]:
            have = st["pins"].get(srv["name"])
            if not have or self.cmp_ver(pins[srv["name"]], have) > 0:
                self.set_hub_pin(srv, pins[srv["name"]])
        for c in hub_clients:
            for srv in [s for s in self.manifest if self.served(s) and s["name"] in state[c]]:
                self.unregister(state, c, srv["name"], f" (served by {HUB})")
            for srv in [s for s in self.manifest if s.get("direct") and s["name"] != HUB and self.for_client(s, c)]:
                if srv["name"] in state[c]:
                    self.info(f"{c}: {srv['name']} stays registered (direct)")
                else:
                    self.info(f"{c}: {srv['name']} is direct and not installed (ai mcp install {srv['name']})")

    def install_via_hub(self, srv, ver, state):
        """A Hub-served server once the hub is on: its Pin goes to the Hub state file, and a
        leftover registration in a client with the hub is removed."""
        if not self.prefetch(srv, ver):
            return
        if ver:
            self.set_hub_pin(srv, ver)
        else:
            self.ok(f"{HUB}: {srv['name']} -> {self.label_of(srv, ver)}")
        for c in [c for c in state if self.hub_in(state, c) and srv["name"] in state[c]]:
            self.unregister(state, c, srv["name"], f" (served by {HUB})")
        for s in srv.get("secrets") or []:
            if any(self.hub_in(state, c) and not (state[c][HUB].get("env") or {}).get(s) for c in state):
                self.warn(f"{srv['name']}: {s} is not in the {HUB} registration; pass it with: "
                          f"ai mcp install {HUB} --env {s}=<value>")

    def select_servers(self, names, verb):
        known = [s["name"] for s in self.manifest]
        for n in names:
            if n not in known:
                hint = "; remove it with `claude mcp remove` / `codex mcp remove`" if verb == "remove" else ""
                raise UsageError(f"'{n}' is not in the MCP manifest (known: {', '.join(known)}){hint}")
        return [s for s in self.manifest if s["name"] in names]

    def read_install_choice(self, state):
        print("MCP servers in the manifest:")
        for i, srv in enumerate(self.manifest, 1):
            where = ", ".join(f"{c} {'installed' if srv['name'] in state[c] else 'missing'}"
                              for c in self.target_clients(srv, state))
            print(f"  {i}. {srv['name']:<16} {srv.get('description', '')} [{where}]")
        a = self.ask("Install which? (numbers, a = all, empty = cancel) ", False).strip().lower()
        if a == "a":
            return [s["name"] for s in self.manifest if s["name"] != HUB]
        picks = [x for x in re.split(r"[\s,]+", a) if x.isdigit() and 1 <= int(x) <= len(self.manifest)]
        return [self.manifest[int(x) - 1]["name"] for x in picks]

    def do_install(self, state, all_configs):
        names = self.opt.names
        if self.opt.all:
            names = [s["name"] for s in self.manifest if s["name"] != HUB]
        elif not names:
            if not self.interactive():
                raise UsageError("install needs server names or --all when not interactive (see: ai mcp list)")
            names = self.read_install_choice(state)
            if not names:
                self.skip("nothing selected")
                return
        # The hub first, so the servers named with it are installed behind it.
        selected = sorted(self.select_servers(names, "install"), key=lambda s: s["name"] != HUB)
        for srv in selected:
            clients = self.target_clients(srv, state)
            if not clients:
                self.skip(f"{srv['name']}: not for {'/'.join(state)}")
                continue
            if srv["name"] == HUB:
                self.install_hub(srv, clients, state, all_configs)
                continue
            served = self.served(srv)
            via_hub = served and self.hub_on(state)
            direct = [c for c in clients if not (served and self.hub_in(state, c))]
            ver = None
            if not self.unversioned(srv):
                state_pin = self.read_hub_state()["pins"].get(srv["name"]) if served else None
                pins = [self.pin_of(srv, state[c][srv["name"]]) for c in direct if srv["name"] in state[c]] + [state_pin]
                pins = [p for p in pins if p and p != "latest"]
                best = None
                for p in pins:
                    if best is None or self.cmp_ver(p, best) > 0:
                        best = p
                ver = best or self.latest_version(srv)
                if not ver:
                    self.fail(f"{srv['name']}: no pin and registry unreachable")
                    continue
            if via_hub:
                self.install_via_hub(srv, ver, state)
            if direct:
                self.write_server(srv, ver, direct, state, all_configs)

    def do_update(self, state, all_configs):
        targets = self.select_servers(self.opt.names, "update") if self.opt.names else self.manifest
        for srv in targets:
            served = self.served(srv)
            via_hub = served and self.hub_on(state)
            clients = [c for c in self.target_clients(srv, state)
                       if srv["name"] in state[c] and not (served and self.hub_in(state, c))]
            if not clients and not via_hub:
                self.skip(f"{srv['name']}: not installed (use install)")
                continue
            ver = None
            if not self.unversioned(srv):
                ver = self.latest_version(srv)
                if not ver:
                    self.fail(f"{srv['name']}: registry unreachable")
                    continue
            want = srv["kind"] if self.unversioned(srv) else ver
            if via_hub:
                pin = self.read_hub_state()["pins"].get(srv["name"])
                if self.unversioned(srv) or pin == ver:
                    self.ok(f"{HUB}: {srv['name']} up to date ({want})")
                elif not pin and not self.opt.names:
                    self.skip(f"{HUB}: {srv['name']} unpinned (install {srv['name']} to pin)")
                elif self.prefetch(srv, ver):
                    self.set_hub_pin(srv, ver)
            stale = [c for c in clients if self.pin_of(srv, state[c][srv["name"]]) != want]
            for c in clients:
                if c not in stale:
                    self.ok(f"{c}: {srv['name']} up to date ({want})")
            if stale:
                self.write_server(srv, ver, stale, state, all_configs)

    def do_remove(self, state):
        if not self.opt.names:
            raise UsageError("remove needs server names")
        for srv in self.select_servers(self.opt.names, "remove"):
            if self.served(srv) and self.hub_on(state) and not self.unversioned(srv):
                self.drop_hub_pin(srv)
            removed = False
            for c in list(state):
                if srv["name"] not in state[c]:
                    self.skip(f"{c}: {srv['name']} not installed")
                    continue
                removed = self.unregister(state, c, srv["name"]) or removed
            if srv["name"] == HUB and removed:
                self.info(f"the servers {HUB} served are no longer reachable; register the ones you use "
                          "directly: ai mcp install <name>...")

    def main(self):
        state = self.client_state()
        # Both clients' configs, for secrets kept in either one.
        all_configs = []
        if os.path.exists(self.claude_json):
            all_configs.append(self.read_claude_servers())
        if os.path.exists(self.codex_toml):
            all_configs.append(read_codex_servers(self.read_codex_text()))
        cmd = self.opt.command
        if cmd == "list":
            self.do_list(state)
        elif cmd == "install":
            self.do_install(state, all_configs)
        elif cmd == "update":
            self.do_update(state, all_configs)
        else:
            self.do_remove(state)
        if self.changed:
            print("Restart Claude Code / Codex to load the new MCP config.", flush=True)
        return 1 if self.failed else 0


# ============================================================================
# CLI
# ============================================================================

def build_parser():
    raw = argparse.RawDescriptionHelpFormatter
    parser = argparse.ArgumentParser(
        allow_abbrev=False, prog="ai mcp", formatter_class=raw,
        usage="ai mcp [list|install|update|remove] [names...] [options]",
        description="\n\n".join(__doc__.split("\n\n")[1:-1]),
        epilog="commands:\n"
               "  list                managed servers per client: pin vs latest, plus unmanaged ones (default)\n"
               "  install [names...]  install (or re-apply) these servers; keeps an existing pin, else pins the\n"
               "                      latest published version; without names: asks which (--all: every one\n"
               "                      except mcp-hub); install mcp-hub moves the Hub-served servers behind it\n"
               "  update [names...]   move pins to the latest version (default: every installed server)\n"
               "  remove <names...>   remove managed servers (unmanaged ones are refused)\n\n"
               "examples:\n"
               "  ai mcp install jupyter --env JUPYTER_TOKEN=<token>\n"
               "  ai mcp update jupyter --client codex\n"
               "  ai mcp install mcp-hub --dry-run")
    parser.add_argument("command", nargs="?", default="list", choices=COMMANDS, help=argparse.SUPPRESS)
    parser.add_argument("names", nargs="*", help=argparse.SUPPRESS)
    parser.add_argument("--client", choices=("all", "claude", "codex"), default="all",
                        help="clients to act on (default all; a server's 'clients' narrows it)")
    parser.add_argument("--all", action="store_true", help="install: every server of the manifest except mcp-hub")
    parser.add_argument("--env", action="append", default=[], metavar="NAME=VALUE",
                        help="an env value, e.g. a secret (repeatable)")
    parser.add_argument("--yes", action="store_true",
                        help="never prompt (install without names then fails; a missing secret fails)")
    add_dry_run(parser)
    return parser


def main(argv):
    parser = build_parser()
    opt = parser.parse_intermixed_args(argv)
    env = {}
    for pair in opt.env:
        m = ENV_RE.match(pair)
        if not m:
            parser.error(f"--env expects NAME=VALUE, got '{pair}'")
        env[m.group(1)] = m.group(2)
    opt.env = env
    try:
        return Manager(opt).main()
    except UsageError as e:
        tag("FAIL", str(e))
        return 2
    except (OSError, ValueError, KeyError) as e:
        tag("FAIL", f"ai mcp {opt.command}: {e}")
        return 1
