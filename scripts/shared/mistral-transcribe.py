"""Transcribe one audio file with Voxtral speaker labels and segment timestamps.

Usage: python mistral-transcribe.py AUDIO [--dry-run]
Writes sibling .json and .txt files, moving existing outputs to timestamped
backups. --dry-run previews actions without the SDK, credentials or network.
Requires: pip install --upgrade mistralai; MISTRAL_API_KEY in the environment,
or the key in the OS keyring (python -m keyring set mistral api_key).
"""

import argparse
import importlib
from datetime import datetime, timezone
import math
from pathlib import Path
import sys
import time


def request_error_summary(error, elapsed):
    """Report structural diagnostics only, never SDK messages or response bodies."""
    kind = type(error).__name__
    status = getattr(error, "status_code", None)
    if type(status) is not int:
        status = getattr(getattr(error, "response", None), "status_code", None)
    prefix = f"Mistral transcription failed after {elapsed:.1f}s ({kind})"
    if type(status) is int and 100 <= status <= 599:
        hints = {
            400: "Request rejected; check model options, audio duration and format.",
            401: "Authentication failed; check MISTRAL_API_KEY.",
            403: "Access denied; check workspace permissions and model access.",
            413: "Upload too large; use a smaller file or split the recording.",
            422: "Request validation failed; check model options and audio format.",
            429: "Rate or quota limit reached; check workspace limits.",
        }
        hint = hints.get(status, "Server error; try later." if status >= 500 else "Request was rejected.")
        return f"{prefix}: HTTP {status}. {hint}"
    # SDK versions use httpx or httpx2; both stay optional for help/dry-run.
    timeout, connection = isinstance(error, TimeoutError), False
    for module_name in ("httpx", "httpx2"):
        try:
            transport = importlib.import_module(module_name)
        except ImportError:
            continue
        timeout = timeout or isinstance(error, transport.TimeoutException)
        connection = connection or isinstance(error, transport.RequestError)
    if timeout:
        return f"{prefix}: request timed out; no HTTP status received."
    if connection:
        return f"{prefix}: connection/transport failure; no HTTP status received."
    return f"{prefix}: no HTTP status available. Check SDK compatibility and configuration."

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mistralkey  # noqa: E402


def backup_path(path):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    candidate = path.with_name(f"{path.name}.bak.{stamp}")
    counter = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.name}.bak.{stamp}.{counter}")
        counter += 1
    return candidate


def format_transcript(segments):
    if not segments:
        raise ValueError("Response has no diarized segments; outputs were not changed.")
    lines = []
    for segment in segments:
        start, end = segment.start, segment.end
        if (not isinstance(start, (int, float)) or not isinstance(end, (int, float))
                or not math.isfinite(start) or not math.isfinite(end)
                or start < 0 or end < start
                or not isinstance(segment.speaker_id, str) or not segment.speaker_id.strip()
                or not isinstance(segment.text, str)):
            raise ValueError("Response contains an invalid diarized segment; outputs were not changed.")
        lines.append(f"[{start:.1f}s–{end:.1f}s] {segment.speaker_id}: {segment.text.strip()}")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path, help="Local audio file to upload to Mistral")
    parser.add_argument("--dry-run", action="store_true", help="Preview without uploading or writing")
    args = parser.parse_args(argv)
    try:
        audio = args.audio.expanduser().resolve()
        outputs = [audio.with_suffix(".json"), audio.with_suffix(".txt")]
        if not audio.is_file():
            raise ValueError(f"Audio file does not exist: {audio}")
        for output in outputs:
            if output.resolve() == audio or (output.exists() and output.samefile(audio)):
                raise ValueError("An output path conflicts with the audio input.")
            if output.is_symlink() or (output.exists() and not output.is_file()):
                raise ValueError(f"Output must be a regular file: {output}")
        if args.dry_run:
            print(f"Would transcribe: {audio}")
            for output in outputs:
                if output.exists():
                    print(f"Would back up: {output} -> {backup_path(output)}")
                print(f"Would write: {output}")
            return 0
        key = mistralkey.get_key()
        try:
            from mistralai.client import Mistral
        except ImportError:
            raise ValueError("Install the SDK: python -m pip install --upgrade mistralai") from None
        with audio.open("rb") as content:
            started = time.monotonic()
            try:
                client = Mistral(api_key=key)
                result = client.audio.transcriptions.complete(
                    model="voxtral-mini-transcribe-3",
                    file={"file_name": audio.name, "content": content},
                    diarize=True,
                    timestamp_granularities=["segment"],
                )
            except Exception as error:
                # SDK error bodies may contain credentials or private audio details.
                raise ValueError(request_error_summary(error, time.monotonic() - started)) from None
        try:
            raw = result.model_dump_json(indent=2)
            transcript = format_transcript(result.segments)
        except (AttributeError, TypeError):
            raise ValueError("Response contains unusable diarized segments; outputs were not changed.") from None
        for output, text in zip(outputs, (raw, transcript)):
            if output.exists():
                backup = backup_path(output)
                output.rename(backup)
                print(f"Backed up: {output} -> {backup}")
            with output.open("x", encoding="utf-8") as destination:
                destination.write(text)
            print(f"Wrote: {output}")
        print(transcript, end="")
        return 0
    except (OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
