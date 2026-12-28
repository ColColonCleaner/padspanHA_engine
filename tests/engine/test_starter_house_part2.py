"""Start with a rough house from your Home Assistant rooms (starter_house.py, ws_maps.ws_maps_starter_house).

The owner's gap pick 1 (2026-11-23): with no drawing, one box room per Home Assistant area, laid out per floor, named
as its area, sized by a guess from its devices, on a blank floor marked as a rough start. The layout is pure and tested
as such; the command runs in the REAL maps, model, fabric and calibration stores, on disk, with a synthetic house (no
real house's areas or plans are in the repo). Never calibration; never a room or a plan that is already there; a second
press makes nothing.
"""
from __future__ import annotations

import pytest
from padspan_engine import starter_house as S

FLOORS = [{"id": "ground", "name": "Ground floor", "level": 0}, {"id": "upper", "name": "Upstairs", "level": 1},
          {"id": "__outside__", "name": "Outside", "level": None}]
AREAS = [{"id": "a_k", "name": "Kitchen", "floor_id": "ground"}, {"id": "a_l", "name": "Living room", "floor_id": "ground"},
         {"id": "a_h", "name": "Hall", "floor_id": "ground"}, {"id": "a_b", "name": "Bedroom", "floor_id": "upper"},
         {"id": "a_t", "name": "Bathroom", "floor_id": "upper"}, {"id": "a_g", "name": "Garage", "floor_id": None},
         {"id": "a_y", "name": "Yard", "floor_id": "__outside__"}]
DEVICES = {"a_k": 9, "a_l": 30, "a_h": 1}


def _boxes(p):
    return {r["name"]: r for f in p["floors"] for r in f["rooms"]}


def _overlap(a, b) -> bool:
    (ax0, ay0), (ax1, ay1) = a[0], a[2]
    (bx0, by0), (bx1, by1) = b[0], b[2]
    return ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1


# ═══ the layout (pure) ═══════════════════════════════════════════════════════

def test_a_box_is_sized_from_its_devices_and_capped():
    assert S.box_side_m(0) == S.box_side_m(4) == 3.5
    assert S.box_side_m(5) == 3.75 and S.box_side_m(8) == 4.5
    assert S.box_side_m(14) == S.box_side_m(200) == S.BOX_MAX_M == 6.0
    assert S.box_side_m(None) == 3.5 and S.box_side_m(-3) == 3.5


def test_boxes_are_packed_in_rows_apart_inside_the_floor():
    sides = {f"Room {i:02d}": S.box_side_m(i) for i in range(23)}
    boxes, across, down = S.pack(sides)
    assert set(boxes) == set(sides)
    names = list(boxes)
    for i, a in enumerate(names):
        pts = boxes[a]
        assert len(pts) == 4 and pts[2][0] - pts[0][0] == pytest.approx(sides[a]) and pts[2][1] - pts[0][1] == pytest.approx(sides[a])
        assert pts[0][0] >= S.EDGE_M - 1e-9 and pts[0][1] >= S.EDGE_M - 1e-9
        assert pts[2][0] <= across - S.EDGE_M + 1e-9 and pts[2][1] <= down - S.EDGE_M + 1e-9
        for b in names[i + 1:]:
            q = boxes[b]
            assert not _overlap(pts, q), (a, b)
            # Half a metre apart at least, one way or the other.
            gap = max(q[0][0] - pts[2][0], pts[0][0] - q[2][0], q[0][1] - pts[2][1], pts[0][1] - q[2][1])
            assert gap >= S.GAP_M - 1e-9, (a, b, gap)
    assert 1.0 <= across / down <= 2.5, "a floor a little wider than deep, not one long row"
    assert S.pack({}) == ({}, 0.0, 0.0)
    one, w, h = S.pack({"Only": 3.5})
    assert one["Only"][0] == [1.0, 1.0] and (w, h) == (5.5, 5.5)


