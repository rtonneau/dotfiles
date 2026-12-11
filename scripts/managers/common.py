# Shared helpers for the managers in scripts/managers (Python 3.10+, standard library only).
#
# What it gives a manager:
#   add_dry_run(parser)   adds the --dry-run flag
#   tag(tag, detail)      prints one action line, "  [TAG] detail"
#   backup(path, ...)     moves a file or folder to <name>.bak.<timestamp>; never deletes
#   require_env(name)     returns an environment variable or stops with the setup hint
#   windows_only(name)    stops a manager that only works on Windows
#   run(cmd, ...)         runs a subprocess and returns the CompletedProcess
#   which(name)           finds a program on PATH (Windows: through PATHEXT, never a bare file)
#   program_argv(p, args) argv running a program with no shell (Windows: npm .cmd shims unwrapped,
#                         other .cmd/.bat refused when an argument holds a cmd.exe metacharacter)
#   can_prompt()          True when stdin is a terminal a user can type into
# Pretty output / Plain output (CONTEXT.md); formatters return strings, the manager prints them:
#   add_plain(parser)     adds the --plain flag
#   is_pretty(plain)      True when stdout is a terminal (or MANAGER_ASSUME_TTY=1) and not --plain
#   paint(text, color)    ANSI color ("bold", "dim", "red", "green", "yellow"); none under NO_COLOR
#   table(rows, header, pretty)   Plain: cells joined by tabs; Pretty: bold header, aligned columns
#   fields(pairs)         Pretty labeled fields ("name:  value")
#   action(verb, rest, pretty)    Plain: f"{verb:<9}{rest}"; Pretty: symbol + colored verb
# Every stop is a SystemExit with code 2 and one line on stderr.
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time

EXIT_REFUSED = 2

_SETUP_HINT = {
    "win32": "run `machine set` (~/dotfiles/bin/machine.cmd from PowerShell, bin/machine from Git Bash) and restart your shell",
    "other": "run `machine set --dev-dir <path>` (~/dotfiles/bin/machine) and restart your shell",
}


def add_dry_run(parser):
    """Add the standard --dry-run flag to an argparse parser."""
    parser.add_argument("--dry-run", action="store_true", dest="dry_run",
                        help="show what would change; change nothing")


def tag(label, detail=""):
    """Print one action line: '  [LABEL] detail'."""
    print(f"  [{label}] {detail}".rstrip(), flush=True)


def refuse(message):
    """Stop with one line on stderr and exit code 2."""
    print(f"[Refused] {message}", file=sys.stderr)
    raise SystemExit(EXIT_REFUSED)


def backup(path, dry_run=False, now=None):
    """Move path to <path>.bak.<timestamp>. Returns the new path, or None if path is absent."""
    path = os.fspath(path)
    if not os.path.lexists(path):
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S", now or time.localtime())
    dest = f"{path}.bak.{stamp}"
    n = 2
    while os.path.lexists(dest):
        dest = f"{path}.bak.{stamp}-{n}"
        n += 1
    if dry_run:
        tag("WOULD BACKUP", f"{path} -> {dest}")
        return dest
    shutil.move(path, dest)
    tag("BACKUP", f"{path} -> {dest}")
    return dest


def require_env(name):
    """Return the value of an environment variable, or refuse with the setup hint."""
    value = os.environ.get(name, "").strip()
    if not value:
        hint = _SETUP_HINT["win32" if sys.platform == "win32" else "other"]
        refuse(f"{name} is not set; {hint}.")
    return value


def windows_only(name="this command"):
    """Refuse when not running on Windows."""
    if sys.platform != "win32":
        refuse(f"{name} only works on Windows.")


def run(cmd, check=False, capture=False, cwd=None, env=None, dry_run=False):
    """Run a subprocess (list form, no shell). With dry_run, print the command and skip it."""
    cmd = [os.fspath(c) for c in cmd]
    if dry_run:
        tag("WOULD RUN", " ".join(cmd))
        return subprocess.CompletedProcess(cmd, 0, "", "")
    return subprocess.run(cmd, check=check, cwd=cwd, env=env, text=True,
                          stdout=subprocess.PIPE if capture else None,
                          stderr=subprocess.PIPE if capture else None)


def _which_all(name, path=None):
    """Every file that runs `name`, in PATH order (see which)."""
    is_win = os.name == "nt"
    if os.path.dirname(name):
        bases = [name]
    else:
        dirs = (os.environ.get("PATH", "") if path is None else path).split(os.pathsep)
        bases = [os.path.join(d.strip('"'), name) for d in dirs if d.strip('"')]
    exts = [e.lower() for e in os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(";") if e]
    for base in bases:
        if is_win:
            cands = [base] if os.path.splitext(base)[1].lower() in exts else [base + e for e in exts]
        else:
            cands = [base]
        for c in cands:
            if os.path.isfile(c) and (is_win or os.access(c, os.X_OK)):
                yield c


