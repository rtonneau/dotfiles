"""Manager "machine": machine setup (dev environment variables, PowerShell profile, conda envs).

Usage:
  machine set [--dev-dir PATH] [--g4-root PATH] [--studies-root PATH] [--dry-run]
  machine pwsh-profile [--target FILE] [--update] [--dry-run]
  machine sync [--dry-run]
  machine conda draft --name NAME [--out-dir DIR] [--force] [--dry-run]
  machine conda restore [--name NAME[,NAME]] [--spec-dir DIR] [--update | --reinstall]
                        [--fix-channels] [--dry-run]

machine set: define the machine-level dev environment variables, then validate them
with claude/hooks/check-env(.ps1), the single validator (ported from setup-dev-env).
  Windows: User-scope DEV_DIR (dev root, e.g. C:\\DEV), G4_ROOT (Geant4 install dir)
  and the optional STUDIES_ROOT (data root of /g4-study; never guessed, an empty answer
  skips it, a missing folder given with --studies-root is created).
  Linux/macOS: DEV_DIR only (ADR 0004), stored in the Dev env file
  ${XDG_CONFIG_HOME:-~/.config}/dotfiles/dev-env.sh as one `export DEV_DIR='...'`
  line, sourced by shell/.bashrc. A previous, different file is moved to
  <file>.bak.<timestamp>.
A variable already set is kept unless a value is passed; a missing one is asked for
when stdin is a terminal. New values reach NEW shells only: restart them afterwards.
Exit 1 when a variable could not be set or check-env reports a FAIL.

machine pwsh-profile: append shell/Microsoft.PowerShell_profile.ps1 to $PROFILE as a
marked block, for machines where the profile is not linked to this repo (ported from
pwsh-append-profile). A missing profile is created; an absent block is appended; an
identical block is left alone; a different block is shown as a diff and replaced
only with --update (exit 1 otherwise). A profile that is a link to the repo file is
left alone. The previous profile is moved to <file>.bak.<timestamp> before a change.

machine sync: bring this machine up to date after the repos changed elsewhere. First
`git pull --ff-only` in this dotfiles repo and in the private overlay ($DOTFILES_PRIVATE,
else ~/dotfiles-private; skipped with a note when absent). A repo with uncommitted
changes, or one that cannot fast-forward, stops the run with [FAIL] before any re-wire
step (exit 1). Then re-runs the idempotent wiring steps: bootstrap (bootstrap.ps1 on
Windows, bootstrap.sh elsewhere: links new config files), `ai bootstrap` (Claude Code
and Codex) and `homerepo link` (only when the overlay exists). --dry-run pulls nothing
and passes --dry-run to every step.

machine conda draft: draft the Env spec <out-dir>/<name>.yml of an existing conda env
(ported from conda-draft-env): conda deps from `conda env export --from-history`, PyPI
deps from `conda list --json` + `pip freeze` (only the directly requested ones). The
result is a draft: review it before committing. Windows only.

machine conda restore: create, update or Reinstall the Tracked envs from the Env specs
<spec-dir>/*.yml (ported from conda-restore-envs). Missing env: conda env create.
Existing env: skipped, or with --update `conda env update` (never --prune), or with
--reinstall (needs --name) rebuilt from scratch, the old env kept as <name>__old until
the new one is created (restored if the create fails). The spec's `name:` must equal
its file name. Stops early when a .condarc lists the `defaults` channel, unless
--fix-channels (removes it, adds conda-forge, channel_priority strict). Windows only.

Test hooks: MACHINE_USER_ENV (a JSON file used instead of the Windows User-scope
environment, HKCU\\Environment; no WM_SETTINGCHANGE broadcast then),
MACHINE_CHECK_ENV (validator command run instead of claude/hooks/check-env(.ps1): a
JSON array of arguments, or a shell-style command line), MACHINE_SYNC_REPO (the dotfiles
repo pulled by machine sync instead of this one), MACHINE_SYNC_STEP (a command prefix,
JSON array or command line, run as <prefix> <step> <args...> instead of each re-wire step;
step is bootstrap, ai or homerepo), DOTFILES_PRIVATE (the overlay; also a real setting).

Exit codes: 0 ok, 1 failed, 2 bad usage or refused.
"""
from __future__ import annotations

import argparse
import difflib
import glob
import json
import os
import re
import shlex
import shutil
import subprocess
import sys

from common import backup, tag, windows_only

IS_WIN = os.name == "nt"
REPO_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
USER_VARS = ("DEV_DIR", "G4_ROOT", "STUDIES_ROOT")


class MachineError(Exception):
    """A failure reported as one line on stderr, exit 1."""


def _can_prompt():
    """True when stdin is a terminal a user can type into."""
    try:
        if sys.stdin is None or not sys.stdin.isatty():
            return False
        if IS_WIN:
            # NUL is a character device too, so isatty() alone says yes for `< NUL`.
            import ctypes
            import msvcrt
            mode = ctypes.c_uint32()
            handle = msvcrt.get_osfhandle(sys.stdin.fileno())
            return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)))
        return True
    except (AttributeError, ValueError, OSError):
        return False


def _ask(prompt):
    try:
        return input(prompt)
    except EOFError:
        return ""


# ============================================================================
# Windows User-scope environment (the seam tests fake)
# ============================================================================

class RegistryUserEnv:
    """HKCU\\Environment, as [Environment]::SetEnvironmentVariable(..., 'User') uses it."""

    def get(self, name):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                value, kind = winreg.QueryValueEx(key, name)
        except OSError:
            return None
        if not value:
            return None
        value = str(value)
        if kind == winreg.REG_EXPAND_SZ:
            # [Environment]::GetEnvironmentVariable(..., 'User') expands %VAR% too.
            value = winreg.ExpandEnvironmentStrings(value)
        return value

    def set(self, name, value):
        """Write a REG_SZ value, as [Environment]::SetEnvironmentVariable does. Raises OSError."""
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        try:
            _broadcast_env_change()
        except Exception as e:  # the value is saved; only already-running programs miss it
            tag("WARN", f"{name} saved, but the WM_SETTINGCHANGE broadcast failed ({e}); "
                        "sign out and in if a new shell does not see it.")


