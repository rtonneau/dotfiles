"""Manager "g4": Geant4 build and health checks on Windows.

Usage:
  g4 build --action {check,deps,configure,build} --version V --root DIR --data-dir DIR
           [--vcpkg-root DIR] [--patch-set NAME --patches FILE[,FILE]] [--install-missing]
           [--dry-run]
  g4 doctor [--fix] [--canonical-root DIR] [--search-roots DIR[,DIR]] [--dry-run]

g4 build: build Geant4 with MSVC + Ninja + vcpkg (ported from build-geant4.ps1; used by
the /build-geant4 command).
  --action check      preflight only (Visual Studio, cmake, vcpkg, source tree)
  --action deps       vcpkg install of the enabled features
  --action configure  cmake configure (Ninja, inside the vcvars64 environment)
  --action build      build + install, logs in <build>\\build.log / install.log
Layout: <root>\\geant4-v<V>-source (input, flat: holds CMakeLists.txt directly), -build and
-install beside it. --version accepts 11.4.3 or v11.4.3.
Patched builds: --patch-set <name> --patches <file>,<file>... copies the pristine source to
geant4-v<V>-<name>-source, applies the patches there once, in order (git apply, recorded
in .applied-patches.json; a different set is refused), and builds into
geant4-v<V>-<name>-build / -install. The pristine tree is never touched.
Every install gets a g4-build-info.json marker (version, source, patch set with patch
hashes, DLL hashes), read by the g4-study wrapper. Schema:
~/dotfiles/claude/skills/g4-study/references/g4-build-info.md
Dependencies and cmake flags come from scripts/shared/build-geant4.features.json.
The MSVC environment (vcvars64.bat) is captured once and passed to cmake and ninja.
Missing cmake / git / vcpkg can be installed (winget, git clone + bootstrap). With a
terminal it asks; without one (e.g. run by Claude) it exits with code 3 and a "MISSING"
list: rerun with --install-missing once the user agreed. Visual Studio (C++ workload)
cannot be installed from here. --dry-run runs the preflight and prints the commands
instead of running them (nothing is installed, copied, patched, built or written); with
missing tools it still exits 3 unless --install-missing is given.
Exit codes: 0 ok, 1 failure, 2 bad usage or refused, 3 installable tools missing.

g4 doctor: check that this machine can configure/build/run Geant4 apps with the shared
(synced) settings: MSVC + Ninja, vcpkg + HDF5, Geant4 install + data, env vars,
canonical %DEV_DIR%\\GEANT4 paths, VS Code CMake Tools kits and the dotfiles
settings.json symlink (ported from g4-doctor.ps1).
--canonical-root defaults to %DEV_DIR%\\GEANT4; if DEV_DIR is unset, the canonical-path
checks fail and point to `machine set`.
Without --fix it only reports. With --fix it applies safe, reversible fixes: User-scope
env vars, User PATH appends (the raw registry value is edited, so REG_EXPAND_SZ and
%VARS% are kept), directory junctions, kit pruning (the old file is copied to
<file>.bak.<timestamp>) and re-linking settings.json (the old file is moved to
<file>.bak.<timestamp>, never deleted). --fix --dry-run shows the fixes as WOULD.
Restart terminals and VS Code (fully quit) after env var fixes.
Exit codes: 0 no FAIL, 1 at least one FAIL (with --fix --dry-run: or one WOULD fix),
2 bad usage or refused.

Both commands are Windows only.

Test hook: G4_ENV_STORE (a JSON file {"User": {...}, "Machine": {...}} used instead of
the registry environment, HKCU\\Environment and HKLM; values are taken as already
expanded; no WM_SETTINGCHANGE broadcast then).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

from common import backup, windows_only

REPO_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FEATURES_FILE = os.path.join(REPO_DIR, "scripts", "shared", "build-geant4.features.json")
TRIPLET = "x64-windows"
VC_COMPONENT = "Microsoft.VisualStudio.Component.VC.Tools.x86.x64"
MARKED_BY = "g4 build"
EXIT_MISSING = 3
_MACHINE_ENV_KEY = r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"


class G4Error(Exception):
    """A failure reported as '  [FAIL] <message>', exit 1."""


def info(m):
    print(f"  [..] {m}", flush=True)


def ok(m):
    print(f"  [OK] {m}", flush=True)


def warn(m):
    print(f"  [WARN] {m}", flush=True)


def fail_line(m):
    print(f"  [FAIL] {m}", flush=True)


def fwd(p):
    return p.replace("\\", "/") if p else p


def _read_text(path):
    """A text file as str: UTF-8 (BOM dropped), undecodable bytes replaced."""
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        return f.read()


def _write_json(path, data):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _stamp():
    return time.strftime("%Y%m%d-%H%M%S")


# ============================================================================
# Seams: environment store, tools, processes (the tests fake these)
# ============================================================================

class RegistryEnv:
    """User- and Machine-scope environment in the registry, as [Environment] reads it."""

    def _get(self, root, path, name, expand=True):
        import winreg
        try:
            with winreg.OpenKey(root, path) as key:
                value, kind = winreg.QueryValueEx(key, name)
        except OSError:
            return None
        if not value:
            return None
        value = str(value)
        if expand and kind == winreg.REG_EXPAND_SZ:
            value = winreg.ExpandEnvironmentStrings(value)
        return value

    def get(self, name, scope="User"):
        import winreg
        if scope == "User":
            return self._get(winreg.HKEY_CURRENT_USER, "Environment", name)
        return self._get(winreg.HKEY_LOCAL_MACHINE, _MACHINE_ENV_KEY, name)

    def set_user(self, name, value):
        """Write a REG_SZ value, as [Environment]::SetEnvironmentVariable does. Raises OSError."""
        from machine import RegistryUserEnv
        RegistryUserEnv().set(name, value)

    def append_user_path(self, directory):
        """Append to the raw User PATH: keeps the value kind (REG_EXPAND_SZ) and %VARS%."""
        import winreg
        from machine import _broadcast_env_change
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0,
                            winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE) as key:
            try:
                raw, kind = winreg.QueryValueEx(key, "Path")
                raw = str(raw or "")
            except FileNotFoundError:
                raw, kind = "", winreg.REG_EXPAND_SZ
            new = raw.rstrip(";") + ";" + directory if raw.strip(";") else directory
            winreg.SetValueEx(key, "Path", 0, kind, new)
        try:
            _broadcast_env_change()
        except Exception as e:  # the value is saved; only already-running programs miss it
            warn(f"PATH saved, but the WM_SETTINGCHANGE broadcast failed ({e}); "
                 "sign out and in if a new shell does not see it.")


class JsonEnv:
    """Test stand-in for the registry environment: {"User": {...}, "Machine": {...}}."""

    def __init__(self, path):
        self.path = path

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return {}

    def _save(self, data):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    def get(self, name, scope="User"):
        values = {k.upper(): v for k, v in self._load().get(scope, {}).items()}
        return values.get(name.upper()) or None

    def set_user(self, name, value):
        data = self._load()
        data.setdefault("User", {})[name] = value
        self._save(data)

    def append_user_path(self, directory):
        data = self._load()
        user = data.setdefault("User", {})
        key = next((k for k in user if k.upper() == "PATH"), "PATH")
        raw = user.get(key) or ""
        user[key] = raw.rstrip(";") + ";" + directory if raw.strip(";") else directory
        self._save(data)


def env_store():
    fake = os.environ.get("G4_ENV_STORE")
    return JsonEnv(fake) if fake else RegistryEnv()


def _which(name, path=None):
    """A command on PATH; on Windows name.exe first, so the path keeps the file's own case."""
    if os.name == "nt" and not os.path.splitext(name)[1]:
        found = shutil.which(name + ".exe", path=path)
        if found:
            return found
    return shutil.which(name, path=path)


