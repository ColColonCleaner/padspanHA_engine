# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The house and the helpers of the ported legacy cases of the correction of a plan from a room scan (scan_correct.py
in the engine package). This module holds no test.

A legacy case made the house of tests/test_plan_carry.py on stand-ins for Home Assistant's stores, called a websocket
handler with a connection, and read the stores. A ported case makes the engine's form of that house
(tests/engine/test_plan_carry_engine.py, `_house`) on a new engine's database in `tmp_path`, with each store that the
engine's start makes. The legacy house measured its plan "n1" with the legacy handler `ws_maps_scale_measure`, and the
engine's house gives "n1" the same placement with the model store's own writer of a measured placement. The house then
gets what the legacy `_house` of tests/test_scan_correct.py added: the room scan "s1", a robot's calibration point, a
light in no room, three sub-zones, two sofas and a door. A command runs through `commands.run`.

The automatic backup is the engine's request to the bridge, and the house's bridge answers it. A case that read the
legacy backup's content reads the placement of "n1" at the moment of the request (`backups_taken`). A robot's link
reaches the engine as the input `robots`. The usage report's count is the engine's count (report.py).
"""
from __future__ import annotations

import copy
import json
import math
from typing import Any

from padspan_engine import commands, inputs
from padspan_engine import house3d_store as H3
from padspan_engine import plan_carry as PC
from padspan_engine import subzones as SZ
from padspan_engine.const import DATA_FABRIC, DATA_HOUSE3D, DATA_SUBZONES, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract import messages

from tests.engine.test_house3d_edit import _DOOR
from tests.engine.test_house3d_pieces import _sofa
from tests.engine.test_plan_carry_engine import BACKUP_ID, opened  # noqa: F401  (the fixture of each database)
from tests.engine.test_plan_carry_engine import _house as _carry_house

PREVIEW = "padspan_ha/scan_correct_preview"
APPLY = "padspan_ha/scan_correct_apply"
UNDO = "padspan_ha/scan_correct_undo"
HIDE = "padspan_ha/scan_correct_hide_note"
SERVED = (PREVIEW, APPLY, UNDO, HIDE)

# The kitchen as it really is: 3.4 m by 2.4 m, with a bay on its long side pushed 0.4 m out along a metre of it.
BAY = [[0, 0], [3.4, 0], [3.4, 2.4], [2.2, 2.4], [2.2, 2.8], [1.2, 2.8], [1.2, 2.4], [0, 2.4]]
# The plan "n1" (1000 x 800 px, 10 x 8 m) has it traced 4 m by 3 m. Corrected, a spot at fraction f of the picture goes
# from (10 fx, 8 fy) to (0.45 + 8.5 fx, 0.5 + 6.4 fy).
to = lambda x, y: [round(0.45 + 0.85 * x, 3), round(0.5 + 0.8 * y, 3)]  # noqa: E731
ROBOT = "[robot] rr_1a2b3c Kitchen (tag 0.12 m above the floor)"
RECT = lambda a, b: [[0, 0], [a, 0], [a, b], [0, b]]  # noqa: E731


def scan_map(pts: list, name: str = "Kitchen scan", floor: str = "main", walls: list | None = None) -> tuple[dict, dict]:
    """A room scan as maps_scan_create stores it: the outline in fractions of its picture, the walls' ends (`walls`,
    else the outline's corners), its placement its size."""
    walls = walls or pts
    across, down = max(p[0] for p in walls), max(p[1] for p in walls)
    m = {"id": "s1", "name": name, "kind": "scan", "floor_id": floor, "image": {"filename": "room-scan.png", "width": 340, "height": 280},
         "updated": "2026-12-18", "room_bounds": {}, "receivers": [], "beacons": [], "lights": [],
         "scan": {"rooms": [{"name": "Kitchen", "points": [[round(x / across, 4), round(y / down, 4)] for x, y in pts]}],
                  "corners": [[round(x / across, 4), round(y / down, 4)] for x, y in walls]}}
    t = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": across, "scale_y_m": down, "rotation_rad": 0.0, "floor_id": floor,
         "origin_anchored": True}
    return m, t


async def house(opened: list, folder, scan: list = BAY) -> tuple[Engine, Any, Any, Any]:  # noqa: F811
    """The legacy `_house` of tests/test_scan_correct.py on the engine: carry-along's house, with a robot's point in
    the kitchen, sub-zones, a sofa and a door, a light in no room, and the scan."""
    engine, mdl, ms, cal = await _carry_house(opened, folder)
    ms.get_map("g1")["floor_id"] = "upper"         # the house's other plan of the main floor covers n1: nothing would stand free
    sm, st = scan_map(scan)
    ms.data["maps"].append(sm)
    mdl.data["map_transforms"]["s1"] = st
    # A robot's stop: where its own map, lined up with the house, says it stood (vacuum_use.stop_point).
    cal.data["points"].append({"id": "cp_r", "label": ROBOT, "room": "Kitchen", "map_id": "", "floor_id": "main", "x_m": 3.0, "y_m": 2.0,
                               "x_frac": 0.5, "y_frac": 0.5, "scanner_readings": {"AA:BB": -58}, "weight": 0.5,
                               "collected_at": "2026-12-01T00:00:00+00:00"})
    await mdl.async_set_light_position_m("light.porch", 0.5, 7.0, "main")          # on the picture, in no room
    zs = await SZ.async_get_store(engine)
    for z in ({"name": "Desk", "floor_id": "main", "points_m": [[2, 2], [3, 2], [3, 3]]},
              {"name": "Sink", "floor_id": "main", "type": "circle", "cx_m": 4.0, "cy_m": 3.0, "r_m": 0.5},
              {"name": "Bench", "floor_id": "main", "type": "circle", "cx_m": 8.0, "cy_m": 3.0, "r_m": 0.5}):
        await zs.async_put(None, z)
    h3 = await H3.async_get_store(engine)
    assert await h3.async_write({**h3.data, "pieces": {"fur_00000001": _sofa(id="fur_00000001", floor_id="main", x_m=2.5, y_m=2.5),
                                                      "fur_00000002": _sofa(id="fur_00000002", floor_id="main", x_m=7.5, y_m=4.0)},
                                 "openings": {"door_0a1b2c3d": {**_DOOR, "a_m": [1.0, 2.0], "b_m": [1.0, 2.9]}}})
    PC.attach(engine)
    return engine, mdl, ms, cal