def _broadcast_env_change():
    """Tell running programs (Explorer) that the environment changed: WM_SETTINGCHANGE."""
    import ctypes
    from ctypes import wintypes
    result = wintypes.DWORD()
    ctypes.windll.user32.SendMessageTimeoutW(
        wintypes.HWND(0xFFFF), 0x001A, 0, "Environment", 0x0002, 5000, ctypes.byref(result))


class JsonUserEnv:
    """Test stand-in for the User-scope environment: a JSON object in a file."""

    def __init__(self, path):
        self.path = path

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return {}

    def get(self, name):
        return self._load().get(name) or None

    def set(self, name, value):
        data = self._load()
        data[name] = value
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)


def user_env():
    """The User-scope environment store: the MACHINE_USER_ENV file when set, else the registry."""
    fake = os.environ.get("MACHINE_USER_ENV")
    return JsonUserEnv(fake) if fake else RegistryUserEnv()


# ============================================================================
# machine set
# ============================================================================

class SetState:
    def __init__(self, dry_run):
        self.dry_run = dry_run
        self.changed = False
        self.failed = False
        self.child_env = {}     # values check-env must see (also in dry-run)

    def fail(self, message):
        tag("FAIL", message)
        self.failed = True


def _run_check_env(extra_env, unset=()):
    """Run the validator with the given variables; returns its exit code."""
    env = dict(os.environ)
    env.update(extra_env)
    for name in unset:
        env.pop(name, None)
    override = os.environ.get("MACHINE_CHECK_ENV")
    if override:
        cmd = json.loads(override) if override.lstrip().startswith("[") else shlex.split(override)
    elif IS_WIN:
        script = os.path.join(REPO_DIR, "claude", "hooks", "check-env.ps1")
        shell = shutil.which("powershell") or shutil.which("pwsh")
        if not shell:
            tag("WARN", "neither powershell nor pwsh found: check-env.ps1 not run")
            return 0
        cmd = [shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script]
    else:
        cmd = ["bash", os.path.join(REPO_DIR, "claude", "hooks", "check-env")]
    sys.stdout.flush()
    return subprocess.run(cmd, env=env).returncode


# ---------------------------------------------------------------- Windows

def normalize_win_dir(path):
    """GetFullPath of the trimmed, unquoted path; no trailing separator except on a root."""
    full = os.path.abspath(os.path.expanduser(path.strip().strip('"')))
    if len(full) > 3:
        full = full.rstrip("\\/")
    return full


def _same_dir(a, b):
    a, b = a.rstrip("\\/"), b.rstrip("\\/")
    return a.lower() == b.lower() if IS_WIN else a == b


def set_user_var(state, store, name, explicit, hint, default=None, optional=False, flag=""):
    """Port of Set-Var in setup-dev-env.ps1."""
    current = store.get(name)
    if explicit is not None and explicit.strip():
        value = normalize_win_dir(explicit)
    elif current and current.strip():
        tag("SKIP", f"{name} already set: {current}")
        return
    elif _can_prompt():
        prompt = f"  {name} ({hint}) [{default}]: " if default else f"  {name} ({hint}): "
        answer = _ask(prompt)
        if not answer.strip():
            answer = default or ""
        if not answer.strip():
            if optional:
                tag("SKIP", f"{name}: skipped (optional).")
            else:
                state.fail(f"{name}: no value given.")
            return
        value = normalize_win_dir(answer)
    elif optional:
        tag("SKIP", f"{name} is not set (optional; pass {flag} <path> to set it).")
        return
    else:
        state.fail(f"{name} is not set and there is no terminal to ask: pass {flag} <path>.")
        return

    if optional and not os.path.exists(value):
        # A data root may not exist yet: create it (the value was given explicitly).
        if state.dry_run:
            print(f"  would: create {value}")
        else:
            try:
                os.makedirs(value, exist_ok=True)
                tag("OK", f"created {value}")
            except OSError as e:
                state.fail(f"{name}: cannot create '{value}': {e}")
                return
    if not os.path.isdir(value) and not (optional and state.dry_run):
        state.fail(f"{name}='{value}' is not an existing directory - nothing changed.")
        return
    if current and _same_dir(current, value):
        tag("SKIP", f"{name} already set to {value}")
        return

    state.child_env[name] = value
    if state.dry_run:
        print(f"  would: set {name}={value} (User scope)")
        return
    try:
        store.set(name, value)
    except OSError as e:
        state.fail(f"{name}: cannot write the User-scope value: {e}")
        return
    os.environ[name] = value
    if current:
        tag("OK", f"{name} changed: {current} -> {value}")
    else:
        tag("OK", f"{name} set: {value}")
    state.changed = True


def default_g4_root(dev_dir):
    """The single <DEV_DIR>/GEANT4/geant4-v*-install folder, if exactly one exists."""
    if not dev_dir:
        return None
    root = os.path.join(dev_dir, "GEANT4")
    if not os.path.isdir(root):
        return None
    cands = [d for d in glob.glob(os.path.join(root, "geant4-v*-install")) if os.path.isdir(d)]
    return cands[0] if len(cands) == 1 else None


def set_windows(args):
    state = SetState(args.dry_run)
    store = user_env()
    default_dev = "C:\\DEV" if os.path.isdir("C:\\DEV") else None
    set_user_var(state, store, "DEV_DIR", args.dev_dir, "dev root, e.g. C:\\DEV", default_dev,
                 flag="--dev-dir")
    dev_now = state.child_env.get("DEV_DIR") or store.get("DEV_DIR")
    set_user_var(state, store, "G4_ROOT", args.g4_root,
                 "Geant4 install dir, e.g. C:\\DEV\\GEANT4\\geant4-v11.4.1-install",
                 default_g4_root(dev_now), flag="--g4-root")
    # Optional: only the /g4-study skill needs it. Never guessed; empty answer = skip.
    set_user_var(state, store, "STUDIES_ROOT", args.studies_root,
                 "optional, simulation-study data root, e.g. D:\\GEANT4-STUDIES; Enter to skip",
                 None, optional=True, flag="--studies-root")

    print("  -- validating (check-env.ps1)", flush=True)
    code = _run_check_env(state.child_env)
    if state.changed:
        tag("NOTE", "Restart your terminals / VS Code / Claude Code so they pick up the new value(s).")
    return 1 if state.failed or code != 0 else 0


