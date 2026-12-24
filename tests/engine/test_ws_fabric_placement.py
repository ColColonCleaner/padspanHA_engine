# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A plan's placement: the commands fabric_map_transform_set and fabric_map_reanchor, and the one writer of a plan's
scale, async_write_measured_transform, in the engine (ws_fabric.py).

The ported cases come from five legacy files: tests/test_transform_set_validation.py (each case that ran the handler),
tests/test_placement_shear.py, tests/test_save_scale_payload.py, tests/test_world_gauge.py and two cases of
tests/test_plan_build_scale.py. A legacy case built a model store by hand, with the placement in its data and the
house's metre scale seeded (store_fakes.seed_world_gauge). Its port puts the same placement into the real model store
of the engine's database and seeds the metre scale the same way. The engine's model store keeps its real fabric store,
where the legacy store had none. The maps store and the calibration store are the engine's real stores: a legacy case
that had no maps store has an empty one here, and the writer reads no map from it.

The cases of fabric_map_reanchor, the count of a hand measurement and the end of the scale reminder are new. No legacy
case ran the reanchor handler, and the two rules of the writer had no case of their own.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from padspan_engine import fabric_truth
from padspan_engine import ws_fabric as F
from padspan_engine.const import DATA_MAPS, DATA_MODEL, DOMAIN, MAPS_STORE_KEY, NOT_LOADED_MESSAGE

from tests.engine.store_fakes import seed_world_gauge
from tests.engine.ws_fabric_commands import (REANCHOR, TRANSFORM_SET, call, counting, house, maps, model,  # noqa: F401
                                             opened, saves)

_ROOT = Path(__file__).resolve().parents[2]
_VIEWS = _ROOT / "custom_components" / "padspan_ha" / "www" / "padspan-ha" / "views"
_SCRIPT = _ROOT / "tests" / "js" / "save_scale_payload.mjs"
_NODE = shutil.which("node")

_MEASURED = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
             "scale_y_m": 15.0, "rotation_rad": 0.0, "floor_id": "main",
             "origin_anchored": True,
             "reference_measurements": [{"p1": [0.1, 0.5], "p2": [0.6, 0.5],
                                         "distance_m": 10.0, "px_per_meter": 80.0}]}

_MAP = {"id": "m1", "floor_id": "main", "name": "Ground",
        "image": {"width": 1600, "height": 1200},
        "stack": {"is_master": True, "scale": 1.0, "scale_x_adj": 1.0,
                  "ref_ar": 0.75, "rotation": 0, "x_offset": 0, "y_offset": 0}}

# What Save Scale posts, minus the scale it could not compute. Five fields and the measurements, as views/maps.js
# builds them.
_SAVE = {"origin_x_m": 0.0, "origin_y_m": 0.0, "rotation_rad": 0.0,
         "floor_id": "main",
         "reference_measurements": [{"p1": [0.1, 0.5], "p2": [0.6, 0.5],
                                     "distance_m": 10.0, "px_per_meter": 80.0}]}

_HAND = {"scale_x_m": 10.5, "scale_y_m": 8.4, "floor_id": "main", "reference_measurements": [
    {"p1": [0.1, 0.5], "p2": [0.6, 0.5], "distance_m": 5.25, "px_per_meter": 95.24, "angle_deg": 0, "date": "2026-11-10"}]}


def _store(engine, transform: dict | None = _MEASURED, map_id: str = "m1"):
    """tests/test_transform_set_validation.py's `_store`: the placement of m1, or none, and the metre scale seeded
    from the map _MAP."""
    mdl = model(engine)
    mdl.data["map_transforms"] = {map_id: dict(transform)} if transform else {}
    seed_world_gauge(mdl, [_MAP])
    return mdl


async def _post(engine, transform: dict, map_id: str = "m1") -> dict:
    return await call(engine, TRANSFORM_SET, map_id=map_id, transform=transform)


# ═══ tests/test_transform_set_validation.py: the scales ══════════════════════

@pytest.mark.parametrize("bad", [None, 0, 0.0, -20.0, "twenty", float("nan"), float("inf")],
                         ids=["null", "int zero", "float zero", "negative", "string", "nan", "inf"])
