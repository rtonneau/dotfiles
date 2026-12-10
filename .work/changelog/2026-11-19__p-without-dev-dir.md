---
bump: patch
floor: patch
---
- Bash `p` with no argument goes to `~/projects` (the HOMEREPO folder) when `DEV_DIR` is unset, as on the Raspberry Pi, instead of failing with a pointer to a Windows script. It still goes to `$DEV_DIR` when that is set.
