---
bump: minor
floor: minor
---
- `mistral-ocr` now renames the PDF `<year>_<title>.pdf` after converting it, and the output folder and markdown take the same name. The title and year come from Crossref when page 1 prints the paper's DOI, otherwise from the first heading and year on page 1. In the name, `:` is removed, spaces become `_`, only letters, digits and `-` are kept, and the length is capped at 100 characters.
- New `--no-rename` flag keeps the original name. If the title or year is not found, or the new name is taken, the original name is kept and a warning is printed.
