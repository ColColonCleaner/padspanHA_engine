# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The hand measurement of "Set this plan's scale now": the command maps_scale_measure in the engine (ws_maps.py), and
the pure rules of plan_ai_write.py that it reads.

The cases came from the legacy files tests/test_scale_nudge.py and tests/test_units_feet.py. The legacy house was the
synthetic house of tests/test_plan_build_scale.py, with the 1000 by 800 plan "n1" on the floor "main", waiting on its
scale and never measured. Each port puts that plan into the engine's real maps store with `put_map`, because no rule
of the command reads the rest of that house. A legacy case saw no disk write. A port sees no store save (`saves`).

The case of the one module that the plan AI writes through is new. It holds the rule of
tests/test_plan_ai_commit.py::test_the_plan_ais_one_writer_is_one_module on the engine's ws_maps.py.
"""
from __future__ import annotations

import base64
import copy
import json
import re
from pathlib import Path

import pytest

from padspan_engine import commands
from padspan_engine import maps_store as MS
from padspan_engine import plan_ai_write as C
from padspan_engine import ws_fabric as F
from padspan_engine.const import DATA_SETTINGS, DOMAIN

from tests.engine.ws_maps_commands import (SCALE_MEASURE, UPLOAD, calibration, call, house, maps, model,  # noqa: F401
                                           opened, put_map, saves)

_PKG = Path(__file__).resolve().parents[2] / "custom_components" / "padspan_ha" / "engine" / "padspan_engine"
_N1 = {"id": "n1", "name": "New plan", "floor_id": "main", "image": {"filename": "n1.png", "width": 1000, "height": 800},
       "scale_nudge": True}
# On the 1000 x 800 plan "n1": half its width is five metres (100 px/m), and half its height is four.
_ACROSS = {"p1": [0.1, 0.5], "p2": [0.6, 0.5], "text": "5 m"}
_DOWN = {"p1": [0.5, 0.1], "p2": [0.5, 0.6], "text": "4 m"}
_DOWN_OFF = {"p1": [0.5, 0.1], "p2": [0.5, 0.6], "text": "5 m"}     # the same 400 px called 5 m: 20 % apart
# Half the 1000 px picture's width: 5 m, typed as 16.4042 (feet) with the switch on, as 5 with it off.
_ENDS = {"p1": [0.1, 0.5], "p2": [0.6, 0.5]}


def _plan(engine) -> None:
    put_map(engine, _N1)


def _feet(engine, on: bool) -> None:
    engine.data[DOMAIN][DATA_SETTINGS].data["units_feet"] = on


def _stores(engine) -> str:
    return json.dumps([model(engine).data, maps(engine).data, calibration(engine).data], sort_keys=True)


async def test_the_preview_reads_the_lengths_and_writes_nothing(house, monkeypatch) -> None:
    """Port of tests/test_scale_nudge.py::test_the_preview_reads_the_lengths_and_writes_nothing."""
    _plan(house)
    before, written = _stores(house), saves(monkeypatch)
    out = await call(house, SCALE_MEASURE, map_id="n1", measures=[{"text": "12"}])
    assert out["metres"] == [12.0] and out["assumed"] == ["metres"] and "across_m" not in out
    out = await call(house, SCALE_MEASURE, map_id="n1", measures=[dict(_ACROSS)])
    assert out["across_m"] == 10.0 and out["down_m"] == 8.0 and out["odd"] is False and "differ_pct" not in out
    out = await call(house, SCALE_MEASURE, map_id="n1", measures=[dict(_ACROSS), dict(_DOWN)])
    assert out["differ_pct"] == 0.0 and out["across_m"] == 10.0
    out = await call(house, SCALE_MEASURE, map_id="n1", measures=[dict(_ACROSS), dict(_DOWN_OFF)])
    assert out["differ_pct"] == 22.2                                 # 100 and 80 px/m: 20 / 90
    out = await call(house, SCALE_MEASURE, map_id="n1", measures=[{"text": "lots"}])
    assert out["invalid"].startswith("Type a length")
    assert _stores(house) == before and written == []


async def test_the_save_is_measures_own_write_a_hand_measurement(house, monkeypatch) -> None:
    """Port of tests/test_scale_nudge.py::test_the_save_is_measures_own_write_a_hand_measurement."""
    _plan(house)
    sent, real = [], F.async_write_measured_transform

    async def spy(engine, map_id, transform):
        sent.append((map_id, copy.deepcopy(transform)))
        return await real(engine, map_id, transform)
    monkeypatch.setattr(F, "async_write_measured_transform", spy)
    out = await call(house, SCALE_MEASURE, map_id="n1", measures=[dict(_ACROSS), dict(_DOWN)], save=True)
    assert out == {"ok": True, "map_id": "n1", "scale_x_m": 10.0, "scale_y_m": 8.0, "lengths": 2}
    (mid, t), = sent
    refs = t["reference_measurements"]
    # Measure's payload: the size, the plan's own floor, both lengths averaged, and no helper source on them.
    assert mid == "n1" and t["scale_x_m"] == 10.0 and t["scale_y_m"] == 8.0 and t["floor_id"] == "main" and len(refs) == 2
    assert all("source" not in r for r in refs) and [r["distance_m"] for r in refs] == [5.0, 4.0]
    stored = model(house).map_transform("n1")["reference_measurements"]
    assert all(r.get("source") not in F.HELPER_SCALE_SOURCES for r in stored)
    assert "scale_nudge" not in maps(house).get_map("n1")              # Save ended the nudge


async def test_a_save_that_cant_go_writes_nothing(house) -> None:
    """Port of tests/test_scale_nudge.py::test_a_save_that_cant_go_writes_nothing."""
    _plan(house)
    before = _stores(house)
    out = await call(house, SCALE_MEASURE, map_id="n1", measures=[{"p1": [0.1, 0.5], "p2": [0.6, 0.5], "text": "lots"}],
                     save=True)
    assert out["ok"] is False and out["code"] == "invalid" and _stores(house) == before
    out = await call(house, SCALE_MEASURE, map_id="gone", measures=[dict(_ACROSS)], save=True)
    assert out["error"] == "not_found"


async def test_a_plan_with_no_picture_size_is_said_and_nothing_is_written(house) -> None:
    """New. A save on a plan whose picture has no size answers no_picture_size in plain words."""
    put_map(house, {**_N1, "image": {"filename": "n1.png"}})
    before = _stores(house)
    out = await call(house, SCALE_MEASURE, map_id="n1", measures=[dict(_ACROSS)], save=True)
    assert out == {"ok": False, "code": "no_picture_size", "message": C.SCALE_WORDS["no_picture_size"]}
    assert _stores(house) == before


async def test_the_first_scale_command_refuses_a_measured_an_outdoor_or_a_calibrated_plan(house) -> None:
    """Port of tests/test_scale_nudge.py::test_the_first_scale_command_refuses_a_measured_an_outdoor_or_a_calibrated_plan."""
    _plan(house)
    mdl, ms, cal = model(house), maps(house), calibration(house)
    assert (await call(house, SCALE_MEASURE, map_id="n1", measures=[dict(_ACROSS)], save=True))["ok"] is True
    before = _stores(house)
    out = await call(house, SCALE_MEASURE, map_id="n1", measures=[dict(_DOWN_OFF)], save=True)
    assert out == {"ok": False, "code": "already_placed", "message": C.SCALE_WORDS["already_placed"]}
    assert _stores(house) == before
    mdl.data["map_transforms"].pop("n1")
    cal.data.setdefault("points", []).append({"id": "p1", "map_id": "n1", "x_m": 1.0, "y_m": 1.0})
    out = await call(house, SCALE_MEASURE, map_id="n1", measures=[dict(_ACROSS)], save=True)
    assert out["ok"] is False and out["code"] == "points_on_plan" and mdl.map_transform("n1") is None
    cal.data["points"].pop()
    ms.get_map("n1")["floor_id"] = "__outside__"
    out = await call(house, SCALE_MEASURE, map_id="n1", measures=[dict(_ACROSS)], save=True)
    assert out["ok"] is False and out["code"] == "outdoor" and "Measure" in out["message"] and mdl.map_transform("n1") is None


async def test_a_sketch_gets_each_direction_its_own_scale_a_proper_plan_never(house) -> None:
    """Port of tests/test_scale_nudge.py::test_a_sketch_gets_each_direction_its_own_scale_a_proper_plan_never."""
    # 1000 x 800 px. Across: 500 px called 5 m (100 px/m). Down: 400 px called 5 m (80 px/m): a sketch drawn too short.
    two = [dict(_ACROSS), dict(_DOWN_OFF)]
    avg = C.scale_from_measures((1000, 800), two, None, "", False)
    assert avg["per_axis"] is False and avg["across_m"] == round(1000 / 90, 4) and avg["down_m"] == round(800 / 90, 4)
    each = C.scale_from_measures((1000, 800), two, None, "", False, per_axis=True)
    assert each["per_axis"] is True and each["across_m"] == 10.0 and each["down_m"] == 10.0 and each["differ_pct"] == 22.2
    # Slanted lengths too: both right at once (a 3-4-5 across-and-down, and a plain down).
    slant = [{"p1": [0.0, 0.0], "p2": [0.3, 0.5], "text": "5 m"}, {"p1": [0.5, 0.0], "p2": [0.5, 0.5], "text": "4 m"}]
    got = C.scale_from_measures((1000, 800), slant, None, "", False, per_axis=True)
    assert got["per_axis"] is True and got["across_m"] == 10.0 and got["down_m"] == 8.0
    # Two lengths the same way, or one alone: the average, as ever.
    same = [dict(_ACROSS), {"p1": [0.1, 0.2], "p2": [0.6, 0.25], "text": "5.2 m"}]
    assert C.scale_from_measures((1000, 800), same, None, "", False, per_axis=True)["per_axis"] is False
    assert C.scale_from_measures((1000, 800), [dict(_ACROSS)], None, "", False, per_axis=True)["per_axis"] is False
    # The command: a proper plan averages. "Not to scale" pressed gives each way its own, and the plan is a sketch after.
    _plan(house)
    ms = maps(house)
    assert "per_axis" not in await call(house, SCALE_MEASURE, map_id="n1", measures=two)
    assert (await call(house, SCALE_MEASURE, map_id="n1", measures=two, not_to_scale=True))["per_axis"] is True
    assert "kind" not in ms.get_map("n1"), "a preview writes nothing"
    out = await call(house, SCALE_MEASURE, map_id="n1", measures=two, not_to_scale=True, save=True)
    assert out["ok"] is True and out["per_axis"] is True and (out["scale_x_m"], out["scale_y_m"]) == (10.0, 10.0)
    assert ms.get_map("n1")["kind"] == "sketch"
    # Uploaded as a sketch: the kind is kept, and no flag is needed. The field `name` of the command is the name of
    # call's own argument, so the uploads go through commands.run.
    up = {"name": "S", "filename": "s.png", "mime": "image/png", "width": 12, "height": 9,
          "png_base64": base64.b64encode(MS.blank_plan_png(2.0, 2.0)[0]).decode()}
    assert (await commands.run(house, UPLOAD, {**up, "floor_id": "main", "kind": "sketch"})).result["map"]["kind"] == "sketch"
    assert "kind" not in (await commands.run(house, UPLOAD, {**up, "floor_id": "main"})).result["map"]


@pytest.mark.parametrize(("feet", "text"), [(True, "16.4042"), (False, "5"), (True, "5 m"), (False, "16' 4 27/32\"")])
async def test_the_upload_nudge_reads_and_saves_in_metres(house, feet, text) -> None:
    """Port of tests/test_units_feet.py::test_the_upload_nudge_reads_and_saves_in_metres."""
    _plan(house)
    _feet(house, feet)
    pv = await call(house, SCALE_MEASURE, map_id="n1", measures=[{**_ENDS, "text": text}])
    assert pv["metres"][0] == pytest.approx(5.0, abs=1e-3) and pv["across_m"] == pytest.approx(10.0, abs=1e-3)
    assert pv["assumed"] == [("feet" if feet else "metres") if text in ("16.4042", "5") else None]
    out = await call(house, SCALE_MEASURE, map_id="n1", measures=[{**_ENDS, "text": text}], save=True)
    t = model(house).map_transform("n1")
    assert out["ok"] is True and t["scale_x_m"] == pytest.approx(10.0, abs=1e-3)
    assert t["reference_measurements"][0]["distance_m"] == pytest.approx(5.0, abs=1e-3)


async def test_a_length_that_isnt_one_is_said_in_the_persons_units(house) -> None:
    """Port of tests/test_units_feet.py::test_a_length_that_isnt_one_is_said_in_the_persons_units."""
    _plan(house)
    _feet(house, True)
    pv = await call(house, SCALE_MEASURE, map_id="n1", measures=[{"text": "lots"}])
    assert pv["invalid"] == "Type a length such as 13' 9\", 13.5 or 4.2 m."
    _feet(house, False)
    pv = await call(house, SCALE_MEASURE, map_id="n1", measures=[{"text": "lots"}])
    assert pv["invalid"] == "Type a length such as 4.2 m, 420 cm or 13' 9\"."


def test_the_command_takes_only_the_pure_names_of_the_plan_ais_writer() -> None:
    """New. The engine's ws_maps.py takes only the reading and the working out of a length and the first-scale stops
    from plan_ai_write.py, and no other engine module imports plan_ai_write.py."""
    used = set(re.findall(r"\bC\.(\w+)", (_PKG / "ws_maps.py").read_text(encoding="utf-8")))
    assert used <= {"measures_preview", "scale_from_measures", "feet_on", "_picture_size", "Refused", "SCALE_WORDS",
                    "scale_stops"}, used
    importers = sorted(p.name for p in _PKG.glob("*.py") if "import plan_ai_write" in p.read_text(encoding="utf-8"))
    assert importers == ["ws_maps.py"], importers
