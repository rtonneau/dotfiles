"""ai claude, ai bootstrap: wire the dotfiles' Claude Code pieces into ~/.claude WITHOUT taking it
over (ported from claude-setup, claude-sync-settings, claude-sync-skills, claude-install-hud
and claude-bootstrap, Linux and Windows).

ai claude setup
  1. hooks      ~/.claude/hooks becomes a link to dotfiles/claude/hooks (Windows: a junction, which
                needs neither admin nor Developer Mode; elsewhere a symlink). A real hooks folder whose
                files are all byte-identical in dotfiles is moved to hooks.bak.<timestamp> first.
  2. skills     ai claude sync-skills (per-skill links in ~/.claude/skills)
  3. CLAUDE.md  ensures ~/.claude/CLAUDE.md imports dotfiles/claude/COMMON_CLAUDE.md
                (inserted at the very top; existing content is kept; copy in ~/.claude/backups)
  4. settings   ai claude sync-settings (compare with common_settings.json, show what is missing,
                ask before changing settings.json; with --dry-run it only compares)
  5. sh.exe     Windows only: appends <Git>\\bin to the User PATH when sh.exe is not on the PATH
                (plugin hooks in exec form spawn "sh" without a shell)

ai claude sync-skills
  For each dotfiles/claude/skills/<name> holding a SKILL.md, asks:
  not installed -> install (link ~/.claude/skills/<name>) or skip;
  installed     -> keep or uninstall (removes only the link).
  ~/.claude/skills itself stays a real folder.

ai claude sync-settings
  Compares common_settings.json with ~/.claude/settings.json, shows what is missing or conflicting
  and asks before changing anything:
  - objects are compared recursively; a key absent locally is "missing"
  - arrays of scalars: missing elements = set difference
  - arrays of objects: matched by deep equality, except hooks.<Event>, where a hook is identified
    by (event, matcher, type, command)
  - a scalar that exists locally with a different value is a "conflict", offered for overwrite
    item by item (default no)
  - settings that exist only locally are ignored; nothing is ever deleted
  - Linux/macOS: hooks whose command runs powershell.exe / pwsh are Windows-only and left out
  - without a terminal and without --yes/--check: behaves like --check
  Exit codes: 0 in sync / applied / declined, 1 drift reported, 2 error (nothing written).

ai claude hud
  Installs and configures claude-hud (https://github.com/jarrodwatts/claude-hud):
  1. marketplace  jarrodwatts/claude-hud (`claude plugin marketplace add`)
  2. plugin       claude-hud@claude-hud (`claude plugin install`)
  3. statusLine   the plugin's own installer sets settings.json's `statusLine` (backup first):
                  Windows: scripts/setup.mjs --shell gitbash (with the statusline.cmd shim);
                  elsewhere: hud.mjs --shell posix
  4. config       dotfiles/claude/claude-hud-config.json -> ~/.claude/plugins/claude-hud/config.json
  Needs `claude` and `node` on the PATH. A failing step does not stop the others.

ai bootstrap
  One command to give a new machine the same Claude Code setup: checks (repo at ~/dotfiles; git,
  node, claude on the PATH), ai claude setup, ai plugins install --client claude, then verifies
  that ~/.claude/hooks links to dotfiles and settings.json holds the shared hook events.

Test hook: AI_CLAUDE_PATH_ENV (a JSON file {"Machine": "...", "User": "..."} used instead of the
Windows registry PATH by the sh.exe step; no WM_SETTINGCHANGE broadcast then).
Exit codes: 0 ok, 1 a step failed, 2 bad usage.
"""
from __future__ import annotations

import argparse
import filecmp
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time

from common import CommandRefused, add_dry_run, backup, can_prompt, program_argv, which

IS_WIN = os.name == "nt"
REPO_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
LINK_WORD = "junction" if IS_WIN else "symlink"
WINDOWS_ONLY_HOOK = re.compile(r"""(^|[\s"'/])(powershell|pwsh)(\.exe)?([\s"']|$)""", re.I)


# ============================================================================
# output
# ============================================================================

class Out:
    """Action lines; fail() marks the run as failed."""

    def __init__(self):
        self.failed = False

    @staticmethod
    def line(text=""):
        print(text, flush=True)

    def ok(self, m):
        self.line(f"  [OK] {m}")

    def skip(self, m):
        self.line(f"  [SKIP] {m}")

    def warn(self, m):
        self.line(f"  [WARN] {m}")

    def fail(self, m):
        self.line(f"  [FAIL] {m}")
        self.failed = True

    def whatif(self, m):
        self.line(f"  [DRY-RUN] would {m}")

    def section(self, m):
        self.line(f"  -- {m}")


def stamp():
    return time.strftime("%Y%m%d-%H%M%S")


def home():
    return os.path.expanduser("~")


def ask_yes(question, answers):
    """y/yes is True. Pre-answers (a list, consumed) come first, then the terminal."""
    if answers:
        a = answers.pop(0)
        Out.line(f"  {question} {a}")
    else:
        try:
            a = input(f"  {question} ")
        except EOFError:
            a = ""
    return re.fullmatch(r"(y|yes)", a.strip(), re.I) is not None


def split_answers(value):
    return [p.strip() for p in (value or "").split(",") if p.strip()]


def read_text(path):
    """(text with LF newlines, has BOM, had CRLF) of a UTF-8 file."""
    with open(path, "rb") as f:
        raw = f.read()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw[3 if bom else 0:].decode("utf-8")
    return text.replace("\r\n", "\n"), bom, "\r\n" in text


def write_text(path, lf_text, crlf=False, bom=False):
    data = (lf_text.replace("\n", "\r\n") if crlf else lf_text).encode("utf-8")
    with open(path, "wb") as f:
        f.write((b"\xef\xbb\xbf" if bom else b"") + data)


# ============================================================================
# directory links (Windows: junctions; elsewhere: symlinks)
# ============================================================================