def _output(cmd):
    """stdout of a command (UTF-8, errors replaced), or None when it cannot start."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError:
        return None
    return r.stdout


def _vswhere_path():
    base = os.environ.get("ProgramFiles(x86)") or os.environ.get("ProgramFiles") or ""
    return os.path.join(base, "Microsoft Visual Studio", "Installer", "vswhere.exe")


def _vs_instances():
    """All VS instances with the x64 C++ tools (vswhere -all -format json), [] if none."""
    vw = _vswhere_path()
    if not os.path.isfile(vw):
        return []
    out = _output([vw, "-all", "-products", "*", "-requires", VC_COMPONENT, "-format", "json", "-utf8"])
    try:
        data = json.loads(out or "[]")
    except ValueError:
        return []
    return data if isinstance(data, list) else [data]


def _vs_latest_path():
    """installationPath of the latest VS with the x64 C++ tools (vswhere -latest), or None."""
    vw = _vswhere_path()
    if not os.path.isfile(vw):
        return None
    out = _output([vw, "-latest", "-products", "*", "-requires", VC_COMPONENT,
                   "-property", "installationPath", "-utf8"])
    lines = [l.strip() for l in (out or "").splitlines() if l.strip()]
    return lines[0] if lines else None


def _run(cmd, env=None, cwd=None, log=None):
    """Run a command; with log, stdout and stderr go to that file. Returns the exit code."""
    cmd = [os.fspath(c) for c in cmd]
    sys.stdout.flush()
    if log:
        with open(log, "wb") as f:
            return subprocess.run(cmd, env=env, cwd=cwd, stdout=f, stderr=subprocess.STDOUT).returncode
    return subprocess.run(cmd, env=env, cwd=cwd).returncode


def _capture_msvc_env(bat):
    """The environment after vcvars64.bat, as {NAME: value} (cmd /u: UTF-16 output)."""
    comspec = os.environ.get("COMSPEC") or "cmd.exe"
    line = f'"{comspec}" /u /c ""{bat}" >nul 2>&1 && set"'
    r = subprocess.run(line, capture_output=True)
    if r.returncode != 0:
        raise G4Error(f"vcvars64.bat failed (exit {r.returncode}): {bat}")
    env = {}
    for entry in r.stdout.decode("utf-16-le", errors="replace").splitlines():
        m = re.match(r"^([^=]+)=(.*)$", entry)
        if m:
            env[m.group(1)] = m.group(2)
    if not env:
        raise G4Error(f"vcvars64.bat produced no environment: {bat}")
    return env


def _make_junction(link, target):
    r = subprocess.run(["cmd", "/c", "mklink", "/J", link, target], capture_output=True,
                       text=True, errors="replace")
    if r.returncode != 0:
        raise OSError((r.stderr or r.stdout).strip() or f"mklink /J failed (exit {r.returncode})")


def _can_prompt():
    from machine import _can_prompt as can
    return can()


def _ask(prompt):
    try:
        return input(prompt)
    except EOFError:
        return ""


# ============================================================================
# Shared helpers
# ============================================================================

def tok(path):
    """A path as ${G4_ROOT}/... or ${DEV_DIR}/... (forward slashes), as in the study stamps."""
    f = fwd(os.path.abspath(path))
    for name in ("G4_ROOT", "DEV_DIR"):
        r = os.environ.get(name, "")
        if not r.strip():
            continue
        r = fwd(os.path.abspath(r)).rstrip("/")
        if f.lower() == r.lower():
            return "${" + name + "}"
        if f.lower().startswith(r.lower() + "/"):
            return "${" + name + "}/" + f[len(r) + 1:]
    return f


def strip_long_prefix(p):
    if p.startswith("\\\\?\\UNC\\"):
        return "\\\\" + p[8:]
    if p.startswith("\\\\?\\") or p.startswith("\\??\\"):
        return p[4:]
    return p


def same_path(a, b):
    if not a or not b:
        return False
    return fwd(a).rstrip("/").lower() == fwd(b).rstrip("/").lower()


def is_link(p):
    """True for a symlink or a junction."""
    try:
        os.readlink(p)
        return True
    except (OSError, ValueError):
        return False


def resolve_real(p, depth=0):
    """Follow a junction/symlink at p (the leaf only) so C:\\DEV\\... == E:\\... compares equal."""
    if depth < 20:
        try:
            target = strip_long_prefix(os.readlink(p))
            if not os.path.isabs(target):
                target = os.path.join(os.path.dirname(p), target)
            return resolve_real(target, depth + 1)
        except (OSError, ValueError):
            pass
    return os.path.abspath(p) if os.path.exists(p) else p


def version_tuple(text):
    m = re.match(r"\d+(?:\.\d+)*", text or "")
    return tuple(int(x) for x in m.group(0).split(".")) if m else ()


# ============================================================================
# g4 build
# ============================================================================

def check_patch_args(patch_set, patches):
    """Validate --patch-set / --patches (before any work). Returns the patch files, absolute."""
    patches = [p for p in (patches or []) if p]
    if patches and not patch_set:
        raise G4Error("--patches needs --patch-set <name> (it names the source, build and install trees).")
    if patch_set and not patches:
        raise G4Error("--patch-set needs --patches <file>,<file>... (without patches, omit --patch-set).")
    if patch_set and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", patch_set):
        raise G4Error(f"--patch-set '{patch_set}' must use letters, digits, '.', '_' or '-'.")
    files = []
    for p in patches:
        if not os.path.isfile(p):
            raise G4Error(f"patch not found: {p}")
        files.append(os.path.abspath(p))
    return files


def split_list(values):
    """Repeatable, comma-separated option values as one flat list."""
    out = []
    for v in values or []:
        out.extend(x.strip() for x in v.split(",") if x.strip())
    return out


class BuildPlan:
    """The trees and settings of one `g4 build` call."""

    def __init__(self, version, root, data_dir, vcpkg_root, patch_set=None, patch_files=()):
        self.version = version.lstrip("vV")   # trees are always named geant4-v<X>-*
        self.root = root
        self.data_dir = data_dir
        self.vcpkg_root = vcpkg_root
        self.patch_set = patch_set or None
        self.patch_files = list(patch_files)
        self.pristine_src = os.path.join(root, f"geant4-v{self.version}-source")
        tag = f"v{self.version}-{patch_set}" if patch_set else f"v{self.version}"
        self.src = os.path.join(root, f"geant4-{tag}-source") if patch_set else self.pristine_src
        self.bld = os.path.join(root, f"geant4-{tag}-build")
        self.inst = os.path.join(root, f"geant4-{tag}-install")
        self.vcpkg_exe = os.path.join(vcpkg_root, "vcpkg.exe")
        self.toolchain = os.path.join(vcpkg_root, "scripts", "buildsystems", "vcpkg.cmake")

    def expand(self, s):
        return (s.replace("{vcpkg}", fwd(self.vcpkg_root)).replace("{install}", fwd(self.inst))
                .replace("{data}", fwd(self.data_dir)))

    def patch_list(self):
        return [{"file": tok(p), "sha256": _sha256(p)} for p in self.patch_files]


def load_features(path=None):
    """(config, enabled) from the features file; enabled = [(name, feature)] in file order."""
    path = path or FEATURES_FILE
    try:
        cfg = json.loads(_read_text(path))
    except (OSError, ValueError) as e:
        raise G4Error(f"cannot read {path}: {e}") from e
    enabled = [(n, f) for n, f in (cfg.get("features") or {}).items() if f.get("enabled")]
    return cfg, enabled


def cmake_flags(plan, cfg, enabled):
    flags = list((cfg.get("core") or {}).get("cmake") or [])
    for _, f in enabled:
        flags += list(f.get("cmake") or [])
    return [plan.expand(x) for x in flags]


def vcpkg_packages(enabled):
    return [f"{p}:{TRIPLET}" for _, f in enabled for p in (f.get("vcpkg") or [])]


def configure_command(plan, cmake, flags):
    return [cmake, "-G", "Ninja", "-S", plan.src, "-B", plan.bld] + flags


def _cmake_ok():
    """(ok, version) of the cmake on PATH; ok needs >= 3.16."""
    exe = _which("cmake")
    if not exe:
        return False, None
    out = _output([exe, "--version"]) or ""
    m = re.search(r"cmake version (\S+)", out)
    ver = m.group(1) if m else ""
    return version_tuple(ver) >= (3, 16), ver


def _refresh_path():
    store = env_store()
    os.environ["PATH"] = (store.get("PATH", "Machine") or "") + ";" + (store.get("PATH", "User") or "")


def _winget(package_id):
    code = _run(["winget", "install", "--id", package_id, "-e", "--silent",
                 "--accept-package-agreements", "--accept-source-agreements"])
    if code:
        raise G4Error(f"winget install {package_id} failed (exit {code})")
    _refresh_path()


def _install_vcpkg(vcpkg_root):
    if not os.path.isfile(os.path.join(vcpkg_root, "bootstrap-vcpkg.bat")):
        if os.path.isdir(vcpkg_root) and os.listdir(vcpkg_root):
            raise G4Error(f"{vcpkg_root} exists, is not empty and is not a vcpkg checkout - refusing to touch it.")
        if _run(["git", "clone", "https://github.com/microsoft/vcpkg.git", vcpkg_root]):
            raise G4Error("git clone failed")
    if _run([os.path.join(vcpkg_root, "bootstrap-vcpkg.bat"), "-disableMetrics"]):
        raise G4Error("bootstrap-vcpkg failed")


def preflight(plan, install_missing, dry_run):
    """Checks the tools and trees. Returns the VS path, or an exit code (1 or 3) to stop with."""
    installers = []   # (name, callable)
    problems = []

    vs = _vs_latest_path()
    if not vs:
        problems.append("Visual Studio with the 'Desktop development with C++' workload not found (vswhere). "
                        "Install it manually.")
    else:
        ok(f"Visual Studio: {vs}")

    cmake_good, cmake_ver = _cmake_ok()
    if not cmake_good:
        if _which("winget"):
            installers.append(("cmake (>= 3.16)", lambda: _winget("Kitware.CMake")))
        else:
            problems.append("cmake >= 3.16 not found and winget is unavailable: install CMake manually.")
    else:
        ok(f"cmake {cmake_ver}")

    if not os.path.isfile(plan.vcpkg_exe):
        need_git = not _which("git")
        if need_git and not _which("winget"):
            problems.append(f"vcpkg missing at {plan.vcpkg_root}, and neither git nor winget is available to install it.")
        else:
            if need_git:
                installers.append(("git", lambda: _winget("Git.Git")))
            installers.append((f"vcpkg (clone + bootstrap into {plan.vcpkg_root})",
                               lambda: _install_vcpkg(plan.vcpkg_root)))
    else:
        ok(f"vcpkg: {plan.vcpkg_exe}")

    if not os.path.isfile(os.path.join(plan.pristine_src, "CMakeLists.txt")):
        problems.append(f"Geant4 source not found: {plan.pristine_src} (expected geant4-v{plan.version}-source "
                        "with a CMakeLists.txt; the release tarball unpacks to geant4-<X>/, move its content there).")
    else:
        ok(f"source: {plan.pristine_src}")
    if plan.patch_set:
        ok(f"patch set '{plan.patch_set}' ({len(plan.patch_files)} patch(es)): source {plan.src}, install {plan.inst}")
    if not os.path.exists(plan.data_dir):
        warn(f"data dir {plan.data_dir} does not exist: datasets will be downloaded there during the build.")

    if problems:
        for p in problems:
            fail_line(p)
        return 1

    if installers:
        print(f"  MISSING (installable): {'; '.join(n for n, _ in installers)}", flush=True)
        if dry_run:
            for name, _ in installers:
                print(f"  [WOULD INSTALL] {name}", flush=True)
            if not install_missing:
                # Same answer as the real run: installing needs the user's approval first.
                print("  Rerun with --install-missing (after the user agrees) to install them.", flush=True)
                return EXIT_MISSING
            return vs
        go = install_missing
        if not go and _can_prompt():
            go = re.fullmatch(r"(?i)y|yes", _ask("  Install them now? [y/N] ").strip()) is not None
        if not go:
            print("  Rerun with --install-missing (after the user agrees) to install them.", flush=True)
            return EXIT_MISSING
        for name, install in installers:
            info(f"installing {name}")
            try:
                install()
            except (G4Error, OSError) as e:
                raise G4Error(f"{name} : {e}") from e
            if name.startswith("cmake") and not _cmake_ok()[0]:
                raise G4Error("cmake still not usable after install (restart the shell?).")
            if name.startswith("vcpkg") and not os.path.isfile(plan.vcpkg_exe):
                raise G4Error(f"vcpkg.exe not found at {plan.vcpkg_exe} after install.")
            ok(f"installed {name}")
    return vs


def msvc_env(vs, plan):
    """The vcvars64 environment (captured once) with VS's ninja and vcpkg's bin on PATH."""
    bat = os.path.join(vs, "VC", "Auxiliary", "Build", "vcvars64.bat")
    if not os.path.isfile(bat):
        raise G4Error(f"vcvars64.bat not found: {bat}")
    env = {k.upper(): v for k, v in os.environ.items()}
    env.update({k.upper(): v for k, v in _capture_msvc_env(bat).items()})
    path = env.get("PATH", "")
    ninja_dir = os.path.join(vs, "Common7", "IDE", "CommonExtensions", "Microsoft", "CMake", "Ninja")
    if os.path.isfile(os.path.join(ninja_dir, "ninja.exe")):
        path = ninja_dir + ";" + path
    elif not _which("ninja", path=path):
        raise G4Error("ninja not found (not bundled with this VS and not on PATH).")
    env["PATH"] = os.path.normpath(os.path.join(plan.vcpkg_root, "installed", TRIPLET, "bin")) + ";" + path
    return env


def _tool_in(env, name):
    """A tool resolved on the given environment's PATH (as PowerShell did after vcvars)."""
    return _which(name, path=env.get("PATH")) or name