# ---------------------------------------------------------------- Linux / macOS

def dev_env_file():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "dotfiles", "dev-env.sh")


def normalize_posix_dir(path, cwd=None):
    """Trimmed, unquoted, ~ expanded, absolute, without trailing slash, . and .. resolved."""
    p = path.strip()
    if p.startswith('"'):
        p = p[1:]
    if p.endswith('"'):
        p = p[:-1]
    home = os.path.expanduser("~")
    if p == "~":
        p = home
    elif p.startswith("~/"):
        p = os.path.join(home, p[2:])
    if not os.path.isabs(p):
        p = os.path.join(cwd or os.getcwd(), p)
    return os.path.normpath(p)


def shell_quote(value):
    """Single-quote a value for sh: ' becomes '\\''."""
    return "'" + value.replace("'", "'\\''") + "'"


def dev_env_content(value):
    return ("# Written by `machine set` (~/dotfiles/bin/machine); sourced by shell/.bashrc.\n"
            f"export DEV_DIR={shell_quote(value)}\n")


def file_value(path):
    """DEV_DIR as a shell sourcing the Dev env file would see it ('' if none)."""
    if not os.path.isfile(path):
        return ""
    r = subprocess.run(["bash", "-c", 'unset DEV_DIR; . "$1" >/dev/null 2>&1; printf %s "${DEV_DIR:-}"',
                        "_", path], capture_output=True, text=True)
    return r.stdout


def set_posix(args):
    if args.g4_root or args.studies_root:
        print("machine set: --g4-root and --studies-root are Windows only; on Linux/macOS "
              "export G4_ROOT and STUDIES_ROOT by hand (ADR 0004)", file=sys.stderr)
        return 2
    state = SetState(args.dry_run)
    env_file = dev_env_file()

    current = file_value(env_file)
    source_of_current = env_file
    if not current and os.environ.get("DEV_DIR"):
        current, source_of_current = os.environ["DEV_DIR"], "the environment"

    value = ""
    if args.dev_dir is not None and args.dev_dir.strip():
        value = normalize_posix_dir(args.dev_dir)
    elif current:
        tag("SKIP", f"DEV_DIR already set: {current} (from {source_of_current})")
    elif _can_prompt():
        home = os.path.expanduser("~")
        default = next((d for d in (os.path.join(home, "DEV"), os.path.join(home, "projects"))
                        if os.path.isdir(d)), "")
        prompt = (f"  DEV_DIR (dev root, e.g. ~/DEV) [{default}]: " if default
                  else "  DEV_DIR (dev root, e.g. ~/DEV): ")
        answer = _ask(prompt)
        if not answer.strip():
            answer = default
        if answer:
            value = normalize_posix_dir(answer)
        else:
            state.fail("DEV_DIR: no value given.")
    else:
        state.fail("DEV_DIR is not set and there is no terminal to ask: pass --dev-dir <path>.")

    if value and not os.path.isdir(value):
        state.fail(f"DEV_DIR='{value}' is not an existing directory - nothing changed.")
        value = ""

    if value:
        if value == current and source_of_current == env_file:
            tag("SKIP", f"DEV_DIR already set to {value}")
        else:
            content = dev_env_content(value)
            differs = False
            if os.path.lexists(env_file):
                try:
                    with open(env_file, encoding="utf-8") as f:
                        differs = f.read().rstrip("\n") != content.rstrip("\n")
                except OSError:
                    differs = True
            if args.dry_run:
                if differs:
                    print(f"  would: back up {env_file} -> {env_file}.bak.<timestamp>")
                print(f"  would: write DEV_DIR={value} to {env_file}")
            else:
                try:
                    os.makedirs(os.path.dirname(env_file), exist_ok=True)
                    if differs:
                        backup(env_file)
                    with open(env_file, "w", encoding="utf-8", newline="\n") as f:
                        f.write(content)
                    if current:
                        tag("OK", f"DEV_DIR changed: {current} -> {value} ({env_file})")
                    else:
                        tag("OK", f"DEV_DIR set: {value} ({env_file})")
                    state.changed = True
                except OSError as e:
                    state.fail(f"cannot write {env_file}: {e}")
            current = value

    print("  -- validating (check-env)", flush=True)
    if current:
        code = _run_check_env({"DEV_DIR": current})
    else:
        code = _run_check_env({}, unset=("DEV_DIR",))
    if state.changed:
        tag("NOTE", "Restart your shell (or run: source ~/.bashrc) so it picks up the new value.")
    return 1 if state.failed or code != 0 else 0


def cmd_set(args):
    return set_windows(args) if IS_WIN else set_posix(args)


# ============================================================================
# machine pwsh-profile
# ============================================================================

BLOCK_BEGIN = "# >>> dotfiles profile >>>"
BLOCK_END = "# <<< dotfiles profile <<<"
BLOCK_RE = re.compile(re.escape(BLOCK_BEGIN) + ".*?" + re.escape(BLOCK_END), re.S)


def _norm_text(text):
    return text.replace("\r\n", "\n").strip()