async def test_an_unusable_scale_does_not_reach_the_record(house, bad) -> None:
    """Port of tests/test_transform_set_validation.py::test_an_unusable_scale_does_not_reach_the_record. A payload
    that does not state a usable scale has not restated it."""
    mdl = _store(house)
    await _post(house, {**_SAVE, "scale_x_m": bad, "scale_y_m": 15.0})
    t = mdl.data["map_transforms"]["m1"]
    assert t["scale_x_m"] == 20.0, f"{bad!r} reached the record as {t['scale_x_m']!r}"
    # The conversions still answer, in both directions.
    assert mdl.map_frac_to_metres(1.0, 1.0, "m1") == (20.0, 15.0)
    assert mdl.metres_to_map_frac(20.0, 15.0, "m1") == pytest.approx((1.0, 1.0))


async def test_a_usable_scale_is_still_the_payloads_to_state(house) -> None:
    """Port of tests/test_transform_set_validation.py::test_a_usable_scale_is_still_the_payloads_to_state."""
    mdl = _store(house)
    await _post(house, {**_SAVE, "scale_x_m": 25.5, "scale_y_m": 17.25})
    t = mdl.data["map_transforms"]["m1"]
    assert (t["scale_x_m"], t["scale_y_m"]) == (25.5, 17.25)


async def test_with_nothing_stored_the_key_is_dropped_not_faked(house) -> None:
    """Port of tests/test_transform_set_validation.py::test_with_nothing_stored_the_key_is_dropped_not_faked. A map
    that never had a scale and is handed a null does not get one."""
    mdl = _store(house, None)
    await _post(house, {"origin_x_m": 0.0, "origin_y_m": 0.0, "rotation_rad": 0.0,
                        "scale_x_m": None, "scale_y_m": None, "floor_id": "main"})
    t = mdl.data["map_transforms"]["m1"]
    assert "scale_x_m" not in t and "scale_y_m" not in t
    assert fabric_truth.measure_world_gauge([_MAP], mdl) is None
    _f = fabric_truth.map_geometry_faults([_MAP], mdl)
    assert [x["terms"] for x in _f] == [["unplaced"]]
    assert mdl.map_frac_to_metres(1.0, 1.0, "m1") == (1.0, 1.0)


async def test_a_null_already_on_disk_is_not_carried_back(house) -> None:
    """Port of tests/test_transform_set_validation.py::test_a_null_already_on_disk_is_not_carried_back."""
    mdl = _store(house, {**_MEASURED, "scale_x_m": None, "scale_y_m": None})
    await _post(house, {"origin_x_m": 0.0, "origin_y_m": 0.0, "rotation_rad": 0.0,
                        "scale_x_m": None, "scale_y_m": None, "floor_id": "main"})
    t = mdl.data["map_transforms"]["m1"]
    assert "scale_x_m" not in t and "scale_y_m" not in t
    assert mdl.map_frac_to_metres(1.0, 1.0, "m1") == (1.0, 1.0)
    assert t.get("reference_measurements")


# ═══ tests/test_transform_set_validation.py: the measurements ════════════════

async def test_a_payload_that_says_nothing_does_not_un_measure_the_map(house) -> None:
    """Port of tests/test_transform_set_validation.py::test_a_payload_that_says_nothing_does_not_un_measure_the_map."""
    mdl = _store(house)
    await _post(house, {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
                        "scale_y_m": 15.0, "rotation_rad": 0.0, "floor_id": "main"})
    t = mdl.data["map_transforms"]["m1"]
    assert t.get("reference_measurements") == _MEASURED["reference_measurements"]
    anchor = fabric_truth.measure_world_gauge([_MAP], mdl)
    assert anchor is not None and anchor["source_map_id"] == "m1", (
        "the house lost its metre anchor to a write that never mentioned it")


async def test_a_re_measure_still_replaces_them(house) -> None:
    """Port of tests/test_transform_set_validation.py::test_a_re_measure_still_replaces_them."""
    mdl = _store(house)
    fresh = [{"p1": [0.0, 0.0], "p2": [1.0, 0.0], "distance_m": 22.0, "px_per_meter": 72.7}]
    await _post(house, {**_SAVE, "scale_x_m": 22.0, "scale_y_m": 16.5, "reference_measurements": fresh})
    assert mdl.data["map_transforms"]["m1"]["reference_measurements"] == fresh


