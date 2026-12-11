---
bump: minor
floor: minor
---
- New `png-to-svg` skill (`claude/skills/png-to-svg/`): redraws a raster image as SVG by tracing it, one SVG for the whole image or several cut out of one sheet (a logo, a wordmark, an app icon on a transparent background), and checks each result by rendering it back beside the source. `scripts/png2svg.py` (run with `uv run`) has `grid` and `probe` to find a component's box, `trace` and `view`. Install it with `ai claude sync-skills`.