class ProfileText:
    """A text file's content (LF line ends) plus how to write it back: encoding, BOM, CRLF."""

    BOMS = ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be"))

    def __init__(self, text="", encoding="utf-8", bom=b"", crlf=False):
        self.text, self.encoding, self.bom, self.crlf = text, encoding, bom, crlf

    @classmethod
    def read(cls, path):
        """Decode like Get-Content: a UTF-8/UTF-16 BOM wins, else UTF-8, else the ANSI code
        page. Raises MachineError when nothing fits."""
        with open(path, "rb") as f:
            data = f.read()
        for bom, enc in cls.BOMS:
            if data.startswith(bom):
                try:
                    text = data[len(bom):].decode(enc)
                except UnicodeDecodeError as e:
                    raise MachineError(f"cannot read {path} as {enc}: {e}") from None
                return cls(text.replace("\r\n", "\n"), enc, bom, "\r\n" in text)
        for enc in ("utf-8", ansi_encoding()):
            try:
                text = data.decode(enc)
            except (UnicodeDecodeError, LookupError):
                continue
            return cls(text.replace("\r\n", "\n"), enc, b"", "\r\n" in text)
        raise MachineError(f"cannot read {path}: neither UTF-8 nor the ANSI code page ({ansi_encoding()})")

    def encode(self, text):
        if self.crlf:
            text = text.replace("\r\n", "\n").replace("\n", "\r\n")
        return self.bom + text.encode(self.encoding)


def ansi_encoding():
    """The code page Windows PowerShell 5.1 assumes for a file without a BOM."""
    if IS_WIN:
        return "mbcs"
    import locale
    return locale.getpreferredencoding(False) or "latin-1"


def new_profile_format(path):
    """A new profile in a WindowsPowerShell folder gets a UTF-8 BOM: PS 5.1 reads BOM-less files as ANSI."""
    if "windowspowershell" in (p.lower() for p in re.split(r"[\\/]", path)):
        return ProfileText(bom=b"\xef\xbb\xbf")
    return ProfileText()


def _read(path):
    return ProfileText.read(path).text


def _write(path, text, fmt=None):
    with open(path, "wb") as f:
        f.write((fmt or ProfileText()).encode(text))


def _replace_file(target, text, fmt):
    """Back up target, then write text in fmt; on a failed write, move the backup back.
    Returns the backup path. Raises MachineError."""
    try:
        bak = backup(target)
    except OSError as e:
        raise MachineError(f"cannot back up {target}: {e}") from None
    try:
        _write(target, text, fmt)
    except OSError as e:
        try:
            os.replace(bak, target)  # replaces only our own partial write
            tag("RESTORE", f"{bak} -> {target}")
        except OSError as e2:
            raise MachineError(f"cannot write {target}: {e}; the previous profile is kept at {bak} "
                               f"(moving it back failed: {e2})") from None
        raise MachineError(f"cannot write {target}: {e}; previous profile restored") from None
    return bak


def default_profile():
    """$PROFILE (CurrentUserCurrentHost) of pwsh, else of Windows PowerShell."""
    for shell in ("pwsh", "powershell"):
        exe = shutil.which(shell)
        if not exe:
            continue
        r = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-Command",
                            "[Console]::OutputEncoding = [Text.Encoding]::UTF8; $PROFILE"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip().splitlines()[-1]
    return None


def _is_link_to(target, source):
    if not os.path.islink(target):
        return False
    try:
        return os.path.samefile(os.path.realpath(target), source)
    except OSError:
        return False


def profile_diff(old, new):
    """'- ' lines only in the installed block, '+ ' lines only in the repo block."""
    out = []
    for line in difflib.ndiff(old.split("\n"), new.split("\n")):
        if line.startswith("- ") or line.startswith("+ "):
            out.append(line)
    return out


def cmd_pwsh_profile(args):
    source = os.path.join(REPO_DIR, "shell", "Microsoft.PowerShell_profile.ps1")
    target = args.target or default_profile()
    if not target:
        print("machine pwsh-profile: neither pwsh nor powershell found to read $PROFILE; "
              "pass --target <file>", file=sys.stderr)
        return 2
    target = os.path.abspath(os.path.expanduser(target))
    if not os.path.isfile(source):
        tag("FAIL", f"Source not found: {source}")
        return 1
    try:
        return _pwsh_profile(args, source, target)
    except MachineError as e:
        tag("FAIL", str(e))
        return 1


def _pwsh_profile(args, source, target):
    source_text = _norm_text(_read(source))
    block = f"{BLOCK_BEGIN}\n{source_text}\n{BLOCK_END}"

    if not os.path.lexists(target):
        if args.dry_run:
            print(f"  would: create {target} with the profile block")
            return 0
        try:
            os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
            _write(target, block + "\n", new_profile_format(target))
        except OSError as e:
            raise MachineError(f"cannot create {target}: {e}") from None
        tag("OK", f"Created {target}")
        return 0

    if _is_link_to(target, source):
        tag("SKIP", f"{target} is linked to the repo file")
        return 0

    fmt = ProfileText.read(target)
    current = fmt.text
    match = BLOCK_RE.search(current)

    if not match:
        if _norm_text(current) == source_text:
            tag("SKIP", f"{target} already has identical content (no marker)")
            return 0
        separator = "\n\n" if current.strip() else ""
        new_text = current.rstrip() + separator + block + "\n"
        if args.dry_run:
            print(f"  would: back up {target} and append the profile block to it")
            return 0
        bak = _replace_file(target, new_text, fmt)
        tag("OK", f"Appended to {target} (backup: {bak})")
        return 0

    if match.group(0) == block:
        tag("OK", "Block already present and identical")
        return 0

    tag("DIFF", f"Block in {target} differs from the repo file (- installed, + repo):")
    for line in profile_diff(match.group(0), block):
        print(f"  {line}")
    if not args.update:
        print("  Re-run with --update to replace the block.")
        return 1
    new_text = current[:match.start()] + block + current[match.end():]
    if args.dry_run:
        print(f"  would: back up {target} and replace the block")
        return 0
    bak = _replace_file(target, new_text, fmt)
    tag("OK", f"Block updated (backup: {bak})")
    return 0


# ============================================================================
# conda (Windows only)
# ============================================================================