def prepare_patched_source(plan, dry_run):
    """Copy the pristine source and apply the patch set once; refuse a tree patched differently."""
    record = os.path.join(plan.src, ".applied-patches.json")
    want = plan.patch_list()
    want_key = ",".join(p["sha256"] for p in want)
    if os.path.exists(plan.src):
        if not os.path.isfile(record):
            raise G4Error(f"{plan.src} exists but has no .applied-patches.json (not made by g4 build): "
                          "remove it or use another --patch-set.")
        try:
            have = json.loads(_read_text(record)).get("patches") or []
        except ValueError as e:
            raise G4Error(f"cannot read {record}: {e}") from e
        if isinstance(have, dict):
            have = [have]
        if ",".join(p.get("sha256", "") for p in have) != want_key:
            raise G4Error(f"{plan.src} was patched with a different patch set: delete it and {plan.bld} "
                          "to re-apply, or use another --patch-set.")
        ok(f"patched source up to date: {plan.src}")
        return
    robocopy = ["robocopy", plan.pristine_src, plan.src, "/E", "/NFL", "/NDL", "/NJH", "/NJS", "/NP", "/MT:8"]
    env = dict(os.environ)
    # Keep git from treating an enclosing repository as the patch target.
    env["GIT_CEILING_DIRECTORIES"] = os.path.dirname(plan.src)
    applies = [["git", "-C", plan.src, "-c", "core.autocrlf=false", "apply", "--whitespace=nowarn", p]
               for p in plan.patch_files]
    if dry_run:
        print(f"  [WOULD RUN] {' '.join(robocopy)}", flush=True)
        for a in applies:
            print(f"  [WOULD RUN] {' '.join(a)}", flush=True)
        print(f"  [WOULD WRITE] {record}", flush=True)
        return
    info(f"copying {plan.pristine_src} -> {plan.src}")
    code = _run(robocopy, log=os.devnull)
    if code >= 8:
        raise G4Error(f"robocopy failed (exit {code})")
    for p, a in zip(plan.patch_files, applies):
        info(f"git apply {p}")
        if _run(a, env=env):
            raise G4Error(f"patch failed to apply: {p}. {plan.src} is partially patched: delete it before retrying.")
    _write_json(record, {"patchSet": plan.patch_set, "pristineSource": tok(plan.pristine_src), "patches": want})
    ok(f"patch set '{plan.patch_set}' applied")


