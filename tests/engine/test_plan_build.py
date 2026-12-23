"""Build from plans: line up (Stage 1, experimental; plan_ai.py's line-up,
plan_geom.py, ws_plan_ai.py's plan_build_* commands; design PadspanResearch
plan-build-design-2026-11.md): the setting and the unlock rule, the
measuring on synthetic plans (no house's plans are in the repo), a whole
session against a fake Claude, every stop reason reached and counted with the
house unchanged, one way to ask the AI, and the opt-in report naming nothing.
"""
from __future__ import annotations
import math
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from padspan_engine import fabric_truth as FT
from padspan_engine import plan_geom as G


# ═══ synthetic plans ═════════════════════════════════════════════════════════
# A plan 10 m × 8 m at 100 px/m on a 1000 × 800 picture: walls, rooms, a door,
# stairs, a chain dimension across (3 + 2.5 + 2.5 m) and one down (3.5 + 2.5 m),
# each tick an extension line and a slash. The "moving" plan is the same drawing
# turned 0.4°, 1.1 times smaller and shifted: a scan of a crop.

_ANCHOR_SIZE, _MOVING_SIZE = (1000, 800), (900, 750)
_FIT = G.Fit(1.1, 1.1, math.radians(0.4), 0.0, 60.0, 40.0)        # moving px → anchor px


def _draw(path: Path) -> None:
    im = Image.new("L", _ANCHOR_SIZE, 255)
    d = ImageDraw.Draw(im)
    d.rectangle([100, 100, 900, 700], outline=0, width=6)
    for a, b in (((400, 100), (400, 450)), ((400, 450), (900, 450)), ((650, 450), (650, 700)), ((100, 300), (400, 300)), ((250, 300), (250, 700))):
        d.line([a, b], fill=0, width=4)
    d.arc([400, 380, 470, 450], 180, 270, fill=0, width=2)
    d.rectangle([150, 520, 230, 660], outline=0, width=2)
    for i in range(12):
        d.line([(150, 520 + i * 12), (230, 520 + i * 12)], fill=0, width=2)
    d.line([(90, 760), (910, 760)], fill=0, width=1)
    for x in (100, 400, 650, 900):
        d.line([(x, 705), (x, 770)], fill=0, width=1)
        d.line([(x - 5, 765), (x + 5, 755)], fill=0, width=2)
    d.line([(960, 90), (960, 710)], fill=0, width=1)
    for y in (100, 450, 700):
        d.line([(905, y), (970, y)], fill=0, width=1)
        d.line([(955, y + 5), (965, y - 5)], fill=0, width=2)
    im.convert("RGB").save(path)


def _moving(anchor: Path, path: Path) -> None:
    a, b, c, dd = _FIT.matrix()
    with Image.open(anchor) as im:
        im.convert("L").transform(_MOVING_SIZE, Image.AFFINE, (a, b, _FIT.tx, c, dd, _FIT.ty), resample=Image.BILINEAR,
                                  fillcolor=255).convert("RGB").save(path)


# ═══ the house ═══════════════════════════════════════════════════════════════

_T_ANCHOR = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0, "scale_y_m": 8.0, "rotation_rad": 0.0}
# The moving plan placed 8 % short going down and about a metre off: what the line-up corrects.
_T_MOVING = {"origin_x_m": 0.9, "origin_y_m": 0.2, "scale_x_m": 9.9, "scale_y_m": 7.6, "rotation_rad": 0.0}


def _truth() -> dict:
    return G.compose(_T_ANCHOR, _ANCHOR_SIZE, _MOVING_SIZE, _FIT)


# ═══ the measuring (plan_geom.py), on synthetic pictures ═════════════════════