def _conda(args, capture=True, merge=False):
    """Run conda; returns (exit code, stdout). The seam the tests replace."""
    exe = shutil.which("conda")
    if not exe:
        return 127, ""
    if not capture:
        sys.stdout.flush()
        return subprocess.run([exe, *args]).returncode, ""
    # conda (a Python program) prints piped output in the ANSI code page unless told
    # otherwise, and fails on characters it can't encode: ask for UTF-8.
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    r = subprocess.run([exe, *args], stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT if merge else subprocess.DEVNULL,
                       text=True, encoding="utf-8", errors="replace", env=env)
    return r.returncode, r.stdout or ""


def conda_available():
    return shutil.which("conda") is not None


def parse_conda_json(text):
    """conda may print noise before the JSON; keep the text from the first '{' or '['."""
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    if not starts:
        raise MachineError(f"no JSON in conda output:\n{text.strip()}")
    return json.loads(text[min(starts):])


def conda_json(args):
    code, out = _conda([*args, "--json"])
    if code != 0:
        raise MachineError(f"conda {' '.join(args)} failed with exit code {code}.\n{out.strip()}")
    return parse_conda_json(out)


def leaf(path):
    """Last component of a prefix path, whatever its separators."""
    return re.split(r"[\\/]", path.rstrip("\\/"))[-1]


def env_names(env_list):
    return [leaf(p) for p in env_list.get("envs", [])]


# ---------------------------------------------------------------- draft

NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
YAML_SPECIAL = re.compile(r"[:#\[\]\{\},&*!|>'\"%@`]")


def norm_pkg(name):
    return name.lower().replace("_", "-")


def yaml_scalar(value):
    if YAML_SPECIAL.search(value) or value != value.strip():
        return "'" + value.replace("'", "''") + "'"
    return value


def history_deps(lines):
    """Conda deps of `conda env export --from-history` (pip itself and pip: left out)."""
    deps, inside = [], False
    for line in lines:
        if re.match(r"^dependencies:\s*$", line):
            inside = True
            continue
        if not inside:
            continue
        m = re.match(r"^\s+-\s+(.+?)\s*$", line)
        if m:
            dep = m.group(1).strip()
            if not re.match(r"^pip\s*:", dep):
                deps.append(dep)
            continue
        if re.match(r"^\S", line):
            break
    return [d for d in deps if d != "pip" and not re.match(r"^pip[=<>! ]", d)]


def pypi_names(conda_packages):
    return {norm_pkg(p["name"]) for p in conda_packages if p.get("channel") in ("pypi", "pypi_0")}


def parse_freeze(lines):
    out = {}
    for line in lines:
        m = re.match(r"^([A-Za-z0-9_.-]+)==(.+)$", line.strip())
        if m:
            out[norm_pkg(m.group(1))] = f"{m.group(1)}=={m.group(2)}"
    return out


def requested_from_inspect(data):
    return [norm_pkg(p["metadata"]["name"]) for p in data.get("installed", []) if p.get("requested") is True]


def pip_deps(requested, pypi, freeze):
    deps = [freeze[n] for n in (norm_pkg(r) for r in requested) if n in pypi and n in freeze]
    return sorted(deps, key=lambda d: norm_pkg(re.sub(r"==.*$", "", d)))


def build_spec_yaml(name, conda_deps, pip_list):
    conda_deps = list(conda_deps)
    if pip_list and not any(re.match(r"^pip([=<>! ]|$)", d) for d in conda_deps):
        conda_deps.append("pip")
    lines = [f"name: {yaml_scalar(name)}", "channels:", "  - conda-forge", "  - nodefaults",
             "dependencies:"]
    lines += [f"  - {d}" for d in sorted(conda_deps, key=lambda s: (s.lower(), s))]
    if pip_list:
        lines.append("  - pip:")
        lines += [f"      - {d}" for d in pip_list]
    return "\n".join(lines) + "\n"


def draft_spec(name):
    """Collect the deps of env <name> through conda and return the spec text."""
    names = env_names(conda_json(["env", "list"]))
    if name not in names:
        raise MachineError(f"conda environment '{name}' not found.\nExisting environments: {', '.join(names)}")

    code, out = _conda(["env", "export", "-n", name, "--from-history"])
    if code != 0:
        raise MachineError(f"conda env export failed (exit code {code})")
    conda_deps = history_deps(out.splitlines())

    try:
        pypi = pypi_names(conda_json(["list", "-n", name]))
    except MachineError as e:
        raise MachineError(f"conda list failed: {e}") from None

    code, out = _conda(["run", "-n", name, "python", "-m", "pip", "freeze"], merge=True)
    if code != 0:
        raise MachineError(f"pip freeze failed in environment '{name}'.\n{out.strip()}")
    freeze = parse_freeze(out.splitlines())

    # pip inspect identifies the packages that were requested directly.
    requested = []
    code, out = _conda(["run", "-n", name, "python", "-m", "pip", "inspect"])
    if code == 0:
        try:
            requested = requested_from_inspect(json.loads(out.strip()))
        except (ValueError, KeyError, TypeError, AttributeError):
            tag("SKIP", "pip inspect output could not be parsed; using pip list --not-required")
    else:
        tag("SKIP", "pip inspect unavailable; using pip list --not-required")

    # Fallback for packages installed by older tools or incomplete metadata.
    if not requested:
        code, out = _conda(["run", "-n", name, "python", "-m", "pip", "list", "--not-required",
                            "--format=json"])
        if code != 0:
            raise MachineError(f"pip list failed in environment '{name}'.\n{out.strip()}")
        try:
            requested = [norm_pkg(p["name"]) for p in json.loads(out.strip())]
        except (ValueError, KeyError, TypeError):
            raise MachineError("Could not parse pip package metadata.") from None

    return build_spec_yaml(name, conda_deps, pip_deps(requested, pypi, freeze))


