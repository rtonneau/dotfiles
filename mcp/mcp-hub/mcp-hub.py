#!/usr/bin/env python3
"""
mcp-hub - the MCP hub: one MCP server (stdio) in front of the Hub-served servers of the
MCP manifest (scripts/shared/mcp-servers.json) and the Hub overlay.

It does not re-expose their tools (ADR 0002). Its own tools:
    list_servers            every Hub-served server: description, status, mode, launch command
    describe(server)        a server's instructions and tool schemas (starts it if needed)
    call(server, tool, ...) runs one of its tools and returns the result unchanged
    reconnect(server)       restarts it, trying Live mode again (after opening the app)
Management tools, refused without confirm: true (the agent asks the user first):
    install/update/remove   run `ai mcp` (scripts/managers/run.py, with this Python) with --yes; dry_run: true
                            needs no confirm. A server whose Pin changed restarts on next use.
    add(entry)              writes a server (MCP manifest format, validated) to the Hub overlay
    adopt(server)           moves an overlay server into the MCP manifest (then commit the repo change)
The Hub state file and the manifest are backed up to <file>.bak.<UTC stamp> before a change.

A Hub-served server starts on first use and runs until the hub exits. A server with `live` and
`headless` args (a desktop app) is tried in Live mode first, then in Headless mode. A server that
crashes is restarted once; after a second crash it is reported failed until `reconnect`.
Direct servers (`"direct": true`) and mcp-hub itself are not served.

Usage:
    python mcp-hub.py

Environment:
    MCP_HUB_MANIFEST       manifest file (default: scripts/shared/mcp-servers.json of this repo)
    MCP_HUB_STATE          Hub state file: Pins and Hub overlay (default ~/.config/mcp-hub/state.json)
    MCP_HUB_LOGS           folder for each server's stderr (default ~/.config/mcp-hub/logs)
    MCP_HUB_LIVE_TIMEOUT   seconds a Live mode start may take before Headless mode (default 10)
    MCP_HUB_START_TIMEOUT  seconds a start may take (default 120: uvx/npx may download)
    MCP_HUB_CALL_TIMEOUT   seconds a forwarded request (or an `ai mcp` run) may take (default 600)
    MCP_HUB_MANAGE         a script run instead of `ai mcp` (tests): .py via python, else bash
Secrets reach the servers through the hub's own environment (set in its client registration).

Requires Python 3.8+ with no external dependencies (3.10+ for install, update and remove,
which run `ai mcp`).
"""

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

HUB_NAME = "mcp-hub"
HUB_VERSION = "1.0.0"
PROTOCOL_VERSIONS = ["2025-06-18", "2025-03-26", "2024-11-05"]
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
IS_WINDOWS = os.name == "nt"


def env_path(name, default):
    return os.path.expanduser(os.environ.get(name) or default)


def env_seconds(name, default):
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return float(default)


MANIFEST = env_path("MCP_HUB_MANIFEST", os.path.join(REPO, "scripts", "shared", "mcp-servers.json"))
STATE = env_path("MCP_HUB_STATE", "~/.config/mcp-hub/state.json")
LOGS = env_path("MCP_HUB_LOGS", "~/.config/mcp-hub/logs")
LIVE_TIMEOUT = env_seconds("MCP_HUB_LIVE_TIMEOUT", 10)
START_TIMEOUT = env_seconds("MCP_HUB_START_TIMEOUT", 120)
CALL_TIMEOUT = env_seconds("MCP_HUB_CALL_TIMEOUT", 600)


def log(msg):
    sys.stderr.write("mcp-hub: %s\n" % msg)
    sys.stderr.flush()


# ------------------------------------------------------------------ manifest and state
def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as e:
        log("cannot read %s: %s" % (path, e))
        return default


def load_servers():
    """{name: entry} of the Hub-served servers: manifest first, then Hub overlay entries."""
    manifest = read_json(MANIFEST, {}).get("servers", [])
    state = read_json(STATE, {})
    out = {}
    for source, entries in (("manifest", manifest), ("overlay", state.get("servers", []))):
        for s in entries:
            name = s.get("name")
            if not name or name == HUB_NAME or s.get("direct"):
                continue
            if name in out:
                log("overlay server '%s' ignored: the manifest has one of that name" % name)
                continue
            out[name] = dict(s, source=source)
    return out, state.get("pins", {})