def which(name, path=None):
    """Full path of a program: a path to it, or a name looked up on PATH; None if absent.

    On Windows a name without an extension is tried with each PATHEXT extension
    (claude -> claude.cmd), and a file without one is never returned: CreateProcess
    cannot run it. Elsewhere the file must be executable."""
    return next(_which_all(name, path), None)


# ----------------------------------------------------------------------------
# Running a program on Windows without cmd.exe re-parsing its arguments
# ----------------------------------------------------------------------------

CMD_META = '"%&|<>^\n\r'


class CommandRefused(Exception):
    """A .cmd/.bat would get an argument cmd.exe reinterprets; the message never holds the argument."""


def _is_exe(p):
    return os.path.splitext(p)[1].lower() in (".exe", ".com")


def _shim_expand(word, here, sets, depth=0):
    """Expand %~dp0, %dp0% and the %VAR% set in the shim; None when a variable is unknown."""
    if depth > 4:
        return None
    word = word.replace("%~dp0", here + "\\").replace("%dp0%", here + "\\")
    out = ""
    for part in re.split(r"(%[A-Za-z_][A-Za-z0-9_]*%)", word):
        if not (part.startswith("%") and part.endswith("%") and len(part) > 2):
            out += part
            continue
        values = [_shim_expand(v, here, sets, depth + 1) for v in sets.get(part[1:-1].upper(), [])]
        values = [v for v in values if v]
        # IF EXIST "...\node.exe" (SET _prog=...\node.exe) ELSE (SET _prog=node): the first that exists.
        pick = next((v for v in values if os.path.isfile(v)), None) or next(
            (v for v in values if not os.path.dirname(v)), None)
        if pick is None:
            return None
        out += pick
    return os.path.normpath(out) if os.path.dirname(out) else out


def shim_argv(cmd_file):
    """The argv an npm-style .cmd shim runs before its %* (node.exe + a script, or the .exe it wraps),
    with every program and script checked to exist; None when the file is not such a shim."""
    try:
        with open(cmd_file, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return None
    here = os.path.dirname(os.path.abspath(cmd_file))
    sets = {}
    for m in re.finditer(r'^[ \t]*@?set[ \t]+"?([A-Za-z_][A-Za-z0-9_]*)=([^"\r\n]*)"?[ \t]*$', text, re.I | re.M):
        sets.setdefault(m.group(1).upper(), []).append(m.group(2))
    line = next((ln for ln in text.splitlines() if "%*" in ln), None)
    if line is None:
        return None
    # `endLocal & goto ... || title %COMSPEC% & "%_prog%" "...\cli.js" %*`: the last command runs it.
    head = re.split(r"&|\|\|", line.split("%*")[0])[-1]
    words = [(a or b).lstrip("@") for a, b in re.findall(r'"([^"]*)"|([^\s"()]+)', head)]
    words = [w for w in words if w]
    if not words:
        return None
    argv = []
    for w in words:
        v = _shim_expand(w, here, sets)
        if not v:
            return None
        argv.append(v)
    prog = argv[0] if os.path.dirname(argv[0]) else next((p for p in _which_all(argv[0]) if _is_exe(p)), None)
    if not prog or not _is_exe(prog) or not os.path.isfile(prog):
        return None
    if any(os.path.dirname(a) and not os.path.isfile(a) for a in argv[1:]):
        return None
    return [prog] + argv[1:]


def program_argv(program, args):
    """The argv that runs `program` with `args` exactly as given, with no shell.

    POSIX: the program found on PATH. Windows: the first .exe/.com for the name on PATH; else
    the first .cmd/.bat, which cmd.exe would re-parse: an npm-style shim is replaced by what it
    runs (node.exe + script, or the .exe it wraps); any other one is refused (CommandRefused)
    when an argument holds a character cmd.exe reinterprets. Never echoes the argument."""
    args = list(args)
    if os.name != "nt":
        return [which(program) or program] + args
    hits = list(_which_all(program))
    exe = next((h for h in hits if _is_exe(h)), None)
    if exe:
        return [exe] + args
    if not hits:
        return [program] + args
    first = hits[0]
    if os.path.splitext(first)[1].lower() in (".cmd", ".bat"):
        shim = shim_argv(first)
        if shim:
            return shim + args
        bad = sorted({c for a in args for c in a if c in CMD_META})
        if bad:
            shown = " ".join({"\n": "\\n", "\r": "\\r"}.get(c, c) for c in bad)
            raise CommandRefused(f"{program}: argument contains a character cmd.exe would reinterpret ({shown})")
    return [first] + args


def can_prompt():
    """True when stdin is a terminal a user can type into (not a pipe, not NUL on Windows)."""
    try:
        if sys.stdin is None or not sys.stdin.isatty():
            return False
        if os.name == "nt":
            # NUL is a character device too, so isatty() alone says yes for `< NUL`.
            import ctypes
            import msvcrt
            mode = ctypes.c_uint32()
            handle = msvcrt.get_osfhandle(sys.stdin.fileno())
            return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)))
        return True
    except (AttributeError, ValueError, OSError):
        return False


