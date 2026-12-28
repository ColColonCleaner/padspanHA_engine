"""Carry-along (plan_carry.py, 2026-11-16): what was placed on a floor plan, moved with it when the plan is.

A plan's place in the house is corrected now and then, and everything put on it is stored in metres, so it stays where
the plan used to be (the owner's basement, 2026-11: two receivers 1.1 m off and four devices outside their room, put
right by hand). The rules: where a plan stood is noted the first time it is moved and never on its first placing; the
list says what would move and moves nothing; only the kinds asked for move, each to the same spot on the picture, after
a backup; a dismissal forgets it; nothing of a calibration point but its place changes. No real house data.

The rules of carry-along are the engine's, and their cases are in tests/engine/test_plan_carry_engine.py. This file
keeps the bridge's cases: the access rule and the registration of the commands. Its house (`_house`, `_POSE`,
`_second_plan`) stays for tests/test_scan_correct.py.

The case of the fit command of the maps is in tests/engine/test_ws_maps_fit_suggest.py, because the command
maps_fit_suggest is the engine's.
"""
from __future__ import annotations

from custom_components.padspan_ha import plan_carry as C
from custom_components.padspan_ha import ws_maps as WM
from custom_components.padspan_ha.const import DATA_FABRIC, DOMAIN
from tests.test_fabric_store import _make_fabric
from tests.test_house3d_edit import disk  # noqa: F401
from tests.test_house3d_store import _run
from tests.test_plan_build import _call
from tests.test_plan_build_scale import _setup

_ACROSS = {"p1": [0.1, 0.5], "p2": [0.6, 0.5], "text": "5 m"}       # the 1000 x 800 plan "n1": 10 m across, 8 m down


def _house(monkeypatch, tmp_path, disk):  # noqa: F811
    h, conn, mdl, ms, cal = _setup(monkeypatch, tmp_path, disk)
    out = _call(WM.ws_maps_scale_measure, h, conn, map_id="n1", measures=[dict(_ACROSS)], save=True)
    assert out["ok"] is True and (out["scale_x_m"], out["scale_y_m"]) == (10.0, 8.0)
    fab = _make_fabric()                                    # the house's metres, in the real store (the fixture's is read-only)
    mdl.fabric = fab
    h.data[DOMAIN][DATA_FABRIC] = fab
    m = ms.get_map("n1")
    # On the plan: a room traced on it, a receiver pinned on it; in that room a light; elsewhere a light and a receiver.
    m["room_bounds"] = {"Kitchen": {"type": "poly", "points": [[0.1, 0.125], [0.5, 0.125], [0.5, 0.5], [0.1, 0.5]]}}
    m["receivers"] = [{"id": "r1", "source": "AA:BB", "x": 0.2, "y": 0.25, "room": "Kitchen"}]
    _run(fab.async_correct_room("main", "Kitchen", {"type": "poly", "points_m": [[1, 1], [5, 1], [5, 4], [1, 4]]}))
    _run(fab.async_correct_room("main", "Hall", {"type": "poly", "points_m": [[6, 1], [9, 1], [9, 7], [6, 7]]}))
    _run(mdl.async_set_scanner_position_m("AA:BB", 2.0, 2.0, 2.2, "main"))
    _run(mdl.async_set_scanner_position_m("CC:DD", 8.0, 6.0, 2.4, "main"))            # not pinned on this plan
    _run(mdl.async_set_light_position_m("light.kitchen", 3.0, 3.0, "main", label="Kitchen light"))
    _run(mdl.async_set_light_position_m("light.hall", 8.0, 2.0, "main"))               # in a room not traced on this plan
    _run(mdl.async_set_rf_barrier_m({"name": "Kitchen north", "floor_id": "main", "points_m": [[1, 1], [5, 1]], "attenuation_dbm": 6}))
    _run(mdl.async_set_rf_barrier_m({"name": "Hall wall", "floor_id": "main", "points_m": [[6, 1], [6, 7]], "attenuation_dbm": 6}))
    _run(mdl.async_set_beacon_position_m("bk", 2.0, 3.5, "main", room="Kitchen", kind="tag", label="Fridge tag"))
    _run(mdl.async_set_beacon_position_m("bh", 8.0, 5.0, "main", room="Hall"))
    for pid, label, x, y, mid in (("cp_a", "Phone", 2.0, 3.0, "n1"), ("cp_b", "[auto] tag", 4.0, 2.0, "n1"), ("cp_c", "Phone", 7.0, 5.0, "other")):
        cal.data.setdefault("points", []).append({"id": pid, "label": label, "room": "Kitchen", "map_id": mid, "floor_id": "main",
                                                  "x_m": x, "y_m": y, "x_frac": x / 10, "y_frac": y / 8, "scanner_readings": {"AA:BB": -60},
                                                  "collected_at": "2026-01-01T00:00:00+00:00"})
    C.attach(h)                                             # as websocket registration does
    return h, conn, mdl, ms, cal


# The plan moved a metre east and made a fifth wider: a spot at fraction f of its width goes from 10 f to 1 + 12 f.
_POSE = {"origin_x_m": 1.0, "origin_y_m": 0.0, "scale_x_m": 12.0, "scale_y_m": 8.0}


def _second_plan(mdl, ms) -> None:
    """The floor's other plan, g1, over the hall's half of the house only (x 5.5 to 10 m), the hall traced on it; and on
    n1's picture two receivers in no room: one where g1 doesn't reach, one where it does."""
    g1 = ms.get_map("g1")
    g1["floor_id"] = "main"
    g1["room_bounds"] = {"Hall": {"type": "poly", "points": [[0.111, 0.125], [0.778, 0.125], [0.778, 0.875], [0.111, 0.875]]}}
    mdl.data["map_transforms"]["g1"] = {**mdl.data["map_transforms"]["g1"], "floor_id": "main", "origin_x_m": 5.5, "scale_x_m": 4.5}
    _run(mdl.async_set_scanner_position_m("EE:FF", 0.5, 7.0, 2.4, "main"))
    _run(mdl.async_set_scanner_position_m("GG:HH", 9.5, 0.5, 2.4, "main"))
    _run(mdl.async_rederive_map_fracs("n1", ms.get_map("n1")))
    assert sorted(r["source"] for r in ms.get_map("n1")["receivers"]) == ["AA:BB", "CC:DD", "EE:FF", "GG:HH"], "as a house has it: all pinned on n1"


def test_the_commands_are_an_administrators_and_registered():
    from custom_components.padspan_ha import websocket as W
    src = (W.__file__ and open(W.__file__, encoding="utf-8").read()) or ""
    assert "from .plan_carry import WS_COMMANDS as _plan_carry_commands" in src
    assert C.WS_COMMANDS == (C.ws_plan_carry_list, C.ws_plan_carry_apply, C.ws_plan_carry_dismiss)
    assert DOMAIN and C.KINDS == ("rooms", "receivers", "points", "devices", "walls", "beacons", "zones")