def stamp():
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())


def backup(path):
    """Copies a file to <path>.bak.<UTC stamp> before a change; returns the backup path (None: no file)."""
    if not os.path.isfile(path):
        return None
    dest = "%s.bak.%s" % (path, stamp())
    shutil.copy2(path, dest)
    return dest


def write_state(state):
    """Writes the Hub state file as `ai mcp` does (2-space JSON), after a backup."""
    saved = backup(STATE)
    os.makedirs(os.path.dirname(os.path.abspath(STATE)), exist_ok=True)
    with open(STATE, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(state, indent=2, ensure_ascii=False) + "\n")
    return saved


# The rules of the MCP manifest (as tests/managers/ai-mcp.test.js checks them).
KINDS = ("uvx", "npx", "local", "command")
CLIENTS = ("claude", "codex")
ENTRY_KEYS = ("name", "description", "kind", "package", "entry", "path", "command", "args", "live",
              "headless", "direct", "env", "secrets", "clients", "codex", "install")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
ENV_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
PACKAGE_RE = re.compile(r"^(@[a-z0-9._-]+/)?[A-Za-z0-9._-]+$")


def entry_errors(s):
    """What is wrong with a manifest entry, as a list of messages (empty: valid)."""
    if not isinstance(s, dict):
        return ["an entry is an object"]
    errs = []
    str_list = lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v)
    program = lambda p: isinstance(p, str) or (isinstance(p, list) and p and str_list(p))
    command_ok = lambda c: isinstance(c, str) or (isinstance(c, dict) and program(c.get("windows")) and program(c.get("linux")))
    errs += ["unknown key '%s'" % k for k in s if k not in ENTRY_KEYS]
    if not isinstance(s.get("name"), str) or not NAME_RE.match(s["name"]):
        errs.append("name: lowercase letters, digits, '-' and '_'")
    if not isinstance(s.get("description"), str) or not s["description"]:
        errs.append("description: a one-line string")
    kind = s.get("kind")
    if kind not in KINDS:
        errs.append("kind: one of %s" % ", ".join(KINDS))
    elif kind == "local":
        if "package" in s:
            errs.append("package: not for a local server")
        p = s.get("path")
        if not isinstance(p, str) or os.path.isabs(p):
            errs.append("path: a repo-relative path to the server script")
        elif not os.path.isfile(os.path.join(REPO, p)):
            errs.append("path: %s is not in the repo" % p)
        if not command_ok(s.get("command")):
            errs.append("command: a program, or { \"windows\": ..., \"linux\": ... }")
    elif kind == "command":
        if "package" in s or "path" in s:
            errs.append("package and path: not for a command server")
        if not command_ok(s.get("command")):
            errs.append("command: a program, or { \"windows\": ..., \"linux\": ... }")
    else:
        if not isinstance(s.get("package"), str) or not PACKAGE_RE.match(s["package"]):
            errs.append("package: the %s package name" % kind)
        if "path" in s or "command" in s:
            errs.append("path and command: not for a %s server" % kind)
        if "entry" in s and kind != "uvx":
            errs.append("entry: only for uvx")
    for k in ("args", "live", "headless"):
        if k in s and not str_list(s[k]):
            errs.append("%s: a list of strings" % k)
    if "live" in s and "headless" not in s:
        errs.append("live needs headless")
    if "args" in s and ("live" in s or "headless" in s):
        errs.append("args and live/headless are exclusive")
    if "direct" in s and s["direct"] is not True:
        errs.append("direct: true or absent")
    env = s.get("env", {})
    if not isinstance(env, dict) or not all(ENV_RE.match(k) and isinstance(v, str) for k, v in env.items()):
        errs.append("env: { NAME: \"string\" }")
    secrets = s.get("secrets", [])
    if not str_list(secrets) or not all(ENV_RE.match(n) for n in secrets):
        errs.append("secrets: a list of env var names (never values)")
    elif isinstance(env, dict) and any(n in env for n in secrets):
        errs.append("secrets: a secret has no value in env")
    if "clients" in s and not (str_list(s["clients"]) and s["clients"] and all(c in CLIENTS for c in s["clients"])):
        errs.append("clients: a list of %s" % ", ".join(CLIENTS))
    if "codex" in s and not (isinstance(s["codex"], dict) and all(
            k in ("startup_timeout_sec", "tool_timeout_sec") and isinstance(v, (int, float)) for k, v in s["codex"].items())):
        errs.append("codex: { startup_timeout_sec, tool_timeout_sec } numbers")
    if "install" in s and (kind != "command" or not isinstance(s["install"], str)):
        errs.append("install: a hint string, only for command servers")
    return errs