def build_info(plan, now=None):
    """The g4-build-info.json content for the install (schema: g4-build-info.md)."""
    dlls = {}
    for d in ("G4global.dll", "G4processes_core.dll"):
        f = os.path.join(plan.inst, "bin", d)
        dlls[d] = _sha256(f) if os.path.isfile(f) else None
    now = now or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return {
        "schemaVersion": 1,
        "geant4Version": plan.version,
        "sourceDir": tok(plan.src),
        "patchSet": plan.patch_set,
        "patches": plan.patch_list(),
        "buildType": "Release",
        "builtAt": now,
        "markedAt": now,
        "markedBy": MARKED_BY,
        "dlls": dlls,
    }


def _would_or_run(cmd, dry_run, **kw):
    if dry_run:
        extra = f"   (> {kw['log']})" if kw.get("log") else ""
        print(f"  [WOULD RUN] {' '.join(os.fspath(c) for c in cmd)}{extra}", flush=True)
        return 0
    return _run(cmd, **kw)


def cmd_build(args):
    windows_only("g4 build")
    patch_files = check_patch_args(args.patch_set, split_list(args.patches))
    vcpkg_root = args.vcpkg_root
    if not vcpkg_root:
        dev = os.environ.get("DEV_DIR", "")
        if not dev.strip():
            raise G4Error("DEV_DIR is not set and --vcpkg-root not given. Run `machine set` "
                          "(~/dotfiles/bin/machine.cmd from PowerShell) and restart the shell.")
        vcpkg_root = os.path.join(dev, "vcpkg")
    plan = BuildPlan(args.version, args.root, args.data_dir, vcpkg_root, args.patch_set, patch_files)
    dry = args.dry_run

    vs = preflight(plan, args.install_missing, dry)
    if isinstance(vs, int):
        return vs
    if args.action == "check":
        ok("preflight passed")
        return 0

    cfg, enabled = load_features()
    info("features: " + ", ".join(n for n, _ in enabled))

    if args.action == "deps":
        pkgs = vcpkg_packages(enabled)
        if not pkgs:
            ok("no vcpkg packages to install")
            return 0
        info(f"vcpkg install {' '.join(pkgs)}")
        code = _would_or_run([plan.vcpkg_exe, "install", *pkgs, "--recurse"], dry)
        if code:
            raise G4Error(f"vcpkg install failed (exit {code}). See the vcpkg output above.")
        ok("vcpkg dependencies " + ("would be installed" if dry else "installed"))
        return 0

    if args.action == "configure":
        if not os.path.isfile(plan.toolchain):
            raise G4Error(f"vcpkg toolchain not found: {plan.toolchain}")
        if plan.patch_set:
            prepare_patched_source(plan, dry)
        env = msvc_env(vs, plan)
        if dry:
            print(f"  [WOULD CREATE] {plan.bld}", flush=True)
        else:
            os.makedirs(plan.bld, exist_ok=True)
        info(f"cmake configure -> {plan.bld}")
        cmd = configure_command(plan, _tool_in(env, "cmake"), cmake_flags(plan, cfg, enabled))
        code = _would_or_run(cmd, dry, env=env)
        if code:
            raise G4Error(f"configure failed (exit {code})")
        ok("would configure" if dry else "configured")
        return 0

    # build
    if not os.path.isfile(os.path.join(plan.bld, "CMakeCache.txt")):
        raise G4Error(f"not configured: run --action configure first ({plan.bld})")
    env = msvc_env(vs, plan)
    cmake = _tool_in(env, "cmake")
    info("building (log: build.log)")
    if _would_or_run([cmake, "--build", ".", "--config", "Release"], dry, env=env, cwd=plan.bld,
                     log=os.path.join(plan.bld, "build.log")):
        raise G4Error(f"build failed, search 'FAILED:' in {plan.bld}\\build.log")
    info("installing (log: install.log)")
    if _would_or_run([cmake, "--install", ".", "--config", "Release"], dry, env=env, cwd=plan.bld,
                     log=os.path.join(plan.bld, "install.log")):
        raise G4Error(f"install failed, see {plan.bld}\\install.log")
    marker = os.path.join(plan.inst, "g4-build-info.json")
    if dry:
        print(f"  [WOULD WRITE] {marker}", flush=True)
        ok(f"would install to {plan.inst}")
        return 0
    _write_json(marker, build_info(plan))
    ok(f"wrote {marker}")
    ok(f"installed to {plan.inst}")
    return 0


