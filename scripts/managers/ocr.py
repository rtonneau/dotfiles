"""Manager "ocr": PDF to markdown with the Mistral OCR API, plus its two helpers.

Usage:
  ocr <pdf|pattern|folder>... [options]   convert PDFs (scripts/shared/mistral-ocr.py)
  ocr transcribe <audio> [--dry-run]       transcribe audio (scripts/shared/mistral-transcribe.py)
  ocr trim <file.md>...                    write a lighter <name>_lite.md (scripts/shared/mistral-trim-md.py)
  ocr --help | ocr transcribe --help

All options are the scripts' own: `ocr --help` prints mistral-ocr.py's help. `--dry-run`
previews without uploading or writing. The scripts run in a child process with this same
Python, without the launcher's -I, so packages installed with `pip install --user`
(mistralai, rich) are found as with the old mistral-ocr wrappers.
Needs: python -m pip install --upgrade mistralai rich, and MISTRAL_API_KEY.
"""
from __future__ import annotations

import os
import subprocess
import sys

SHARED = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "shared")

SCRIPTS = {
    "transcribe": "mistral-transcribe.py",
    "trim": "mistral-trim-md.py",
}
CONVERT = "mistral-ocr.py"


def script_for(argv):
    """(script file name, its arguments) for an ocr command line."""
    if argv and argv[0] in SCRIPTS:
        return SCRIPTS[argv[0]], argv[1:]
    return CONVERT, argv


def main(argv):
    argv = list(argv)
    if argv[:1] in (["-h"], ["--help"]) or not argv:
        out = sys.stdout if argv else sys.stderr
        print("usage: ocr <pdf>... [options] | ocr transcribe <audio> | ocr trim <file.md>...", file=out)
        print(file=out)
        print(__doc__.strip(), file=out)
        if not argv:
            return 2
        print("\nOptions of `ocr <pdf>...` (mistral-ocr.py):\n")
    name, args = script_for(argv)
    if name == "mistral-trim-md.py" and (not args or args[0] in ("-h", "--help")):
        print("usage: ocr trim <file.md> [more.md ...]\nWrites <name>_lite.md next to each input; originals are untouched.")
        return 0 if args else 2
    script = os.path.join(SHARED, name)
    sys.stdout.flush()
    try:
        return subprocess.call([sys.executable, script, *args])
    except OSError as e:
        print(f"[FAIL] ocr: cannot run {name}: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