def cmd_conda_draft(args):
    windows_only("machine conda")
    if not NAME_RE.match(args.name):
        print(f"machine conda draft: --name '{args.name}' must match [A-Za-z0-9_.-]+", file=sys.stderr)
        return 2
    if not conda_available():
        tag("FAIL", "conda not found on PATH. Install Miniconda/Anaconda and reopen the shell.")
        return 1
    out_dir = args.out_dir or os.path.join(REPO_DIR, "conda", "envs")
    out_file = os.path.join(out_dir, f"{args.name}.yml")
    if os.path.exists(out_file) and not args.force:
        tag("SKIP", f"{out_file} exists; use --force to overwrite.")
        return 0
    try:
        text = draft_spec(args.name)
    except MachineError as e:
        first, _, rest = str(e).partition("\n")
        tag("FAIL", first)
        if rest:
            print(rest)
        return 1
    if args.dry_run:
        print(f"  would: write {out_file}:")
        sys.stdout.write(text)
        return 0
    os.makedirs(out_dir, exist_ok=True)
    if os.path.exists(out_file):
        backup(out_file)
    _write(out_file, text)
    tag("OK", f"wrote {out_file}")
    tag("OK", f"draft generated from environment '{args.name}'; review before committing")
    return 0


# ---------------------------------------------------------------- restore

def defaults_sources():
    """The .condarc files whose `channels` list contains 'defaults'."""
    sources = conda_json(["config", "--show-sources"])
    return [path for path, cfg in sources.items()
            if os.path.isfile(path) and isinstance(cfg, dict) and "defaults" in (cfg.get("channels") or [])]


def spec_declared_name(path):
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            m = re.match(r"^name:\s*(\S+)", line)
            if m:
                return m.group(1)
    return None


def select_specs(spec_dir, names):
    """(selected spec paths, failure count). Names may be comma-separated."""
    specs = sorted((p for p in glob.glob(os.path.join(spec_dir, "*.yml")) if os.path.isfile(p)),
                   key=lambda p: os.path.basename(p).lower())
    if not names:
        return specs, 0
    by_base = {os.path.splitext(os.path.basename(p))[0]: p for p in specs}
    selected, failed = [], 0
    wanted = [n.strip() for arg in names for n in arg.split(",") if n.strip()]
    for n in wanted:
        if n in by_base:
            selected.append(by_base[n])
        else:
            tag("FAIL", f"no spec named '{n}' in {spec_dir}")
            failed += 1
    return selected, failed


def fix_channels(rc_files, dry_run):
    cmds = [["config", "--file", f, "--remove", "channels", "defaults"] for f in rc_files]
    cmds += [["config", "--add", "channels", "conda-forge"],
             ["config", "--set", "channel_priority", "strict"]]
    for c in cmds:
        if dry_run:
            print(f"  [WHATIF] would run: conda {' '.join(c)}")
            continue
        code, _ = _conda(c)
        if code != 0:
            tag("FAIL", f"conda {' '.join(c)} failed (exit code {code})")
            return False
    if not dry_run:
        left = defaults_sources()
        if left:
            tag("FAIL", f"'defaults' is still configured in: {', '.join(left)}")
            return False
        tag("OK", f"conda channels: conda-forge only (defaults removed from {', '.join(rc_files)})")
    return True


def reinstall(base, spec, prefix, has_backup, dry_run):
    """Rebuild env <base> from <spec>, keeping the old one as <base>__old until the create works."""
    old = f"{base}__old"
    steps = []
    if has_backup:
        steps.append(["env", "remove", "-n", old, "-y"])
    steps += [["rename", "-n", base, old], ["env", "create", "-f", spec], ["env", "remove", "-n", old, "-y"]]
    if dry_run:
        for s in steps:
            print(f"  [WHATIF] {base} would run: conda {' '.join(s)}")
        return True

    if has_backup:
        code, _ = _conda(steps[0])
        if code != 0:
            tag("FAIL", f"{base} : could not remove stale backup {old} (exit code {code}), env left untouched")
            return False
    code, _ = _conda(["rename", "-n", base, old])
    if code != 0:
        tag("FAIL", f"{base} : could not rename to {old} (exit code {code}), env left untouched")
        return False

    code, _ = _conda(["env", "create", "-f", spec], capture=False)
    if code == 0:
        code, _ = _conda(["env", "remove", "-n", old, "-y"])
        if code != 0:
            print(f"         could not remove the backup {old} (exit code {code}); run: conda env remove -n {old} -y")
        tag("OK", f"{base} : reinstalled from {spec}")
        return True

    # create failed: drop whatever it left behind, then put the backup back.
    try:
        listed = base in env_names(conda_json(["env", "list"]))
    except (MachineError, ValueError):
        listed = False
    if listed:
        _conda(["env", "remove", "-n", base, "-y"])
    if prefix and os.path.isdir(prefix):
        # The half-built env folder, not user data: conda's own leftovers of a failed create.
        shutil.rmtree(prefix, ignore_errors=True)
    code, _ = _conda(["rename", "-n", old, base])
    if code == 0:
        tag("FAIL", f"{base} : reinstall failed, previous env restored")
    else:
        tag("FAIL", f"{base} : reinstall failed and the backup {old} is kept (rename back failed, exit code {code})")
        print(f"         restore it with: conda rename -n {old} {base}")
    return False