def json_inline(v):
    """One-line JSON in the manifest's style: { "k": v } and ["a", "b"]."""
    if isinstance(v, dict):
        return "{ %s }" % ", ".join("%s: %s" % (json.dumps(k), json_inline(x)) for k, x in v.items()) if v else "{}"
    if isinstance(v, list):
        return "[%s]" % ", ".join(json_inline(x) for x in v)
    return json.dumps(v, ensure_ascii=False)


def manifest_entry_text(entry, nl):
    """A server object as the manifest writes one: a key per line, values on one line except an
    env of several variables (one per line)."""
    lines = []
    for k, v in entry.items():
        text = json_inline(v)
        if k == "env" and isinstance(v, dict) and len(v) > 1:
            text = "{" + nl + ("," + nl).join("        %s: %s" % (json.dumps(a), json_inline(b))
                                              for a, b in v.items()) + nl + "      }"
        lines.append("      %s: %s" % (json.dumps(k), text))
    return "    {" + nl + ("," + nl).join(lines) + nl + "    }"


def append_to_manifest(entry):
    """Adds an entry after the last server of the manifest, leaving the rest of the text as it is."""
    with open(MANIFEST, encoding="utf-8", newline="") as f:
        text = f.read()
    nl = "\r\n" if "\r\n" in text else "\n"
    end = re.search(r"\}(\s*\]\s*\}\s*)$", text)
    if not end:
        raise ServerError("cannot find the end of the server list in %s" % MANIFEST)
    new = text[:end.start() + 1] + "," + nl + manifest_entry_text(entry, nl) + end.group(1)
    json.loads(new)  # never write a manifest that does not parse
    saved = backup(MANIFEST)
    with open(MANIFEST, "w", encoding="utf-8", newline="") as f:
        f.write(new)
    return saved


def manage_argv(command, names, client, dry_run):
    """argv to run `ai mcp` without prompts: scripts/managers/run.py of this repo with this Python
    (no PATH lookup), or the MCP_HUB_MANAGE script (tests: .py via this Python, else bash)."""
    script = os.environ.get("MCP_HUB_MANAGE")
    if not script:
        base = [sys.executable, "-I", os.path.join(REPO, "scripts", "managers", "run.py"), "ai", "mcp"]
    elif script.endswith(".py"):
        base = [sys.executable, script]
    else:
        prog = find_program(["bash"])
        if not prog:
            raise ServerError("bash not found: it runs %s" % script)
        base = [prog, script]
    argv = base + [command] + names + ["--yes"]
    if client:
        argv += ["--client", client]
    return argv + (["--dry-run"] if dry_run else [])


ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
MANAGE = ("install", "update", "remove")  # the hub tools that run `ai mcp`


def candidates(entry):
    cmd = entry.get("command")
    if isinstance(cmd, dict):
        cmd = cmd.get("windows" if IS_WINDOWS else "linux")
    return cmd if isinstance(cmd, list) else [cmd] if cmd else []


def find_program(names):
    for n in names:
        found = shutil.which(n) or (n if os.path.isfile(n) else None)
        if found:
            return found
    return None


def launch_argv(entry, pin, mode):
    """argv to start a server in a mode ('live', 'headless' or 'default'); None when its program is missing."""
    extra = entry.get(mode) if mode in ("live", "headless") else entry.get("args")
    extra = list(extra or [])
    kind = entry.get("kind")
    if kind == "uvx":
        spec = "%s==%s" % (entry["package"], pin) if pin else entry["package"]
        prog = find_program(["uvx"])
        base = ["--from", spec, entry["entry"]] if entry.get("entry") else [spec]
        return [prog] + base + extra if prog else None
    if kind == "npx":
        spec = "%s@%s" % (entry["package"], pin) if pin else entry["package"]
        prog = find_program(["npx"])
        return [prog, "-y", spec] + extra if prog else None
    prog = find_program(candidates(entry))
    if not prog:
        return None
    if kind == "local":
        return [prog, os.path.normpath(os.path.join(REPO, entry["path"]))] + extra
    return [prog] + extra