# ============================================================================
# Pretty output / Plain output (CONTEXT.md)
# ============================================================================
# Formatters return strings; the Manager prints them. Pretty output is for a terminal
# (stdout is a TTY, or MANAGER_ASSUME_TTY=1 in tests) unless --plain is given; Plain
# output is the stable, script-friendly text. NO_COLOR drops colors, not the layout.
_ANSI = {"bold": "1", "dim": "2", "red": "31", "green": "32", "yellow": "33"}
# verb -> (symbol, ASCII fallback, color)
_VERBS = {}
for _names, _sym in (("add link mkdir commit push creating", ("+", "+", "green")),
                     ("update relink backup", ("~", "~", "yellow")),
                     ("remove unalias", ("\u2212", "-", "red")),
                     ("ok", ("\u2713", "v", "dim")),
                     ("warn missing", ("!", "!", "yellow")),
                     ("note next would", ("\u00b7", ".", "dim"))):
    for _n in _names.split():
        _VERBS[_n] = _sym
_OTHER_VERB = ("\u00b7", ".", None)
VERB_WIDTH = 9


def add_plain(parser):
    """Add the standard --plain flag to an argparse parser."""
    parser.add_argument("--plain", action="store_true",
                        help="plain output (tab-separated, no color), as when piped")


def is_pretty(plain=False, stream=None):
    """True for Pretty output: not --plain, and the stream is a terminal (or MANAGER_ASSUME_TTY=1)."""
    if plain:
        return False
    if os.environ.get("MANAGER_ASSUME_TTY") == "1":
        return True
    stream = sys.stdout if stream is None else stream
    try:
        return bool(stream.isatty())
    except (AttributeError, ValueError):
        return False


def use_color():
    """Colors are on unless NO_COLOR is set (to anything non-empty)."""
    return not os.environ.get("NO_COLOR")


def paint(text, color, colored=None):
    """text wrapped in the ANSI code of color ("bold", "dim", "red", ...); unchanged when off."""
    colored = use_color() if colored is None else colored
    code = _ANSI.get(color) if color else None
    return f"\033[{code}m{text}\033[0m" if code and colored and text else text


def _can_encode(text, encoding=None):
    encoding = encoding or getattr(sys.stdout, "encoding", None) or "ascii"
    try:
        text.encode(encoding)
        return True
    except (UnicodeEncodeError, LookupError):
        return False


def _cell(c):
    return c if isinstance(c, tuple) else (str(c), None)


def table(rows, header=(), pretty=False, colored=None):
    """Lines of a table. rows: lists of cells; a cell is text or (text, color).

    Plain: each row's cells joined by a tab, no header. Pretty: header in bold, columns padded
    to the widest cell, two spaces between, no trailing spaces."""
    rows = [[_cell(c) for c in r] for r in rows]
    if not pretty:
        return ["\t".join(t for t, _ in r) for r in rows]
    head = [(h, "bold") for h in header]
    all_rows = ([head] if head else []) + rows
    ncol = max((len(r) for r in all_rows), default=0)
    widths = [max((len(r[i][0]) for r in all_rows if i < len(r)), default=0) for i in range(ncol)]
    lines = []
    for r in all_rows:
        last = max((i for i, (t, _) in enumerate(r) if t), default=-1)
        parts = []
        for i, (t, color) in enumerate(r[:last + 1]):
            pad = "" if i == last else " " * (widths[i] - len(t))
            parts.append(paint(t, color, colored) + pad)
        lines.append("  ".join(parts))
    return lines


def fields(pairs, colored=None):
    """Pretty labeled fields: 'label:  value', labels padded to the same width and dimmed."""
    width = max((len(k) for k, _ in pairs), default=0) + 1
    return [paint(f"{k}:", "dim", colored) + " " * (width - len(k)) + v for k, v in pairs]


def action(verb, rest="", pretty=False, colored=None, encoding=None):
    """One action line. Plain: f"{verb:<9}{rest}" (a verb ending in ':' is followed by one space).
    Pretty: a symbol and the colored verb, same padding; ASCII symbol if the stream can't encode it."""
    sep = " " if verb.endswith(":") else " " * max(VERB_WIDTH - len(verb), 1)
    if not pretty:
        return f"{verb}{sep}{rest}" if rest else verb
    sym, ascii_sym, color = _VERBS.get(verb.rstrip(":"), _OTHER_VERB)
    if not _can_encode(sym, encoding):
        sym = ascii_sym
    head = f"{paint(sym, color, colored)} {paint(verb, color, colored)}"
    return f"{head}{sep}{rest}" if rest else head
