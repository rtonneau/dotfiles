---
name: png-to-svg
description: Redraw a raster image (PNG, JPEG, screenshot, AI-generated logo, brand sheet) as SVG by tracing it, and check the result against the source. Use whenever the user wants an SVG made from an existing picture - "make an svg of this png", "exact svg redraw", "vectorize", "trace this", "convert to svg", "I need the logo as svg" - and also to cut several SVGs out of one sheet, or to get a logo, wordmark or app icon as an SVG with a transparent background. Not for drawing a new SVG from a description, for charts and diagrams, or for turning an SVG into a PNG.
---

# PNG to SVG

Redraw a picture as SVG by **tracing** it: a tracer turns the pixels into filled paths, one per
patch of colour. This is the only way to stay faithful to painted artwork, and it is what "exact"
means here: the SVG rendered back looks like the source. It is not a hand-built drawing: lettering
becomes outlines (not editable text), and a painted texture costs thousands of paths.

Tell the user both limits in the final message. A trace is also only as sharp as its source: the
soft edge of a small flat shape is redrawn as it is, a little soft and uneven when zoomed far in.
So when the picture is a simple geometric mark (a few flat shapes and a word), trace it as asked,
and offer in the final message to write that SVG by hand instead: a few kilobytes, crisp, with
real text.

## The script

`scripts/png2svg.py` does the work: `grid` and `probe` to find where things are, `trace` to make
the SVGs and their check images, `view` to look closer. Its header is the full reference (every
option, every key of the spec): read it once before the first run.

```bash
uv run ${CLAUDE_SKILL_DIR}/scripts/png2svg.py <command> ...
```