def modes_of(entry):
    if entry.get("headless") is not None:
        return ["live", "headless"] if entry.get("live") is not None else ["headless"]
    return ["default"]


# ------------------------------------------------------------------ a Hub-served server
class ServerError(Exception):
    pass


class Child:
    """One Hub-served server process, spoken to as an MCP client over stdio."""

    def __init__(self, name, entry, pin):
        self.name, self.entry, self.pin = name, entry, pin
        self.lock = threading.RLock()
        self.proc = None
        self.status = "stopped"  # stopped | running | failed
        self.mode = None
        self.error = None
        self.restarts = 0
        self.info = {}
        self.tools = None
        self.next_id = 0
        self.write_lock = threading.Lock()

    # -- process
    def alive(self):
        # A server that closed its stdout can no longer answer, even before its exit is seen.
        p = self.proc
        return p is not None and p.poll() is None and not p.hub_eof.is_set()

    def _spawn(self, argv):
        os.makedirs(LOGS, exist_ok=True)
        logf = open(os.path.join(LOGS, "%s.log" % self.name), "ab")
        logf.write(("\n--- %s start: %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), " ".join(argv))).encode("utf-8"))
        logf.flush()
        env = dict(os.environ)
        for k, v in (self.entry.get("env") or {}).items():
            env.setdefault(k, str(v))
        flags = subprocess.CREATE_NO_WINDOW if IS_WINDOWS else 0
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=logf,
                                env=env, creationflags=flags)
        logf.close()
        proc.hub_eof = threading.Event()
        proc.hub_pending = {}  # request id -> slot, per process so a dead one never fails the next
        threading.Thread(target=self._reader, args=(proc,), daemon=True).start()
        return proc

    def _reader(self, proc):
        for raw in proc.stdout:
            line = raw.strip()
            if not line:
                continue
            try:
                msg = json.loads(line.decode("utf-8"))
            except ValueError:
                continue
            if "id" in msg and ("result" in msg or "error" in msg):
                slot = proc.hub_pending.pop(msg["id"], None)
                if slot:
                    slot["msg"] = msg
                    slot["event"].set()
            elif "id" in msg and "method" in msg:
                # A request from the server (sampling, roots...): the hub offers none.
                self._send({"jsonrpc": "2.0", "id": msg["id"],
                            "error": {"code": -32601, "message": "not supported by mcp-hub"}}, proc)
            elif msg.get("method") == "notifications/tools/list_changed":
                self.tools = None
        # EOF: the process ended; fail what is still waiting.
        proc.hub_eof.set()
        for slot in list(proc.hub_pending.values()):
            slot["event"].set()

    def _send(self, msg, proc=None):
        proc = proc or self.proc
        data = (json.dumps(msg, separators=(",", ":")) + "\n").encode("utf-8")
        with self.write_lock:
            proc.stdin.write(data)
            proc.stdin.flush()

    def request(self, method, params=None, timeout=None):
        proc = self.proc
        if proc is None or proc.poll() is not None:
            raise ServerError("%s is not running" % self.name)
        with self.write_lock:
            self.next_id += 1
            rid = self.next_id
        slot = {"event": threading.Event(), "msg": None}
        proc.hub_pending[rid] = slot
        msg = {"jsonrpc": "2.0", "id": rid, "method": method}
        if params is not None:
            msg["params"] = params
        try:
            self._send(msg, proc)
        except OSError as e:
            proc.hub_pending.pop(rid, None)
            raise ServerError("%s: write failed (%s)" % (self.name, e))
        deadline = time.monotonic() + (timeout or CALL_TIMEOUT)
        while not slot["event"].wait(0.2):
            if proc.poll() is not None and proc.hub_eof.is_set():
                break  # it died before reading the request
            if time.monotonic() > deadline:
                proc.hub_pending.pop(rid, None)
                raise ServerError("%s: no answer to %s within %ss" % (self.name, method, int(timeout or CALL_TIMEOUT)))
        if slot["msg"] is None:
            raise ServerError("%s exited (see %s)" % (self.name, os.path.join(LOGS, self.name + ".log")))
        if "error" in slot["msg"]:
            err = slot["msg"]["error"]
            raise ServerError("%s: %s" % (self.name, err.get("message", err)))
        return slot["msg"]["result"]

    def _kill(self):
        proc, self.proc = self.proc, None
        if proc is None or proc.poll() is not None:
            return
        try:
            if IS_WINDOWS:
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                proc.terminate()
            proc.wait(5)
        except Exception:
            proc.kill()

    def _start_mode(self, mode, timeout):
        argv = launch_argv(self.entry, self.pin, mode)
        if argv is None:
            hint = self.entry.get("install")
            raise ServerError("%s: program not found (%s)%s" % (
                self.name, " or ".join(candidates(self.entry)) or self.entry.get("kind"),
                "; install it first: %s" % hint if hint else ""))
        self.proc = self._spawn(argv)
        try:
            self.info = self.request("initialize", {
                "protocolVersion": PROTOCOL_VERSIONS[0], "capabilities": {},
                "clientInfo": {"name": HUB_NAME, "version": HUB_VERSION}}, timeout)
            self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except (ServerError, OSError):
            self._kill()
            raise
        self.mode, self.status, self.error, self.tools = mode, "running", None, None

    def start(self):
        """Starts the server: Live mode first when it has one, then Headless mode."""
        errors = []
        for mode in modes_of(self.entry):
            timeout = LIVE_TIMEOUT if mode == "live" else START_TIMEOUT
            try:
                self._start_mode(mode, timeout)
                return
            except ServerError as e:
                errors.append(str(e))
        self.status, self.mode, self.error = "failed", None, "; ".join(errors)
        raise ServerError(self.error)

    def ensure(self):
        with self.lock:
            if self.alive() and self.status == "running":
                return
            if self.status == "failed":
                raise ServerError("%s failed: %s (reconnect to try again)" % (self.name, self.error))
            if self.status == "running":  # it was running and has died
                if self.restarts >= 1:
                    self.status, self.error = "failed", "crashed twice"
                    self._kill()
                    raise ServerError("%s crashed again; reconnect to try again (log: %s)" % (
                        self.name, os.path.join(LOGS, self.name + ".log")))
                self.restarts += 1
                log("%s exited; restarting it" % self.name)
            self.start()

    def reconnect(self):
        with self.lock:
            self._kill()
            self.status, self.mode, self.error, self.restarts, self.tools = "stopped", None, None, 0, None
            self.start()

    def stop(self):
        with self.lock:
            self._kill()

    def retarget(self, entry, pin):
        """A new entry or Pin: the running process is stopped, the next use starts the new one."""
        with self.lock:
            self._kill()
            self.entry, self.pin = entry, pin
            self.status, self.mode, self.error, self.restarts, self.tools = "stopped", None, None, 0, None

    # -- MCP
    def list_tools(self):
        self.ensure()
        if self.tools is None:
            tools, cursor = [], None
            while True:
                r = self.request("tools/list", {"cursor": cursor} if cursor else {})
                tools += r.get("tools", [])
                cursor = r.get("nextCursor")
                if not cursor:
                    break
            self.tools = tools
        return self.tools

    def call(self, tool, arguments):
        # Not retried when the server dies during the call: the tool may have had an effect.
        # The next use restarts it (once).
        self.ensure()
        try:
            return self.request("tools/call", {"name": tool, "arguments": arguments or {}})
        except ServerError as e:
            if self.alive():
                raise
            raise ServerError("%s; it is restarted on next use" % e)

    def summary(self):
        modes = modes_of(self.entry)
        argv = {m: launch_argv(self.entry, self.pin, m) for m in modes}
        out = {
            "name": self.name,
            "description": self.entry.get("description", ""),
            "source": self.entry["source"],
            "kind": self.entry.get("kind"),
            "status": "running" if self.status == "running" and self.alive() else
                      "stopped" if self.status == "running" else self.status,
            "mode": self.mode if self.status == "running" else None,
            "modes": modes,
            "launch": {m: a for m, a in argv.items()},
        }
        if self.pin:
            out["pin"] = self.pin
        if self.error:
            out["error"] = self.error
        return out


# ------------------------------------------------------------------ the hub
class Hub:
    def __init__(self):
        servers, pins = load_servers()
        self.children = {n: Child(n, e, pins.get(n)) for n, e in servers.items()}
        self.reload_lock = threading.Lock()

    def reload(self):
        """Reads the manifest and the Hub state file again: new servers are added, removed ones
        stopped, and a server whose entry or Pin changed is restarted on next use."""
        with self.reload_lock:
            servers, pins = load_servers()
            children = {}
            for n, e in servers.items():
                c = self.children.get(n)
                if c is None:
                    c = Child(n, e, pins.get(n))
                elif c.entry != e or c.pin != pins.get(n):
                    c.retarget(e, pins.get(n))
                children[n] = c
            for n, c in self.children.items():
                if n not in children:
                    c.stop()
            changed = set(children) != set(self.children)
            self.children = children  # one assignment: threads reading the old dict are not disturbed
        if changed:
            send({"jsonrpc": "2.0", "method": "notifications/tools/list_changed"})

    def child(self, name):
        c = self.children.get(name)
        if c is None:
            raise ServerError("unknown server '%s' (known: %s)" % (name, ", ".join(sorted(self.children)) or "none"))
        return c

    def instructions(self):
        lines = [
            "mcp-hub is the entry point to the MCP servers of this machine. Their tools are not listed "
            "here: call describe(server) to get a server's instructions and tool schemas, then "
            "call(server, tool, arguments). list_servers shows status and mode. A server for a desktop "
            "app attaches to the running app (Live mode) or, when it is closed, runs without a window "
            "(Headless mode); after opening the app, reconnect(server) attaches to it.",
            "",
            "install, update and remove (run ai mcp), add (a server for this machine only, in the Hub "
            "overlay) and adopt (moves an overlay server into the MCP manifest, for every machine) change "
            "this machine's setup: ask the user first, and pass confirm: true only after they agree. "
            "install, update and remove take dry_run: true to show what they would do.",
            "", "Servers:"]
        for n in sorted(self.children):
            lines.append("- %s: %s" % (n, self.children[n].entry.get("description", "")))
        return "\n".join(lines)

    def tools(self):
        server = {"type": "string", "description": "server name, from list_servers",
                  "enum": sorted(self.children)} if self.children else {"type": "string"}
        any_server = {"type": "string", "description": "a server of the MCP manifest (mcp-hub included)"}
        client = {"type": "string", "enum": ["all", "claude", "codex"], "description": "clients to act on (default all)"}
        dry_run = {"type": "boolean", "description": "show what would change, change nothing (no confirm needed)"}
        confirm = {"type": "boolean", "description": "true only after the user agreed to this change"}
        gate = "Ask the user first; refused without confirm: true."
        return [
            {"name": "list_servers",
             "description": "List the servers behind mcp-hub: description, status (stopped, running, failed), "
                            "mode (live, headless, default) and launch command.",
             "inputSchema": {"type": "object", "properties": {}}},
            {"name": "describe",
             "description": "A server's instructions and tool schemas (name, description, inputSchema). "
                            "Starts the server if needed. Read it before the first call to a server.",
             "inputSchema": {"type": "object", "properties": {"server": server}, "required": ["server"]}},
            {"name": "call",
             "description": "Run a tool of a server and return its result unchanged.",
             "inputSchema": {"type": "object", "properties": {
                 "server": server,
                 "tool": {"type": "string", "description": "tool name, from describe"},
                 "arguments": {"type": "object", "description": "the tool's arguments, per its inputSchema"}},
                 "required": ["server", "tool"]}},
            {"name": "reconnect",
             "description": "Restart a server, trying Live mode again (attach to the desktop app once it runs). "
                            "Also clears a failed status.",
             "inputSchema": {"type": "object", "properties": {"server": server}, "required": ["server"]}},
            {"name": "install",
             "description": "Install a server of the MCP manifest with ai mcp (a Hub-served one gets its Pin "
                            "in the Hub state file; mcp-hub itself moves the servers it serves behind it). "
                            "Returns ai mcp's output and exit status. " + gate,
             "inputSchema": {"type": "object", "properties": {
                 "server": any_server, "client": client, "dry_run": dry_run, "confirm": confirm},
                 "required": ["server"]}},
            {"name": "update",
             "description": "Move Pins to the latest version with ai mcp (default: every installed server). "
                            "Returns ai mcp's output and exit status. " + gate,
             "inputSchema": {"type": "object", "properties": {
                 "server": any_server, "client": client, "dry_run": dry_run, "confirm": confirm}}},
            {"name": "remove",
             "description": "Remove a server with ai mcp (remove mcp-hub rolls the hub back). "
                            "Returns ai mcp's output and exit status. " + gate,
             "inputSchema": {"type": "object", "properties": {
                 "server": any_server, "client": client, "dry_run": dry_run, "confirm": confirm},
                 "required": ["server"]}},
            {"name": "add",
             "description": "Add a server for this machine only to the Hub overlay (the Hub state file); it is "
                            "then served like the others. The entry follows the MCP manifest's format: name, "
                            "description, kind (uvx, npx, local, command), package (uvx, npx), entry (uvx), "
                            "path (local, repo-relative), command (local, command: a program or "
                            "{windows, linux}), args or live + headless, env, secrets (names only), install. "
                            + gate,
             "inputSchema": {"type": "object", "properties": {
                 "entry": {"type": "object", "description": "the server, in the MCP manifest's format"},
                 "confirm": confirm}, "required": ["entry"]}},
            {"name": "adopt",
             "description": "Move a server of the Hub overlay into the MCP manifest "
                            "(scripts/shared/mcp-servers.json), so every machine gets it once committed. " + gate,
             "inputSchema": {"type": "object", "properties": {
                 "server": {"type": "string", "description": "an overlay server, from list_servers (source: overlay)"},
                 "confirm": confirm}, "required": ["server"]}},
        ]

    # -- management
    def gate(self, tool, args):
        if args.get("confirm") is not True:
            raise ServerError("%s changes this machine's MCP setup: ask the user first, then call it again with "
                              "confirm: true once they agree%s." % (
                                  tool, " (dry_run: true shows what it would do)" if tool in MANAGE else ""))

    def run_manage(self, command, args):
        name = args.get("server")
        if name is not None and (not isinstance(name, str) or not NAME_RE.match(name)):
            raise ServerError("%s: '%s' is not a server name" % (command, name))
        if name is None and command != "update":
            raise ServerError("%s needs a server name" % command)
        client = args.get("client")
        if client not in (None, "all") + CLIENTS:
            raise ServerError("client: all, claude or codex")
        dry = args.get("dry_run") is True
        if not dry:
            self.gate(command, args)
        names = [name] if name else []
        argv = manage_argv(command, names, None if client in (None, "all") else client, dry)
        env = dict(os.environ, MCP_HUB_STATE=STATE)
        if os.environ.get("MCP_HUB_MANIFEST"):
            env["MCP_MANAGE_MANIFEST"] = MANIFEST
        try:
            r = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               env=env, timeout=CALL_TIMEOUT,
                               creationflags=subprocess.CREATE_NO_WINDOW if IS_WINDOWS else 0)
        except subprocess.TimeoutExpired:
            raise ServerError("ai mcp %s did not finish within %ss" % (command, int(CALL_TIMEOUT)))
        except OSError as e:
            raise ServerError("cannot run ai mcp: %s" % e)
        if not dry:
            self.reload()
        result = text_result({"command": " ".join(["ai", "mcp", command] + names), "dry_run": dry,
                              "exit": r.returncode, "output": ANSI_RE.sub("", r.stdout.decode("utf-8", "replace"))})
        if r.returncode != 0:
            result["isError"] = True
        return result

    def add(self, args):
        entry = args.get("entry")
        errs = entry_errors(entry)
        if not errs and entry.get("direct"):
            errs.append("direct: a Direct server goes in the MCP manifest and is registered with ai mcp")
        if errs:
            raise ServerError("add: invalid entry: " + "; ".join(errs))
        name = entry["name"]
        state = read_json(STATE, {})
        taken = [s.get("name") for s in read_json(MANIFEST, {}).get("servers", [])] + [HUB_NAME]
        if name in taken:
            raise ServerError("add: '%s' is already in the MCP manifest" % name)
        if name in [s.get("name") for s in state.get("servers", [])]:
            raise ServerError("add: '%s' is already in the Hub overlay" % name)
        self.gate("add", args)
        state.setdefault("pins", {})
        state.setdefault("servers", []).append(entry)
        saved = write_state(state)
        self.reload()
        out = {"added": name, "state_file": STATE, "backup": saved,
               "next": "describe('%s') starts it; adopt('%s') moves it into the MCP manifest for every machine."
                       % (name, name)}
        if entry.get("secrets"):
            out["secrets"] = ("the hub passes its own environment on: set %s in its registration with "
                              "ai mcp install mcp-hub --env NAME=<value> (in a terminal, not here)"
                              % ", ".join(entry["secrets"]))
        return text_result(out)

    def adopt(self, args):
        name = args.get("server")
        state = read_json(STATE, {})
        overlay = state.get("servers", [])
        entry = next((s for s in overlay if s.get("name") == name), None)
        if entry is None:
            raise ServerError("adopt: '%s' is not in the Hub overlay (overlay: %s)" % (
                name, ", ".join(s.get("name", "?") for s in overlay) or "empty"))
        errs = entry_errors(entry)
        if errs:
            raise ServerError("adopt: the overlay entry is invalid: " + "; ".join(errs))
        if name in [s.get("name") for s in read_json(MANIFEST, {}).get("servers", [])]:
            raise ServerError("adopt: '%s' is already in the MCP manifest" % name)
        self.gate("adopt", args)
        manifest_backup = append_to_manifest(entry)
        state["servers"] = [s for s in overlay if s.get("name") != name]
        state_backup = write_state(state)
        self.reload()
        return text_result({
            "adopted": name, "manifest": MANIFEST, "backups": [b for b in (manifest_backup, state_backup) if b],
            "next": "the MCP manifest changed in the repo: commit it (git add scripts/shared/mcp-servers.json, "
                    "git commit) and push, so every machine gets '%s'. The backup next to it is not tracked." % name})

    # Each returns a CallToolResult.
    def run_tool(self, name, args):
        try:
            if name == "list_servers":
                return text_result([c.summary() for _, c in sorted(self.children.items())])
            if name == "describe":
                c = self.child(args.get("server"))
                tools = c.list_tools()
                return text_result({
                    "server": c.name, "mode": c.mode,
                    "instructions": c.info.get("instructions"),
                    "serverInfo": c.info.get("serverInfo"),
                    "tools": [{k: t[k] for k in ("name", "description", "inputSchema") if k in t} for t in tools]})
            if name == "call":
                c = self.child(args.get("server"))
                if not args.get("tool"):
                    raise ServerError("call needs a tool name (see describe)")
                return c.call(args["tool"], args.get("arguments"))
            if name == "reconnect":
                c = self.child(args.get("server"))
                c.reconnect()
                return text_result(c.summary())
            if name in MANAGE:
                return self.run_manage(name, args)
            if name == "add":
                return self.add(args)
            if name == "adopt":
                return self.adopt(args)
            raise ServerError("unknown tool '%s'" % name)
        except ServerError as e:
            return {"content": [{"type": "text", "text": str(e)}], "isError": True}

    def stop(self):
        for c in self.children.values():
            c.stop()


