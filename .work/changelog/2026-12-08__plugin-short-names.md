---
bump: minor
floor: minor
---
- `ai plugins install <plugin>` and `ai plugins update <plugin_name>` accept the aliases of `scripts/shared/plugins.json` (`gps`, `sp`, `pocock`, `pwf`): `ai plugins update gps` updates `grill-plan-ship@grill-plan-ship`. A duplicate alias in the manifest is a `[FAIL]`.
