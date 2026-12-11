"""Tests of scripts/png2svg.py on the synthetic sheet of fixture.py.

Run (from the dotfiles root; uv fetches the script's dependencies):

    uv run --with pytest --with "vtracer>=1.0" --with resvg-py --with numpy --with pillow --with scipy \
        pytest claude/skills/png-to-svg/tests

Not part of CI: the tracer and the renderer are compiled packages that CI does not install.
"""
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from scipy import ndimage

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts"))

import fixture  # noqa: E402
import png2svg  # noqa: E402

SPEC = {
    "components": {
        "sheet": {},
        "mascot": {"box": fixture.MASCOT_BOX, "cut": "flood"},
        "wordmark": {"box": fixture.WORDMARK_BOX, "cut": "key"},
        "app-icon": {"box": [610, 50, 810, 250], "cut": {"round": fixture.TILE}},
    }
}


@pytest.fixture(scope="module")
def traced(tmp_path_factory):
    work = tmp_path_factory.mktemp("png2svg")
    fixture.sheet().save(work / "sheet.png")
    (work / "spec.json").write_text(json.dumps(SPEC), encoding="utf-8")
    code = png2svg.main(["trace", str(work / "sheet.png"), str(work / "out"), "--spec", str(work / "spec.json")])
    assert code == 0
    return work


def alpha(traced, name, zoom=1):
    svg = (traced / "out" / f"{name}.svg").read_text(encoding="utf-8")
    report = json.loads((traced / "out" / "check" / "report.json").read_text(encoding="utf-8"))[name]
    image = png2svg.render(svg, report["width"] * zoom, report["height"] * zoom)
    return np.asarray(image)[:, :, 3], report


def test_every_component_is_wellformed_and_close_to_the_source(traced):
    report = json.loads((traced / "out" / "check" / "report.json").read_text(encoding="utf-8"))
    assert set(report) == set(SPEC["components"])
    for name, info in report.items():
        root = ET.parse(traced / "out" / f"{name}.svg").getroot()
        assert root.tag == "{http://www.w3.org/2000/svg}svg"
        assert root.get("viewBox") and root.get("width") and root.get("height")
        assert info["psnr_db"] >= 22, name  # thin lettering scores lowest: it is all edges
        assert (traced / "out" / "check" / f"{name}.png").exists()


def test_whole_image_is_opaque_and_keeps_its_size(traced):
    a, report = alpha(traced, "sheet")
    assert (report["width"], report["height"]) == fixture.SHEET_SIZE
    assert (a == 255).all()


def test_flood_removes_the_paper_and_keeps_light_areas_inside_the_outline(traced):
    a, report = alpha(traced, "mascot")
    assert a[0, 0] == 0 and a[-1, -1] == 0
    # The view box is fitted to the fish: the artwork touches all four sides.
    assert a[:, 0].any() and a[:, -1].any() and a[0].any() and a[-1].any()
    x0, y0 = report["source_box"][:2]
    belly = a[round(178 - y0), round(155 - x0)]  # the cream belly, drawn at (155, 178) on the sheet
    assert belly == 255


def test_key_keeps_the_weight_of_the_strokes_and_every_dot(traced):
    zoom = 4  # compared enlarged: the small text has strokes under two pixels wide
    a, report = alpha(traced, "wordmark", zoom)
    size = (report["width"] * zoom, report["height"] * zoom)
    truth = fixture.wordmark_layer().resize(size, Image.BICUBIC, box=tuple(report["source_box"]))
    truth = np.asarray(truth)[:, :, 3] >= 128
    got = a >= 128
    assert 0.92 < got.sum() / truth.sum() < 1.12  # neither thinner nor bolder than the source
    assert (truth & got).sum() / (truth | got).sum() > 0.88
    # Same number of separate parts: no dot of an "i" and no full stop was dropped as a speck.
    assert ndimage.label(got)[1] == ndimage.label(truth)[1]


def test_round_clips_to_the_tile_and_fits_the_view_box(traced):
    a, report = alpha(traced, "app-icon")
    x0, y0, x1, y1, _ = fixture.TILE
    assert report["source_box"] == [x0, y0, x1, y1]
    assert a[0, 0] == 0 and a[-1, -1] == 0 and a[0, -1] == 0 and a[-1, 0] == 0
    assert a[a.shape[0] // 2, a.shape[1] // 2] == 255 and a[0, a.shape[1] // 2] > 0
    svg = (traced / "out" / "app-icon.svg").read_text(encoding="utf-8")
    assert re.search(r'<clipPath id="app-icon-clip">', svg)


def test_names_limit_the_run_and_bad_specs_fail(traced, capsys):
    out = traced / "only"
    code = png2svg.main(["trace", str(traced / "sheet.png"), str(out), "--spec", str(traced / "spec.json"), "mascot"])
    assert code == 0 and [p.name for p in out.glob("*.svg")] == ["mascot.svg"]

    bad = traced / "bad.json"
    bad.write_text(json.dumps({"components": {"x": {"cut": "magic"}, "y": {"colour": 3}}}), encoding="utf-8")
    code = png2svg.main(["trace", str(traced / "sheet.png"), str(traced / "bad"), "--spec", str(bad)])
    err = capsys.readouterr().err
    assert code == 1 and "x: [FAIL]" in err and "y: [FAIL]" in err and "unknown key" in err


def test_grid_probe_and_view_write_their_output(traced, capsys):
    sheet = str(traced / "sheet.png")
    assert png2svg.main(["grid", sheet, str(traced / "grid.png"), "--box", "600,40,820,260"]) == 0
    assert (traced / "grid.png").exists()

    capsys.readouterr()
    assert png2svg.main(["probe", sheet, "600,150", "640,150"]) == 0
    runs = capsys.readouterr().out.strip().splitlines()
    # Paper, then the tile from its left edge at x = 620: the first run ends there.
    assert len(runs) >= 2 and re.match(r"600,150 to 6(19|20),150 ", runs[0]), runs
    assert png2svg.main(["probe", sheet, "600,150", "640,150", "--all"]) == 0
    assert len(capsys.readouterr().out.strip().splitlines()) == 41

    assert png2svg.main([
        "view", str(traced / "out" / "wordmark.svg"), str(traced / "view.png"),
        "--zoom", "4", "--region", "0,0,100,60", "--ref", sheet, "--ref-box", "280,70,590,230",
    ]) == 0
    assert Image.open(traced / "view.png").size == (400 + 8 + 400, 240)