def text_result(obj):
    return {"content": [{"type": "text", "text": json.dumps(obj, indent=2, ensure_ascii=False)}]}


# ------------------------------------------------------------------ stdio server
out_lock = threading.Lock()


def send(msg):
    data = (json.dumps(msg, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")
    with out_lock:
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()


def handle(hub, msg):
    method, rid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
    if rid is None:
        return  # a notification
    try:
        if method == "initialize":
            asked = params.get("protocolVersion")
            result = {"protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                      "capabilities": {"tools": {"listChanged": True}},
                      "serverInfo": {"name": HUB_NAME, "version": HUB_VERSION},
                      "instructions": hub.instructions()}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": hub.tools()}
        elif method == "tools/call":
            result = hub.run_tool(params.get("name"), params.get("arguments") or {})
        else:
            send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "method not found: %s" % method}})
            return
        send({"jsonrpc": "2.0", "id": rid, "result": result})
    except Exception as e:  # never let one request take the hub down
        send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32603, "message": str(e)}})


def main():
    hub = Hub()
    try:
        for raw in sys.stdin.buffer:
            line = raw.strip()
            if not line:
                continue
            try:
                msg = json.loads(line.decode("utf-8"))
            except ValueError:
                send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
                continue
            if msg.get("method") == "tools/call":
                threading.Thread(target=handle, args=(hub, msg), daemon=True).start()
            else:
                handle(hub, msg)
    except KeyboardInterrupt:
        pass
    finally:
        hub.stop()


if __name__ == "__main__":
    main()