async def test_the_reply_still_reports_what_was_stored(house) -> None:
    """Port of tests/test_transform_set_validation.py::test_the_reply_still_reports_what_was_stored. The panel prints
    these back, so they are the record's and not the payload's."""
    _store(house)
    res = await _post(house, {**_SAVE, "scale_x_m": None, "scale_y_m": None})
    assert (res["scale_x_m"], res["scale_y_m"]) == (20.0, 15.0)
    assert res["refs"] == 1


# ═══ tests/test_transform_set_validation.py: the floor ═══════════════════════

async def test_a_payload_that_does_not_mention_a_floor_does_not_move_the_map(house) -> None:
    """Port of tests/test_transform_set_validation.py::test_a_payload_that_does_not_mention_a_floor_does_not_move_the_map."""
    mdl = _store(house, {**_MEASURED, "floor_id": "upper"})
    await _post(house, {k: v for k, v in _SAVE.items() if k != "floor_id"} | {"scale_x_m": 22.0, "scale_y_m": 16.5})
    assert mdl.data["map_transforms"]["m1"]["floor_id"] == "upper"


async def test_stating_a_floor_still_moves_it(house) -> None:
    """Port of tests/test_transform_set_validation.py::test_stating_a_floor_still_moves_it."""
    mdl = _store(house, {**_MEASURED, "floor_id": "upper"})
    await _post(house, {**_SAVE, "floor_id": "attic", "scale_x_m": 22.0, "scale_y_m": 16.5})
    assert mdl.data["map_transforms"]["m1"]["floor_id"] == "attic"


async def test_a_first_measurement_still_gets_a_floor(house) -> None:
    """Port of tests/test_transform_set_validation.py::test_a_first_measurement_still_gets_a_floor."""
    mdl = _store(house, None)
    await _post(house, {"origin_x_m": 0.0, "origin_y_m": 0.0, "rotation_rad": 0.0, "scale_x_m": 20.0, "scale_y_m": 15.0})
    assert mdl.data["map_transforms"]["m1"]["floor_id"] == "main"


# ═══ tests/test_placement_shear.py, tests/test_world_gauge.py ════════════════

_SHEARED_RECORD = {"origin_x_m": 4.0, "origin_y_m": 5.0, "scale_x_m": 10.0,
                   "scale_y_m": 10.0, "rotation_rad": 0.3, "shear_rad": -0.1161,
                   "floor_id": "main", "origin_anchored": True}
_FIVE_FIELD_SAVE = {"origin_x_m": 4.0, "origin_y_m": 5.0, "scale_x_m": 10.5,
                    "scale_y_m": 10.5, "rotation_rad": 0.3, "floor_id": "main"}


async def test_the_five_field_save_survives_the_endpoint_it_is_posted_to(house) -> None:
    """Port of tests/test_placement_shear.py::test_the_five_field_save_survives_the_endpoint_it_is_posted_to. The
    legacy store held the record with no metre scale seeded, and so does this one."""
    mdl = model(house)
    mdl.data["map_transforms"] = {"m": dict(_SHEARED_RECORD)}
    res = await _post(house, dict(_FIVE_FIELD_SAVE), map_id="m")
    assert "error" not in res, res
    assert mdl.data["map_transforms"]["m"]["shear_rad"] == pytest.approx(-0.1161), (
        "the endpoint straightened the map on the way through")


def _world_map(mid: str, *, master: bool, scale: float = 1.0, ar: float = 0.75) -> dict:
    return {"id": mid, "floor_id": "main", "name": mid.title(),
            "image": {"width": 1600, "height": int(1600 * ar)},
            "stack": {"is_master": master, "scale": scale, "scale_x_adj": 1.0,
                      "ref_ar": ar, "rotation": 0,
                      "x_offset": 0.0 if master else 0.2,
                      "y_offset": 0.0 if master else -0.1}}