def everything(engine: Engine, mdl, ms, cal) -> str:
    """Every store a correction writes, as text."""
    dom = engine.data[DOMAIN]
    return json.dumps({"model": mdl.data, "maps": ms.data, "cal": cal.data, "fabric": dom[DATA_FABRIC].data,
                       "zones": dom[DATA_SUBZONES].data, "h3": dom[DATA_HOUSE3D].data}, sort_keys=True, default=str)


async def call(engine: Engine, name: str, **data) -> dict[str, Any]:
    """The command's result, as the legacy `_call` gave the result that the connection sent."""
    reply = await commands.run(engine, name, data)
    assert reply.ok, f"{reply.code}: {reply.error}"
    return reply.result


async def preview(engine: Engine, **kw) -> dict[str, Any]:
    return await call(engine, PREVIEW, scan_id="s1", **kw)


async def apply(engine: Engine, **kw) -> dict[str, Any]:
    return await call(engine, APPLY, **{"scan_id": "s1", "map_id": "n1", "room": "Kitchen", **kw})


async def undo(engine: Engine, map_id: str = "n1") -> dict[str, Any]:
    return await call(engine, UNDO, map_id=map_id)


def backups(engine: Engine) -> list[dict]:
    """The data of each request `auto_backup` that the engine sent the bridge, in order."""
    return [request.data for request in engine.bridge.asked if request.type == "auto_backup"]


def backups_taken(engine: Engine, mdl) -> list[dict]:
    """From now on, the bridge answers each request for a backup with its id, and the list gets the placement of each
    map at the moment of the request: what the legacy case read in the backup's model store."""
    taken: list[dict] = []

    def _bridge(kind, data):
        taken.append(copy.deepcopy(mdl.data.get("map_transforms") or {}))
        return messages.Result(ok=True, result=BACKUP_ID)

    engine.bridge.handler = _bridge
    return taken


def robots(engine: Engine, *links: dict | None) -> None:
    """The input `robots` with one robot for each link, in order."""
    inputs.apply(engine, "robots", {"robots": [{"id": f"robot-{i + 1}", "link": link} for i, link in enumerate(links)]})


def near(P: list, Q: list, tol: float) -> bool:
    return len(P) == len(Q) and all(math.dist(a[:2], b[:2]) <= tol for a, b in zip(P, Q))


def xy(v: dict) -> list[float]:
    return [round(float(v["x_m"]), 3), round(float(v["y_m"]), 3)]


def trace(ms, room: str, x0: float, y0: float, x1: float, y1: float, plan: str = "n1") -> None:
    ms.get_map(plan)["room_bounds"][room] = {"type": "poly", "points": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}


def scan(ms, mdl, sid: str, name: str, rooms: list, created: str = "2026-12-19") -> None:
    """A room scan as maps_scan_create stores it, of one room or several in one frame: rooms [(name, outline in
    metres)], its picture its rooms' extent, not placed in the house."""
    across = max(p[0] for _, P in rooms for p in P)
    down = max(p[1] for _, P in rooms for p in P)
    fr = lambda P: [[round(x / across, 6), round(y / down, 6)] for x, y in P]  # noqa: E731
    ms.data["maps"].append({"id": sid, "name": name, "kind": "scan", "floor_id": "main", "created": created,
                            "image": {"filename": sid + ".png", "width": 400, "height": 300}, "room_bounds": {}, "receivers": [], "beacons": [],
                            "lights": [], "scan": {"rooms": [{"name": n, "points": fr(P)} for n, P in rooms],
                                                   "corners": fr([p for _, P in rooms for p in P])}})
    mdl.data["map_transforms"][sid] = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": across, "scale_y_m": down, "rotation_rad": 0.0,
                                       "floor_id": "main", "origin_anchored": True}


# n1 truly 10 x 8 m on a plan given 11.4 x 10.64: 14 % too big across, 33 % too big down; a near-square kitchen,
# 3.24 x 3.0 m truly, traced at K.
UNEVEN = {"scale_x_m": 11.4, "scale_y_m": 10.64}
K = (0.1, 0.125, 0.424, 0.5)


async def uneven(opened: list, folder, kitchen=(3.24, 3.0)):  # noqa: F811
    engine, mdl, ms, cal = await house(opened, folder, scan=RECT(*kitchen))
    mdl.data["map_transforms"]["n1"].update(UNEVEN)
    ms.get_map("n1")["room_bounds"]["Kitchen"]["points"] = [[K[0], K[1]], [K[2], K[1]], [K[2], K[3]], [K[0], K[3]]]
    return engine, mdl, ms, cal