def link_kind(path):
    """'symlink', 'junction' or None (not a link, or absent)."""
    try:
        st = os.lstat(path)
    except OSError:
        return None
    if stat.S_ISLNK(st.st_mode):
        return "symlink"
    if IS_WIN and getattr(st, "st_reparse_tag", 0) == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003):
        return "junction"
    return None


def link_target(path):
    """Where a link points, as written in it (Windows: without the \\\\?\\ prefix)."""
    try:
        target = os.readlink(path)
    except (OSError, ValueError):
        return ""
    if IS_WIN:
        if target.startswith("\\\\?\\UNC\\"):
            target = "\\\\" + target[8:]
        elif target.startswith("\\\\?\\") or target.startswith("\\??\\"):
            target = target[4:]
    return target


def norm(path):
    """A path for comparison: absolute, case-folded on Windows, no trailing separator."""
    p = os.path.abspath(path) if IS_WIN else os.path.realpath(path)
    return os.path.normcase(p).rstrip("\\/") or p


def links_to(link, src):
    """True when the link at `link` points at `src`."""
    if IS_WIN:
        target = link_target(link)
        if not target:
            return False
        if not os.path.isabs(target):
            target = os.path.join(os.path.dirname(link), target)
        return norm(target) == norm(src)
    return os.path.realpath(link) == os.path.realpath(src)


def make_link(src, link):
    """Create a directory link; raises OSError."""
    if IS_WIN:
        import _winapi
        _winapi.CreateJunction(os.path.abspath(src), os.path.abspath(link))
    else:
        os.symlink(src, link)


def remove_link(link):
    """Remove a link only, never its target's content."""
    if IS_WIN and os.path.isdir(link):
        os.rmdir(link)  # a junction or directory symlink: removes the reparse point only
    else:
        os.unlink(link)


# ============================================================================
# ai claude sync-skills
# ============================================================================

def sync_skills(args, out=None):
    out = out or Out()
    skills_src = os.path.join(args.dotfiles_dir, "claude", "skills")
    skills_dir = os.path.join(args.claude_dir, "skills")
    out.section("skills")
    answers = split_answers(args.skill_answers)
    prompt_ok = bool(answers) or can_prompt()

    def ask(question, default):
        hint = "[Y/n]" if default else "[y/N]"
        if answers:
            a = answers.pop(0)
            out.line(f"  {question} {hint} {a}")
        else:
            try:
                a = input(f"  {question} {hint} ")
            except EOFError:
                a = ""
        a = a.strip().lower()
        return default if not a else a in ("y", "yes")

    if not os.path.isdir(skills_src):
        out.fail(f"source not found: {skills_src}")
        return out
    # Only directories holding a SKILL.md are skills.
    for name in sorted(os.listdir(skills_src)):
        src = os.path.join(skills_src, name)
        if not os.path.isdir(src) or not os.path.isfile(os.path.join(src, "SKILL.md")):
            continue
        link = os.path.join(skills_dir, name)
        kind = link_kind(link)
        if kind:
            if not links_to(link, src):
                out.fail(f"{link} is a {kind} to '{link_target(link)}', not to {src} - left alone. "
                         "Remove that link yourself, then rerun.")
                continue
            # Installed: keep (default) or uninstall. Uninstalling always needs an interactive answer.
            if args.dry_run or args.yes or not prompt_ok:
                out.skip(f"skill {name} installed ({link})")
                continue
            if not ask(f"Skill '{name}' is installed. Uninstall it?", False):
                out.skip(f"skill {name} kept")
                continue
            try:
                remove_link(link)
                out.ok(f"skill {name} uninstalled ({link} removed)")
            except OSError as e:
                out.fail(f"could not remove {link} ({e})")
            continue
        if os.path.lexists(link):
            what = "directory" if os.path.isdir(link) else "file"
            out.fail(f"{link} already exists as a real {what} - left alone. Move or delete it yourself, then rerun.")
            continue
        # Not installed: install (default) or skip. --dry-run shows the install; --yes installs.
        if not (args.dry_run or args.yes):
            if not prompt_ok:
                out.warn(f"skill {name} not installed (rerun interactively or with --yes to install it)")
                continue
            if not ask(f"Install skill '{name}' ({link} -> {src})?", True):
                out.skip(f"skill {name} skipped")
                continue
        if args.dry_run:
            out.whatif(f"create {LINK_WORD} {link} -> {src}")
            continue
        try:
            os.makedirs(skills_dir, exist_ok=True)
            make_link(src, link)
            out.ok(f"skill {name} installed ({link} -> {src})")
        except OSError as e:
            out.fail(f"could not create {link} ({e})")
    return out


# ============================================================================
# ai claude sync-settings
# ============================================================================

class SettingsError(Exception):
    """An error that stops sync-settings with exit 2 (nothing written)."""


def _no_constant(name):
    raise ValueError(f"{name} is not valid JSON")


