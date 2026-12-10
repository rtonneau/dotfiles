---
bump: minor
floor: minor
---
- `mistral-ocr` prints the chosen paper name (`Name: <stem>`, or `Would name:` with `--dry-run`).
- A second `mistral-ocr` run on an already converted PDF does nothing: it prints `Already converted` and exits 0, with no API call.