def restore_envs(spec_dir, names=None, update=False, reinstall_mode=False, fix=False, dry_run=False):
    """Port of conda-restore-envs.ps1 after its preflight; returns the exit code."""
    try:
        rc_files = defaults_sources()
    except (MachineError, ValueError) as e:
        tag("FAIL", f"could not read conda config: {e}")
        return 1
    if rc_files:
        if not fix:
            tag("FAIL", f"the 'defaults' channel is configured in: {', '.join(rc_files)}")
            print("         conda would ask for Anaconda's Terms of Service. Rerun with --fix-channels, or run:")
            for f in rc_files:
                print(f'           conda config --file "{f}" --remove channels defaults')
            print("           conda config --add channels conda-forge")
            print("           conda config --set channel_priority strict")
            return 1
        try:
            if not fix_channels(rc_files, dry_run):
                return 1
        except (MachineError, ValueError) as e:
            tag("FAIL", str(e))
            return 1

    specs, failed = select_specs(spec_dir, names)
    if not specs and failed == 0:
        tag("SKIP", f"no specs found in {spec_dir}")
        return 0

    env_list = {"envs": []}
    if specs:
        try:
            env_list = conda_json(["env", "list"])
        except (MachineError, ValueError) as e:
            tag("FAIL", f"could not list conda envs: {e}")
            return 1
    existing = env_names(env_list)

    for spec in specs:
        name = os.path.basename(spec)
        base = os.path.splitext(name)[0]
        try:
            declared = spec_declared_name(spec)
            if declared != base:
                tag("FAIL", f"{name}: name '{declared or ''}' does not match file name '{base}'")
                failed += 1
                continue
            exists = base in existing
            if exists and reinstall_mode:
                prefix = next((p for p in env_list.get("envs", []) if leaf(p) == base), None)
                if not reinstall(base, spec, prefix, f"{base}__old" in existing, dry_run):
                    failed += 1
                continue
            if exists and not update:
                tag("SKIP", f"{base} exists (use --update to sync)")
                continue
            if exists:
                desc = f"conda env update -n {base} -f {spec}"
                conda_args = ["env", "update", "-n", base, "-f", spec]
            else:
                desc = f"conda env create -f {spec}"
                conda_args = ["env", "create", "-f", spec]
            if dry_run:
                print(f"  [WHATIF] {base} would run: {desc}")
                continue
            code, _ = _conda(conda_args, capture=False)
            if code != 0:
                tag("FAIL", f"{base} : {desc} failed (exit code {code})")
                failed += 1
            else:
                tag("OK", f"{base} : {desc}")
        except (OSError, MachineError) as e:
            tag("FAIL", f"{base} : {e}")
            failed += 1
    return 1 if failed else 0


def cmd_conda_restore(args):
    windows_only("machine conda")
    # Rebuilding every env by accident would be costly, so --reinstall always needs names.
    if args.reinstall and not args.name:
        tag("FAIL", "--reinstall needs --name (e.g. --name GEANT4)")
        return 1
    if not conda_available():
        tag("FAIL", "conda not found on PATH. Install Anaconda/Miniconda, reopen the shell, then rerun.")
        return 1
    spec_dir = args.spec_dir or os.path.join(REPO_DIR, "conda", "envs")
    if not os.path.isdir(spec_dir):
        tag("FAIL", f"spec directory not found: {spec_dir}")
        return 1
    return restore_envs(spec_dir, args.name, args.update, args.reinstall, args.fix_channels, args.dry_run)



# ============================================================================
# machine sync
# ============================================================================

def _git(repo, *args):
    from common import program_argv
    r = subprocess.run(program_argv("git", ["-C", repo, *args]), capture_output=True, text=True)
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


def sync_overlay_dir():
    return os.environ.get("DOTFILES_PRIVATE") or os.path.join(os.path.expanduser("~"), "dotfiles-private")


def _check_pullable(name, repo):
    """Raise MachineError when repo is dirty."""
    code, out, err = _git(repo, "status", "--porcelain")
    if code != 0:
        raise MachineError(f"[FAIL] {name} ({repo}): not a git repo: {err}")
    if out:
        raise MachineError(f"[FAIL] {name} ({repo}) has uncommitted changes: commit or stash them, then run again")


def _pull(name, repo, dry_run):
    if dry_run:
        tag("DRY", f"would: git -C {repo} pull --ff-only")
        return
    code, out, err = _git(repo, "pull", "--ff-only")
    if code != 0:
        raise MachineError(f"[FAIL] {name} ({repo}) cannot fast-forward: {err or out}")
    tag("OK", f"{name} pulled: {out.splitlines()[-1] if out else 'done'}")


def _step_argv(step, args):
    override = os.environ.get("MACHINE_SYNC_STEP")
    if override:
        prefix = json.loads(override) if override.lstrip().startswith("[") else shlex.split(override)
        return prefix + [step] + args
    runner = os.path.join(REPO_DIR, "scripts", "managers", "run.py")
    if step == "bootstrap":
        if IS_WIN:
            shell = shutil.which("pwsh") or shutil.which("powershell") or "powershell"
            flags = ["-DryRun"] if "--dry-run" in args else []
            return [shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                    os.path.join(REPO_DIR, "bootstrap.ps1"), *flags]
        return ["bash", os.path.join(REPO_DIR, "bootstrap.sh"), *args]
    return [sys.executable, "-I", runner, step, *args]


def _run_step(label, step, args):
    argv = _step_argv(step, args)
    tag("RUN", label)
    sys.stdout.flush()
    code = subprocess.run(argv).returncode
    if code != 0:
        raise MachineError(f"[FAIL] {label} exited with {code}")


def cmd_sync(args):
    dry = args.dry_run
    flag = ["--dry-run"] if dry else []
    repo = os.environ.get("MACHINE_SYNC_REPO") or REPO_DIR
    overlay = sync_overlay_dir()
    repos = [("dotfiles", repo)]
    if os.path.isdir(overlay):
        repos.append(("private overlay", overlay))
    else:
        tag("NOTE", f"no private overlay at {overlay}: skipped")
    for name, path in repos:
        _check_pullable(name, path)
    for name, path in repos:
        _pull(name, path, dry)
    _run_step("bootstrap (links)", "bootstrap", flag)
    _run_step("ai bootstrap", "ai", ["bootstrap", *flag])
    if len(repos) > 1:
        _run_step("homerepo link", "homerepo", ["link", *flag])
    else:
        tag("SKIP", "homerepo link: no private overlay")
    tag("OK", "sync done" + (" (dry run: nothing changed)" if dry else "; restart your shell and VS Code"))
    return 0


# ============================================================================
# CLI
# ============================================================================

def _dry_run(p, text="show what would change; change nothing"):
    p.add_argument("--dry-run", action="store_true", dest="dry_run", help=text)


