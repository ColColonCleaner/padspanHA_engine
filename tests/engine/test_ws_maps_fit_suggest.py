# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Where a plan would sit over the floor of the Reference plan: the command maps_fit_suggest in the engine
(ws_maps.py). It changes nothing.

The first case came from the legacy file tests/test_plan_carry.py. The legacy house measured its plan "n1" with the
command maps_scale_measure. Its port gives "n1" the same placement, 10 m by 8 m,
in the engine's model store, and it draws the floor below with the engine's fabric store, as the legacy case did.

The second case came from the legacy file tests/test_robot_link.py. Its synthetic rooms are the legacy
file's own (MAIN, BASEMENT), and it also runs the command on a floor that holds the plan's own rooms.

The other cases are new, and each docstring says so.
"""
from __future__ import annotations

import json

from padspan_engine import roomplan_import as RP

from tests.engine.ws_maps_commands import FIT, call, fabric, house, maps, model, opened, place, put_map  # noqa: F401

_N1 = {"id": "n1", "name": "New plan", "floor_id": "main", "image": {"filename": "n1.png", "width": 1000, "height": 800}}
_MEASURED = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0, "scale_y_m": 8.0, "rotation_rad": 0.0,
             "floor_id": "main"}


async def _house(engine) -> None:
    """The floor below: three rooms filling 9 x 7 m. The plan "n1" (10 x 8 m of picture) is of the floor above them,
    with three rooms traced on it."""
    put_map(engine, _N1)
    place(engine, "n1", _MEASURED)
    for name, pts in (("A", [[0, 0], [5, 0], [5, 3], [0, 3]]), ("B", [[5, 0], [9, 0], [9, 3], [5, 3]]),
                      ("Cc", [[0, 3], [9, 3], [9, 7], [0, 7]])):
        await fabric(engine).async_correct_room("below", name, {"type": "poly", "points_m": pts})
    put_map(engine, {"id": "ref", "name": "Below", "floor_id": "below", "image": {"width": 100, "height": 100},
                     "room_bounds": {}, "receivers": []})
    m = maps(engine).get_map("n1")
    f = lambda pts: {"type": "poly", "points": [[x / 10, y / 8] for x, y in pts]}  # noqa: E731
    m["room_bounds"] = {"X": f([[0.5, 0.5], [4, 0.5], [4, 7.5], [0.5, 7.5]]), "Y": f([[4, 0.5], [9.5, 0.5], [9.5, 4], [4, 4]]),
                        "Z": f([[4, 4], [9.5, 4], [9.5, 7.5], [4, 7.5]])}


# ═══ tests/test_plan_carry.py ════════════════════════════════════════════════

async def test_suggest_a_fit_answers_through_its_command(house) -> None:
    """Port of tests/test_plan_carry.py::test_suggest_a_fit_answers_through_its_command. 0.38.256 shipped this command
    answering "no fit" always (a name it never imported, swallowed): held end to end."""
    await _house(house)
    out = await call(house, FIT, map_id="n1", ref_map_id="ref")
    assert out["fit"] and set(out["fit"]) == {"origin_x_m", "origin_y_m", "rotation_rad", "score"}, out
    assert abs(out["fit"]["origin_x_m"] + 0.5) <= 0.3 and abs(out["fit"]["origin_y_m"] + 0.5) <= 0.3 and out["fit"]["rotation_rad"] == 0, out
    assert await call(house, FIT, map_id="n1", ref_map_id="nope") == {"fit": None}


# ═══ tests/test_robot_link.py ════════════════════════════════════════════════

MAIN = {"Living": [[0, 0], [6, 0], [6, 5], [0, 5]],
        "Kitchen": [[6, 0], [9.5, 0], [9.5, 3], [6, 3]],
        "Bedroom": [[6, 4.2], [9.5, 4.2], [9.5, 8], [6, 8]],
        "Bath": [[3.5, 5], [6, 5], [6, 7], [3.5, 7]],
        "Office": [[9.5, 0], [12, 0], [12, 2.5], [9.5, 2.5]],
        "Garage": [[0, 5], [3.5, 5], [3.5, 9], [0, 9]]}
BASEMENT = {"Rec": [[0, 0], [9, 0], [9, 6], [0, 6]], "Storage": [[9, 0], [12, 0], [12, 3], [9, 3]],
            "Laundry": [[0, 6], [4, 6], [4, 9], [0, 9]], "Utility": [[9, 3], [12, 3], [12, 6], [9, 6]]}


def _rooms_flat() -> dict:
    out = {n: {"type": "poly", "floor_id": "main", "points_m": p} for n, p in MAIN.items()}
    out.update({n: {"type": "poly", "floor_id": "basement", "points_m": p} for n, p in BASEMENT.items()})
    return out


async def test_floor_rooms_m_is_the_expression_suggest_a_fit_had(house) -> None:
    """Port of tests/test_robot_link.py::test_floor_rooms_m_is_the_expression_suggest_a_fit_had. The command leaves
    out each room of the floor that is traced on the plan itself: a floor that holds only those rooms gives no fit,
    and the same rooms under other names give one."""
    flat = {**_rooms_flat(), "Hall": {"type": "poly", "points_m": [[0, 0, 1], [1, 0, 1], [1, 1, 1]]},     # no floor: main
            "Round": {"type": "circle", "floor_id": "main", "cx_m": 1, "cy_m": 1, "r_m": 1}, "Bad": "x"}
    for floor in ("main", "basement", "upper"):
        for skip in ((), {"Living", "Hall"}):
            old = {n: [p[:2] for p in (g.get("points_m") or [])] for n, g in flat.items()
                   if isinstance(g, dict) and str(g.get("floor_id") or "main") == floor and n not in skip}
            assert RP.floor_rooms_m(flat, floor, skip=skip) == old
    put_map(house, _N1)
    place(house, "n1", _MEASURED)
    for floor in ("own", "other"):
        put_map(house, {"id": f"ref_{floor}", "name": floor, "floor_id": floor, "image": {"width": 100, "height": 100}})
    traced = {"X": [[0.5, 0.5], [4, 0.5], [4, 7.5], [0.5, 7.5]], "Y": [[4, 0.5], [9.5, 0.5], [9.5, 4], [4, 4]],
              "Z": [[4, 4], [9.5, 4], [9.5, 7.5], [4, 7.5]]}
    for name, pts in traced.items():
        await fabric(house).async_correct_room("own", name, {"type": "poly", "points_m": pts})
        await fabric(house).async_correct_room("other", f"{name} below", {"type": "poly", "points_m": pts})
    maps(house).get_map("n1")["room_bounds"] = {n: {"type": "poly", "points": [[x / 10, y / 8] for x, y in pts]}
                                                for n, pts in traced.items()}
    assert (await call(house, FIT, map_id="n1", ref_map_id="ref_other"))["fit"]
    assert await call(house, FIT, map_id="n1", ref_map_id="ref_own") == {"fit": None}


# ═══ new cases ═══════════════════════════════════════════════════════════════

async def test_a_plan_with_no_scale_gets_no_fit_and_nothing_is_written(house, monkeypatch) -> None:
    """New. A plan with no placement, or with a scale of zero, gets no suggestion and never reaches the fit, and the
    fit writes no store."""
    await _house(house)
    before = json.dumps([model(house).data, maps(house).data], sort_keys=True, default=str)
    assert (await call(house, FIT, map_id="n1", ref_map_id="ref"))["fit"]
    assert json.dumps([model(house).data, maps(house).data], sort_keys=True, default=str) == before
    fitted: list[dict] = []
    monkeypatch.setattr(RP, "fit_to_floor", lambda mine, rooms: fitted.append(mine))
    place(house, "n1", {**_MEASURED, "scale_x_m": 0.0})
    assert await call(house, FIT, map_id="n1", ref_map_id="ref") == {"fit": None}
    model(house).data["map_transforms"].pop("n1")
    assert await call(house, FIT, map_id="n1", ref_map_id="ref") == {"fit": None}
    assert fitted == []