# ============================================================================
# g4 doctor
# ============================================================================

class Doctor:
    """One doctor run: the report lines and the fix/dry-run switches."""

    def __init__(self, fix, dry_run, store):
        self.fix = fix
        self.dry_run = dry_run
        self.store = store
        self.results = []

    def report(self, name, status, detail):
        self.results.append((name, status, detail))
        print(f"  [{status:<5}] {name}: {detail}", flush=True)

    def count(self, status):
        return sum(1 for _, s, _ in self.results if s == status)

    def user(self, name):
        return self.store.get(name, "User")

    def machine(self, name):
        return self.store.get(name, "Machine")

    def effective(self, name):
        return self.user(name) or self.machine(name)

    def apply(self, name, done, would, action):
        """Run a fix (or show it under --dry-run); report FIXED/WOULD, or FAIL on OSError."""
        if self.dry_run:
            self.report(name, "WOULD", would)
            return True
        try:
            action()
        except OSError as e:
            self.report(name, "FAIL", f"fix failed: {e}")
            return False
        self.report(name, "FIXED", done)
        return True

    def set_user(self, name, value, done):
        def action():
            self.store.set_user(name, value)
            os.environ[name] = value
        return self.apply(name, done, f"would: {done}", action)


def is_g4_install(p):
    return bool(p) and os.path.isfile(os.path.join(p, "lib", "cmake", "Geant4", "Geant4Config.cmake"))


def find_installs(search_roots):
    """Geant4 installs named geant4-v*-install directly under the search roots (no links)."""
    found = []
    for r in search_roots:
        try:
            names = os.listdir(r)
        except OSError:
            continue
        for n in names:
            p = os.path.join(r, n)
            if re.fullmatch(r"(?i)geant4-v.*-install", n) and os.path.isdir(p) and is_g4_install(p):
                found.append(p)
    return found


def best_install(found):
    plain = [p for p in found if not is_link(p)]
    return max(plain, key=lambda p: os.path.basename(p).lower()) if plain else None


def dataset_dirs(config_text):
    m = re.search(r'set\(Geant4_DATASET_DESCRIPTIONS "([^"]+)"\)', config_text)
    if not m:
        return []
    out = []
    for entry in m.group(1).split(";"):
        parts = entry.split("|")
        if len(parts) > 2:
            out.append(parts[2])
    return out


def leaf(p):
    return re.split(r"[\\/]", p.rstrip("\\/"))[-1]


def parent(p):
    return re.sub(r"[\\/][^\\/]*$", "", p.rstrip("\\/"))


def doctor_toolchain(d):
    print("\n[Toolchain]", flush=True)
    instances = _vs_instances()
    vs = max(instances, key=lambda i: version_tuple(i.get("installationVersion", "")), default=None)
    if vs:
        d.report("Visual Studio C++", "OK", f"{vs.get('displayName')} {vs.get('installationVersion')} "
                                            f"({vs.get('instanceId')}) at {vs.get('installationPath')}")
    else:
        d.report("Visual Studio C++", "FAIL", "no VS with the x64 C++ tools (Desktop development with C++ workload)")

    ninja = None
    if vs:
        cand = os.path.join(vs.get("installationPath", ""), "Common7", "IDE", "CommonExtensions",
                            "Microsoft", "CMake", "Ninja", "ninja.exe")
        if os.path.isfile(cand):
            ninja = cand
    ninja = ninja or _which("ninja")
    if ninja:
        d.report("Ninja", "OK", ninja)
    else:
        d.report("Ninja", "FAIL", "not bundled with VS and not on PATH")

    # PowerShell 7: MSI installs to Program Files\PowerShell\7, the Store build to
    # WindowsApps. Both put pwsh on PATH, which is all that matters.
    pwsh = _which("pwsh")
    if pwsh:
        out = _output([pwsh, "-NoProfile", "-NoLogo", "-Command", "$PSVersionTable.PSVersion.ToString()"]) or ""
        ver = (out.strip().splitlines() or [""])[0].strip()
        kind = "Microsoft Store" if re.search(r"(?i)WindowsApps", pwsh) else "MSI/winget"
        if version_tuple(ver) >= (7, 0):
            d.report("PowerShell 7", "OK", f"{ver} ({kind}, {pwsh})")
        else:
            d.report("PowerShell 7", "WARN",
                     f"pwsh {ver} is older than 7.0: winget upgrade --id Microsoft.PowerShell --source winget")
    else:
        d.report("PowerShell 7", "WARN", "pwsh not found: install with  winget install --id Microsoft.PowerShell "
                                         "--source winget  (then reopen terminals)")

    cmake = _which("cmake")
    if cmake:
        first = ((_output([cmake, "--version"]) or "").splitlines() or [""])[0]
        d.report("CMake", "OK", f"{first.replace('cmake version ', '')} ({cmake})")
    else:
        d.report("CMake", "FAIL", "cmake not on PATH")
    return instances