@pytest.mark.parametrize("text,m", [
    ("30'-5 1/2\"", 9.2837), ("9'-1\"", 2.7686), ("8'", 2.4384), ("3 1/2\"", 0.0889), ("1'-9 3/4\"", 0.55245), ("12'-0\"", 3.6576),
    ("11'-1/4\"", 3.3591), ("9284", 9.284), ("9.284 m", 9.284), ("2 400", 2.4), ("928 cm", 9.28), ("2400 mm", 2.4),
    ("8' + 1'-9 3/4\" + 2'-10 1/2\" + 8'-9 1/2\" + 3 1/2\" + 2'-1\" + 3 1/2\" + 4'-4 1/2\" + 1'-11 1/4\"", 9.2837),
    ("3 m + 2.5 m + 2.5 m", 8.0), ("′9'-1″", None), ("hello", None), ("", None), ("12'-13\"", None)])
def test_parse_length(text, m):
    got = G.parse_length(text)
    assert (got is None) if m is None else (got is not None and abs(got - m) < 5e-4), (text, got)


# Read wrongly or not at all before (the real-Claude test, 2026-11-11), each with its unit word.
@pytest.mark.parametrize("text,expect,m,unit", [
    # printed fraction characters
    ("30'-5⅜\"", None, 30 * 0.3048 + 5.375 * 0.0254, None), ("5½\"", None, 5.5 * 0.0254, None), ("½\"", None, 0.0127, None),
    ("15'-6⅜\"", None, 15 * 0.3048 + 6.375 * 0.0254, None), ("1'-9¾\" + 2'-10½\"", None, 0.55245 + 0.8763, None),
    # a decimal comma
    ("12,48", None, 12.48, "metres"), ("12,48 m", None, 12.48, None), ("4,35 m", None, 4.35, None), ("4,5 cm", None, 0.045, None),
    # a comma then three digits: thousands as before with no unit or mm; a decimal comma with m, or where thousands can't be a building
    ("1,200 mm", None, 1.2, None), ("2,400", None, 2.4, "millimetres"), ("1,200,000", None, 1200.0, "millimetres"),
    ("1,250 m", None, 1.25, None), ("600,000 mm", None, 0.6, None), ("1,250 cm", None, 12.5, None),
    # chains separated by |
    ("5 1/2\" | 5'-5 3/4\"", None, 5.5 * 0.0254 + 5 * 0.3048 + 5.75 * 0.0254, None), ("3 m | 2.5 m | 2.5 m", None, 8.0, None),
    # feet and inches with a dash and no marks: only with the length expected, and only when it agrees
    ("66-7", None, None, None), ("66-7", 20.2946, 66 * 0.3048 + 7 * 0.0254, "feet and inches"), ("66-7", 5.0, None, None),
    ("66-7 1/2", 20.31, 66 * 0.3048 + 7.5 * 0.0254, "feet and inches"),
    # a bare whole number in centimetres: only with the length expected; otherwise millimetres, said
    ("435", None, 0.435, "millimetres"), ("435", 4.35, 4.35, "centimetres"), ("435", 0.435, 0.435, "millimetres"),
    ("1665 + 3395", 50.6, 50.6, "centimetres"), ("1665 + 3395", 5.06, 5.06, "millimetres"),
])
def test_length_read_takes_what_was_thrown_away(text, expect, m, unit):
    got, said = G.length_read(text, expect)
    assert ((got is None) if m is None else (got is not None and abs(got - m) < 5e-4)) and (m is None or said == unit), (text, got, said)


@pytest.mark.parametrize("text,m", [
    ("30'-5 1/2\"", 9.2837), ("9'-1\"", 2.7686), ("12'-0\"", 3.6576), ("9284", 9.284), ("9.284 m", 9.284), ("2 400", 2.4), ("928 cm", 9.28),
    ("3 m + 2.5 m + 2.5 m", 8.0), ("12", 12.0), ("450", 0.45)])
def test_a_length_already_read_reads_the_same_with_the_length_expected(text, m):
    """What was read before is read the same with Claude's metres agreeing (the other reading is taken only when the usual one disagrees)."""
    for expect in (None, m, m * 1.015, m * 0.985):
        assert G.length_read(text, expect) == G.length_read(text), (text, expect)
    assert G.chain_length(["3 m", "2.5 m", "2.5 m"]) == 8.0 and G.chain_length(["66-7"]) is None and G.chain_length([]) is None
    assert abs(G.chain_length(["66-7", "1-5"], 20.73) - (67 * 0.3048 + 12 * 0.0254)) < 5e-4


