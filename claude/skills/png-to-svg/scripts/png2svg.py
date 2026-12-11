# /// script
# requires-python = ">=3.10"
# dependencies = ["vtracer>=1.0", "resvg-py", "numpy", "pillow", "scipy"]
# ///
"""png2svg: redraw a raster image (PNG, JPEG, ...) as SVG by tracing it, and check the result.

Run it with uv, which installs the dependencies above in a cache of its own:

    uv run png2svg.py <command> ...

Commands

  grid <image> <out.png> [--box L,T,R,B] [--zoom N] [--step N]
      Draw a labelled pixel grid over the image (or over one box of it), to read the box of a
      component off the picture. Labels are pixel coordinates of the whole image.

  probe <image> X0,Y0 X1,Y1 [--all]
      Print the runs of one colour along the segment, one line per run: where it starts, where it
      ends, its length and its mean colour. A new run starts at each sharp colour change, so the
      lines give where a tile or a panel starts and ends, to the pixel. --all prints every pixel.

  trace <image> <out_dir> [--spec spec.json] [--check DIR] [name ...]
      Trace the image. Without --spec: one SVG of the whole image, named after the file. With
      --spec: one SVG per component (only the named ones when names are given). For each SVG it
      renders the result back, writes <check>/<name>.png (the source on the left, the SVG on a
      flat colour on the right) and prints one line: size in pixels, file size, number of paths,
      the share of opaque pixels and how far the render is from the source. --check defaults to
      <out_dir>/check. <check>/report.json holds the same numbers and each SVG's source box.

  view <svg> <out.png> [--zoom N] [--bg RRGGBB] [--region X0,Y0,X1,Y1] [--ref <image> --ref-box L,T,R,B]
      Render an SVG enlarged on a flat colour, the whole of it or one region (in the SVG's own
      width and height units). With --ref the same part of the source is put on the left;
      --ref-box is the SVG's source box, printed by trace (default: the whole reference image).

Spec (JSON)

  {
    "defaults":   {"scale": 4},
    "components": {
      "board":    {},
      "logo":     {"box": [100, 310, 416, 544], "cut": "flood"},
      "wordmark": {"box": [470, 326, 848, 530], "cut": "key"},
      "app-icon": {"box": [1166, 330, 1372, 532], "cut": {"round": [1172.5, 336, 1364.5, 526, 45]}}
    }
  }

  Keys of a component, all optional (a key in "defaults" applies to every component):
    box               [left, top, right, bottom] in image pixels. Default: the whole image.
    cut               How to make the background transparent. Default: no cut, a rectangle.
                        "flood"  remove the background connected to the box border. For artwork
                                 with an outline; light areas inside the outline are kept.
                        "key"    remove every pixel of the background colour, holes included.
                                 For lettering and flat marks.
                        {"round": [x0, y0, x1, y1, r]}  clip to a rounded rectangle given in
                                 image pixels (an app-icon tile).
    background        "#rrggbb". Default: the median colour of the box border.
    tolerance         Colour distance (0-441) below which a pixel counts as background.
                      Default 45 for "flood", 60 for "key".
    key_level         "key" only, 0-1, default 0.5: where the edge of a stroke is put between the
                      background (0) and the ink (1). Higher makes the strokes thinner.
    fit               true (default): the SVG is trimmed to what is left after the cut.
    scale             Enlargement before tracing. Default 4 up to 1000 px on the long side, 3 up
                      to 2000, else 2. Small text needs 3 or more.
    color_precision   1-8, default 8. Lower merges close colours.
    layer_difference  default 6. Higher gives fewer, flatter colour layers.
    filter_speckle    default 4. Patches smaller than this (enlarged pixels) are dropped.
    title             The SVG's <title>. Default: the component name.
    check_bg          "RRGGBB" behind the SVG in the check image. Default 3a6ea5.

Exit codes: 0 ok, 1 a component failed, 2 bad usage.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

import resvg_py
import vtracer

DEFAULTS = {
    "color_precision": 8,
    "layer_difference": 6,
    "filter_speckle": 4,
    "fit": True,
    "check_bg": "3a6ea5",
}
KEYS = set(DEFAULTS) | {"box", "cut", "background", "tolerance", "key_level", "scale", "title"}


# ---------------------------------------------------------------------------- helpers


def numbers(text, count, kind=float):
    parts = [p for p in re.split(r"[,\s]+", text.strip()) if p]
    if len(parts) != count:
        raise argparse.ArgumentTypeError(f"expected {count} numbers separated by commas, got {text!r}")
    return [kind(p) for p in parts]


def hex_colour(text):
    text = text.strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", text):
        raise ValueError(f"not a colour (RRGGBB): {text!r}")
    return tuple(int(text[i : i + 2], 16) for i in (0, 2, 4))


def render(svg, width, height):
    """Rasterise SVG text to an RGBA image of the given size."""
    data = bytes(resvg_py.svg_to_bytes(svg_string=svg, width=int(width), height=int(height)))
    return Image.open(io.BytesIO(data)).convert("RGBA")


def on_colour(img, rgb):
    flat = Image.new("RGBA", img.size, tuple(rgb) + (255,))
    flat.alpha_composite(img)
    return flat.convert("RGB")


def side_by_side(left, right):
    gap = 8
    out = Image.new("RGB", (left.width + gap + right.width, max(left.height, right.height)), "white")
    out.paste(left, (0, 0))
    out.paste(right, (left.width + gap, 0))
    return out


# ---------------------------------------------------------------------------- cut-outs


def background_distance(rgb, background):
    """Colour distance of each pixel to the background."""
    a = rgb.astype(np.float64)
    if background is None:
        edge = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
        ref = np.median(edge, axis=0)
    else:
        ref = np.array(background, dtype=np.float64)
    return np.sqrt(((a - ref) ** 2).sum(axis=2))


def keep_parts(mask, min_pixels):
    labels, n = ndimage.label(mask)
    if n == 0:
        return mask
    sizes = ndimage.sum(mask, labels, range(1, n + 1))
    return np.isin(labels, np.flatnonzero(sizes >= min_pixels) + 1)


def cut_flood(dist, scale, tolerance):
    """Foreground = everything but the background connected to the border."""
    labels, _ = ndimage.label(dist < tolerance)
    border = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    background = np.isin(labels, border[border != 0])
    # The pixels on the edge are a blend of artwork and background. Take one source pixel more,
    # or a fringe of background colour stays around the outline.
    background = ndimage.binary_dilation(background, iterations=scale)
    # Loose specks are dirt, not artwork.
    return keep_parts(~background, 0.002 * dist.size)


def cut_key(dist, scale, tolerance, level):
    """Foreground = every pixel that is not background-coloured."""
    # Half-way between the background and the local ink colour, so a stroke keeps its weight
    # whatever its colour (dark lettering and a pale swoosh in the same mark).
    peak = ndimage.maximum_filter(dist, size=4 * scale + 1)
    fg = dist > np.maximum(tolerance, level * peak)
    # Small on purpose: the dot of an "i" and a full stop are a few source pixels.
    return keep_parts(fg, 1.5 * scale * scale)


def bleed_inner_colour(rgb, fg, scale):
    """Give the rim of the foreground the colour found just inside it.

    The rim pixels of lettering are a blend with the background; traced as they are, they draw a
    pale line around every glyph.
    """
    core = ndimage.binary_erosion(fg, iterations=max(1, scale // 2 + 1))
    if not core.any():
        return rgb
    far, idx = ndimage.distance_transform_edt(~core, return_indices=True)
    out = rgb[idx[0], idx[1]]
    out[core] = rgb[core]
    thin = far > 2 * scale  # hairlines have no core nearby: keep their own colour
    out[thin] = rgb[thin]
    return out


# ---------------------------------------------------------------------------- trace


def default_scale(w, h):
    side = max(w, h)
    return 4 if side <= 1000 else 3 if side <= 2000 else 2


def trace_component(image, name, spec, out_dir, check_dir):
    unknown = set(spec) - KEYS
    if unknown:
        raise ValueError(f"unknown key(s) {sorted(unknown)}; known: {sorted(KEYS)}")
    spec = {**DEFAULTS, **spec}
    x0, y0, x1, y1 = (int(v) for v in spec.get("box") or (0, 0, *image.size))
    if not (0 <= x0 < x1 <= image.width and 0 <= y0 < y1 <= image.height):
        raise ValueError(f"box {[x0, y0, x1, y1]} is not inside the image {image.size}")
    w, h = x1 - x0, y1 - y0
    scale = int(spec.get("scale") or default_scale(w, h))
    cut = spec.get("cut")
    background = hex_colour(spec["background"]) if spec.get("background") else None

    # Bicubic on purpose. A sharper filter (nearest, Hamming) scores better against the source
    # but traces every pixel as a stair step.
    big = image.crop((x0, y0, x1, y1)).resize((w * scale, h * scale), Image.BICUBIC)
    rgba = np.asarray(big).copy()
    rgb, fg = rgba[:, :, :3], rgba[:, :, 3] >= 128

    view = (0.0, 0.0, float(w * scale), float(h * scale))  # in enlarged box pixels
    clip = None
    if cut in ("flood", "key"):
        dist = background_distance(rgb, background)
        if cut == "flood":
            fg &= cut_flood(dist, scale, spec.get("tolerance", 45))
        else:
            fg &= cut_key(dist, scale, spec.get("tolerance", 60), float(spec.get("key_level", 0.5)))
            rgb = bleed_inner_colour(rgb, fg, scale)
    elif isinstance(cut, dict) and set(cut) == {"round"} and len(cut["round"]) == 5:
        rx0, ry0, rx1, ry1, r = (float(v) for v in cut["round"])
        clip = ((rx0 - x0) * scale, (ry0 - y0) * scale, (rx1 - x0) * scale, (ry1 - y0) * scale, r * scale)
        if spec["fit"]:
            view = clip[:4]
    elif cut is not None:
        raise ValueError(f'cut must be "flood", "key" or {{"round": [x0, y0, x1, y1, r]}}, got {cut!r}')
    if not fg.any():
        raise ValueError("nothing is left after the cut: check the box, background and tolerance")
    if spec["fit"] and clip is None and not fg.all():
        ys, xs = np.nonzero(fg)
        view = (float(xs.min()), float(ys.min()), float(xs.max() + 1), float(ys.max() + 1))

    pixels = np.dstack([rgb, np.where(fg, 255, 0).astype(np.uint8)])
    config = vtracer.Config(
        clustering="color-cluster",
        hierarchical="stacked",
        mode="spline",
        filter_speckle=int(spec["filter_speckle"]),
        color_precision=int(spec["color_precision"]),
        layer_difference=int(spec["layer_difference"]),
        corner_threshold=60,
        length_threshold=4.0,
        max_iterations=10,
        splice_threshold=45,
        # Whole numbers are enough once the image is enlarged, and keep the file small.
        path_precision=0 if scale > 1 else 2,
    )
    traced = config.convert_pixels(pixels.tobytes(), w * scale, h * scale)
    body = traced[traced.index(">", traced.index("<svg")) + 1 : traced.rindex("</svg>")].strip()

    vw, vh = view[2] - view[0], view[3] - view[1]
    out_w, out_h = max(1, round(vw / scale)), max(1, round(vh / scale))
    title = str(spec.get("title") or name).replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")
    head = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{out_w}" height="{out_h}" '
        f'viewBox="{view[0]:g} {view[1]:g} {vw:g} {vh:g}" role="img" aria-label="{title}">\n'
        f"<title>{title}</title>\n"
    )
    if clip:
        # The id carries the name, so two of these SVGs inlined in one page do not clash.
        clip_id = re.sub(r"[^A-Za-z0-9_-]", "-", name) + "-clip"
        head += (
            f'<clipPath id="{clip_id}"><rect x="{clip[0]:g}" y="{clip[1]:g}" width="{clip[2] - clip[0]:g}" '
            f'height="{clip[3] - clip[1]:g}" rx="{clip[4]:g}"/></clipPath>\n<g clip-path="url(#{clip_id})">\n'
        )
        body += "\n</g>"
    svg = head + body + "\n</svg>\n"
    svg_path = out_dir / f"{name}.svg"
    svg_path.write_text(svg, encoding="utf-8", newline="\n")

    # Check: render the SVG back at the source's pixel size and compare where it is opaque.
    source_box = tuple(v / scale + o for v, o in zip(view, (x0, y0, x0, y0)))
    back = render(svg, out_w, out_h)
    ref = image.convert("RGB").resize((out_w, out_h), Image.BICUBIC, box=source_box)
    opaque = np.asarray(back)[:, :, 3] == 255
    diff = np.abs(np.asarray(ref, dtype=np.float64) - np.asarray(back.convert("RGB"), dtype=np.float64))[opaque]
    psnr = float(10 * np.log10(255**2 / max((diff**2).mean(), 1e-9))) if diff.size else 0.0

    zoom = min(4.0, max(1.0, 700 / max(out_w, out_h)))
    zw, zh = round(out_w * zoom), round(out_h * zoom)
    side_by_side(
        image.convert("RGB").resize((zw, zh), Image.BICUBIC, box=source_box),
        on_colour(render(svg, zw, zh), hex_colour(spec["check_bg"])),
    ).save(check_dir / f"{name}.png")

    info = {
        "svg": str(svg_path),
        "width": out_w,
        "height": out_h,
        "source_box": [round(v, 2) for v in source_box],
        "scale": scale,
        "bytes": svg_path.stat().st_size,
        "paths": body.count("<path"),
        "opaque": round(float(opaque.mean()), 4),
        "psnr_db": round(psnr, 1),
        "mean_abs_diff": round(float(diff.mean()) if diff.size else 0.0, 2),
    }
    print(
        f"{name}: {out_w}x{out_h} px, {info['bytes'] / 1e6:.2f} MB, {info['paths']} paths, "
        f"opaque {info['opaque'] * 100:.0f}%, PSNR {info['psnr_db']} dB, "
        f"source box {','.join(f'{v:g}' for v in info['source_box'])}",
        flush=True,
    )
    return info


def cmd_trace(args):
    image = Image.open(args.image).convert("RGBA")
    if args.spec:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
        defaults = spec.get("defaults", {})
        components = {n: {**defaults, **c} for n, c in spec.get("components", {}).items()}
        if not components:
            sys.exit('the spec has no "components"')
    else:
        components = {Path(args.image).stem: {}}
    missing = [n for n in args.names if n not in components]
    if missing:
        sys.exit(f"not in the spec: {', '.join(missing)} (it has: {', '.join(components)})")

    out_dir = Path(args.out_dir)
    check_dir = Path(args.check) if args.check else out_dir / "check"
    out_dir.mkdir(parents=True, exist_ok=True)
    check_dir.mkdir(parents=True, exist_ok=True)
    report_path = check_dir / "report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
    failed = False
    for name, component in components.items():
        if args.names and name not in args.names:
            continue
        try:
            report[name] = trace_component(image, name, component, out_dir, check_dir)
        except ValueError as error:
            print(f"{name}: [FAIL] {error}", file=sys.stderr)
            failed = True
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 1 if failed else 0


# ---------------------------------------------------------------------------- grid, probe, view


def cmd_grid(args):
    image = Image.open(args.image).convert("RGB")
    x0, y0, x1, y1 = (int(v) for v in args.box) if args.box else (0, 0, *image.size)
    zoom = args.zoom or min(4.0, max(1.0, 1400 / (x1 - x0)))
    step = args.step or next(s for s in (5, 10, 20, 50, 100, 200, 500) if s * zoom >= 36)
    crop = image.crop((x0, y0, x1, y1))
    crop = crop.resize((round(crop.width * zoom), round(crop.height * zoom)), Image.BICUBIC)
    draw = ImageDraw.Draw(crop)
    minor, major, label = (0, 120, 255), (0, 255, 255), (255, 0, 255)
    for x in range((x0 // step + 1) * step, x1, step):
        px = (x - x0) * zoom
        draw.line([(px, 0), (px, crop.height)], fill=major if x % (step * 5) == 0 else minor)
        draw.text((px + 2, 2), str(x), fill=label)
    for y in range((y0 // step + 1) * step, y1, step):
        py = (y - y0) * zoom
        draw.line([(0, py), (crop.width, py)], fill=major if y % (step * 5) == 0 else minor)
        draw.text((2, py + 2), str(y), fill=label)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    crop.save(args.out)
    print(f"{args.out}: box {x0},{y0},{x1},{y1}, zoom {zoom:g}, a line every {step} px")
    return 0


def cmd_probe(args):
    pixels = np.asarray(Image.open(args.image).convert("RGB")).astype(int)
    (ax, ay), (bx, by) = args.start, args.end
    steps = int(max(abs(bx - ax), abs(by - ay)))
    points = []
    for i in range(steps + 1):
        x = round(ax + (bx - ax) * i / max(steps, 1))
        y = round(ay + (by - ay) * i / max(steps, 1))
        if not (0 <= x < pixels.shape[1] and 0 <= y < pixels.shape[0]):
            sys.exit(f"({x},{y}) is outside the image")
        points.append((x, y, pixels[y, x]))

    def show(run):
        mean = np.mean([c for _, _, c in run], axis=0).round().astype(int)
        (sx, sy, _), (ex, ey, _) = run[0], run[-1]
        print(f"{sx},{sy} to {ex},{ey}  {len(run):4d} px  #{mean[0]:02x}{mean[1]:02x}{mean[2]:02x}")

    run = []
    for point in points:
        # A sharp change from the previous pixel starts a new run.
        if run and (args.all or float(np.sqrt(((point[2] - run[-1][2]) ** 2).sum())) > 40):
            show(run)
            run = []
        run.append(point)
    show(run)
    return 0


def cmd_view(args):
    svg = Path(args.svg).read_text(encoding="utf-8")
    tag = re.search(r"<svg\b[^>]*>", svg)
    size = [re.search(rf'\b{k}="([\d.]+)(?:px)?"', tag.group(0)) for k in ("width", "height")] if tag else []
    box = re.search(r'\bviewBox="([^"]+)"', tag.group(0)) if tag else None
    if not tag or not all(size) or not box:
        sys.exit("view needs an <svg> with a width, a height and a viewBox")
    width, height = (float(m.group(1)) for m in size)
    vx, vy, vw, vh = numbers(box.group(1), 4)
    rx0, ry0, rx1, ry1 = args.region or (0.0, 0.0, width, height)
    # Render the region only: move the view box instead of cropping a huge render.
    region_tag = re.sub(r'\bviewBox="[^"]+"', "", tag.group(0))
    region_tag = re.sub(r'\b(width|height)="[^"]+"', "", region_tag)[:-1] + (
        f' width="{rx1 - rx0:g}" height="{ry1 - ry0:g}" viewBox="{vx + rx0 * vw / width:g} '
        f'{vy + ry0 * vh / height:g} {(rx1 - rx0) * vw / width:g} {(ry1 - ry0) * vh / height:g}">'
    )
    zw, zh = round((rx1 - rx0) * args.zoom), round((ry1 - ry0) * args.zoom)
    out = on_colour(render(svg.replace(tag.group(0), region_tag, 1), zw, zh), hex_colour(args.bg))
    if args.ref:
        reference = Image.open(args.ref).convert("RGB")
        bx0, by0, bx1, by1 = args.ref_box or (0, 0, *reference.size)
        sx, sy = (bx1 - bx0) / width, (by1 - by0) / height
        ref_box = (bx0 + rx0 * sx, by0 + ry0 * sy, bx0 + rx1 * sx, by0 + ry1 * sy)
        out = side_by_side(reference.resize((zw, zh), Image.BICUBIC, box=ref_box), out)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    out.save(args.out)
    print(f"{args.out}: {out.width}x{out.height}")
    return 0


# ---------------------------------------------------------------------------- main


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="png2svg", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("grid", allow_abbrev=False)
    p.add_argument("image")
    p.add_argument("out")
    p.add_argument("--box", type=lambda t: numbers(t, 4))
    p.add_argument("--zoom", type=float)
    p.add_argument("--step", type=int)
    p.set_defaults(run=cmd_grid)

    p = sub.add_parser("probe", allow_abbrev=False)
    p.add_argument("image")
    p.add_argument("start", type=lambda t: numbers(t, 2))
    p.add_argument("end", type=lambda t: numbers(t, 2))
    p.add_argument("--all", action="store_true")
    p.set_defaults(run=cmd_probe)

    p = sub.add_parser("trace", allow_abbrev=False)
    p.add_argument("image")
    p.add_argument("out_dir")
    p.add_argument("names", nargs="*")
    p.add_argument("--spec")
    p.add_argument("--check")
    p.set_defaults(run=cmd_trace)

    p = sub.add_parser("view", allow_abbrev=False)
    p.add_argument("svg")
    p.add_argument("out")
    p.add_argument("--zoom", type=float, default=3.0)
    p.add_argument("--bg", default="3a6ea5")
    p.add_argument("--region", type=lambda t: numbers(t, 4))
    p.add_argument("--ref")
    p.add_argument("--ref-box", type=lambda t: numbers(t, 4))
    p.set_defaults(run=cmd_view)

    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
