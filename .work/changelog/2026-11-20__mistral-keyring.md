---
bump: minor
floor: minor
---
- `mistral-ocr` and `mistral-transcribe.py` read the Mistral API key from the OS keyring (`python -m keyring set mistral api_key`) when `MISTRAL_API_KEY` is unset; the variable still wins when set.