def doctor_vcpkg(d, dev_dir):
    print("\n[vcpkg]", flush=True)
    # The VS kit sets VCPKG_ROOT to VS's bundled vcpkg inside VS Code, so the synced
    # settings use USER_VCPKG_ROOT for the standalone one. Never pick the bundled one.
    vcpkg = None
    for c in (d.user("USER_VCPKG_ROOT"), d.user("VCPKG_ROOT"), d.machine("VCPKG_ROOT"),
              os.path.join(dev_dir, "vcpkg") if dev_dir else None):
        if (c and not re.search(r"(?i)Microsoft Visual Studio", c)
                and os.path.isfile(os.path.join(c, "scripts", "buildsystems", "vcpkg.cmake"))):
            vcpkg = c
            break
    if not vcpkg:
        d.report("vcpkg root", "FAIL", "no standalone vcpkg found (USER_VCPKG_ROOT / VCPKG_ROOT / %DEV_DIR%\\vcpkg)")
        return None
    d.report("vcpkg root", "OK", vcpkg)
    triplet = os.path.join(vcpkg, "installed", TRIPLET)
    if os.path.exists(os.path.join(triplet, "share", "hdf5")):
        d.report("vcpkg hdf5", "OK", f"installed ({TRIPLET})")
    else:
        d.report("vcpkg hdf5", "FAIL", f"missing: run  vcpkg install hdf5:{TRIPLET} hdf5[cpp]:{TRIPLET}")

    want = fwd(vcpkg)
    cur = d.user("USER_VCPKG_ROOT")
    if same_path(cur, want):
        d.report("USER_VCPKG_ROOT", "OK", cur)
    elif d.fix:
        d.set_user("USER_VCPKG_ROOT", want, f"set to {want} (user scope)")
    else:
        d.report("USER_VCPKG_ROOT", "FAIL",
                 f"is '{cur or ''}', VS Code settings need '{want}' (toolchain becomes /scripts/... otherwise)")

    # CMake 3.2x FindHDF5 chokes on backslashes in HDF5_ROOT ("Invalid character escape '\D'").
    name, want = "HDF5_ROOT", fwd(os.path.join(triplet, "share", "hdf5"))
    eff = d.effective(name)
    bad = (not eff) or ("\\" in eff) or not os.path.exists(eff)
    if not bad:
        d.report(name, "OK", eff)
    elif d.fix:
        d.set_user(name, want, f"user-scope override {want} (machine value: '{d.machine(name) or ''}')")
    else:
        d.report(name, "FAIL", f"'{eff or ''}' (needs forward slashes and an existing dir; want {want})")
    return vcpkg


def doctor_geant4(d, vcpkg, search_roots):
    print("\n[Geant4]", flush=True)
    g4 = d.effective("G4_ROOT")
    if not is_g4_install(g4):
        best = best_install(find_installs(search_roots))
        if best and d.fix:
            d.set_user("G4_ROOT", best, f"set to {best}")
            g4 = best
        elif best:
            d.report("G4_ROOT", "FAIL", f"'{g4 or ''}' is not a Geant4 install; found {best}")
            g4 = best
        else:
            d.report("G4_ROOT", "FAIL", f"'{g4 or ''}' is not a Geant4 install and none found under "
                                        f"{', '.join(search_roots)}")
            return None, None
    else:
        d.report("G4_ROOT", "OK", g4)

    cfg_dir = os.path.join(g4, "lib", "cmake", "Geant4")
    g4ver = None
    try:
        m = re.search(r'set\(PACKAGE_VERSION "([\d.]+)"\)', _read_text(os.path.join(cfg_dir, "Geant4ConfigVersion.cmake")))
        g4ver = m.group(1) if m else None
    except OSError:
        pass
    types = sorted(n[len("Geant4LibraryDepends-"):-len(".cmake")] for n in os.listdir(cfg_dir)
                   if re.fullmatch(r"(?i)Geant4LibraryDepends-.+\.cmake", n))
    # Projects build RelWithDebInfo. A Release or RelWithDebInfo Geant4 links fine (same
    # /MD runtime); a Debug-only install uses /MDd and does not.
    low = [t.lower() for t in types]
    status = "OK" if ("relwithdebinfo" in low or "release" in low) else "WARN"
    d.report("Geant4 build", status, f"version {g4ver}, build type(s): {', '.join(types)} "
                                     "(projects build RelWithDebInfo: needs a Release or RelWithDebInfo Geant4)")

    # Datasets: names come from the install's own Geant4Config.cmake.
    try:
        ds_dirs = dataset_dirs(_read_text(os.path.join(cfg_dir, "Geant4Config.cmake")))
    except OSError:
        ds_dirs = []
    data = d.effective("GEANT4_DATA_DIR")
    if (not data or not os.path.exists(data)) and ds_dirs:
        guess = parent(ds_dirs[0])
        if d.fix and os.path.exists(guess):
            if d.set_user("GEANT4_DATA_DIR", guess, f"set to {guess}"):
                data = guess
    if data and os.path.exists(data):
        missing = [leaf(x) for x in ds_dirs if not os.path.exists(os.path.join(data, leaf(x)))]
        if not missing:
            d.report("GEANT4_DATA_DIR", "OK", f"{data} ({len(ds_dirs)} datasets)")
        else:
            d.report("GEANT4_DATA_DIR", "FAIL", f"{data} is missing: {', '.join(missing)}")
    else:
        d.report("GEANT4_DATA_DIR", "FAIL", f"'{data or ''}' does not exist")

    # Runtime DLLs: Geant4 bin and vcpkg bin must be on PATH; flag other Geant4 bins.
    entries = [e for e in ((d.machine("PATH") or "") + ";" + (d.user("PATH") or "")).split(";") if e]
    needed = [os.path.normpath(os.path.join(g4, "bin"))]
    if vcpkg:
        needed.append(os.path.normpath(os.path.join(vcpkg, "installed", TRIPLET, "bin")))
    for directory in needed:
        if any(same_path(e, directory) for e in entries):
            d.report("PATH", "OK", f"contains {directory}")
        elif d.fix:
            d.apply("PATH", f"appended {directory} (user scope)", f"would append {directory} (user scope)",
                    lambda directory=directory: d.store.append_user_path(directory))
        else:
            d.report("PATH", "FAIL", f"missing {directory} (DLLs not found at run time)")
    g4bin = os.path.join(g4, "bin")
    for s in entries:
        if re.search(r"(?i)geant4", s) and not same_path(s, g4bin):
            gone = "" if os.path.exists(s) else " (does not exist)"
            d.report("PATH", "WARN", f"other Geant4 entry '{s}'{gone} - may load the wrong DLLs; remove it by hand")
    return g4, g4ver


