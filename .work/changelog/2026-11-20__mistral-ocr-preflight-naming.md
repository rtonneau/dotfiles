---
bump: minor
floor: minor
---
- `mistral-ocr` names papers `<year>_<Author>_<keywords>` (first author's family name, the first 5 title words without filler words, ASCII only, at most 60 characters); `--keywords N` sets how many title words are kept.
- `mistral-ocr` checks everything before the first billed call: the PDF is a real PDF under 50 MiB, the output folder accepts a write as deep as the deepest output path, and Mistral accepts the API key.
- `mistral-ocr` saves the paid OCR response next to the PDF as soon as it arrives; if a later step fails, the error gives the `--from-json` command that rebuilds without a new API call.
- `mistral-ocr` writes through Windows long paths, so an output deeper than 260 characters no longer fails.
