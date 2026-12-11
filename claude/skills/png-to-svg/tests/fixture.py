"""Synthetic images for the png-to-svg tests and test cases: no real artwork, no fonts to install.

    uv run --with pillow --with numpy python fixture.py <out_dir>

writes sheet.png (a brand sheet: mascot, wordmark, app-icon tile on textured paper) and
poster.png (one flat illustration). Everything is drawn 4x too large and reduced, so the edges are
anti-aliased like those of a real export.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

S = 4  # supersampling
PAPER = (244, 234, 210)
INK = (27, 38, 68)
TEAL = (20, 130, 130)
ORANGE = (236, 132, 36)

SHEET_SIZE = (840, 300)
# Where each component sits on the sheet, in sheet pixels.
MASCOT_BOX = (30, 40, 250, 260)
WORDMARK_BOX = (280, 70, 590, 230)
TILE = (620.0, 60.0, 800.0, 240.0, 40.0)  # x0, y0, x1, y1, corner radius


def _font(size):
    return ImageFont.load_default(size=size * S)


def _paper(size, seed=7):
    """Paper with a faint texture: a real scan is never one flat colour."""
    rng = np.random.default_rng(seed)
    noise = rng.normal(0, 2.0, (size[1] // 4 + 1, size[0] // 4 + 1))
    noise = np.asarray(Image.fromarray(noise).resize(size, Image.BICUBIC))
    return Image.fromarray(np.clip(np.array(PAPER) + noise[:, :, None], 0, 255).astype(np.uint8), "RGB")


def _reduce(layer):
    return layer.resize((layer.width // S, layer.height // S), Image.LANCZOS)


def wordmark_layer():
    """The lettering alone, on transparency, at sheet size: the truth the cut-out is compared to."""
    layer = Image.new("RGBA", (SHEET_SIZE[0] * S, SHEET_SIZE[1] * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.text((290 * S, 80 * S), "Tidepool", font=_font(64), fill=INK + (255,))
    d.text((294 * S, 165 * S), "fish in, insight out.", font=_font(22), fill=INK + (255,))
    d.line([(292 * S, 212 * S), (430 * S, 205 * S), (570 * S, 214 * S)], fill=ORANGE + (255,), width=5 * S, joint="curve")
    return _reduce(layer)


def sheet():
    big = Image.new("RGBA", (SHEET_SIZE[0] * S, SHEET_SIZE[1] * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    # Mascot: an outlined fish with a light belly and eye (light areas inside the outline).
    d.ellipse([60 * S, 80 * S, 220 * S, 220 * S], fill=ORANGE, outline=(20, 16, 24), width=5 * S)
    d.polygon([(60 * S, 150 * S), (34 * S, 100 * S), (34 * S, 200 * S)], fill=ORANGE, outline=(20, 16, 24), width=5 * S)
    d.ellipse([110 * S, 150 * S, 200 * S, 205 * S], fill=(250, 240, 220))
    d.ellipse([160 * S, 105 * S, 195 * S, 140 * S], fill=(255, 252, 244), outline=(20, 16, 24), width=3 * S)
    d.ellipse([174 * S, 117 * S, 186 * S, 129 * S], fill=(20, 16, 24))
    # App-icon tile.
    x0, y0, x1, y1, r = TILE
    d.rounded_rectangle([x0 * S, y0 * S, x1 * S, y1 * S], radius=r * S, fill=TEAL, outline=(12, 84, 88), width=4 * S)
    d.text((676 * S, 84 * S), "T", font=_font(110), fill=(250, 244, 228))
    out = _paper(SHEET_SIZE).convert("RGBA")
    out.alpha_composite(_reduce(big))
    out.alpha_composite(wordmark_layer())
    return out.convert("RGB")


def poster():
    size = (600, 400)
    big = Image.new("RGB", (size[0] * S, size[1] * S), (255, 222, 173))
    d = ImageDraw.Draw(big)
    d.ellipse([400 * S, 50 * S, 520 * S, 170 * S], fill=(250, 120, 60))
    d.polygon([(0, 400 * S), (0, 260 * S), (180 * S, 180 * S), (360 * S, 290 * S), (600 * S, 220 * S), (600 * S, 400 * S)], fill=(40, 90, 110))
    d.polygon([(0, 400 * S), (0, 330 * S), (260 * S, 280 * S), (600 * S, 340 * S), (600 * S, 400 * S)], fill=(24, 54, 74))
    d.text((40 * S, 40 * S), "Visit the coast", font=_font(44), fill=(60, 30, 40))
    d.text((42 * S, 100 * S), "trains every hour, tickets at the pier.", font=_font(16), fill=(60, 30, 40))
    return _reduce(big)


if __name__ == "__main__":
    out_dir = Path(sys.argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)
    sheet().save(out_dir / "sheet.png")
    poster().save(out_dir / "poster.png")
    print(f"wrote {out_dir / 'sheet.png'} and {out_dir / 'poster.png'}")