async def test_the_first_measurement_seeds_it_without_waiting_for_a_restart(house) -> None:
    """Port of tests/test_world_gauge.py::test_the_first_measurement_seeds_it_without_waiting_for_a_restart. An
    install that measures its first map after upgrading."""
    maps(house).data["maps"] = [_world_map("ground", master=True)]
    mdl = model(house)
    mdl.data["map_transforms"] = {}
    assert fabric_truth.metre_gauge(mdl) is None
    res = await _post(house, {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0, "scale_y_m": 15.0,
                              "rotation_rad": 0.0, "shear_rad": 0.0, "floor_id": "main",
                              "reference_measurements": [{"m": 1}]}, map_id="ground")
    assert "error" not in res, res
    assert fabric_truth.metre_gauge(mdl) == {"m_per_unit": 20.0, "source_map_id": "ground"}


# ═══ tests/test_save_scale_payload.py ════════════════════════════════════════

_SHEARED = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
            "scale_y_m": 15.0, "rotation_rad": 0.0, "shear_rad": -0.1161,
            "floor_id": "main", "origin_anchored": True}


@pytest.fixture(scope="module")
def built() -> dict:
    """The payloads that the shipped Save Scale expression builds, run in node (tests/js/save_scale_payload.mjs)."""
    if _NODE is None:
        pytest.skip("node is not installed")
    res = subprocess.run([_NODE, str(_SCRIPT), str(_VIEWS)], capture_output=True, text=True, encoding="utf-8",
                         timeout=60)
    lines = [ln for ln in (res.stdout or "").strip().splitlines() if ln.startswith("{")]
    assert lines, f"the harness itself failed:\n{(res.stderr or '')[-3000:]}"
    return json.loads(lines[-1])


@pytest.mark.parametrize("cache", ["panel has no record", "panel agrees", "panel is stale"])
async def test_the_map_still_leans_after_the_endpoint_has_had_it(house, built, cache) -> None:
    """Port of tests/test_save_scale_payload.py::test_the_map_still_leans_after_the_endpoint_has_had_it. The object
    that the button builds, through the command that it posts to, against the stored record."""
    mdl = model(house)
    mdl.data["map_transforms"] = {"m": dict(_SHEARED)}
    before = mdl.map_frac_to_metres(1.0, 1.0, "m")
    res = await _post(house, dict(built["payloads"][cache]), map_id="m")
    assert "error" not in res, res
    assert mdl.data["map_transforms"]["m"]["shear_rad"] == pytest.approx(-0.1161), "Save Scale straightened the map"
    assert mdl.map_frac_to_metres(1.0, 1.0, "m") == pytest.approx(before, abs=1e-9)


# ═══ tests/test_plan_build_scale.py ══════════════════════════════════════════

async def test_measures_own_handler_goes_through_the_same_writer(house, monkeypatch) -> None:
    """Port of tests/test_plan_build_scale.py::test_measures_own_handler_goes_through_the_same_writer. The handler
    writes nothing itself: the writer, stood in for, gets the map and its answer is the reply's."""
    calls = []

    async def spy(engine, map_id, transform):
        calls.append(map_id)
        return {"scale_x_m": 1.0, "scale_y_m": 1.0, "reference_measurements": []}
    monkeypatch.setattr(F, "async_write_measured_transform", spy)
    model(house).data["map_transforms"] = {}
    out = await _post(house, {"scale_x_m": 3.0, "scale_y_m": 2.0}, map_id="n1")
    assert calls == ["n1"] and out["ok"] is True
    assert out == {"ok": True, "map_id": "n1", "scale_x_m": 1.0, "scale_y_m": 1.0, "refs": 0}
    assert "n1" not in model(house).data["map_transforms"]


async def test_a_corrupt_stored_record_never_stops_a_measure_save(house) -> None:
    """Port of tests/test_plan_build_scale.py::test_a_corrupt_stored_record_never_stops_a_measure_save. The legacy
    house was the plan reader's. The rule is the writer's, so the house here holds the corrupt record alone."""
    model(house).data["map_transforms"] = {"n1": {"scale_x_m": 3.0, "scale_y_m": 2.0, "reference_measurements": 5}}
    out = await _post(house, json.loads(json.dumps(_HAND)), map_id="n1")
    assert out.get("ok") is True and model(house).map_transform("n1")["scale_x_m"] == 10.5


# ═══ new: the writer's rules, and what the handler adds ══════════════════════