def build_parser():
    raw = argparse.RawDescriptionHelpFormatter
    parser = argparse.ArgumentParser(allow_abbrev=False, prog="machine", formatter_class=raw,
                                     description="Machine setup: dev environment variables, "
                                                 "PowerShell profile, conda envs.")
    sub = parser.add_subparsers(dest="command", required=True, metavar="{set,pwsh-profile,sync,conda}")

    s = sub.add_parser("set", allow_abbrev=False, formatter_class=raw,
        help="define DEV_DIR (Windows: also G4_ROOT, STUDIES_ROOT) and validate them",
        description="Windows: sets the User-scope DEV_DIR, G4_ROOT and the optional STUDIES_ROOT.\n"
                    "Linux/macOS: writes DEV_DIR only to the Dev env file\n"
                    "${XDG_CONFIG_HOME:-~/.config}/dotfiles/dev-env.sh (ADR 0004).\n"
                    "A variable already set is kept unless a value is passed; a missing one is\n"
                    "asked for on a terminal. Then runs claude/hooks/check-env(.ps1).\n"
                    "Restart your shells afterwards.",
        epilog="examples:\n  machine set\n  machine set --dev-dir D:\\DEV --g4-root E:\\GEANT4\\geant4-v11.4.1-install\n"
               "  machine set --studies-root D:\\GEANT4-STUDIES\n  machine set --dev-dir ~/DEV --dry-run")
    s.add_argument("--dev-dir", dest="dev_dir", metavar="PATH", help="dev root (an existing directory)")
    s.add_argument("--g4-root", dest="g4_root", metavar="PATH", help="Geant4 install dir (Windows only)")
    s.add_argument("--studies-root", dest="studies_root", metavar="PATH",
                   help="data root of /g4-study, created when missing (Windows only)")
    _dry_run(s)
    s.set_defaults(func=cmd_set)

    p = sub.add_parser("pwsh-profile", allow_abbrev=False, formatter_class=raw,
        help="append the repo's PowerShell profile to $PROFILE as a marked block",
        description="Appends shell/Microsoft.PowerShell_profile.ps1 to $PROFILE as a marked block,\n"
                    "for machines where the profile is not linked to this repo. A different block\n"
                    "is shown as a diff and replaced only with --update.")
    p.add_argument("--target", metavar="FILE", help="profile file to use instead of $PROFILE")
    p.add_argument("--update", action="store_true", help="replace an outdated block")
    _dry_run(p)
    p.set_defaults(func=cmd_pwsh_profile)

    y = sub.add_parser("sync", allow_abbrev=False, formatter_class=raw,
        help="pull dotfiles and the private overlay, then re-run bootstrap, ai bootstrap, homerepo link",
        description="git pull --ff-only in this repo and the private overlay (refused when one has\n"
                    "uncommitted changes or cannot fast-forward), then bootstrap, ai bootstrap and\n"
                    "homerepo link. Run it after the repos changed on another machine.",
        epilog="examples:\n  machine sync --dry-run\n  machine sync")
    _dry_run(y, "pull nothing; pass --dry-run to every step")
    y.set_defaults(func=cmd_sync)

    c = sub.add_parser("conda", allow_abbrev=False, formatter_class=raw,
        help="draft and restore Env specs of conda envs (Windows only)",
        description="Env specs are conda/envs/<name>.yml in this repo. Windows only.")
    csub = c.add_subparsers(dest="conda_command", required=True, metavar="{draft,restore}")

    d = csub.add_parser("draft", allow_abbrev=False, formatter_class=raw,
        help="draft the Env spec of an existing env",
        description="Drafts <out-dir>/<name>.yml from an existing env: conda deps from\n"
                    "`conda env export --from-history`, the directly requested PyPI deps from\n"
                    "`conda list` + `pip freeze`. Review the draft before committing.",
        epilog="examples:\n  machine conda draft --name GEANT4\n  machine conda draft --name GEANT4 --force\n"
               "  machine conda draft --name GEANT4 --dry-run")
    d.add_argument("--name", required=True, help="conda env name ([A-Za-z0-9_.-]+)")
    d.add_argument("--out-dir", dest="out_dir", metavar="DIR", help="output folder (default: conda/envs of this repo)")
    d.add_argument("--force", action="store_true",
                   help="overwrite an existing spec (the old one is moved to <file>.bak.<timestamp>)")
    _dry_run(d, "print the spec instead of writing it")
    d.set_defaults(func=cmd_conda_draft)

    r = csub.add_parser("restore", allow_abbrev=False, formatter_class=raw,
        help="create, update or Reinstall the Tracked envs from their Env specs",
        description="Missing env: conda env create. Existing env: skipped, synced with --update\n"
                    "(never --prune), or rebuilt with --reinstall (needs --name; the old env is\n"
                    "kept as <name>__old until the new one is created, restored on failure).\n"
                    "Stops when a .condarc lists the 'defaults' channel, unless --fix-channels.",
        epilog="examples:\n  machine conda restore\n  machine conda restore --update\n"
               "  machine conda restore --name GEANT4 --reinstall\n  machine conda restore --fix-channels\n"
               "  machine conda restore --dry-run")
    r.add_argument("--name", action="append", metavar="NAME[,NAME]",
                   help="only these specs (repeatable, or comma-separated; unknown name = FAIL)")
    r.add_argument("--spec-dir", dest="spec_dir", metavar="DIR", help="spec folder (default: conda/envs of this repo)")
    mode = r.add_mutually_exclusive_group()
    mode.add_argument("--update", action="store_true", help="sync existing envs with their spec")
    mode.add_argument("--reinstall", action="store_true", help="rebuild the --name envs from their spec")
    r.add_argument("--fix-channels", dest="fix_channels", action="store_true",
                   help="remove the 'defaults' channel from conda config first")
    _dry_run(r, "print what would run; run no create/update/reinstall step")
    r.set_defaults(func=cmd_conda_restore)
    return parser


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace", newline="\n")
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except MachineError as e:
        print(f"machine {args.command}: {e}", file=sys.stderr, flush=True)
        return 1
