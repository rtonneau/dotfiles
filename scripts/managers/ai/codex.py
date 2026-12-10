"""ai codex setup: give Codex the shared conventions from dotfiles WITHOUT taking ~/.codex over
(ported from codex-setup, Linux and Windows).

Codex does not expand "@" imports, so ~/.codex/AGENTS.md carries a managed block holding a
verbatim copy of dotfiles/claude/COMMON_CLAUDE.md:
  - no AGENTS.md          -> created with the block (Windows: CRLF line endings)
  - block present         -> rewritten only when it differs from the source
  - AGENTS.md w/o block   -> backed up to ~/.codex/backups, dead "@...COMMON_CLAUDE.md" lines
                             removed, block inserted at the top, the rest kept
  - ~/.codex missing      -> [SKIP], nothing is created
Warns (never fixes) about other "@path" lines outside the block.
A block written by the old scripts (scripts/linux/codex-setup, scripts/windows/codex-setup.ps1)
is recognised and its marker rewritten to this command's.
Never touches text outside the managed block, except the dead import lines above.

Exit codes: 0 ok, 1 a step failed, 2 bad usage.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import time

from common import add_dry_run

IS_WIN = os.name == "nt"
REPO_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def marker(where):
    return f"<!-- BEGIN dotfiles: COMMON_CLAUDE.md (managed by {where}, do not edit) -->"


BEGIN = marker("ai codex setup")
# Markers of the old scripts (Linux, Windows, and the Windows script's older location).
OLD_BEGINS = (marker("scripts/linux/codex-setup"), marker("scripts/windows/codex-setup.ps1"),
              marker("scripts/" + "codex-setup.ps1"))
END = "<!-- END dotfiles -->"


class Setup:
    def __init__(self, args):
        self.args = args
        self.failed = False
        self.agents = os.path.join(args.codex_dir, "AGENTS.md")

    @staticmethod
    def say(text):
        print(text, flush=True)

    def ok(self, m):
        self.say(f"  [OK] {m}")

    def skip(self, m):
        self.say(f"  [SKIP] {m}")

    def warn(self, m):
        self.say(f"  [WARN] {m}")

    def fail(self, m):
        self.say(f"  [FAIL] {m}")
        self.failed = True

    def whatif(self, m):
        self.say(f"  [DRY-RUN] would {m}")

    @staticmethod
    def read(path):
        """(LF text, has BOM, had CRLF) so a write can keep the file's style."""
        with open(path, "rb") as f:
            raw = f.read()
        bom = raw.startswith(b"\xef\xbb\xbf")
        text = raw[3 if bom else 0:].decode("utf-8")
        return text.replace("\r\n", "\n"), bom, "\r\n" in text

    @staticmethod
    def write(path, lf_text, crlf, bom):
        data = (lf_text.replace("\n", "\r\n") if crlf else lf_text).encode("utf-8")
        with open(path, "wb") as f:
            f.write((b"\xef\xbb\xbf" if bom else b"") + data)

    @staticmethod
    def normalize_markers(text):
        migrate = False
        for m in OLD_BEGINS:
            if m in text:
                migrate = True
                text = text.replace(m, BEGIN)
        return text, migrate

    def sync_block(self):
        a, agents = self.args, self.agents
        common_md = os.path.join(a.dotfiles_dir, "claude", "COMMON_CLAUDE.md")
        if not os.path.isdir(a.codex_dir):
            self.skip(f"Codex not installed ({a.codex_dir} not found)")
            return
        if not os.path.isfile(common_md):
            self.fail(f"not found: {common_md}")
            return
        src = self.read(common_md)[0].rstrip("\n")
        block = BEGIN + "\n" + src + "\n" + END

        if not os.path.isfile(agents):
            if a.dry_run:
                self.whatif(f"create {agents} with the managed block")
                return
            self.write(agents, block + "\n", IS_WIN, False)
            self.ok(f"created {agents} with the managed block")
            return

        text, bom, crlf = self.read(agents)
        text, migrate = self.normalize_markers(text)
        b = text.find(BEGIN)
        e = text.find(END, b) if b >= 0 else -1
        if b >= 0 and e >= 0:
            e += len(END)
            if not migrate and text[b:e] == block:
                self.skip(f"{agents} block already up to date")
                return
            if a.dry_run:
                self.whatif(f"rewrite the managed block in {agents}")
                return
            self.write(agents, text[:b] + block + text[e:], crlf, bom)
            self.ok(f"updated the managed block in {agents}")
            return
        if b >= 0:
            self.fail(f"{agents} has a BEGIN marker without its END marker - left alone. "
                      "Fix or delete the block, then rerun.")
            return

        # No block yet: drop the dead import lines (Codex never expands them), insert the block at the top.
        lines = text.split("\n")
        # The old PowerShell -notmatch ignored case: so does Windows here.
        kept = [l for l in lines if not re.fullmatch(r"\s*@\S*COMMON_CLAUDE\.md\s*", l, re.I if IS_WIN else 0)]
        removed = len(lines) - len(kept)
        rest = "\n".join(kept).lstrip("\n")
        new = block + "\n\n" + rest if rest.strip() else block + "\n"
        if a.dry_run:
            self.whatif(f"insert the managed block at the top of {agents} (removing {removed} dead import line(s))")
            return
        backup_dir = os.path.join(a.codex_dir, "backups")
        os.makedirs(backup_dir, exist_ok=True)
        bak = os.path.join(backup_dir, f"AGENTS.md.{time.strftime('%Y%m%d-%H%M%S')}.bak")
        shutil.copy2(agents, bak)
        self.write(agents, new, crlf, bom)
        self.ok(f"inserted the managed block at the top of {agents}, removed {removed} dead import line(s) "
                f"(backup: {bak})")

    def warn_imports(self):
        if not os.path.isfile(self.agents):
            return
        text = self.normalize_markers(self.read(self.agents)[0])[0]
        b = text.find(BEGIN)
        e = text.find(END, b) if b >= 0 else -1
        if b >= 0 and e >= 0:
            text = text[:b] + text[e + len(END):]
        for line in text.split("\n"):
            m = re.fullmatch(r"\s*@(\S+)\s*", line)
            if not m:
                continue
            p = m.group(1)
            if p.startswith("~"):
                resolved = os.path.join(os.path.expanduser("~"), p[1:].lstrip("/\\"))
            elif os.path.isabs(p):
                resolved = p
            else:
                resolved = os.path.join(self.args.codex_dir, p)
            extra = "" if os.path.exists(resolved) else f" (and {resolved} does not exist)"
            self.warn(f"{self.agents} has the line '@{p}', which Codex does not expand{extra}")

    def run(self):
        self.say("  -- AGENTS.md conventions block")
        try:
            self.sync_block()
            self.warn_imports()
        except (OSError, UnicodeDecodeError) as e:
            self.fail(f"{self.agents}: {e}")
        return 1 if self.failed else 0


def build_parser():
    raw = argparse.RawDescriptionHelpFormatter
    parser = argparse.ArgumentParser(allow_abbrev=False, prog="ai codex", formatter_class=raw,
                                     description="Codex wiring: the shared conventions in ~/.codex/AGENTS.md.")
    sub = parser.add_subparsers(dest="command", required=True, metavar="{setup}")
    s = sub.add_parser("setup", allow_abbrev=False, formatter_class=raw,
                       help="write the managed COMMON_CLAUDE.md block into ~/.codex/AGENTS.md",
                       description=__doc__.split("\n\n", 1)[1].rsplit("\n\nExit codes", 1)[0])
    add_dry_run(s)
    s.add_argument("--yes", action="store_true", help="accepted for symmetry with ai claude setup (no prompts here)")
    s.add_argument("--codex-dir", default=os.path.join(os.path.expanduser("~"), ".codex"), help="default: ~/.codex (tests)")
    s.add_argument("--dotfiles-dir", default=REPO_DIR, help="default: the repo holding this manager (tests)")
    return parser


def main(argv):
    return Setup(build_parser().parse_args(argv)).run()