`uv` installs the script's packages (vtracer, resvg-py, numpy, pillow, scipy) in its own cache, so
nothing is added to the user's Python. Without `uv`, install them into a scratch folder, never
into the user's environment: `python -m pip install --target <scratch>/pylib "vtracer>=1.0"
resvg-py numpy pillow scipy`, then run the script with `PYTHONPATH=<scratch>/pylib`.

Working files (the spec, grids, check images) go in a scratch folder that git ignores:
`.scratch/` when the project ignores one, else the system's temp folder. Only the SVGs go where
the project keeps its assets.

## Steps

1. **Look at the picture and decide what to deliver.** Read the image. A single illustration is
   one SVG. A sheet that shows several things (a brand board with a logo, a wordmark, an icon,
   a palette) is one SVG of the whole sheet plus one per thing someone would use alone. A logo
   without the background it was shown on is worth far more than a rectangle cut out of the
   sheet, so cut those out (step 3). Take each component whole, as the sheet shows it: a wordmark
   keeps the tagline and the underline set with it. Name the files in lowercase with hyphens,
   after what they show.

2. **Find the box of each component.** Skip this for a whole-image trace.
   `grid <image> <out.png> [--box L,T,R,B]` draws labelled pixel lines; read the box off it,
   with a margin of about ten pixels of plain background all round. Run it again on a smaller
   box for a closer look. For a tile with straight edges (an app icon), `probe` prints the runs
   of colour along a line: where a run ends is the edge, to the pixel.

3. **Write the spec**, a JSON file with one entry per SVG:

   ```json
   {
     "components": {
       "brand-board": {},
       "logo":     {"box": [100, 310, 416, 544], "cut": "flood"},
       "wordmark": {"box": [470, 326, 848, 530], "cut": "key"},
       "app-icon": {"box": [1166, 330, 1372, 532], "cut": {"round": [1172.5, 336, 1364.5, 526, 45]}}
     }
   }
   ```

   `cut` makes the background transparent. Pick it from what the component is:

   | The component is | `cut` | Why |
   |---|---|---|
   | Artwork with a dark outline on a plain background (a mascot) | `"flood"` | Removes only the background that touches the box border, so light areas inside the outline (a beard, a page, an eye) stay. |
   | Lettering, or a flat mark with no outline | `"key"` | Removes every background-coloured pixel, the holes of the letters too. It would also eat a light area inside a mascot. |
   | A tile with rounded corners (an app icon) | `{"round": [x0, y0, x1, y1, r]}` | Clips to the tile's outer edge, in image pixels. A tile close in colour to its background cannot be found by colour. |
   | A panel, a banner, the whole image | none | Stays a rectangle. |

   For the corner radius `r`: `probe` along the diagonal from the corner of the tile's bounding
   box; when the tile starts `d` pixels in (along x), `r` is about `d / 0.29`. Then let the check
   image settle it.

   The background colour is taken from the border of the box, so the box border must be plain
   background. When it cannot be, give `"background": "#rrggbb"`.

4. **Trace.** `trace <image> <out_dir> --spec <spec.json>`. Without `--spec` it traces the whole
   image into one SVG. Add component names at the end to redo only those. It prints one line per
   SVG and writes a check image for each in `<out_dir>/check/`: point `--check` at the scratch
   folder when `<out_dir>` is the project's assets folder.

5. **Look at every check image.** Each one shows the source on the left and the SVG, rendered
   back on a flat blue, on the right. The numbers `trace` prints are a guard against a broken run
   (a PSNR under about 22 dB, or an opaque share that makes no sense for the cut), not the
   verdict: the eye is. Thin lettering cut with `"key"` scores lowest, near 25 dB, because it is
   all edges. Use `view --zoom 6 --region ... --ref <image> --ref-box <source box>` on
   small text and on edges (`trace` prints each source box). Look for:

   | What you see | Cause | Fix |
   |---|---|---|
   | Small text broken or blobby | Traced too small | `"scale": 4` (never under 3 for text) |
   | A dot of an "i", a full stop or an accent is gone | Taken for a speck | Lower `filter_speckle` (2) for that component; compare the count of dots with the source |
   | A pale rim around the cut-out | Background blended into the edge | `"flood"`: raise `tolerance` a little. `"key"`: check `background` is the real one |
   | Part of the artwork is missing after `"flood"` | A light area touches the background through a gap in the outline | Lower `tolerance`, or use `"round"` or no cut |
   | Background left inside the artwork after `"flood"` | It does not touch the box border (the hole of a handle) | `"key"` if nothing inside is background-coloured; else say so |
   | Slivers of background at the corners of a tile, or its border cut | Wrong rectangle or radius | Adjust `round` by a pixel or two |
   | Strokes look bolder or thinner than the source | Where `"key"` puts the edge of a stroke | Set `key_level` (default 0.5; higher is thinner) |
   | Flat colour where the source had a soft gradient | Layers merged | Lower `layer_difference` (4); costs size |

   Fix the spec and trace that component again until each check image holds up. For a logo, also
   `view` it on the colour it will sit on (`--bg`): a dark mark vanishes on a dark page, and the
   user should hear that from you.

6. **Deliver.** Put the SVGs in the project's assets folder (ask the repo's own instructions
   where; do not commit unless asked). In the final message give, per file: what it is, whether
   the background is transparent, and its size. Then the limits that apply: traced outlines, not
   editable text; rectangles cut from a sheet carry a sliver of their surroundings; any mark that
   does not read on dark or on light. Report what the check images showed, not what might be
   wrong: "an edge may show a rim" means the check was not done. Say where the spec is, so the
   run can be repeated.

## Size against fidelity

A traced path costs 150 to 300 bytes. Flat artwork (lettering, icons) is cheap: 0.1 to 0.6 MB.
Painted artwork is not: a 300 px mascot with shading is about 2 MB, and a 1400 x 1000 painted
board is 10 MB or more. A file that large is slow in a browser and heavy in git, so report the
sizes and offer a lighter trace instead of silently choosing one.

To make a file lighter, in order of how little they hurt: raise `layer_difference` (10 to 16),
raise `filter_speckle` (6 to 10), lower `scale` to 3 (not when there is small text), lower
`color_precision` (7, then 6). To make it more faithful, go the other way: `layer_difference` 4,
`filter_speckle` 2 or 3. The default scale is 4 up to 1000 px on the long side, 3 up to 2000,
then 2.

Do not judge two settings by the PSNR alone. A blocky trace that follows every pixel as a stair
step scores higher than a smooth one and looks worse at any size but the source's. That is why
the script enlarges with a smooth filter, and why step 5 is done by eye.