def doctor_canonical(d, canonical_root, g4, g4ver):
    print("\n[Canonical paths]", flush=True)
    if not canonical_root:
        d.report("canonical root", "FAIL", "DEV_DIR is not set: run `machine set` (~/dotfiles/bin/machine.cmd from PowerShell), "
                                           "then restart your shell (or pass --canonical-root)")
        return
    if not (g4 and g4ver):
        return
    canon_install = os.path.join(canonical_root, f"geant4-v{g4ver}-install")
    if is_g4_install(canon_install):
        d.report("install path", "OK", f"{canon_install} -> {resolve_real(canon_install)}")
    elif not os.path.lexists(canon_install) and d.fix:
        target = resolve_real(g4)

        def make():
            os.makedirs(canonical_root, exist_ok=True)
            _make_junction(canon_install, target)
        d.apply("install path", f"junction {canon_install} -> {target}",
                f"would create junction {canon_install} -> {target}", make)
    else:
        d.report("install path", "FAIL", f"{canon_install} missing or not a Geant4 install")

    # Tooling expects <root>\geant4-v<ver>-source\ holding CMakeLists.txt (flat layout).
    canon_src = os.path.join(canonical_root, f"geant4-v{g4ver}-source")
    cand = os.path.join(os.path.dirname(resolve_real(g4)), f"geant4-v{g4ver}-source")
    src_cand = cand if os.path.isfile(os.path.join(cand, "CMakeLists.txt")) else None
    if os.path.isfile(os.path.join(canon_src, "CMakeLists.txt")):
        d.report("source path", "OK", f"{canon_src} -> {resolve_real(canon_src)}")
    elif os.path.isfile(os.path.join(canon_src, f"geant4-v{g4ver}", "CMakeLists.txt")):
        d.report("source path", "WARN", f"{canon_src} uses the old nested layout (geant4-v{g4ver}\\ inside); "
                                        "move its content up one level")
    elif src_cand and d.fix and not os.path.lexists(canon_src):
        def make():
            os.makedirs(os.path.dirname(canon_src), exist_ok=True)
            _make_junction(canon_src, src_cand)
        d.apply("source path", f"junction {canon_src} -> {src_cand}",
                f"would create junction {canon_src} -> {src_cand}", make)
    elif src_cand:
        d.report("source path", "FAIL", f"{canon_src} missing; source found at {src_cand}")
    else:
        d.report("source path", "WARN", f"{canon_src} missing and no source tree next to the install "
                                        "(only needed for browsing examples)")


def doctor_vscode(d, instances):
    print("\n[VS Code]", flush=True)
    kits_file = os.path.join(os.environ.get("LOCALAPPDATA", ""), "CMakeTools", "cmake-tools-kits.json")
    if os.path.isfile(kits_file):
        try:
            kits = json.loads(_read_text(kits_file))
        except ValueError as e:
            kits = None
            d.report("CMake kits", "WARN", f"cannot parse {kits_file}: {e}")
        if kits is not None:
            kits = kits if isinstance(kits, list) else [kits]
            ids = [i.get("instanceId") for i in instances]
            stale = [k for k in kits if isinstance(k, dict) and k.get("visualStudio")
                     and k.get("visualStudio") not in ids]
            if not ids:
                d.report("CMake kits", "WARN", "skipped: no VS instances detected, cannot tell which kits are stale")
            elif not stale:
                d.report("CMake kits", "OK", f"{len(kits)} kit(s), none stale")
            elif d.fix:
                kept = [k for k in kits if not any(k is s for s in stale)]
                bak = f"{kits_file}.bak.{_stamp()}"

                def prune():
                    shutil.copy2(kits_file, bak)
                    _write_json(kits_file, kept)
                d.apply("CMake kits", f"removed {len(stale)} stale kit(s) (old file kept as {bak}); "
                                      "now run 'CMake: Select a Kit' in each workspace",
                        f"would remove {len(stale)} stale kit(s) (backup {bak})", prune)
            else:
                d.report("CMake kits", "FAIL", "stale (VS not installed): "
                                               + "; ".join(str(k.get("name")) for k in stale))
    else:
        d.report("CMake kits", "INFO", "no kits file yet (VS Code: 'CMake: Scan for Kits')")

    user_settings = os.path.join(os.environ.get("APPDATA", ""), "Code", "User", "settings.json")
    dot_settings = os.path.join(REPO_DIR, ".vscode", "settings.json")
    if not (os.path.isfile(dot_settings) and os.path.exists(user_settings)):
        return
    linked = False
    if os.path.islink(user_settings):
        try:
            linked = same_path(strip_long_prefix(os.readlink(user_settings)), dot_settings)
        except OSError:
            linked = False
    if linked:
        d.report("settings.json", "OK", "symlinked to dotfiles")
    else:
        a = _read_text(user_settings).replace("\r", "")
        b = _read_text(dot_settings).replace("\r", "")
        if a != b:
            d.report("settings.json", "FAIL", f"not a symlink and differs from dotfiles: merge {user_settings} "
                                              f"into {dot_settings}, then rerun --fix")
        elif d.fix and d.dry_run:
            d.report("settings.json", "WOULD", f"would move {user_settings} to {user_settings}.bak.<timestamp> "
                                               "and link it to dotfiles")
        elif d.fix:
            try:
                bak = backup(user_settings)
            except OSError as e:
                d.report("settings.json", "FAIL", f"cannot move the old file aside: {e}")
                bak = None
            if bak:
                try:
                    os.symlink(dot_settings, user_settings)
                    d.report("settings.json", "FIXED", f"re-linked to dotfiles (old file kept as {bak})")
                except OSError as e:
                    shutil.move(bak, user_settings)
                    d.report("settings.json", "FAIL", f"symlink needs Developer Mode or an admin shell: {e}")
        else:
            d.report("settings.json", "FAIL", "plain copy instead of symlink (edits won't sync to dotfiles)")

    # Absolute paths in the synced settings that don't exist on this machine.
    text = _read_text(dot_settings)
    seen = {}
    for m in re.finditer(r'(?<![A-Za-z])[A-Za-z]:[/\\][^";$*]+', text):
        p = m.group(0).rstrip("/\\ ")
        seen.setdefault(p.lower(), p)
    for key in sorted(seen):
        p = seen[key]
        if not os.path.exists(p):
            d.report("settings path", "WARN", f"'{p}' does not exist here (prefer ${{env:...}} or the kit)")


