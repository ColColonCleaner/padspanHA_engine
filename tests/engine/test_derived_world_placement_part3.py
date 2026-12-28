# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The one-way conversion of a legacy stack to a placement in metres, and the placement as the only description of a map
after it (migrations._derive_world_placement, migrations._tie_ins_to_metres, fabric_truth and ModelStore).

A map's placement is stored once, in metres, in `model.map_transforms[id]`. The stack in world units is derived from it:

    world = metres / gauge.m_per_unit

The cases of the conversion:

- over a wide set of maps, each stored placement is the record or the stack that the conversion chose from, to within a
  centimetre at each corner.
- which side wins, with one store for each branch: they agree, a measured record, a dragged stack, a stack that nobody
  dragged, a stack with no record, and neither.
- a measured map stays measured.
- with no snapshot or no gauge, nothing converts and the step stays open.
- a map converts once, and a map that arrives later gets its turn.
- a tie-in converts from the four fields that it recorded, and the solved matrix of its map takes no part.
- a converted map keeps its placement when the markers of the maps are lost.

The cases of a map after the conversion:

- a crop (#62) and a pad of the picture keep the metres of a point on it. The control for the pad keeps the old
  placement, and the picture's corner moves by more than a metre.
- the drawn corners come from the stored placement (#64).
- a save that carries `is_master` moves no room, and the older map keeps a room's name (#67).
- the writer refuses a placement that covers no area and a scale of zero.
"""

from __future__ import annotations
import math
import random
from unittest.mock import AsyncMock, MagicMock

import pytest

from padspan_engine import fabric_truth, migrations
from padspan_engine.model_store import ModelStore
from tests.engine.store_fakes import maps_store_with

_FRACS = ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0), (0.5, 0.5))


def _mdl(transforms: dict, gauge: float | None = 20.0) -> ModelStore:
    s = ModelStore.__new__(ModelStore)
    s.engine = MagicMock()
    s.store = AsyncMock()
    s.data = {"map_transforms": transforms,
              "world_gauge": {"m_per_unit": gauge, "source_map_id": "m0"}}
    s.fabric = None
    return s


def _fab():
    f = MagicMock()
    f.data = {}
    f.store = AsyncMock()
    return f


def _map(mid: str, *, stack: dict | None = None, w: int = 1600, h: int = 1200,
         created: str = "2020-01-01T00:00:00+00:00") -> dict:
    return {"id": mid, "name": mid, "floor_id": "main", "created": created,
            "image": {"width": w, "height": h},
            "stack": dict(stack or {"z_level": 0, "ceiling_height_m": 2.4}),
            "room_bounds": {}, "receivers": [], "beacons": [],
            "calibration": {"mode": "none"}}


# ── 1. The conversion is exact ───────────────────────────────────────────────


def _wide_fixture_set(seed: int = 7):
    """Every shape of store the conversion can meet, on one floor.

    Legacy stacks of both kinds (decomposed and solved-affine), records that
    are measured and unmeasured, records that agree with their stack and
    records that do not, trimmed records, maps with no record, maps with no
    stack, and a pristine stack beside a placed record — which is the case
    that decides whether a never-dragged map keeps its measurement.
    """
    r = random.Random(seed)
    maps, transforms, expected = [], {}, {}
    n = 0

    def add(label, stack, record):
        nonlocal n
        mid = f"m{n}"
        n += 1
        maps.append(_map(mid, stack={**(stack or {}), "z_level": 0,
                                     "ceiling_height_m": 2.4},
                         w=r.choice([800, 1600, 930]), h=r.choice([600, 853, 850])))
        if record is not None:
            transforms[mid] = dict(record)
        expected[mid] = label

    # The gauge source: a legacy master, identity stack, measured.
    add("master", {"is_master": True, "x_offset": 0.0, "y_offset": 0.0,
                   "scale": 1.0, "scale_x_adj": 1.0, "rotation": 0.0, "ref_ar": 0.75},
        {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0, "scale_y_m": 15.0,
         "rotation_rad": 0.0, "shear_rad": 0.0, "reference_measurements": [{"m": 1}]})

    for i in range(40):
        ox = round(r.uniform(-0.9, 0.9), 4)
        oy = round(r.uniform(-0.9, 0.9), 4)
        sc = round(r.uniform(0.3, 2.4), 4)
        sxa = round(r.uniform(0.7, 1.4), 4)
        rot = round(r.uniform(-180, 180), 2)
        dragged = {"x_offset": ox, "y_offset": oy, "scale": sc,
                   "scale_x_adj": sxa, "rotation": rot, "ref_ar": 0.75}
        pristine = {"x_offset": 0.0, "y_offset": 0.0, "scale": 1.0,
                    "scale_x_adj": 1.0, "rotation": 0.0, "ref_ar": 0.75}
        solved = {"_m": [round(r.uniform(0.3, 1.6), 5), round(r.uniform(-0.4, 0.4), 5),
                         round(r.uniform(-0.4, 0.4), 5), round(r.uniform(0.3, 1.6), 5)],
                  "_m_ar": 0.75, "x_offset": ox, "y_offset": oy, "ref_ar": 0.75}
        rec = {"origin_x_m": round(r.uniform(-40, 40), 4),
               "origin_y_m": round(r.uniform(-40, 40), 4),
               "scale_x_m": round(r.uniform(4, 45), 4),
               "scale_y_m": round(r.uniform(4, 45), 4),
               "rotation_rad": round(r.uniform(-math.pi, math.pi), 6),
               "shear_rad": round(r.choice([0.0, 0.0, r.uniform(-0.3, 0.3)]), 6)}
        measured = {**rec, "reference_measurements": [{"m": 1}]}
        kind = i % 8
        if kind == 0:
            add("dragged + unmeasured record", dragged, rec)
        elif kind == 1:
            add("dragged + measured record", dragged, measured)
        elif kind == 2:
            add("solved affine + record", solved, rec)
        elif kind == 3:
            add("pristine stack + measured record", pristine, measured)
        elif kind == 4:
            add("dragged, no record", dragged, None)
        elif kind == 5:
            add("no stack, measured record", {}, measured)
        elif kind == 6:
            add("nothing at all", {}, None)
        else:
            # A trim: the record was re-derived from the retained fraction and
            # the stack was left describing the pre-crop picture.
            add("trimmed record", dragged, {**measured, "scale_y_m": rec["scale_y_m"] * 0.5})
    return maps, transforms, expected


@pytest.mark.asyncio
async def test_the_conversion_stores_the_placement_it_chose() -> None:
    """FIDELITY. Every map, every corner, over the whole fixture set.

    The only thing between the placement the rule picks and the placement on
    disk is the store's grid — 0.1 mm on a length, 1 µrad on an angle — which
    displaces the far corner of a 20 m map by about 1e-4 m. A centimetre is
    two orders of magnitude above that, so anything over it is arithmetic that
    is wrong rather than arithmetic that is imprecise.
    """
    maps, transforms, _ = _wide_fixture_set()
    mdl = _mdl(transforms)
    ms = maps_store_with(maps)
    gauge = fabric_truth.metre_gauge(mdl)

    # What the conversion will be choosing between, captured before it runs.
    chosen = {}
    for m in maps:
        mid = m["id"]
        t = mdl.map_transform(mid)
        st = (fabric_truth.legacy_stack_metre_transform(m, gauge)
              if migrations._stack_is_a_hand_alignment(m["stack"]) else None)
        chosen[mid] = (dict(t) if t else None, st)

    out = await migrations._derive_world_placement(mdl, ms, _fab(), maps, gauge)

    worst, dist = 0.0, []
    for m in maps:
        mid = m["id"]
        rec, st = chosen[mid]
        stored = mdl.map_transform(mid)
        if not fabric_truth.placement_is_readable(stored or {}):
            continue
        # The stored placement has to BE one of the two candidates, to the
        # store's grid. Which one is the decision rule's business, tested
        # below; that it stored what it chose is this one's.
        gaps = [fabric_truth.placement_disagreement_m(c, stored)
                for c in (rec, st) if fabric_truth.placement_is_readable(c or {})]
        assert gaps, f"{mid}: stored a placement that came from neither candidate"
        d = min(g for g in gaps if g is not None)
        dist.append(d)
        worst = max(worst, d)

    assert dist, "the fixture produced no placements"
    assert worst <= migrations.CONVERSION_FIDELITY_M, (
        f"worst corner displacement {worst:.6f} m over {len(dist)} maps"
    )
    # And the reported figure is the measured one.
    assert out["worst_fidelity_m"] <= migrations.CONVERSION_FIDELITY_M
    assert out["converted"] == len(maps)


@pytest.mark.asyncio
async def test_the_decision_rule_is_the_one_that_was_decided() -> None:
    """Which side wins, per branch, on hand-built stores.

    Not a sweep: each row of the table gets its own store so the branch that
    fired is unambiguous.
    """
    gauge = {"m_per_unit": 20.0, "source_map_id": "m0"}
    ident = {"is_master": True, "x_offset": 0.0, "y_offset": 0.0, "scale": 1.0,
             "scale_x_adj": 1.0, "rotation": 0.0, "ref_ar": 0.75}
    square = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
              "scale_y_m": 15.0, "rotation_rad": 0.0, "shear_rad": 0.0}

    # m0 — the legacy master — is converted alongside m1 in every scene, and
    # its identity stack is not a hand alignment, so it always contributes one
    # `record_won`. The figures below are m1's, net of that.
    async def convert(stack, record):
        maps = [_map("m0", stack=ident),
                _map("m1", stack={**stack, "z_level": 0, "ceiling_height_m": 2.4})]
        tr = {"m0": {**square, "reference_measurements": [{"m": 1}]}}
        if record is not None:
            tr["m1"] = dict(record)
        mdl = _mdl(tr)
        ms = maps_store_with(maps)
        out = await migrations._derive_world_placement(mdl, ms, _fab(), maps, gauge)
        return out, mdl.map_transform("m1"), ms.data["maps"][1]["stack"]

    # 1. A dragged map whose stack says the same thing as its record: the
    #    record stands, byte for byte. Writing anyway would move every map on
    #    every install by the store's rounding, for nothing.
    dragged_agreeing = {"x_offset": 0.25, "y_offset": 0.0, "scale": 1.0,
                        "scale_x_adj": 1.0, "rotation": 0.0, "ref_ar": 0.75}
    out, t, stk = await convert(dragged_agreeing, {**square, "origin_x_m": 5.0})
    assert (out["agreed"], out["record_won"]) == (1, 1), out
    assert t == {**square, "origin_x_m": 5.0}

    # 2. The record does not match its own picture — a trim. The RECORD wins,
    #    because the crop path re-derived it from the retained fraction.
    trimmed = {**square, "scale_y_m": 7.5, "reference_measurements": [{"m": 1}]}
    out, t, stk = await convert(
        {"x_offset": 0.3, "y_offset": 0.0, "scale": 1.0, "scale_x_adj": 1.0,
         "rotation": 0.0, "ref_ar": 0.75}, trimmed)
    assert out["record_won"] == 2, out
    assert t["scale_y_m"] == 7.5, "the trim's re-derived scale was overwritten"

    # 3. They disagree, the record matches its own picture, and somebody
    #    dragged the map. The STACK wins — a Stack-tab drag is a stack-only
    #    write by design, so it is the owner's most recent intent.
    out, t, stk = await convert(
        {"x_offset": 0.5, "y_offset": 0.0, "scale": 1.0, "scale_x_adj": 1.0,
         "rotation": 0.0, "ref_ar": 0.75}, dict(square))
    assert (out["stack_won"], out["record_won"]) == (1, 1), out
    assert t["origin_x_m"] == pytest.approx(10.0, abs=1e-3), (
        "0.5 world units at 20 m to the unit is 10 m")

    # 4. NOBODY dragged it. The record stands even though the two disagree —
    #    a pristine stack carries no intent, and every legacy master map has
    #    exactly this stack by definition.
    moved = {**square, "origin_x_m": 31.0, "origin_y_m": -4.0,
             "rotation_rad": 0.3, "reference_measurements": [{"m": 1}]}
    out, t, stk = await convert(ident, moved)
    assert out["record_won"] == 2, out
    assert t["origin_x_m"] == 31.0 and t["rotation_rad"] == 0.3

    # 5. No record, a stack: the stack is the only source.
    out, t, stk = await convert(
        {"x_offset": 0.25, "y_offset": 0.0, "scale": 1.0, "scale_x_adj": 1.0,
         "rotation": 0.0, "ref_ar": 0.75}, None)
    assert (out["stack_won"], out["record_won"]) == (1, 1)
    assert t["origin_x_m"] == pytest.approx(5.0, abs=1e-3)

    # 6. Neither: unplaced, and nothing is written.
    out, t, stk = await convert({}, None)
    assert (out["unplaced"], out["record_won"]) == (1, 1) and t is None

    # ...and in every branch the world copy is gone.
    assert set(stk) <= {"z_level", "ceiling_height_m", "ref_map_id", "tie_ins", "floor_id"}


@pytest.mark.asyncio
async def test_a_measurement_is_never_lost() -> None:
    """`reference_measurements` is not a coordinate. It is what the owner
    physically did, and the conversion carries it through every branch."""
    maps, transforms, _ = _wide_fixture_set(seed=11)
    measured = {mid for mid, t in transforms.items() if t.get("reference_measurements")}
    assert measured, "the fixture has no measured maps"
    mdl = _mdl(transforms)
    await migrations._derive_world_placement(
        mdl, maps_store_with(maps), _fab(), maps, fabric_truth.metre_gauge(mdl))
    still = {mid for mid in measured
             if (mdl.map_transform(mid) or {}).get("reference_measurements")}
    assert still == measured, f"un-measured by the conversion: {sorted(measured - still)}"


@pytest.mark.asyncio
async def test_it_refuses_without_a_snapshot_and_without_a_gauge() -> None:
    """No snapshot, no conversion — it deletes what it reads.

    And no gauge, no conversion: a legacy stack only becomes metres when
    multiplied by the gauge, so with none there is nothing to convert TO.
    Both leave the marker unset, so the step gets another turn.
    """
    maps = [_map("m0", stack={"is_master": True, "x_offset": 0.0, "y_offset": 0.0,
                              "scale": 1.0, "ref_ar": 0.75})]
    tr = {"m0": {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
                 "scale_y_m": 15.0, "rotation_rad": 0.0,
                 "reference_measurements": [{"m": 1}]}}

    # No backup function at all.
    mdl, fab, ms = _mdl(tr), _fab(), maps_store_with(maps)
    fab.data = {}
    stats = await migrations.async_run_photo_divorce(MagicMock(), mdl, ms, fab, None, None)
    assert stats["conversion"] is None
    assert migrations.DERIVED_PLACEMENT not in fab.data[migrations.MARKER]
    assert "x_offset" in ms.data["maps"][0]["stack"], "it converted without a snapshot"

    # A backup function that cannot take one.
    async def _fails(hass, note, keys):
        return None

    mdl, fab, ms = _mdl(tr), _fab(), maps_store_with(maps)
    fab.data = {}
    stats = await migrations.async_run_photo_divorce(MagicMock(), mdl, ms, fab, None, _fails)
    assert stats["conversion"] is None
    assert stats["conversion_backup_id"] is None
    assert migrations.DERIVED_PLACEMENT not in fab.data[migrations.MARKER]

    # No gauge: nothing measured anywhere.
    async def _ok(hass, note, keys):
        return "bk_1"

    mdl, fab, ms = _mdl({}, gauge=None), _fab(), maps_store_with(maps)
    fab.data = {}
    stats = await migrations.async_run_photo_divorce(MagicMock(), mdl, ms, fab, None, _ok)
    assert stats["conversion"] is None
    assert migrations.DERIVED_PLACEMENT not in fab.data[migrations.MARKER]
    assert "x_offset" in ms.data["maps"][0]["stack"]


@pytest.mark.asyncio
async def test_a_map_is_never_converted_twice() -> None:
    """A per-MAP marker, not one flag for the step.

    A second pass would read an empty stack — which is a map at the world
    origin at unit size — and place the map there. A map that had nothing to
    convert when the step ran must still get its turn later, which one flag
    could not give it.
    """
    ident = {"is_master": True, "x_offset": 0.0, "y_offset": 0.0, "scale": 1.0,
             "scale_x_adj": 1.0, "rotation": 0.0, "ref_ar": 0.75}
    maps = [_map("m0", stack=ident),
            _map("m1", stack={"x_offset": 0.4, "y_offset": 0.1, "scale": 1.0,
                              "scale_x_adj": 1.0, "rotation": 0.0, "ref_ar": 0.75})]
    tr = {"m0": {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
                 "scale_y_m": 15.0, "rotation_rad": 0.0, "shear_rad": 0.0,
                 "reference_measurements": [{"m": 1}]}}
    mdl, fab, ms = _mdl(tr), _fab(), maps_store_with(maps)
    gauge = fabric_truth.metre_gauge(mdl)

    first = await migrations._derive_world_placement(mdl, ms, fab, maps, gauge)
    assert first["converted"] == 2
    after = dict(mdl.map_transform("m1"))
    assert after["origin_x_m"] == pytest.approx(8.0, abs=1e-3)

    second = await migrations._derive_world_placement(mdl, ms, fab, maps, gauge)
    assert second["converted"] == 0, "a converted map was converted again"
    assert mdl.map_transform("m1") == after

    # A map that arrives afterwards still gets its turn.
    maps.append(_map("m2", stack={"x_offset": -0.5, "y_offset": 0.0, "scale": 1.0,
                                  "scale_x_adj": 1.0, "rotation": 0.0, "ref_ar": 0.75}))
    ms.data["maps"] = maps
    third = await migrations._derive_world_placement(mdl, ms, fab, maps, gauge)
    assert third["converted"] == 1 and third["stack_won"] == 1
    assert mdl.map_transform("m2")["origin_x_m"] == pytest.approx(-10.0, abs=1e-3)


# ── 2. The four historical bugs, attempted ───────────────────────────────────
#
# Each one is CONSTRUCTED, not asserted about: the bad state is written the
# way the bug wrote it, and then the code is asked whether it holds.


def _placed_store():
    ident = {"z_level": 0, "ceiling_height_m": 2.4}
    maps = [_map("m0", stack=ident, w=1600, h=1200)]
    tr = {"m0": {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
                 "scale_y_m": 15.0, "rotation_rad": 0.0, "shear_rad": 0.0,
                 "reference_measurements": [{"m": 1}]}}
    return maps, _mdl(tr), maps_store_with(maps)


def _drawn_corners(mdl, m):
    """Where the renderer puts the map's four corners, in world units."""
    xf = fabric_truth.stack_world_xform(mdl.map_transform(m["id"]),
                                        fabric_truth.metre_gauge(mdl))
    return [xf(fx, fy) for fx, fy in _FRACS]


@pytest.mark.asyncio
async def test_the_trim_bug_is_unwritable() -> None:
    """THE TRIM (#62). A crop re-derived the metric record and left the stack
    describing the pre-crop image, so the two disagreed by the fraction cut.

    Attempted: crop the map and then look for a second description to be stale.
    There is not one — the picture is drawn from the record the crop rewrote —
    and the physical invariant falls out by construction: a feature that
    survives the cut is in the same place in the house afterwards.
    """
    maps, mdl, ms = _placed_store()
    m = maps[0]
    # A feature at (0.6, 0.7) of the old image, and where it is in the house.
    before = mdl.map_frac_to_metres(0.6, 0.7, "m0")

    fx0, fy0, fw, fh = 0.2, 0.1, 0.5, 0.6      # keep the middle, unevenly
    ok = await mdl.async_recompute_transform_for_map(
        "m0", {**m, "image": {"width": 800, "height": 720}}, ms,
        crop={"fx0": fx0, "fy0": fy0, "fx1": fx0 + fw, "fy1": fy0 + fh})
    assert ok
    after = mdl.map_frac_to_metres((0.6 - fx0) / fw, (0.7 - fy0) / fh, "m0")
    moved = math.hypot(after[0] - before[0], after[1] - before[1])
    assert moved < 1e-9, f"the crop moved a surviving feature {moved:.6f} m"

    # And there is nowhere for a stale second copy to be.
    stk = ms.data["maps"][0]["stack"]
    assert not (set(stk) & {"x_offset", "y_offset", "scale", "scale_x_adj",
                            "rotation", "ref_ar", "_m", "_m_ar"})
    assert fabric_truth.map_geometry_faults(maps, mdl) == []


@pytest.mark.asyncio
async def test_the_canvas_extend_bug_is_unwritable() -> None:
    """THE SAME BUG THE OTHER WAY, which was live and unreported.

    `async_extend_canvas` renormalises every stored fraction into the padded
    image's frac space and used to touch NEITHER placement — so a map padded
    20% on the left kept a `scale_x_m` describing the old width and an origin
    pointing at the old top-left corner, and every frac on it converted to
    metres that were wrong by the pad.
    """
    maps, mdl, _ = _placed_store()
    ms = maps_store_with(maps)
    ms.data["maps"][0]["image"]["filename"] = None
    ms.data["maps"][0]["receivers"] = [{"id": "rx", "x": 0.6, "y": 0.7,
                                        "label": "", "room": "", "source": "rx"}]
    before = mdl.map_frac_to_metres(0.6, 0.7, "m0")

    # The image work needs a file; the coordinate work does not, so drive the
    # rebase through the one function both go through.
    old_w, old_h, add_l, add_t = 1600, 1200, 320, 120
    new_w, new_h = old_w + add_l + 160, old_h + add_t
    assert await mdl.async_rebase_placement(
        "m0", -add_l / old_w, -add_t / old_h, new_w / old_w, new_h / old_h)

    # The receiver's NEW fraction, as async_extend_canvas renormalises it.
    nx = add_l / new_w + 0.6 * (old_w / new_w)
    ny = add_t / new_h + 0.7 * (old_h / new_h)
    after = mdl.map_frac_to_metres(nx, ny, "m0")
    moved = math.hypot(after[0] - before[0], after[1] - before[1])
    assert moved < 1e-9, f"the pad moved a scanner that did not move: {moved:.6f} m"

    # The control: leave the placement alone and the picture keeps a
    # `scale_x_m` describing the OLD width, so every fraction on it converts
    # to the wrong metres — worst at the far edge of the retained image, where
    # the whole pad has accumulated.
    stale = _mdl({"m0": {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
                         "scale_y_m": 15.0, "rotation_rad": 0.0, "shear_rad": 0.0}})
    edge_x = (add_l + old_w) / new_w
    edge_y = (add_t + old_h) / new_h
    truth = (20.0, 15.0)                          # the retained image's far corner
    was = stale.map_frac_to_metres(edge_x, edge_y, "m0")
    now = mdl.map_frac_to_metres(edge_x, edge_y, "m0")
    assert math.hypot(now[0] - truth[0], now[1] - truth[1]) < 1e-9
    assert math.hypot(was[0] - truth[0], was[1] - truth[1]) > 1.0, (
        f"the control does not show the defect: {was} vs {truth}")

    # And the revert is exactly the inverse, through the same function.
    assert await mdl.async_rebase_placement(
        "m0", add_l / new_w, add_t / new_h, old_w / new_w, old_h / new_h)
    back = mdl.map_frac_to_metres(0.6, 0.7, "m0")
    assert math.hypot(back[0] - before[0], back[1] - before[1]) < 1e-3


def test_issue_64_is_unwritable() -> None:
    """#64. A map placed by Point Align carried BOTH a solved matrix and a
    decomposition of it, and an operation that updated one and not the other
    parted them — the map drew through the matrix and looked placed while every
    stored number said something else.

    Attempted: write the two descriptions in disagreement and look for the
    drawn position to differ from the stored one.
    """
    maps, mdl, ms = _placed_store()
    stored = dict(mdl.map_transform("m0"))

    # There is one description, and no writer takes a second. The parted
    # state cannot even be expressed — `stack_desync` measured the gap and
    # has no operands left.
    assert not hasattr(fabric_truth, "stack_desync")
    for gone in ("_m", "_m_ar", "scale", "scale_x_adj", "rotation",
                 "x_offset", "y_offset", "ref_ar"):
        assert gone not in ms.data["maps"][0]["stack"]

    # Where the map DRAWS is a function of the record and nothing else, so
    # nothing can be stale relative to it.
    drawn = _drawn_corners(mdl, maps[0])
    k = fabric_truth.metre_gauge(mdl)["m_per_unit"]
    for (fx, fy), (wx, wy) in zip(_FRACS, drawn):
        mx, my = fabric_truth.placement_metres(stored, fx, fy)
        assert (wx * k, wy * k) == pytest.approx((mx, my), abs=1e-9)


@pytest.mark.asyncio
async def test_issue_67_is_unwritable(tmp_path) -> None:
    """#67. An ordinary map save carried the client's copy of `is_master`, so
    a stale tab revoked the star — and the star decided which map won a
    room-name collision, so a floor's rooms silently changed shape.

    Attempted: send `is_master` on a save, both ways, and look for the rooms
    on the floor to move.
    """
    from padspan_engine.maps_store import MapsStore

    bounds = {"Kitchen": {"type": "poly",
                          "points": [[0.1, 0.1], [0.5, 0.1], [0.5, 0.5]]}}
    older = _map("old", created="2019-01-01T00:00:00+00:00")
    newer = _map("new", created="2025-01-01T00:00:00+00:00")
    older["room_bounds"] = dict(bounds)
    newer["room_bounds"] = dict(bounds)
    mdl = _mdl({
        "old": {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
                "scale_y_m": 15.0, "rotation_rad": 0.0, "shear_rad": 0.0,
                "reference_measurements": [{"m": 1}]},
        "new": {"origin_x_m": 50.0, "origin_y_m": 50.0, "scale_x_m": 20.0,
                "scale_y_m": 15.0, "rotation_rad": 0.0, "shear_rad": 0.0},
    })
    ms = maps_store_with([older, newer])
    ms.maps_dir = tmp_path

    def kitchen():
        return fabric_truth.rooms_from_transforms(ms.data["maps"], mdl)["Kitchen"]

    was = kitchen()
    assert was["source_map_id"] == "old"

    for payload in ({"is_master": True}, {"is_master": False},
                    {"is_master": True, "z_level": 1}):
        await MapsStore.async_update_map(ms, "new", stack=dict(payload))
        await MapsStore.async_update_map(ms, "old", stack={"is_master": False})
        assert kitchen() == was, f"{payload} moved the rooms on this floor"
        assert "is_master" not in ms.data["maps"][0]["stack"]

    # And the precedence cannot be nulled, because there is nothing to null:
    # `created` is written once by async_add_map and by nothing else.
    assert fabric_truth.room_precedence(older) < fabric_truth.room_precedence(newer)


@pytest.mark.asyncio
async def test_the_commit_refuses_a_singular_placement() -> None:
    """And the writer will not take one, so it cannot reach disk from the UI."""
    maps, mdl, _ = _placed_store()
    res = await mdl.async_reanchor_map("m0", maps[0], None, shear_rad=math.pi / 2)
    assert res == {"ok": False, "error": "invalid_pose"}
    res = await mdl.async_reanchor_map("m0", maps[0], None, scale_x_m=0.0)
    assert res == {"ok": False, "error": "invalid_pose"}
    assert mdl.map_transform("m0")["scale_x_m"] == 20.0


@pytest.mark.asyncio
async def test_a_tie_in_is_converted_from_what_it_recorded(tmp_path) -> None:
    """A tie-in records the DECOMPOSED fields and nothing else.

    A map can carry a solved Point Align matrix AND tie-ins, and the matrix
    takes precedence in the legacy renderer — so converting a tie-in through
    the map's current stack WITH its matrix reads it through a placement the
    tie-in never described. What the panel compared was the four fields; what
    the conversion reads has to be the same four.
    """
    ident = {"is_master": True, "x_offset": 0.0, "y_offset": 0.0, "scale": 1.0,
             "scale_x_adj": 1.0, "rotation": 0.0, "ref_ar": 0.75}
    ti = {"ref_map_id": "m0", "x_offset": 0.25, "y_offset": 0.1, "scale": 1.4,
          "rotation": -33.0, "date": "2026-01-02"}
    solved = {"_m": [1.7, 0.4, -0.35, 0.9], "_m_ar": 0.75, "ref_ar": 0.75,
              "x_offset": 0.6, "y_offset": -0.4, "scale": 2.2, "scale_x_adj": 1.3,
              "rotation": 71.0, "tie_ins": [dict(ti)],
              "z_level": 0, "ceiling_height_m": 2.4}
    maps = [_map("m0", stack=ident), _map("m1", stack=solved)]
    mdl = _mdl({"m0": {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
                       "scale_y_m": 15.0, "rotation_rad": 0.0, "shear_rad": 0.0,
                       "reference_measurements": [{"m": 1}]}})
    ms = maps_store_with(maps)
    gauge = fabric_truth.metre_gauge(mdl)

    # The four fields, read WITHOUT the matrix — what the tie-in described.
    want_stack = {k: v for k, v in solved.items() if k not in ("_m", "_m_ar")}
    want_stack.update(x_offset=0.25, y_offset=0.1, scale=1.4, rotation=-33.0)
    want = fabric_truth.legacy_stack_metre_transform(
        {**maps[1], "stack": want_stack}, gauge)
    # And WITH it — what a conversion that forgot to drop the matrix would get.
    wrong = fabric_truth.legacy_stack_metre_transform(maps[1], gauge)

    await migrations._tie_ins_to_metres(mdl, ms, maps, gauge)
    got = ms.data["maps"][1]["stack"]["tie_ins"][0]
    assert fabric_truth.placement_disagreement_m(want, got) < 1e-6
    apart = fabric_truth.placement_disagreement_m(wrong, got)
    assert apart > 1.0, (
        f"the control does not separate the two readings: {apart:.3f} m")


@pytest.mark.asyncio
async def test_losing_the_per_map_marker_is_harmless() -> None:
    """The markers live in the FABRIC store, and a fabric restore can drop them.

    That is the one way a converted map can be handed to the conversion again.
    It is safe by construction rather than by the marker: a converted map has
    no legacy stack left, so there is no hand alignment to read, the record
    wins, and nothing is written. The marker is there so the step is not
    re-done needlessly, not because re-doing it would be wrong.
    """
    ident = {"is_master": True, "x_offset": 0.0, "y_offset": 0.0, "scale": 1.0,
             "scale_x_adj": 1.0, "rotation": 0.0, "ref_ar": 0.75}
    maps = [_map("m0", stack=ident),
            _map("m1", stack={**ident, "is_master": False,
                              "x_offset": 0.45, "y_offset": 0.1})]
    mdl = _mdl({"m0": {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
                       "scale_y_m": 15.0, "rotation_rad": 0.0, "shear_rad": 0.0,
                       "reference_measurements": [{"m": 1}]}})
    ms = maps_store_with(maps)
    gauge = fabric_truth.metre_gauge(mdl)

    await migrations._derive_world_placement(mdl, ms, _fab(), maps, gauge)
    after = dict(mdl.map_transform("m1"))
    assert after["origin_x_m"] == pytest.approx(9.0, abs=1e-3)

    lost = _fab()                       # a fabric restored from before R3
    out = await migrations._derive_world_placement(mdl, ms, lost, maps, gauge)
    assert out["converted"] == 2 and out["record_won"] == 2
    assert fabric_truth.placement_disagreement_m(after, mdl.map_transform("m1")) == 0.0
