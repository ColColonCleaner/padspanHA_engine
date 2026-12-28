"""A plan's stretch learnt from several scanned rooms (scan_correct.py, "Several rooms"; the owner's pick by form,
2026-12-20: "Learn the stretch from several rooms").

One rectangle can't check its own stretch: two scales lay any rectangle on any rectangle at either quarter turn with no
error left. Where more than one scanned room bears on a plan, the plan's two scales come from them together. Held here:
two rooms that agree confirm the stretch; two that disagree are named, each with its own say, and one is left out only
by the owner's tick; the rooms of one scan lie one way round together, their layout saying which; a near-square room
takes the way an elongated one says, while two near-square rooms still ask; a later scan checks a correction already
made, the rooms together offered as a new one, through the same backup, carry-along, ledger and Undo; across and down
within 3 % together are one scale; a room alone is corrected as it always was.
A made-up house only: no real house data.

The correction is the engine's (scan_correct.py in the engine package), and the cases of this file are in
tests/engine/test_scan_correct_rooms.py. This file holds no test.
"""
from __future__ import annotations

import json
import math

import pytest

from custom_components.padspan_ha import fabric_truth as FT
from custom_components.padspan_ha import scan_correct as S
from tests.test_house3d_edit import _DOOR, disk  # noqa: F401  (the on-disk store fixture)
from tests.test_plan_build import _call
from tests.test_scan_correct import _apply, _everything, _house, _preview

_RECT = lambda a, b: [[0, 0], [a, 0], [a, b], [0, b]]  # noqa: E731


def _scan(ms, mdl, sid: str, name: str, rooms: list, created: str = "2026-12-19") -> None:
    """A room scan as ws_maps_scan_create stores it, of one room or several in one frame: rooms [(name, outline in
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


def _trace(ms, room: str, x0: float, y0: float, x1: float, y1: float, plan: str = "n1") -> None:
    ms.get_map(plan)["room_bounds"][room] = {"type": "poly", "points": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}


# n1 (1000 x 800 px) is given 10 x 8 m but truly is 8.5 x 6.4 (the kitchen, 3.4 x 2.4 m, is traced 4 x 3): its den,
# 3.0 x 2.0 m truly, traced from [0.55, 0.6].
_DEN = (0.55, 0.6, 0.55 + 3.0 / 8.5, 0.6 + 2.0 / 6.4)


def _two_rooms(monkeypatch, tmp_path, disk, den=(3.0, 2.0), kitchen=None):  # noqa: F811
    h, conn, mdl, ms, cal = _house(monkeypatch, tmp_path, disk, **({"scan": kitchen} if kitchen else {}))
    _trace(ms, "Den", *_DEN)
    _scan(ms, mdl, "s2", "Den scan", [("Den", _RECT(*den))])
    return h, conn, mdl, ms, cal


def _by(p: dict) -> dict:
    return {r["room"]: r for r in p["rooms_used"]}


_UNEVEN = {"scale_x_m": 11.4, "scale_y_m": 10.64}       # n1 truly 10 x 8 m: 14 % too big across, 33 % too big down
_K = (0.1, 0.125, 0.424, 0.5)                          # a near-square kitchen, 3.24 x 3.0 m truly


def _uneven(monkeypatch, tmp_path, disk, kitchen=(3.24, 3.0)):  # noqa: F811
    h, conn, mdl, ms, cal = _house(monkeypatch, tmp_path, disk, scan=_RECT(*kitchen))
    mdl.data["map_transforms"]["n1"].update(_UNEVEN)
    ms.get_map("n1")["room_bounds"]["Kitchen"]["points"] = [[_K[0], _K[1]], [_K[2], _K[1]], [_K[2], _K[3]], [_K[0], _K[3]]]
    return h, conn, mdl, ms, cal