def test_the_ticks_of_a_chain_give_the_true_span(tmp_path):
    p = tmp_path / "a.png"
    _draw(p)
    g = G.grey(Image.open(p))
    t = G.dimension_ticks(g, [150, 745, 820, 770], "x", chain=[3.0, 2.5, 2.5])     # a box that stops short, as Claude's do
    assert t is not None and abs(t.span - 800) <= 2 and t.matched >= 3
    t = G.dimension_ticks(g, [950, 100, 975, 700], "y", chain=[3.5, 2.5])
    assert t is not None and abs(t.span - 600) <= 2
    # A chain that isn't the one drawn there: no reading.
    assert G.dimension_ticks(g, [100, 745, 900, 770], "x", chain=[1.0, 6.0, 1.0]) is None
    # A single line's ends among the wall faces: the pair that agrees with the chains.
    t = G.dimension_ticks(g, [100, 745, 900, 770], "x", ends=[[110, 760], [880, 760]], expect_span=805)
    assert t is not None and abs(t.span - 800) <= 2


def test_tilt_and_the_fit_recover_a_known_turn_and_scale(tmp_path):
    a, m = tmp_path / "a.png", tmp_path / "m.png"
    _draw(a)
    _moving(a, m)
    ga, gm = G.grey(Image.open(a)), G.grey(Image.open(m))
    assert abs(abs(math.degrees(G.scan_tilt(gm))) - 0.4) < 0.1, math.degrees(G.scan_tilt(gm))
    start = G.search_start(gm, ga, (1.1, 1.1))
    fit = G.register(gm, ga, start, (1.1, 1.1))
    assert fit.corr >= G.ACCEPT_CORR and abs(fit.sx - 1.1) < 0.01 and abs(math.degrees(fit.rot) - 0.4) < 0.1
    for x, y in ((0, 0), (900, 0), (900, 750), (0, 750)):
        assert math.dist(fit.apply(x, y), _FIT.apply(x, y)) < 2.0
    assert G.max_move(G.compose(_T_ANCHOR, _ANCHOR_SIZE, _MOVING_SIZE, fit), _truth()) < 0.03


def test_a_fit_is_accepted_only_when_match_overlap_and_dimensions_agree():
    good = G.Fit(1.06, 1.06, 0.0, 0.0, 0.0, 0.0, corr=0.9)
    assert G.accepted(good, (1.061, 1.06), 0.9) is None
    assert G.accepted(G.Fit(1.06, 1.06, 0, 0, 0, 0, corr=0.84), (1.06, 1.06), 0.9) == "low_corr"
    assert G.accepted(good, (1.06, 1.06), 0.29) == "low_overlap"
    assert G.accepted(good, (1.10, None), 0.9) == "ratio_disagree"


def test_compose_and_scale_only_keep_the_model():
    t = G.compose(_T_ANCHOR, _ANCHOR_SIZE, _MOVING_SIZE, _FIT)
    for fx, fy in ((0, 0), (1, 0), (1, 1), (0.3, 0.6)):
        x, y = _FIT.apply(fx * 900, fy * 750)
        assert math.dist(FT.placement_metres(t, fx, fy), FT.placement_metres(_T_ANCHOR, x / 1000, y / 800)) < 1e-3
    s = G.scale_only(_T_MOVING, _MOVING_SIZE, (100.0, None), (0.5, 0.5))
    assert abs(s["scale_x_m"] - 9.0) < 1e-4 and s["scale_y_m"] == _T_MOVING["scale_y_m"]
    assert math.dist(FT.placement_metres(s, 0.5, 0.5), FT.placement_metres(_T_MOVING, 0.5, 0.5)) < 1e-3