async def test_a_hand_measurement_of_the_helpers_scale_is_counted_by_how_far_it_moved(house) -> None:
    """New: a plan whose stored measurement the rooms helper made, measured again by hand, is counted by the band of
    the change (5 percent here, the band 3_10). A measurement that is still the helper's is not counted."""
    counts = counting(house)
    helper = {**_HAND, "scale_x_m": 10.0, "scale_y_m": 8.0,
              "reference_measurements": [{**_HAND["reference_measurements"][0], "source": "guided"}]}
    model(house).data["map_transforms"] = {"n1": json.loads(json.dumps(helper))}
    assert (await _post(house, json.loads(json.dumps(helper)), map_id="n1"))["ok"] is True
    assert not any(k.startswith("plan_build_scale_remeasured") for k in counts)
    assert (await _post(house, json.loads(json.dumps(_HAND)), map_id="n1"))["ok"] is True
    assert counts == {"plan_build_scale_remeasured:3_10": 1}


async def test_a_scale_ends_the_plans_scale_reminder(house) -> None:
    """New: the upload's "Set this plan's scale now" waits no more once the plan has a scale, whichever door it came
    through. A write with no scale leaves the reminder."""
    maps(house).data["maps"] = [{**_MAP, "scale_nudge": True}]
    _store(house, None)
    await _post(house, {"origin_x_m": 0.0, "origin_y_m": 0.0, "rotation_rad": 0.0, "floor_id": "main"})
    assert maps(house).get_map("m1").get("scale_nudge") is True
    await _post(house, {**_SAVE, "scale_x_m": 20.0, "scale_y_m": 15.0})
    assert "scale_nudge" not in maps(house).get_map("m1")


async def test_the_writer_alone_seeds_the_house_scale_and_moves_the_calibration_points(house, monkeypatch) -> None:
    """New: the writer called as the bridge's files call it, with no command. The first measurement gets the default
    floor and seeds the house's metre scale, and the calibration store re-derives the plan's points from their
    metres."""
    from padspan_engine.const import DATA_CALIBRATION
    remapped = []

    async def _remap(map_id):
        remapped.append(map_id)
        return 0
    monkeypatch.setattr(house.data[DOMAIN][DATA_CALIBRATION], "async_remap_from_metres", _remap)
    maps(house).data["maps"] = [dict(_MAP)]
    model(house).data["map_transforms"] = {}
    stored = await F.async_write_measured_transform(house, "m1", {"origin_x_m": 0.0, "origin_y_m": 0.0,
                                                                  "scale_x_m": 20.0, "scale_y_m": 15.0,
                                                                  "rotation_rad": 0.0,
                                                                  "reference_measurements": [{"m": 1}]})
    assert stored["floor_id"] == "main" and stored["scale_x_m"] == 20.0
    assert fabric_truth.metre_gauge(model(house)) == {"m_per_unit": 20.0, "source_map_id": "m1"}
    assert remapped == ["m1"]


async def test_a_transform_with_no_plan_or_no_placement_is_refused(house) -> None:
    """New: the handler's own sentence, and the writer is never reached."""
    _store(house)
    for msg in ({"map_id": " ", "transform": {"scale_x_m": 1.0}}, {"map_id": "m1", "transform": [1.0]}):
        assert await call(house, TRANSFORM_SET, **msg) == {
            "error": "invalid", "message": "Pick a floor plan and its placement."}
    assert model(house).data["map_transforms"]["m1"] == _MEASURED


async def test_each_command_refuses_while_a_store_is_missing(house) -> None:
    """New: the legacy refusals no_model and no_maps."""
    maps_store = house.data[DOMAIN].pop(DATA_MAPS)
    assert await call(house, REANCHOR, map_id="m1") == {"error": "no_maps", "message": NOT_LOADED_MESSAGE}
    house.data[DOMAIN][DATA_MAPS] = maps_store
    house.data[DOMAIN].pop(DATA_MODEL)
    assert await _post(house, {"scale_x_m": 1.0}) == {"error": "no_model", "message": NOT_LOADED_MESSAGE}
    assert await call(house, REANCHOR, map_id="m1") == {"error": "no_model", "message": NOT_LOADED_MESSAGE}


# ═══ new: fabric_map_reanchor ═════════════════════════════════════════════════

