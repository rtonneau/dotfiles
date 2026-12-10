---
bump: minor
floor: minor
---
- New `mistral-ocr` command (Windows and Linux): converts a scientific PDF into `<stem>/<stem>.md` with LaTeX equations, inline tables and figures, plus `assets/` holding the figures, the full reference list (`references.md`, anchored, with numeric citations in the text linked to it), BibTeX resolved on Crossref (`references.bib`) and the raw OCR response.
- `mistral-ocr` options: `--lite` writes a lighter markdown without page furniture and back matter, `--from-json` rebuilds without calling Mistral again, `--pages` limits the OCR, `--no-resolve` skips Crossref, `--force` replaces an existing output after backing it up, `--dry-run` previews every action.
- `mistral-trim-md.py` now shares its trimming with `mistral-ocr --lite`; its output is unchanged.
