"""Build from plans, Stage 2 (experimental): rooms, doors, windows and stairs
read together, two reads a plan (plan_ai.py's rooms, plan_geom.py's outlines,
plan_ai_write.py's rooms_commit / rooms_undo / settle_rooms, ws_plan_ai.py's
plan_build_rooms_* commands; design PadspanResearch plan-build-design-2026-11.md
section 5). A synthetic floor (no house's plans or rooms are in the repo): two
of the person's rooms, a third the plans don't show, two extra spaces, doors,
a window and a stair; a fake Claude answering read 1 and read 2 differently
where the test needs it. The REAL fabric, model and 3D stores, on disk, so
every write is the real one.
"""
from __future__ import annotations

import pytest
from padspan_engine import plan_geom as G

# ═══ the floor ═══════════════════════════════════════════════════════════════
# His rooms (metres): Den and Shop side by side across a 0.2 m wall, Garage far
# off (no plan shows it). The plan (pixels = metres × 100): DEN and SHOP over
# his two, STORE and NOOK below them (in none of his rooms: extra spaces, a
# 0.1 m wall apart), a door in the Den-Shop wall, a sliding door out of the
# Shop, a window in the Den, a stair in the Den. Read 2 draws SHOP shorter
# (the reads differ there) and adds a doorway between STORE and NOOK (a maybe).

_DEN, _SHOP, _GARAGE = [[1, 1], [4, 1], [4, 4.5], [1, 4.5]], [[4.2, 1], [9, 1], [9, 4.5], [4.2, 4.5]], [[20, 20], [22, 20], [22, 22], [20, 22]]


def _box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def test_a_merge_is_one_clean_polygon_across_a_wall():
    a, b = _box(0, 0, 4, 3), _box(4.2, 0, 7, 3)                  # two rooms a 0.2 m wall apart
    out, pieces = G.merge_outline([a, b])
    assert pieces == 1 and len(out) == 4
    xs, ys = sorted({p[0] for p in out}), sorted({p[1] for p in out})
    assert xs == pytest.approx([0, 7], abs=0.03) and ys == pytest.approx([0, 3], abs=0.03)
    out, pieces = G.merge_outline([a, b, _box(0, 3.2, 3, 5)])    # an L: still one, six corners
    assert pieces == 1 and len(out) == 6
    out, pieces = G.merge_outline([a, _box(20, 20, 22, 22)])     # too far apart: the larger kept, said
    assert pieces == 2 and G.area(out) == pytest.approx(12, rel=0.05)
    ring = [_box(0, 0, 6, 1), _box(0, 5, 6, 6), _box(0, 1.1, 1, 4.9), _box(5, 1.1, 6, 4.9)]   # a hole in the middle is filled
    out, pieces = G.merge_outline(ring)
    assert pieces == 1 and G.area(out) == pytest.approx(36, rel=0.03) and len(out) == 4
    assert G.merge_outline([a])[0] == [[0, 0], [4, 0], [4, 3], [0, 3]]


def test_overlap_shares_and_edges():
    assert G.poly_iou(_DEN, _DEN) == pytest.approx(1.0) and G.poly_iou(_DEN, _GARAGE) == 0.0
    assert G.share_inside(_box(1, 1, 2, 2), _DEN) == pytest.approx(1.0, abs=0.05) and G.share_inside(_DEN, _box(1, 1, 2.5, 4.5)) == pytest.approx(0.5, abs=0.05)
    assert G.union_iou([_box(0, 0, 1, 1), _box(1, 0, 2, 1)], [_box(0, 0, 2, 1)]) == pytest.approx(1.0, abs=0.06)
    e = G.nearest_edge(_DEN, 4.1, 2.0)
    assert e["at"] == pytest.approx((4.0, 2.0)) and abs(e["u"][1]) == pytest.approx(1.0) and e["d"] == pytest.approx(0.1)