def read_strict_json(path, label):
    """Parse a file as strict JSON (like Claude Code: never "repair" a file it would reject)."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            text = f.read()
    except OSError as e:
        raise SettingsError(f"{label} could not be read ({path}): {e}") from None
    try:
        return json.loads(text, parse_constant=_no_constant)
    except ValueError as e:
        raise SettingsError(f"{label} is not strict JSON ({path}): {e}") from None


def _canon_value(v):
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, dict):
        return {k: _canon_value(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_canon_value(x) for x in v]
    return v


def canon(v):
    """Canonical string for deep comparison (key order ignored)."""
    return json.dumps(_canon_value(v), sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def short(v):
    s = json.dumps(v, separators=(",", ":"), ensure_ascii=False)
    return s[:107] + "..." if len(s) > 110 else s


def js_str(v, missing="undefined"):
    """String(v) as JavaScript writes it (the hook identity of the original script)."""
    if v is _MISSING:
        return missing
    if isinstance(v, str):
        return v
    if v is None:
        return "null"
    return json.dumps(v, ensure_ascii=False)


_MISSING = object()


def strip_windows_only_hooks(common):
    """Remove the powershell/pwsh hooks of common_settings (non-Windows); returns their labels."""
    skipped = []
    hooks = common.get("hooks")
    if not isinstance(hooks, dict):
        return skipped
    for ev in list(hooks):
        groups = hooks[ev]
        if not isinstance(groups, list):
            continue
        new_groups = []
        for g in groups:
            if isinstance(g, dict) and isinstance(g.get("hooks"), list):
                kept = []
                for h in g["hooks"]:
                    if isinstance(h, dict) and isinstance(h.get("command"), str) and WINDOWS_ONLY_HOOK.search(h["command"]):
                        skipped.append(f"hooks.{ev}: {h['command']}")
                    else:
                        kept.append(h)
                g = dict(g, hooks=kept)
                if not kept:
                    continue
            new_groups.append(g)
        if new_groups:
            hooks[ev] = new_groups
        else:
            del hooks[ev]
    return skipped


def diff_settings(common, local):
    """Items {kind: add|conflict, path, apply(), common, local} turning `local` toward `common`."""
    items = []

    def add(kind, p, apply, c=None, l=None):
        items.append({"kind": kind, "path": p, "apply": apply, "common": c, "local": l})

    def matcher_of(g):
        return js_str(g["matcher"]) if isinstance(g, dict) and "matcher" in g else None

    def compare_hooks(cgroups, lgroups, p):
        for cg in cgroups:
            cm = matcher_of(cg)
            for ch in (cg["hooks"] if isinstance(cg, dict) and isinstance(cg.get("hooks"), list) else []):
                chd = ch if isinstance(ch, dict) else {}
                found = any(
                    matcher_of(lg) == cm and isinstance(lg, dict) and isinstance(lg.get("hooks"), list) and any(
                        js_str((lh if isinstance(lh, dict) else {}).get("type", _MISSING)) == js_str(chd.get("type", _MISSING))
                        and js_str((lh if isinstance(lh, dict) else {}).get("command", _MISSING)) == js_str(chd.get("command", _MISSING))
                        for lh in lg["hooks"])
                    for lg in lgroups)
                if found:
                    continue
                label = f"matcher '{cm}'" if cm is not None else "no matcher"

                def apply(cg=cg, ch=ch, cm=cm):
                    target = next((lg for lg in lgroups if matcher_of(lg) == cm), None)
                    if target is None:
                        target = {k: v for k, v in cg.items() if k != "hooks"}
                        target["hooks"] = []
                        lgroups.append(target)
                    if not isinstance(target.get("hooks"), list):
                        target["hooks"] = [] if target.get("hooks") is None else [target["hooks"]]
                    target["hooks"].append(ch)
                add("add", f"{p}[{label}] -> {js_str(chd.get('command', _MISSING))}", apply)

    def compare(c, l, p, parent, key):
        if isinstance(c, dict):
            if not isinstance(l, dict):
                return add("conflict", p, lambda: parent.__setitem__(key, c), c, l)
            for k in c:
                cp = f"{p}.{k}" if p else k
                if k not in l:
                    add("add", cp, lambda l=l, k=k: l.__setitem__(k, c[k]), c[k])
                else:
                    compare(c[k], l[k], cp, l, k)
            return None
        if isinstance(c, list):
            if not isinstance(l, list):
                return add("conflict", p, lambda: parent.__setitem__(key, c), c, l)
            if re.fullmatch(r"hooks\.[^.]+", p):
                return compare_hooks(c, l, p)
            have = [canon(x) for x in l]
            for el in c:
                if canon(el) in have:
                    continue
                add("add", f"{p} += {short(el)}", lambda l=l, el=el: l.append(el), el)
            return None
        if canon(c) != canon(l):
            add("conflict", p, lambda: parent.__setitem__(key, c), c, l)
        return None

    compare(common, local, "", None, None)
    return items


def sync_settings(args):
    """Returns 0 (in sync / applied / declined), 1 (drift reported) or 2 (error)."""
    out = Out()
    try:
        return _sync_settings(args, out)
    except SettingsError as e:
        out.fail(str(e))
        return 2
    except OSError as e:
        out.fail(f"{e.filename or ''}: {e.strerror or e}".lstrip(": "))
        return 2


def _sync_settings(args, out):
    common_path, target = args.common, args.target
    answers = split_answers(args.answers)
    report_only = args.check or (not args.yes and not (answers or can_prompt()))

    if not os.path.isfile(common_path):
        raise SettingsError(f"common settings file not found: {common_path}")
    common = read_strict_json(common_path, "common_settings.json")
    if not isinstance(common, dict):
        raise SettingsError(f"common settings must be a JSON object: {common_path}")
    # Windows-only hooks (powershell.exe / pwsh) would fail on every run elsewhere: leave them out.
    skipped = [] if IS_WIN else strip_windows_only_hooks(common)

    out.line(f"  common: {common_path}")
    out.line(f"  local : {target}")
    for s in skipped:
        out.skip(f"Windows-only {s}")

    def dump(obj):
        return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"

    if not os.path.exists(target):
        out.line(f"  [MISSING] {target} does not exist; it would be created from common_settings.json.")
        if report_only:
            return 1
        if not (args.yes or ask_yes("Create it? [y/N]", answers)):
            out.skip("nothing written.")
            return 0
        try:
            os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
            with open(target, "w", encoding="utf-8", newline="\n") as f:
                f.write(dump(common))
        except OSError as e:
            raise SettingsError(f"could not write {target}: {e}") from None
        out.ok(f"created {target}")
        return 0

    local = read_strict_json(target, "settings.json")
    if not isinstance(local, dict):
        raise SettingsError(f"settings.json must be a JSON object: {target}")

    items = diff_settings(common, local)
    if not items:
        out.ok("settings.json is in sync with common_settings.json.")
        return 0

    adds = [i for i in items if i["kind"] == "add"]
    conflicts = [i for i in items if i["kind"] == "conflict"]
    out.line()
    for i in adds:
        out.line(f"  + {i['path']}")
    for i in conflicts:
        out.line(f"  ~ {i['path']}")
        out.line(f"      local : {short(i['local'])}")
        out.line(f"      common: {short(i['common'])}")
    out.line()
    out.line(f"  {len(adds)} missing item(s), {len(conflicts)} conflict(s).")
    if report_only:
        return 1

    accepted = []
    if adds and (args.yes or ask_yes(f"Add {len(adds)} missing item(s) to {target}? [y/N]", answers)):
        accepted += adds
    for i in conflicts:
        if args.yes:
            yes = args.overwrite
        else:
            yes = ask_yes(f"Overwrite {i['path']} (local: {short(i['local'])} -> common: {short(i['common'])})? [y/N]", answers)
        if yes:
            accepted.append(i)
    if not accepted:
        out.skip("nothing changed.")
        return 0

    backup_dir = os.path.join(os.path.dirname(os.path.abspath(target)), "backups")
    bak = os.path.join(backup_dir, f"settings.json.{stamp()}.bak")
    try:
        os.makedirs(backup_dir, exist_ok=True)
        shutil.copy2(target, bak)
    except OSError as e:
        raise SettingsError(f"could not back up {target}: {e}") from None
    for i in accepted:
        i["apply"]()
    text = dump(local)
    if canon(json.loads(text)) != canon(local):
        raise SettingsError(f"internal error: round-trip mismatch; {target} left untouched (backup: {bak})")
    tmp = target + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, target)
    except OSError as e:
        raise SettingsError(f"could not write {target}: {e} (backup: {bak})") from None
    out.ok(f"applied {len(accepted)} change(s); backup: {bak}")
    return 0


# ============================================================================
# ai claude setup
# ============================================================================

def sync_hooks_link(args, out):
    hooks_src = os.path.join(args.dotfiles_dir, "claude", "hooks")
    hooks_link = os.path.join(args.claude_dir, "hooks")
    out.section("hooks")
    if not os.path.isdir(hooks_src):
        out.fail(f"source not found: {hooks_src}")
        return
    if not args.dry_run:
        os.makedirs(args.claude_dir, exist_ok=True)
    kind = link_kind(hooks_link)
    if kind:
        if links_to(hooks_link, hooks_src):
            out.skip(f"{hooks_link} already links to {hooks_src}")
        else:
            out.fail(f"{hooks_link} is a {kind} to '{link_target(hooks_link)}', not to {hooks_src} - left alone. "
                     "Remove that link yourself, then rerun.")
        return
    if os.path.lexists(hooks_link):
        if not os.path.isdir(hooks_link):
            out.fail(f"{hooks_link} is a file, expected a directory - left alone.")
            return
        # A real directory may only be replaced if every entry is a file dotfiles holds, byte-identical.
        foreign, covered = [], 0
        for name in sorted(os.listdir(hooks_link)):
            entry, twin = os.path.join(hooks_link, name), os.path.join(hooks_src, name)
            if (os.path.isfile(entry) and not link_kind(entry) and os.path.isfile(twin)
                    and filecmp.cmp(entry, twin, shallow=False)):
                covered += 1
            else:
                foreign.append(name)
        if foreign:
            out.fail(f"{hooks_link} has entries dotfiles does not hold (or that differ): {', '.join(foreign)}. "
                     f"Move them into {hooks_src} (or delete them), then rerun.")
            return
        if args.dry_run:
            out.whatif(f"replace real directory {hooks_link} ({covered} file(s), all byte-identical in dotfiles) "
                       f"by a {LINK_WORD}")
            backup(hooks_link, dry_run=True)
            out.whatif(f"create {LINK_WORD} {hooks_link} -> {hooks_src}")
            return
        try:
            backup(hooks_link)  # moved to hooks.bak.<timestamp>, never deleted
        except OSError as e:
            out.fail(f"could not move {hooks_link} aside ({e})")
            return
    if args.dry_run:
        out.whatif(f"create {LINK_WORD} {hooks_link} -> {hooks_src}")
        return
    try:
        make_link(hooks_src, hooks_link)
        out.ok(f"{hooks_link} -> {hooks_src}")
    except OSError as e:
        out.fail(f"could not create {hooks_link} ({e})")


def active_lines(text):
    """Lines outside fenced code blocks, with inline code spans blanked (imports there are not parsed)."""
    in_fence, marker = False, ""
    for line in text.split("\n"):
        line = line.rstrip("\r")
        m = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if m:
            mk = m.group(1)
            if not in_fence:
                in_fence, marker = True, mk
                continue
            if mk[0] == marker[0] and len(mk) >= len(marker):
                in_fence = False
                continue
        if in_fence:
            continue
        yield re.sub(r"`[^`]*`", "", line)


def sync_claude_md_import(args, out):
    common_md = os.path.join(args.dotfiles_dir, "claude", "COMMON_CLAUDE.md")
    claude_md = os.path.join(args.claude_dir, "CLAUDE.md")
    out.section("CLAUDE.md import")
    if not os.path.isfile(common_md):
        out.fail(f"not found: {common_md}")
        return
    full = os.path.abspath(common_md) if IS_WIN else os.path.realpath(common_md)
    h = (os.path.abspath(home()) if IS_WIN else os.path.realpath(home())).rstrip("\\/")
    if os.path.normcase(full).startswith(os.path.normcase(h) + os.sep):
        ref = "~/" + full[len(h) + 1:].replace("\\", "/")
    else:
        ref = full.replace("\\", "/")
    import_line = f"@{ref}"

    if not os.path.isfile(claude_md):
        if args.dry_run:
            out.whatif(f"create {claude_md} with import line {import_line}")
            return
        try:
            os.makedirs(args.claude_dir, exist_ok=True)
            write_text(claude_md, import_line + "\n", crlf=IS_WIN)
            out.ok(f"created {claude_md} with {import_line}")
        except OSError as e:
            out.fail(f"could not create {claude_md} ({e})")
        return

    try:
        with open(claude_md, "rb") as f:
            raw = f.read()
    except OSError as e:
        out.fail(f"could not read {claude_md} ({e})")
        return
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw[3 if bom else 0:].decode("utf-8", "replace")
    nl = "\r\n" if "\r\n" in text else "\n"

    hit = None
    for line in active_lines(text):
        m = re.search(r"(?:^|\s)@(\S*COMMON_CLAUDE\.md)(?=\s|$)", line, re.I if IS_WIN else 0)
        if m:
            hit = m.group(1)
            break
    if hit:
        if hit.startswith("~"):
            resolved = os.path.join(home(), hit[1:].lstrip("/\\"))
        elif os.path.isabs(hit):
            resolved = hit
        else:
            resolved = os.path.join(args.claude_dir, hit)
        if os.path.isfile(resolved):
            out.skip(f"{claude_md} already imports @{hit}")
        else:
            out.warn(f"{claude_md} imports @{hit} but that file does not exist ({resolved})")
    elif args.dry_run:
        out.whatif(f"insert '{import_line}' at the top of {claude_md}")
    else:
        backup_dir = os.path.join(args.claude_dir, "backups")
        bak = os.path.join(backup_dir, f"CLAUDE.md.{stamp()}.bak")
        try:
            os.makedirs(backup_dir, exist_ok=True)
            shutil.copy2(claude_md, bak)
        except OSError as e:
            out.fail(f"could not back up {claude_md} ({e})")
            return
        try:
            # Keep a UTF-8 BOM and CRLF line endings if the file has them.
            with open(claude_md, "wb") as f:
                f.write((b"\xef\xbb\xbf" if bom else b"") + (import_line + nl + nl + text).encode("utf-8"))
            out.ok(f"inserted '{import_line}' at the top of {claude_md} (backup: {bak})")
        except OSError as e:
            out.fail(f"could not update {claude_md} ({e}; backup: {bak})")
            return

    # The moved conventions would load twice if the old copy is still in the local file.
    try:
        now = read_text(claude_md)[0]
    except (OSError, UnicodeDecodeError):
        return
    if any(re.fullmatch(r"# Global Geant4-DNA Conventions\s*", l) for l in active_lines(now)):
        out.warn(f"{claude_md} still contains '# Global Geant4-DNA Conventions', which is now loaded from "
                 "COMMON_CLAUDE.md too (duplicate context). Delete that section from the local file.")


# ---------------------------------------------------------------- Windows: sh.exe on the PATH

class RegistryPath:
    """The Machine and User PATH of the registry (what a new Claude Code sees)."""

    def dirs(self):
        import winreg
        out = []
        for root, sub in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                          (winreg.HKEY_CURRENT_USER, "Environment")):
            try:
                with winreg.OpenKey(root, sub) as key:
                    value = str(winreg.QueryValueEx(key, "Path")[0] or "")
            except OSError:
                continue
            out += [winreg.ExpandEnvironmentStrings(d.strip()) for d in value.split(";") if d.strip()]
        return out

    def append_user(self, directory):
        """Edit the raw value: keeps REG_EXPAND_SZ and leaves %VARS% unexpanded. Raises OSError."""
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0,
                            winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE) as key:
            try:
                raw, kind = winreg.QueryValueEx(key, "Path")
            except FileNotFoundError:
                raw, kind = "", winreg.REG_EXPAND_SZ
            raw = str(raw or "")
            new = raw.rstrip(";") + ";" + directory if raw.strip(";") else directory
            winreg.SetValueEx(key, "Path", 0, kind, new)
        try:
            import ctypes
            from ctypes import wintypes
            result = wintypes.DWORD()
            ctypes.windll.user32.SendMessageTimeoutW(
                wintypes.HWND(0xFFFF), 0x001A, 0, "Environment", 0x0002, 5000, ctypes.byref(result))
        except Exception:  # the value is saved; only already-running programs miss it
            pass


class JsonPath:
    """Test stand-in for the registry PATH: {"Machine": "a;b", "User": "c"} in a file."""

    def __init__(self, path):
        self.path = path

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return {}

    def dirs(self):
        data = self._load()
        return [os.path.expandvars(d.strip()) for scope in ("Machine", "User")
                for d in str(data.get(scope) or "").split(";") if d.strip()]

    def append_user(self, directory):
        data = self._load()
        raw = str(data.get("User") or "")
        data["User"] = raw.rstrip(";") + ";" + directory if raw.strip(";") else directory
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)


def path_store():
    fake = os.environ.get("AI_CLAUDE_PATH_ENV")
    return JsonPath(fake) if fake else RegistryPath()


def find_git_bin():
    """<Git>\\bin holding sh.exe: walk up from git.exe, else the Git for Windows registry key."""
    git = which("git")
    if git:
        d = os.path.dirname(os.path.abspath(git))
        for _ in range(3):
            d = os.path.dirname(d)
            if d and os.path.isfile(os.path.join(d, "bin", "sh.exe")):
                return os.path.join(d, "bin")
    try:
        import winreg
    except ImportError:
        return None
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(root, r"SOFTWARE\GitForWindows") as key:
                base = str(winreg.QueryValueEx(key, "InstallPath")[0])
        except OSError:
            continue
        if os.path.isfile(os.path.join(base, "bin", "sh.exe")):
            return os.path.join(base, "bin")
    return None


def sync_git_sh_path(args, out):
    # Plugin hooks in exec form ("command": "sh") are spawned without a shell: sh.exe must be on the
    # Windows PATH. Git for Windows only adds Git\cmd; sh.exe is in Git\bin. Git\usr\bin is NOT added:
    # its find/sort/link would shadow the Windows ones. The registry PATH is checked, not this process's.
    out.section("Git sh.exe on PATH")
    store = path_store()
    try:
        have = [d for d in store.dirs() if os.path.isfile(os.path.join(d, "sh.exe"))]
    except (OSError, ValueError) as e:
        out.warn(f"could not read the PATH ({e})")
        return
    if have:
        out.skip(f"sh.exe already on PATH: {have[0]}")
        return
    git_bin = find_git_bin()
    if not git_bin:
        out.warn("Git for Windows not found: install it (winget install -e --id Git.Git), then rerun.")
        return
    if args.dry_run:
        out.whatif(f"append {git_bin} to the User PATH")
        return
    try:
        store.append_user(git_bin)
    except (OSError, ValueError) as e:
        out.fail(f"could not append {git_bin} to the User PATH ({e})")
        return
    out.ok(f"appended {git_bin} to the User PATH - restart Claude Code (Desktop: quit it from the tray) to pick it up")


def guarded(out, step, *a):
    """Run one step; a filesystem error is a [FAIL] line (exit 1), not a traceback, and the run goes on."""
    try:
        step(*a)
    except OSError as e:
        out.fail(f"{e.filename or ''}: {e.strerror or e}".lstrip(": "))


def setup(args):
    out = Out()
    guarded(out, sync_hooks_link, args, out)
    guarded(out, sync_skills, args, out)
    guarded(out, sync_claude_md_import, args, out)
    out.section("settings.json vs common_settings.json")
    sargs = argparse.Namespace(
        common=os.path.join(args.dotfiles_dir, "claude", "common_settings.json"),
        target=os.path.join(args.claude_dir, "settings.json"),
        check=args.dry_run, yes=args.yes and not args.dry_run, overwrite=False, answers="")
    if sync_settings(sargs) == 2:
        out.fail("settings sync failed (see above)")
    if IS_WIN:
        guarded(out, sync_git_sh_path, args, out)
    return 1 if out.failed else 0


# ============================================================================
# ai claude hud
# ============================================================================

HUD_MARKETPLACE = "claude-hud"
HUD_SOURCE = "jarrodwatts/claude-hud"
HUD_PLUGIN = "claude-hud@claude-hud"
HUD_SHELL = "gitbash" if IS_WIN else "posix"


def _version_key(name):
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)", name)
    return tuple(int(x) for x in m.groups()) if m else None


def find_hud_helper(claude_dir):
    """The newest installed claude-hud version's installer, or None.

    Windows: <version>/scripts/setup.mjs (inspect/install); elsewhere: <version>/hud.mjs
    (doctor/install, claude-hud 0.15.3+)."""
    cache = os.path.join(claude_dir, "plugins", "cache")
    rel = os.path.join("scripts", "setup.mjs") if IS_WIN else "hud.mjs"
    found = []
    try:
        markets = os.listdir(cache)
    except OSError:
        return None
    for market in markets:
        base = os.path.join(cache, market, "claude-hud")
        try:
            versions = os.listdir(base)
        except OSError:
            continue
        for v in versions:
            key = _version_key(v)
            helper = os.path.join(base, v, rel)
            if key and os.path.isfile(helper):
                found.append((key, helper))
    return max(found)[1] if found else None


class Hud:
    def __init__(self, args):
        self.args = args
        self.out = Out()
        self.env = dict(os.environ, CLAUDE_CONFIG_DIR=args.claude_dir)  # read by claude and the installer

    def run_cmd(self, cmd, capture=False):
        """CompletedProcess of a command (no shell); raises OSError/CommandRefused."""
        sys.stdout.flush()
        return subprocess.run(program_argv(cmd[0], cmd[1:]), env=self.env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE if capture else None,
                              stderr=subprocess.DEVNULL if capture else None)

    def step(self, cmd):
        """Run unless --dry-run; a non-zero exit is a [FAIL] and the run goes on."""
        label = " ".join(cmd)
        if self.args.dry_run:
            self.out.line(f"  [DRY-RUN] would run: {label}")
            return
        try:
            rc = self.run_cmd(cmd).returncode
        except (OSError, CommandRefused) as e:
            self.out.fail(f"{label} ({e})")
            return
        if rc != 0:
            self.out.fail(f"{label} (exit code {rc})")
        else:
            self.out.ok(label)

    def confirm_replace(self, question):
        if self.args.overwrite:
            return True
        if self.args.yes or self.args.dry_run or not can_prompt():
            return False
        try:
            a = input(f"  {question} [y/N] ")
        except EOFError:
            return False
        return a.strip().lower() in ("y", "yes")

    def json_of(self, cmd):
        """The JSON a command prints; raises ValueError."""
        try:
            r = self.run_cmd(cmd, capture=True)
        except (OSError, CommandRefused) as e:
            raise ValueError(str(e)) from None
        if r.returncode != 0:
            raise ValueError(f"exit code {r.returncode}")
        return json.loads(r.stdout.decode("utf-8", "replace") or "null")

    def names(self, field, cmd):
        data = self.json_of(cmd)
        return {e[field] for e in (data if isinstance(data, list) else [data])
                if isinstance(e, dict) and e.get(field)}

    def run(self):
        a, out = self.args, self.out
        hud_dir = os.path.join(a.claude_dir, "plugins", "claude-hud")
        hud_config = os.path.join(hud_dir, "config.json")
        source_config = os.path.join(a.dotfiles_dir, "claude", "claude-hud-config.json")

        out.section("preflight")
        missing = [t for t in ("claude", "node") if not which(t)]
        if missing:
            hint = ("Install them (Claude Code: https://claude.com/claude-code; Node.js: winget install OpenJS.NodeJS.LTS)"
                    if IS_WIN else "Install Claude Code (https://claude.com/claude-code) and Node.js")
            out.fail(f"not found on PATH: {', '.join(missing)}. {hint}, reopen the shell, then rerun.")
            return 1
        if not os.path.isfile(source_config):
            out.fail(f"not found: {source_config}")
            return 1
        lists = {}
        for key, field, cmd in (("known", "name", ["claude", "plugin", "marketplace", "list", "--json"]),
                                ("installed", "id", ["claude", "plugin", "list", "--json"])):
            try:
                lists[key] = self.names(field, cmd)
            except ValueError as e:
                out.fail(f"could not read '{' '.join(cmd)}': {e}")
                return 1

        out.section("marketplace")
        if HUD_MARKETPLACE in lists["known"]:
            out.skip(f"marketplace {HUD_MARKETPLACE} already added")
        else:
            self.step(["claude", "plugin", "marketplace", "add", HUD_SOURCE])

        out.section("plugin")
        if HUD_PLUGIN not in lists["installed"]:
            self.step(["claude", "plugin", "install", HUD_PLUGIN])
        elif a.update:
            self.step(["claude", "plugin", "update", HUD_PLUGIN])
        else:
            out.skip(f"plugin {HUD_PLUGIN} already installed")

        out.section("statusLine")
        self.status_line(hud_dir)

        out.section("config")
        try:
            wanted = read_text(source_config)[0]
        except (OSError, UnicodeDecodeError) as e:
            out.fail(f"could not read {source_config} ({e})")
            return 1
        if not os.path.isfile(hud_config):
            if a.dry_run:
                out.whatif(f"write {hud_config}")
            else:
                try:
                    os.makedirs(hud_dir, exist_ok=True)
                    write_text(hud_config, wanted)
                    out.ok(f"wrote {hud_config}")
                except OSError as e:
                    out.fail(f"could not write {hud_config} ({e})")
        elif self._same_text(hud_config, wanted):
            out.skip("config.json already matches dotfiles")
        elif self.confirm_replace("config.json differs from dotfiles/claude/claude-hud-config.json. "
                                  "Replace it? (backup made first)"):
            if a.dry_run:
                out.whatif(f"replace {hud_config}")
            else:
                bak = f"{hud_config}.bak.{stamp()}"
                try:
                    shutil.copy2(hud_config, bak)
                    write_text(hud_config, wanted)
                    out.ok(f"replaced {hud_config} (backup: {bak})")
                except OSError as e:
                    out.fail(f"could not replace {hud_config} ({e})")
        else:
            out.skip("kept the existing config.json, which differs from dotfiles (rerun with --overwrite to replace it)")
        return 1 if out.failed else 0

    @staticmethod
    def _same_text(path, wanted):
        try:
            return read_text(path)[0] == wanted
        except (OSError, UnicodeDecodeError):
            return False

    def status_line(self, hud_dir):
        a, out = self.args, self.out
        helper = find_hud_helper(a.claude_dir)
        if not helper:
            if a.dry_run:
                out.skip("plugin not installed yet: the statusLine step would run after the install")
            else:
                out.fail(f"claude-hud setup helper not found under {os.path.join(a.claude_dir, 'plugins', 'cache')}; "
                         "is the plugin installed?")
            return
        install = ["node", helper, "install", "--shell", HUD_SHELL]
        try:
            report = self.json_of(["node", helper, "inspect" if IS_WIN else "doctor"] + (["--shell", HUD_SHELL] if IS_WIN else []))
            if not isinstance(report, dict):
                raise ValueError("not a JSON object")
        except ValueError as e:
            out.fail(f"could not inspect settings.json: {e}")
            return
        if IS_WIN:
            existing, preview = report.get("existing"), report.get("existingPreview")
            launchers = ("statusline.mjs", "statusline.cmd")
        else:
            sl = report.get("statusLine") if isinstance(report.get("statusLine"), dict) else {}
            existing, preview = sl.get("kind") or "none", sl.get("command") or ""
            launchers = ("statusline.mjs",)
        if existing == "claude-hud":
            if all(os.path.isfile(os.path.join(hud_dir, f)) for f in launchers):
                out.skip("statusLine already runs claude-hud")
            else:
                self.step(install)
        elif existing == "other":
            out.warn(f"settings.json already has another statusLine: {preview}")
            if self.confirm_replace("Replace it with claude-hud? (settings.json is backed up first)"):
                self.step(install if IS_WIN else install + ["--replace"])
            else:
                out.skip("kept the existing statusLine (rerun with --overwrite to replace it)")
        else:
            self.step(install)


# ============================================================================
# ai bootstrap
# ============================================================================

def bootstrap(args):
    out = Out()
    claude_dir = os.path.join(home(), ".claude")
    out.line("== checks")
    want = os.path.join(home(), "dotfiles")
    if norm(REPO_DIR) != norm(want):
        dest = '"$HOME\\dotfiles"' if IS_WIN else "~/dotfiles"
        out.fail(f"repo is at {REPO_DIR}, expected {want}. Clone it there: "
                 f"git clone https://github.com/rtonneau/dotfiles {dest}")
    hints = ({"git": "winget install -e --id Git.Git", "node": "winget install -e --id OpenJS.NodeJS.LTS",
              "claude": "see https://code.claude.com/docs (npm install -g @anthropic-ai/claude-code)"} if IS_WIN else
             {"git": "your package manager, e.g. sudo apt install git",
              "node": "your package manager, e.g. sudo apt install nodejs npm, or https://nodejs.org",
              "claude": "see https://code.claude.com/docs (curl -fsSL https://claude.ai/install.sh | bash)"})
    for t, hint in hints.items():
        if which(t):
            out.ok(f"{t} found")
        elif t == "claude" and args.skip_plugins:
            out.warn(f"claude not found (needed later to run it): {hint}")
        else:
            out.fail(f"{t} not found on PATH. Install it ({hint}), reopen the shell, then rerun.")
    if out.failed:
        out.line("Fix the checks above, then rerun. Nothing was changed.")
        return 1

    out.line("== claude setup")
    rc = setup(argparse.Namespace(claude_dir=claude_dir, dotfiles_dir=REPO_DIR, dry_run=args.dry_run,
                                  yes=args.yes, skill_answers=""))
    if rc != 0:
        out.fail(f"ai claude setup failed (exit code {rc})")

    out.line("== plugins")
    if args.skip_plugins:
        out.skip("plugins (--skip-plugins)")
    else:
        from . import plugins
        rc = plugins.Installer(argparse.Namespace(client="claude", yes=args.yes, update=False,
                                                  dry_run=args.dry_run)).run()
        if rc != 0:
            out.fail(f"ai plugins install failed (exit code {rc})")

    out.line("== verify")
    if args.dry_run:
        out.skip("verify (--dry-run: nothing was changed)")
    else:
        hooks_src = os.path.join(REPO_DIR, "claude", "hooks")
        hooks = os.path.join(claude_dir, "hooks")
        if link_kind(hooks) and links_to(hooks, hooks_src):
            out.ok(f"~/.claude/hooks -> {hooks_src}")
        else:
            out.fail(f"~/.claude/hooks does not link to {hooks_src}")
        try:
            common = read_strict_json(os.path.join(REPO_DIR, "claude", "common_settings.json"), "common_settings.json")
            if not IS_WIN:
                strip_windows_only_hooks(common)
            want_ev = list((common.get("hooks") or {}).keys())
            settings_path = os.path.join(claude_dir, "settings.json")
            have = []
            if os.path.isfile(settings_path):
                have = list((read_strict_json(settings_path, "settings.json").get("hooks") or {}).keys())
            missing = [e for e in want_ev if e not in have]
            if missing:
                out.warn(f"settings.json is missing hook events: {', '.join(missing)} (rerun ai claude sync-settings)")
            else:
                out.ok(f"settings.json has hooks: {', '.join(want_ev)}")
        except (SettingsError, AttributeError) as e:
            out.warn(f"could not compare settings.json with common_settings.json: {e}")

    if out.failed:
        return 1
    out.line("Done. Restart Claude Code to see the plugin-version line.")
    return 0


# ============================================================================
# command line
# ============================================================================

RAW = argparse.RawDescriptionHelpFormatter


def _doc_section(title):
    """The block of the module docstring that starts with `title`."""
    body = __doc__.split("\n" + title + "\n", 1)[1]
    return body.split("\n\nai ", 1)[0].split("\n\nTest hook", 1)[0]


def _dirs(p):
    p.add_argument("--claude-dir", default=os.path.join(home(), ".claude"), help="default: ~/.claude (tests)")
    p.add_argument("--dotfiles-dir", default=REPO_DIR, help="default: the repo holding this manager (tests)")


def build_parser():
    parser = argparse.ArgumentParser(allow_abbrev=False, prog="ai claude", formatter_class=RAW,
                                     description="Claude Code wiring: ~/.claude hooks, skills, CLAUDE.md, settings, HUD.")
    sub = parser.add_subparsers(dest="command", required=True,
                                metavar="{setup,sync-settings,sync-skills,hud}")

    s = sub.add_parser("setup", allow_abbrev=False, formatter_class=RAW, description=_doc_section("ai claude setup"),
                       help="link hooks and skills into ~/.claude, import CLAUDE.md, sync settings.json")
    add_dry_run(s)
    s.add_argument("--yes", action="store_true",
                   help="non-interactive: settings sync adds missing items, missing skills are installed (never uninstalled)")
    _dirs(s)
    s.add_argument("--skill-answers", default="", metavar="y,n,...", help="pre-answer the skills prompts in order (tests)")

    k = sub.add_parser("sync-skills", allow_abbrev=False, formatter_class=RAW,
                       description=_doc_section("ai claude sync-skills"),
                       help="link the dotfiles skills into ~/.claude/skills")
    add_dry_run(k)
    k.add_argument("--yes", action="store_true", help="non-interactive: missing skills are installed (never uninstalled)")
    _dirs(k)
    k.add_argument("--skill-answers", default="", metavar="y,n,...", help="pre-answer the prompts in order (tests)")

    t = sub.add_parser("sync-settings", allow_abbrev=False, formatter_class=RAW,
                       description=_doc_section("ai claude sync-settings"),
                       help="compare ~/.claude/settings.json with common_settings.json and add what is missing")
    t.add_argument("--check", "--dry-run", action="store_true", dest="check",
                   help="report only; exit 1 if anything is missing or conflicting")
    t.add_argument("--yes", action="store_true", help="add the missing items without asking")
    t.add_argument("--overwrite", action="store_true", help="with --yes, also overwrite conflicting values")
    t.add_argument("--common", default=os.path.join(REPO_DIR, "claude", "common_settings.json"),
                   help="default: claude/common_settings.json of this repo")
    t.add_argument("--target", default=os.path.join(home(), ".claude", "settings.json"),
                   help="default: ~/.claude/settings.json")
    t.add_argument("--answers", default="", metavar="y,n,...", help="pre-supplied answers to the prompts, in order (tests)")

    h = sub.add_parser("hud", allow_abbrev=False, formatter_class=RAW, description=_doc_section("ai claude hud"),
                       help="install and configure the claude-hud status line")
    add_dry_run(h)
    h.add_argument("--yes", action="store_true", help="non-interactive: installs what is missing, replaces nothing")
    h.add_argument("--overwrite", action="store_true",
                   help="also replace a foreign statusLine and a differing config.json (backup made first)")
    h.add_argument("--update", action="store_true", help="update the plugin if it is already installed")
    h.add_argument("--claude-dir", default=os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(home(), ".claude"),
                   help="default: $CLAUDE_CONFIG_DIR or ~/.claude")
    h.add_argument("--dotfiles-dir", default=REPO_DIR, help="default: the repo holding this manager (tests)")

    return parser


def build_bootstrap_parser():
    p = argparse.ArgumentParser(allow_abbrev=False, prog="ai bootstrap", formatter_class=RAW,
                                description=_doc_section("ai bootstrap") +
                                "\n\nRestart Claude Code afterwards. Exit code: 1 if a check or step failed.")
    add_dry_run(p)
    p.add_argument("--yes", action="store_true", help="non-interactive: accept settings/skills, skip installed plugins")
    p.add_argument("--skip-plugins", action="store_true", help="only the setup step (no network)")
    return p


def _run(fn, args):
    """Last-resort guard: an unexpected filesystem error is one [FAIL] line and exit 1."""
    try:
        return fn(args)
    except OSError as e:
        Out().fail(f"{e.filename or ''}: {e.strerror or e}".lstrip(": "))
        return 1


def main(argv):
    args = build_parser().parse_args(argv)
    if args.command == "setup":
        return _run(setup, args)
    if args.command == "sync-skills":
        out = Out()
        guarded(out, sync_skills, args, out)
        return 1 if out.failed else 0
    if args.command == "sync-settings":
        return sync_settings(args)
    return _run(lambda a: Hud(a).run(), args)


def bootstrap_main(argv):
    return _run(bootstrap, build_bootstrap_parser().parse_args(argv))
