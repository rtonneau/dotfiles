---
bump: minor
floor: minor
---
- `mistral-ocr` converts several PDFs in one run: `mistral-ocr a.pdf b.pdf "papers/*.pdf" inbox/`. Wildcard patterns are expanded by the script, so they work in PowerShell too. A folder gives the `*.pdf` files directly inside it, and a PDF named twice is converted once. Each PDF's output comes under an `[i/n] <name>.pdf` header. A failed PDF is reported and the batch goes on. A final table lists converted, already done and failed PDFs, and the exit code is 1 when any PDF failed. The API key is checked once per batch. `--from-json PATH` needs a single PDF; a bare `--from-json` works for each.
- `mistral-ocr -o DIR` now always names a parent folder: each PDF is written to `DIR/<name>/` (created when missing), which follows the rename. Before, `-o DIR` was the output folder of the single PDF and was not renamed.
- `mistral-ocr` writes `<stem>.lite.md` by default. `--no-lite` leaves it out, and `--lite` is still accepted and does nothing.
