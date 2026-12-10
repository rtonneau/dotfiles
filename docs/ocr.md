[← Back to the README](../README.md)

# PDF and audio with Mistral

## Audio transcription

Install the Mistral SDK into your Python environment:

```powershell
py -m pip install --upgrade mistralai
```

Create a key in [Mistral Studio](https://console.mistral.ai/) and set
`MISTRAL_API_KEY` in your local environment. Keep the key out of this repository.

Better, store it once per machine in the OS keyring (Windows Credential Manager,
macOS Keychain, Secret Service on Linux) with a hidden prompt; the scripts read it
from there when `MISTRAL_API_KEY` is unset, so it never sits in your shell
environment or history:

```powershell
py -m pip install keyring
py -m keyring set mistral api_key
```

`MISTRAL_API_KEY` still wins when set (CI, a one-off run). A headless machine with
no keyring service keeps the variable in a `chmod 600` file outside the repo,
sourced by the shell profile. Never pass the key as a command argument.
With the managers on `PATH` (any folder, any OS):

```powershell
ocr transcribe "path/to/conversation.wav" --dry-run
ocr transcribe "path/to/conversation.wav"
```

On Linux use `python` or `python3` instead of `py`; the same script and options
apply. The real command uploads the audio to Mistral. It saves the complete API
response as `conversation.json` and a UTF-8 transcript as `conversation.txt`
beside the audio, and prints the transcript:

```text
[0.0s–3.2s] speaker_1: Hello, how are you?
```

Existing outputs move to `<name>.bak.<timestamp>` before replacement; the audio
is untouched. `--dry-run` previews uploads, backups and writes without needing
the SDK or API key and without making changes. Missing files, credentials,
dependencies, failed requests and unusable segments report an error with a
nonzero exit code. API failures report elapsed time, exception type and HTTP
status when available, distinguishing timeouts from rejected requests without
printing credentials or response bodies. A write failure can leave partial new outputs; previous
outputs remain available in their backups.

The command uses `voxtral-mini-transcribe-3` with diarization and segment
timestamps, following the [official guide](https://docs.mistral.ai/studio/audio/speech-to-text/diarize-speakers).
Speaker labels distinguish voices within that recording; review them before
replacing labels with names. Audio conversion is manual. If Mistral rejects an
M4A recording, try converting it with FFmpeg and submit the WAV file:

```powershell
ffmpeg -i conversation.m4a -vn -c:a pcm_s16le conversation.wav
```

Run the offline mocked tests with
`python -m unittest discover -s scripts/shared/tests -p "test_mistral_transcribe.py" -v`.
They do not upload audio or incur API charges.

## PDF to markdown (Mistral OCR)

`ocr` converts scientific PDFs (figures, tables, equations, references)
into folders of markdown and assets with the Mistral OCR API. It is the `ocr`
Manager (`bin/ocr`, `bin/ocr.cmd`), which runs `scripts/shared/mistral-ocr.py`
with the same options (`ocr --help`).

```powershell
py -m pip install --upgrade mistralai rich   # rich is optional: plain output without it
ocr paper.pdf --dry-run                      # preview: no upload, no writes
ocr paper.pdf                                # convert (markdown + lighter markdown)
ocr a.pdf b.pdf "papers/*.pdf" inbox/ -o notes   # a batch, outputs in notes/<name>/
```

It needs `MISTRAL_API_KEY` (see above). The PDF is uploaded to Mistral, processed with
`mistral-ocr-latest` (billed per page) and the upload is deleted afterwards. Output,
next to the PDF, or in `DIR/<name>/` with `-o DIR`.

Several PDFs can be given at once: files, wildcard patterns (the script expands them,
so `"papers/*.pdf"` works in PowerShell too) and folders (the `*.pdf` files directly
inside). A PDF named twice is converted once. Each PDF's output comes under an
`[i/n] <name>.pdf` header. A failed PDF is reported and the batch goes on. A final
table lists what was converted, already done or failed, and the exit code is 1 when
any PDF failed. The API key is checked once; Ctrl-C stops the batch.

After the conversion the PDF is moved into the output folder's `not_to_use/`, so
the folder you converted from is left with only the output folders. The full markdown
goes there too: the lite one is the text to read. Nothing in `not_to_use/` is ever
replaced; if the PDF cannot be moved it stays where it was, with a warning.

The PDF is also renamed `<year>_<Author>_<keywords>.pdf`, for
example `2026_Dupont_Monte_Carlo_simulation_impact_free.pdf`, and the output folder
and markdown take the same name (`paper` below). The title, year and first author
come from Crossref when the first page prints the paper's own DOI, otherwise from
the first heading, the line of names under it and the first year on that page.
`<Author>` is the first author's family name (left out if not found); `<keywords>`
are the first 5 title words (`--keywords N`) without filler words such as *of*,
*the*, *on*. Accents become plain ASCII, only letters, digits and `-` are kept, and
the name is capped at 60 characters. If the title or year is not found, or the new
name is already taken, everything keeps its original name and a warning says so.
The chosen name is printed (`Name: <stem>`) before anything is written.

Running it again on the same PDF (`paper/not_to_use/paper.pdf`, or its old path)
converts nothing: the output folder already holds `assets/ocr.json`, so it prints
`Already converted` and exits 0 with no check and no API call. `--force` redoes the
OCR; `--from-json --force` rebuilds for free. On a folder converted before
`not_to_use/` existed, that run tidies it, still for free: the PDF next to the folder
and the root `paper.md` (when `paper.lite.md` exists) move into `not_to_use/`, and
the markdown's `assets/` links become `../assets/`. `--dry-run` shows the moves first;
a folder argument only lists the PDFs directly inside it, so re-run a folder of
converted papers with a pattern: `ocr "Literature/*/not_to_use/*.pdf" --dry-run`.

Nothing is billed until every check passes: the file is a real PDF under Mistral's
50 MiB limit, the output folder accepts a test write as deep as the deepest output
path (Windows long paths, permissions, OneDrive), and Mistral accepts the API key
(a free call). The paid OCR response is saved next to the PDF as
`<pdf-stem>.ocr-<timestamp>.json` the moment it arrives. If a later step fails, the
error names that file and the `--from-json` command that rebuilds without paying
again; after a successful run it is removed (the same response is in
`assets/ocr.json`).

```text
paper/
├── paper.lite.md        the text to read: no page furniture or back matter
├── not_to_use/
│   ├── paper.pdf        the original PDF
│   └── paper.md         full text: LaTeX equations, inline tables, figures,
│                        numeric citations [12] linked to the reference list
│                        (--no-lite: no lite file, paper.md at the root)
└── assets/
    ├── img-0.jpeg ...   figures
    ├── references.md    full reference list, one anchor (#ref-N) per entry
    ├── references.bib   BibTeX from Crossref; unresolved entries kept as @misc
    └── ocr.json         raw OCR response
```

| Option | Effect |
| --- | --- |
| `-o DIR` | Parent of the output folders: each PDF goes to `DIR/<name>/`, which follows the rename (default `<name>/` beside the PDF). `DIR` is created when missing. |
| `--no-lite` | Do not write `<stem>.lite.md` (written by default; `--lite` is still accepted); the full `<stem>.md` then stays at the folder's root. The lite file drops running headers, page counters, acknowledgements, funding, declarations and the references pointer; keeps appendices. |
| `--pages 0-5` | Only OCR these 0-based pages (`0,2-4` works too). |
| `--from-json [PATH]` | Rebuild from a saved `ocr.json` (default `DIR/assets/ocr.json`) without calling Mistral or paying again. An explicit `PATH` needs a single PDF. |
| `--no-resolve` | Skip the Crossref lookup of the references; no `references.bib`. The paper's own title lookup still runs. |
| `--no-rename` | Keep the PDF name; the output folder and markdown use it too. |
| `--keywords N` | Title keywords in the new name, 1 to 12 (default 5). |
| `--force` | Replace an existing output folder (the original or the renamed one); the old one moves to `DIR.bak.<timestamp>`. Without it an existing folder is refused, or the rename is skipped. |
| `--dry-run` | Show every action; no network, no writes. |
| `--model NAME`, `--no-color` | Other OCR model; plain output. |

Notes:

- Crossref lookups send each reference's text to `api.crossref.org` (free, no key).
  A match is only accepted when the title and at least two of year, volume, first
  page and first author agree, so some real references stay unresolved rather
  than resolve to the wrong record; the run warns with their numbers.
- Only numeric citations are linked; author-year citations are left as they are.
- Tables are inline markdown, so merged cells are flattened.
- To trim a markdown file you already have: `ocr trim file.md`
  writes `file_lite.md` (same trimming as `<stem>.lite.md`).

Run the offline mocked tests (no Mistral or Crossref calls) with
`python -m unittest discover -s scripts/shared/tests -v`.
