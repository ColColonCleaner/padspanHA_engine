"""The words that a refused first scale of a plan says to a person (plan_ai_write.py, SCALE_WORDS).

The command maps_scale_measure (ws_maps.py) gives each refusal of the engine: its own check of the picture's size and
of the outdoors, and the two stops of plan_ai_write.scale_stops. Each case makes the house that brings the refusal,
runs the save, and reads the answer. The rules of the command itself are in tests/engine/test_ws_maps_scale_measure.py.
"""
from __future__ import annotations

import re

import pytest

from tests.engine.ws_maps_commands import SCALE_MEASURE, calibration, call, house, opened, place, put_map  # noqa: F401

# Names of the code that mean nothing to a person.
INSIDE_WORDS = re.compile(r"\b(anchor|refile|fabric|gauge|transform|placement|proposal)", re.I)
_PLAN = {"id": "n1", "name": "New plan", "floor_id": "main", "image": {"filename": "n1.png", "width": 1000, "height": 800}}


def _no_size(engine) -> None:
    put_map(engine, {**_PLAN, "image": {"filename": "n1.png"}})


def _outdoors(engine) -> None:
    put_map(engine, {**_PLAN, "floor_id": "__outside__"})


def _has_a_scale(engine) -> None:
    put_map(engine, _PLAN)
    place(engine, "n1", {"scale_x_m": 10.0, "scale_y_m": 8.0, "floor_id": "main"})


def _has_a_calibration_spot(engine) -> None:
    put_map(engine, _PLAN)
    calibration(engine).data.setdefault("points", []).append({"id": "p1", "map_id": "n1", "x_m": 1.0, "y_m": 1.0})


@pytest.mark.parametrize(("make", "code", "says"), [
    (_no_size, "no_picture_size", "no size on record"),
    (_outdoors, "outdoor", "of the outdoors"),
    (_has_a_scale, "already_placed", "already has a scale"),
    (_has_a_calibration_spot, "points_on_plan", "Calibration spots are already saved"),
])
async def test_a_refused_scale_says_its_reason_and_where_to_measure_with_no_inside_word(house, make, code, says) -> None:  # noqa: F811
    make(house)
    out = await call(house, SCALE_MEASURE, map_id="n1", save=True,
                     measures=[{"p1": [0.1, 0.5], "p2": [0.6, 0.5], "text": "5 m"}])
    assert (out["ok"], out["code"]) == (False, code)
    assert says in out["message"] and "Mapping → Edit → Measure" in out["message"]
    assert not INSIDE_WORDS.search(out["message"])