def test_one_box_per_area_on_its_floor_named_as_the_area():
    p = S.plan(FLOORS, AREAS, DEVICES, set(), set())
    assert [f["floor_id"] for f in p["floors"]] == ["ground", "upper"], "indoor floors only, in the house's order"
    by = {f["floor_id"]: {r["name"] for r in f["rooms"]} for f in p["floors"]}
    assert by == {"ground": {"Kitchen", "Living room", "Hall", "Garage"}, "upper": {"Bedroom", "Bathroom"}}
    b = _boxes(p)
    assert (b["Kitchen"]["devices"], b["Kitchen"]["side_m"]) == (9, 4.75) and b["Living room"]["side_m"] == 6.0 and b["Hall"]["side_m"] == 3.5
    assert p["skipped"] == [{"room": "Yard", "why": "outdoor", "floor_id": "__outside__"}]
    # Garage has no floor in Home Assistant: on the first floor made, and said so.
    assert p["no_floor"] == {"to": "ground", "rooms": ["Garage"]}
    assert p["choices"] == [["ground", "Ground floor"], ["upper", "Upstairs"]]
    # A floor called Garden is the outdoors too, whatever its id.
    g = S.plan([*FLOORS, {"id": "floor_9", "name": "Garden"}], [*AREAS, {"id": "a_s", "name": "Shed", "floor_id": "floor_9"}], {}, set(), set())
    assert {"room": "Shed", "why": "outdoor", "floor_id": "floor_9"} in g["skipped"] and "floor_9" not in {f["floor_id"] for f in g["floors"]}
    for f in p["floors"]:
        pts = [r["points_m"] for r in f["rooms"]]
        assert all(not _overlap(a, c) for i, a in enumerate(pts) for c in pts[i + 1:])
        assert f["across_m"] >= max(q[2][0] for q in pts) + S.EDGE_M - 1e-9


def test_areas_with_no_floor_go_where_the_person_picks():
    p = S.plan(FLOORS, AREAS, {}, set(), set(), no_floor_to="upper")
    assert p["no_floor"] == {"to": "upper", "rooms": ["Garage"]} and "Garage" in {r["name"] for r in p["floors"][1]["rooms"]}
    # A floor that isn't offered (outdoors, unknown, taken): the default.
    for bad in ("__outside__", "nowhere"):
        assert S.plan(FLOORS, AREAS, {}, set(), set(), no_floor_to=bad)["no_floor"]["to"] == "ground"
    assert S.plan(FLOORS, AREAS, {}, {"ground"}, set())["no_floor"]["to"] == "upper", "the first floor being made"
    # A house with no floors in Home Assistant: everything on the main floor PadSpan has.
    main = S.plan([{"id": "main", "name": "Main Floor"}], [dict(a, floor_id=None) for a in AREAS[:3]], {}, set(), set())
    assert [f["floor_id"] for f in main["floors"]] == ["main"] and len(main["floors"][0]["rooms"]) == 3
    assert main["no_floor"]["rooms"] == ["Hall", "Kitchen", "Living room"]


def test_rooms_and_floors_that_exist_are_left_alone_and_listed():
    p = S.plan(FLOORS, AREAS, {}, {"upper"}, {"Kitchen"})
    assert [f["floor_id"] for f in p["floors"]] == ["ground"]
    assert {r["name"] for r in p["floors"][0]["rooms"]} == {"Living room", "Hall", "Garage"}
    why = {s["room"]: s["why"] for s in p["skipped"]}
    assert why == {"Kitchen": "drawn", "Bedroom": "floor_has_plan", "Bathroom": "floor_has_plan", "Yard": "outdoor"}
    assert set(why.values()) <= set(S.SKIPPED)
    # Every floor taken: nothing to make, every area said why.
    none = S.plan(FLOORS, AREAS, {}, {"ground", "upper"}, set())
    assert none["floors"] == [] and none["choices"] == [] and {s["room"] for s in none["skipped"]} == {a["name"] for a in AREAS}
    # One floor only: its areas, and those with no floor go on it unless the person picks another.
    one = S.plan(FLOORS, AREAS, {}, set(), set(), only="upper")
    assert [f["floor_id"] for f in one["floors"]] == ["upper"] and one["no_floor"] == {"to": "upper", "rooms": ["Garage"]} and one["skipped"] == []
    assert {r["name"] for r in one["floors"][0]["rooms"]} == {"Bedroom", "Bathroom", "Garage"}
    # A floor too big for a blank floor is left out, its rooms listed.
    big = S.plan(FLOORS, AREAS, {}, set(), set(), max_m=6.0)
    assert big["floors"] == [] and {s["why"] for s in big["skipped"]} == {"too_big", "outdoor"}
