---
bump: minor
floor: minor
---
- `ai plugins install <plugin@marketplace> --client claude` installs one Claude Code plugin (any marketplace; a marketplace listed in `scripts/shared/plugins.json` is added first when missing), without the unslop step. `--update` updates it when already installed.
- New `ai plugins update <plugin_name> --client claude` updates one installed Claude Code plugin by name (`superpowers`) or full id (`superpowers@superpowers-marketplace`); a name installed from several marketplaces is refused.
- `ai plugins` no longer counts plugins synced from claude.ai but not installed on this machine (`scope: "synced"`) as installed.
