---
bump: minor
floor: minor
---
- `mistral-ocr` moves the original PDF into the output folder's `not_to_use/` (with `-o` too), so the folder you converted from keeps only the output folders. The full markdown goes there as well, with its links pointing to `../assets/`. `<stem>.lite.md` stays at the root as the text to read; with `--no-lite`, `<stem>.md` stays at the root.
- A re-run on a paper converted before this change tidies it for free (no OCR, no Crossref, no key check): the PDF and the root full markdown move into `not_to_use/` and the links are fixed. A file already in `not_to_use/` is never replaced. `--dry-run` previews the moves.
- `mistral-ocr --help` now prints the full guide (output layout, renaming, billing, API key, re-runs). A folder of converted papers is re-run with `mistral-ocr "papers/*/not_to_use/*.pdf"`; a folder argument that finds no PDF suggests that pattern.
