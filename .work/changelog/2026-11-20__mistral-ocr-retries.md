---
bump: patch
floor: patch
---
- `mistral-ocr` retries a Crossref lookup that gets HTTP 429 or 503: it waits as long as Crossref's `Retry-After` header says (at most 60 s), or 2, 4 and 8 s, before giving up. Large batches no longer leave every later reference unresolved after the first rate limit.
- On Windows, `mistral-ocr` retries renaming the output folder for up to 10 s while OneDrive or an antivirus holds a file in it, instead of failing with `WinError 5: Access is denied`.