async def test_a_reanchor_moves_a_measured_plan_and_says_where(house) -> None:
    """New: the plan's origin and turn are the message's, and the reply is the model store's answer."""
    maps(house).data["maps"] = [dict(_MAP)]
    mdl = _store(house)
    res = await call(house, REANCHOR, map_id="m1", origin_x_m=1.5, origin_y_m=-2.0, rotation_rad=0.1)
    assert res["ok"] is True and (res["origin_x_m"], res["origin_y_m"], res["rotation_rad"]) == (1.5, -2.0, 0.1)
    t = mdl.map_transform("m1")
    assert (t["origin_x_m"], t["origin_y_m"], t["rotation_rad"], t["scale_x_m"]) == (1.5, -2.0, 0.1, 20.0)


async def test_a_reanchor_of_a_plan_that_is_not_there_is_refused(house) -> None:
    """New: the handler's own refusal, before the model store is asked."""
    _store(house)
    assert await call(house, REANCHOR, map_id="gone", origin_x_m=1.0) == {"error": "not_found",
                                                                          "message": "Map not found"}


@pytest.mark.parametrize(("answer", "message"), [
    ({"ok": False, "error": "points_out_of_range", "out_of_range": 3, "owned": 4},
     "Re-anchor refused: 3/4 calibration pins would land off the map under this pose; nothing was changed"),
    ({"ok": False, "error": "not_measured"}, "Map has no measured transform to re-anchor"),
    ({"ok": False, "error": "invalid_pose"},
     "Placement must be finite numbers describing a map with some area — a zero scale or a 90° lean places nothing"),
    ({"ok": False, "error": "remap_failed", "detail": "x"}, "Re-anchor refused"),
    ({"ok": False}, "Re-anchor refused"),
], ids=["out_of_range", "not_measured", "invalid_pose", "other", "no_code"])
async def test_a_reanchor_that_the_model_store_refuses_says_why(house, monkeypatch, answer, message) -> None:
    """New: each refusal of the model store becomes the handler's sentence for its code, and the maps store is not
    saved."""
    maps(house).data["maps"] = [dict(_MAP)]
    _store(house)

    async def _refuses(*_a, **_k):
        return dict(answer)
    monkeypatch.setattr(model(house), "async_reanchor_map", _refuses)
    saved = saves(monkeypatch)
    res = await call(house, REANCHOR, map_id="m1", origin_x_m=1.0)
    assert res == {"error": answer.get("error", "reanchor_failed"), "message": message}
    assert MAPS_STORE_KEY not in saved


async def test_the_real_model_store_refuses_an_unmeasured_plan_and_a_flat_pose(house) -> None:
    """New: the two refusals through the real model store, and the record stays as it was."""
    maps(house).data["maps"] = [dict(_MAP)]
    _store(house, None)
    assert (await call(house, REANCHOR, map_id="m1", origin_x_m=1.0))["error"] == "not_measured"
    mdl = _store(house)
    assert (await call(house, REANCHOR, map_id="m1", scale_x_m=0.0))["error"] == "invalid_pose"
    assert mdl.map_transform("m1")["scale_x_m"] == 20.0


@pytest.mark.parametrize("rederived", [0, 2])
async def test_the_maps_store_is_saved_only_when_the_plans_items_moved(house, monkeypatch, rederived) -> None:
    """New: the model store's answer names how many of the plan's items it drew again, and only then is the maps
    store saved. Each field of the message reaches the model store."""
    maps(house).data["maps"] = [dict(_MAP)]
    _store(house)
    asked = []

    async def _reanchor(map_id, m, cal, **fields):
        asked.append((map_id, m["id"], fields))
        return {"ok": True, "map_items_rederived": rederived}
    monkeypatch.setattr(model(house), "async_reanchor_map", _reanchor)
    saved = saves(monkeypatch)
    fields = {"origin_x_m": 1.0, "origin_y_m": 2.0, "rotation_rad": 0.5, "scale_x_m": 21.0, "scale_y_m": 16.0,
              "shear_rad": 0.01}
    res = await call(house, REANCHOR, map_id=" m1 ", **fields)
    assert res == {"ok": True, "map_items_rederived": rederived}
    assert asked == [("m1", "m1", fields)]
    assert (MAPS_STORE_KEY in saved) is bool(rederived)