def cmd_doctor(args):
    windows_only("g4 doctor")
    d = Doctor(args.fix, args.dry_run, env_store())
    # DEV_DIR is the machine's dev root (set by `machine set`). Fall back to the User-scope
    # value so a shell opened before `machine set` still sees it.
    dev_dir = os.environ.get("DEV_DIR") or d.user("DEV_DIR")
    canonical_root = args.canonical_root or (os.path.join(dev_dir, "GEANT4") if dev_dir else None)
    search_roots = split_list(args.search_roots)
    if not search_roots:
        search_roots = [r for r in (canonical_root, "D:\\GEANT4", "E:\\GEANT4") if r]

    mode = "(fix mode, dry run)" if (args.fix and args.dry_run) else \
        "(fix mode)" if args.fix else "(report only; rerun with --fix to repair)"
    print(f"\ng4 doctor {mode}", flush=True)

    instances = doctor_toolchain(d)
    vcpkg = doctor_vcpkg(d, dev_dir)
    g4, g4ver = doctor_geant4(d, vcpkg, search_roots)
    doctor_canonical(d, canonical_root, g4, g4ver)
    doctor_vscode(d, instances)

    fails, warns, fixed, would = d.count("FAIL"), d.count("WARN"), d.count("FIXED"), d.count("WOULD")
    summary = f"Summary: {fails} fail, {warns} warn, {fixed} fixed"
    if would:
        summary += f", {would} would be fixed"
    print(f"\n{summary}", flush=True)
    if fixed:
        print("Env vars changed: fully quit VS Code and reopen terminals, then "
              "'CMake: Delete Cache and Reconfigure'.", flush=True)
    if fails and not args.fix:
        print("Rerun with --fix to repair what can be repaired automatically.", flush=True)
    # A WOULD item is not fixed yet: a dry run still exits 1 on a broken machine.
    return 1 if fails or would else 0


# ============================================================================
# CLI
# ============================================================================

def build_parser():
    raw = argparse.RawDescriptionHelpFormatter
    parser = argparse.ArgumentParser(allow_abbrev=False, prog="g4", formatter_class=raw,
                                     description="Geant4 build and health checks (Windows only).")
    sub = parser.add_subparsers(dest="command", required=True, metavar="{build,doctor}")

    b = sub.add_parser("build", allow_abbrev=False, formatter_class=raw,
        help="build Geant4 with MSVC + Ninja + vcpkg",
        description="Builds Geant4 from <root>\\geant4-v<V>-source into -build and -install beside it.\n"
                    "Features (vcpkg packages, cmake flags): scripts/shared/build-geant4.features.json.\n"
                    "Exit 3: installable tools missing; rerun with --install-missing once approved.",
        epilog="examples:\n"
               "  g4 build --action check --version 11.4.3 --root D:\\GEANT4 --data-dir D:\\GEANT4\\geant4-data\n"
               "  g4 build --action deps ...\n  g4 build --action configure ...\n"
               "  g4 build --action build ...   (logs in <build>\\build.log and install.log)\n"
               "  g4 build --action configure ... --patch-set mf --patches a.patch,b.patch\n"
               "  g4 build --action configure ... --dry-run")
    b.add_argument("--action", required=True, choices=("check", "deps", "configure", "build"))
    b.add_argument("--version", required=True, metavar="V", help="Geant4 version, 11.4.3 or v11.4.3")
    b.add_argument("--root", required=True, metavar="DIR", help="folder holding geant4-v<V>-source")
    b.add_argument("--data-dir", dest="data_dir", required=True, metavar="DIR", help="dataset folder")
    b.add_argument("--vcpkg-root", dest="vcpkg_root", metavar="DIR", help="default: %%DEV_DIR%%\\vcpkg")
    b.add_argument("--patch-set", dest="patch_set", metavar="NAME", help="name of the patched trees")
    b.add_argument("--patches", action="append", metavar="FILE[,FILE]",
                   help="patch files applied in order (repeatable or comma-separated); needs --patch-set")
    b.add_argument("--install-missing", dest="install_missing", action="store_true",
                   help="install missing cmake / git / vcpkg without asking")
    b.add_argument("--dry-run", action="store_true", dest="dry_run",
                   help="run the preflight, print the commands; run, install and write nothing")
    b.set_defaults(func=cmd_build)

    d = sub.add_parser("doctor", allow_abbrev=False, formatter_class=raw,
        help="check the Geant4 toolchain of this machine (--fix repairs)",
        description="Checks MSVC + Ninja, vcpkg + HDF5, the Geant4 install and data, env vars,\n"
                    "canonical %DEV_DIR%\\GEANT4 paths, VS Code kits and the settings.json symlink.\n"
                    "Report only unless --fix (safe, reversible fixes).",
        epilog="examples:\n  g4 doctor\n  g4 doctor --fix\n  g4 doctor --fix --dry-run\n"
               "  g4 doctor --canonical-root D:\\GEANT4\n  g4 doctor --search-roots D:\\GEANT4,E:\\GEANT4")
    d.add_argument("--fix", action="store_true", help="apply safe, reversible fixes")
    d.add_argument("--canonical-root", dest="canonical_root", metavar="DIR", help="default: %%DEV_DIR%%\\GEANT4")
    d.add_argument("--search-roots", dest="search_roots", action="append", metavar="DIR[,DIR]",
                   help="where to look for an install if G4_ROOT is wrong")
    d.add_argument("--dry-run", action="store_true", dest="dry_run", help="with --fix: show the fixes, apply none")
    d.set_defaults(func=cmd_doctor)
    return parser


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace", newline="\n")
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except G4Error as e:
        fail_line(str(e))
        return 1
    except OSError as e:
        fail_line(f"g4 {args.command}: {e}")
        return 1
