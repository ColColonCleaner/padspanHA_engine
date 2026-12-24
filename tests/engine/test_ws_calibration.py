# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The calibration points' commands of the engine's side (ws_calibration.py).

The cases of the clears and their backup came from tests/test_calibration_clear_backup.py and
tests/test_calibration_store.py. The cases of the swap and the relearn of a receiver, of a refused point and of a clear
on purpose came from tests/test_calibration_store.py. The case of the beacon profiles came from
tests/test_device_detail_fixes.py, the case of a refused point in the log from tests/test_field_warnings.py, the case
of the model's leave-one-out from tests/test_loo_off_the_loop.py, the cases of the retrain and of the model's accuracy
from tests/test_rf_background.py, the cases of Walk a room from tests/test_room_walk.py, and the cases of the automatic
points of unpinned beacons from tests/test_unpin_auto_points.py and tests/test_shared_beacons.py. Each docstring of a
new case says that it is new. A case calls the command through `commands.run`, on the real calibration store on the
engine's database where the legacy case did not need another one.
"""
from __future__ import annotations

import asyncio
import copy
import logging
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from padspan_engine import commands
from padspan_engine import room_walk as RW
from padspan_engine import ws_calibration as W
from padspan_engine.calibration_store import CalibrationStore, NoScaleError
from padspan_engine.const import CALIBRATION_STORE_KEY, DATA_CALIBRATION, DATA_MODEL, DATA_SETTINGS, DOMAIN, NOT_LOADED_MESSAGE
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.settings_store import DEFAULT_SETTINGS
from padspan_engine.storage import db, stored
from padspan_engine.ws_common import _DATA_SNAPSHOT_CACHE

CLEAR, CLEAR_MAP, SAVE, DELETE, PREVIEW, WALK_SAVE, WALK_REMOVE, UNPINNED, HEALTH, COMPUTE, RETRAIN, SWAP, RELEARN, \
    PROFILES = (f"padspan_ha/calibration_{name}" for name in (
        "clear", "clear_map", "save_point", "delete_point", "room_walk_preview", "room_walk_save", "room_walk_remove",
        "unpinned_auto_remove", "health_check", "compute_model", "retrain_rf", "swap_radio", "relearn_radio",
        "beacon_profiles"))
EVICT = "padspan_ha/object_evict"
REFUSAL = "The safety backup couldn't be made, so no calibration point was removed."
BACKUP_ID = "bk_0123456789ab"


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


async def _engine(database, tmp_path, *, points: list[dict] | None = None, model: dict | None = None,
                  settings: dict | None = None, extra: dict | None = None) -> tuple[Engine, CalibrationStore]:
    """An engine with a settings store that counts for the report, and the real calibration store on its database,
    made by the command's own `_get_cal_store`. The points go into the database too. `extra` goes into the
    engine's data before the store is made, such as a model store."""
    engine = Engine(database=database, data_dir=tmp_path / "data")
    st = SimpleNamespace(data={**DEFAULT_SETTINGS, "telemetry_enabled": True, **(settings or {})})

    async def _set(**kw):
        st.data.update(kw)
    st.async_set = _set
    engine.data[DOMAIN] = {DATA_SETTINGS: st, **(extra or {})}
    cal = await W._get_cal_store(engine)
    if points is not None or model is not None:
        cal.data["points"] = copy.deepcopy(points or [])
        cal.data["model"] = copy.deepcopy(model or {})
        await cal.store.async_save(cal.data)
    return engine, cal


async def _saved(engine: Engine) -> dict:
    """What the engine's database holds for the calibration store."""
    again = CalibrationStore(engine)
    await again.async_setup_fast()
    return again.data


def _result(reply: messages.Reply):
    assert reply.ok, f"the command sent no result; error={reply.code}: {reply.error}"
    return reply.result


def _refused(reply: messages.Reply) -> tuple[str, str]:
    assert not reply.ok, f"the command sent a result: {reply.result}"
    return reply.code, reply.error


def _asked(note: str) -> list[tuple[str, dict]]:
    """The one request of an automatic backup of the calibration store, as backups.py sends it."""
    return [("auto_backup", {"note": note, "store_keys": [CALIBRATION_STORE_KEY], "mark_absent": False, "slot": None,
                             "exact": False, "slot_keep": 1})]


# ── the clears and their backup, from tests/test_calibration_clear_backup.py ──

def _point(pid: str, map_id: str) -> dict:
    return {"id": pid, "map_id": map_id, "room": "Kitchen", "x_frac": 0.2, "y_frac": 0.3, "x_m": 1.0, "y_m": 2.0,
            "scanner_readings": [{"source": "s1", "name": "s1", "rssi_samples": [-60.0], "rssi_mean": -60.0}]}


_POINTS = [_point("a", "m1"), _point("b", "m1"), _point("c", "m2")]
_CLEARS = [(CLEAR, {}, 3, [], "Before clearing all calibration points"),
           (CLEAR_MAP, {"map_id": "m1"}, 2, ["c"], "Before clearing a map's calibration points")]


@pytest.mark.parametrize("name,data,deleted,left,note", _CLEARS)
async def test_the_backup_is_taken_before_the_points_are_gone(database, tmp_path, name, data, deleted, left, note):
    engine, cal = await _engine(database, tmp_path, points=_POINTS)
    seen: list[list[str]] = []

    def _bridge(_type, _data):
        seen.append([p["id"] for p in cal.data["points"]])
        return messages.Result(ok=True, result=BACKUP_ID)
    engine.bridge.handler = _bridge
    out = _result(await commands.run(engine, name, data))
    assert [(r.type, r.data) for r in engine.bridge.asked] == _asked(note)
    assert seen == [["a", "b", "c"]], "the backup was asked for after the points went"
    assert [p["id"] for p in cal.data["points"]] == left
    assert [p["id"] for p in (await _saved(engine))["points"]] == left
    assert out["deleted"] == deleted


@pytest.mark.parametrize("name,data,deleted,left,note", _CLEARS)
@pytest.mark.parametrize("failed", [None, ""])
async def test_a_backup_that_fails_refuses_the_clear_and_keeps_every_point(database, tmp_path, name, data, deleted, left,
                                                                          note, failed):
    engine, cal = await _engine(database, tmp_path, points=_POINTS, model={"coverage_by_map": {"m1": {"n": 2}}})
    before = copy.deepcopy(cal.data)
    engine.bridge.handler = lambda _type, _data: messages.Result(ok=True, result=failed)
    assert _refused(await commands.run(engine, name, data)) == ("backup_failed", REFUSAL)
    assert [(r.type, r.data) for r in engine.bridge.asked] == _asked(note)
    assert cal.data == before
    assert await _saved(engine) == before
    assert engine.counts == {}, "a clear that did not happen is not counted as one"


@pytest.mark.parametrize("name,data,points", [(CLEAR, {}, []), (CLEAR_MAP, {"map_id": "m1"}, [_point("c", "m2")])])
async def test_nothing_to_clear_takes_no_backup(database, tmp_path, name, data, points):
    engine, cal = await _engine(database, tmp_path, points=points)
    assert _result(await commands.run(engine, name, data))["deleted"] == 0
    assert engine.bridge.asked == []
    assert len(cal.data["points"]) == len(points)


async def test_the_clear_of_a_map_deletes_its_points_with_metres(database, tmp_path):
    """From tests/test_calibration_store.py (`test_ws_clear_map_deletes`), where the legacy case asserted the call
    `async_clear_map("mapA", delete=True)`. Here the real store shows it: a point with metres is deleted, where a clear
    with no `delete` keeps it detached from its map."""
    engine, cal = await _engine(database, tmp_path, points=[_point("a", "mapA"), _point("b", "mapB")])
    engine.bridge.handler = lambda _type, _data: messages.Result(ok=True, result=BACKUP_ID)
    assert _result(await commands.run(engine, CLEAR_MAP, {"map_id": "mapA"})) == {"ok": True, "map_id": "mapA",
                                                                                  "deleted": 1}
    assert [(p["id"], p["map_id"]) for p in (await _saved(engine))["points"]] == [("b", "mapB")]


async def test_a_clear_on_purpose_is_counted_and_moves_the_reports_marker(database, tmp_path):
    """From tests/test_calibration_store.py: so the next report does not read cleared points as lost."""
    for name, word, data, points in ((CLEAR, "calibration_cleared_all", {}, []),
                                     (CLEAR_MAP, "calibration_cleared_map", {"map_id": "m1"}, [{"id": "keep"}])):
        engine, cal = await _engine(database, tmp_path, points=points)
        _result(await commands.run(engine, name, data))
        assert engine.counts.get(word) == 1
        assert engine.data[DOMAIN][DATA_SETTINGS].data["calibration_points_seen"] == len(cal.data["points"])


# ── swap and relearn retrain the forest, from tests/test_calibration_store.py (TestSwapAndRelearn) ──

async def _forest(database, tmp_path, points: list[dict], algorithm: str) -> tuple[Engine, CalibrationStore]:
    """The store made with k-NN, so its start trains nothing, then the setting of the case. A background task is
    counted and never runs, and the model's computation records whether the forest was out of date then."""
    engine, cal = await _engine(database, tmp_path, points=points)
    engine.data[DOMAIN][DATA_SETTINGS].data["positioning_algorithm"] = algorithm
    engine.async_create_background_task = MagicMock(side_effect=lambda coro, *a, **kw: coro.close())
    cal._async_train_rf = AsyncMock()
    cal.compute_model = MagicMock(side_effect=lambda **kw: setattr(cal, "_stale_at_compute", cal.rf_stale))
    return engine, cal


@pytest.mark.parametrize("algorithm", ["knn", "rf"])
async def test_swap_marks_the_forest_and_keeps_new_scanners_own_reading(database, tmp_path, algorithm):
    from tests.engine.test_calibration_store import _make_point
    both = _make_point(readings={"old": -60.0, "new": -70.0})
    only_old = _make_point(x_frac=0.2, readings={"old": -65.0})
    engine, cal = await _forest(database, tmp_path, [both, only_old], algorithm)
    res = _result(await commands.run(engine, SWAP, {"old_source": "old", "new_source": "new"}))
    cal._async_train_rf.assert_not_awaited()      # never waited for
    assert cal.rf_stale
    assert engine.async_create_background_task.call_count == (algorithm == "rf")
    both, only_old = cal.data["points"]
    assert [r["source"] for r in both["scanner_readings"]] == ["new"]
    assert both["scanner_readings"][0]["mean_rssi"] == -70.0
    assert [r["source"] for r in only_old["scanner_readings"]] == ["new"]
    assert res["updated_readings"] == 1 and res["dropped_readings"] == 1


@pytest.mark.parametrize("algorithm", ["knn", "rf"])
async def test_relearn_marks_the_forest_before_the_model_is_computed(database, tmp_path, algorithm):
    from tests.engine.test_calibration_store import _make_point
    engine, cal = await _forest(database, tmp_path, [_make_point(readings={"s1": -60.0})], algorithm)
    _result(await commands.run(engine, RELEARN, {"source": "s1", "gain_db": 3}))
    cal._async_train_rf.assert_not_awaited()
    assert cal._stale_at_compute is True          # its accuracy is not reported as today's
    assert engine.async_create_background_task.call_count == (algorithm == "rf")


async def test_the_refusals_of_a_swap_and_a_relearn_change_no_reading(database, tmp_path):
    """New: each refusal of the legacy handlers, with its code and its sentence, and the readings stay."""
    from tests.engine.test_calibration_store import _make_point
    engine, cal = await _engine(database, tmp_path, points=[_make_point(readings={"s1": -60.0})])
    before = copy.deepcopy(cal.data)
    for name, data, refusal in (
            (SWAP, {"old_source": " ", "new_source": "s2"}, ("invalid", "Pick the old receiver and the new one.")),
            (SWAP, {"old_source": "s1", "new_source": " s1 "},
             ("invalid", "The old receiver and the new one must be different.")),
            (RELEARN, {"source": "", "gain_db": 3.0}, ("invalid_source", "Pick a receiver first.")),
            (RELEARN, {"source": "s1", "gain_db": 0.0},
             ("invalid_gain", "Enter how much the antenna change gained or lost, in dB (not 0).")),
            (RELEARN, {"source": "s1", "gain_db": 30.5}, ("invalid_gain", "The change must be between -30 and +30 dB.")),
            (RELEARN, {"source": "s9", "gain_db": 2.0}, ("no_data", "No calibration readings found for scanner 's9'"))):
        assert _refused(await commands.run(engine, name, data)) == refusal, data
    assert cal.data == before and await _saved(engine) == before


async def test_a_relearn_shifts_each_sample_and_saves_it(database, tmp_path):
    """New: on the real store, the samples, the mean and the spread of the receiver's readings move by the gain, and
    the database holds them."""
    from tests.engine.test_calibration_store import _make_point
    point = _make_point(readings={"s1": -60.0, "s2": -70.0})
    point["scanner_readings"][0]["rssi_samples"] = [-60.0, -62.0]
    engine, cal = await _engine(database, tmp_path, points=[point])
    out = _result(await commands.run(engine, RELEARN, {"source": "s1", "gain_db": -4.0}))
    assert out == {"ok": True, "source": "s1", "gain_db": -4.0, "updated_points": 1, "updated_readings": 1}
    s1, s2 = (await _saved(engine))["points"][0]["scanner_readings"]
    assert (s1["rssi_samples"], s1["mean_rssi"], s1["std_rssi"]) == ([-64.0, -66.0], -65.0, 1.0)
    assert s2["rssi_samples"] == [-70.0]


# ── saving a point ──────────────────────────────────────────────────────

async def test_the_no_scale_refusal_is_its_own_error_and_counted_as_such(database, tmp_path):
    """From tests/test_calibration_store.py."""
    assert issubclass(NoScaleError, ValueError)        # old callers catching ValueError still do
    engine, cal = await _engine(database, tmp_path)
    for exc, word in ((NoScaleError("This map has no metre scale yet"), "calibration_save_refused_no_scale"),
                      (RuntimeError("disk full"), "calibration_save_failed_other")):
        cal.async_add_point = AsyncMock(side_effect=exc)
        assert _refused(await commands.run(engine, SAVE, {"point": {}})) == ("save_failed", str(exc))
        assert engine.counts.get(word) == 1


async def test_a_refused_calibration_point_is_not_a_warning(database, tmp_path, caplog):
    """From tests/test_field_warnings.py, with the engine's logger."""
    engine, cal = await _engine(database, tmp_path)
    caplog.set_level(logging.DEBUG, logger="padspan_engine")
    cal.async_add_point = AsyncMock(side_effect=NoScaleError("no metre scale"))
    assert _refused(await commands.run(engine, SAVE, {"point": {}}))[0] == "save_failed"
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]
    caplog.clear()
    cal.async_add_point = AsyncMock(side_effect=RuntimeError("disk full"))
    _refused(await commands.run(engine, SAVE, {"point": {}}))
    assert [r for r in caplog.records if r.levelno >= logging.WARNING], "a real failure must still warn"
    assert sorted(engine.counts) == ["calibration_save_failed_other", "calibration_save_refused_no_scale"]


async def test_a_point_is_saved_counted_and_reaches_the_engines_database(database, tmp_path):
    """New: the real store cleans the point and saves it."""
    from tests.engine.test_rf_background import _point as _rf_point
    engine, cal = await _engine(database, tmp_path)
    out = _result(await commands.run(engine, SAVE, {"point": _rf_point(0)}))
    assert out["ok"] is True and (out["total_points"], out["total_scanners"]) == (1, 3)
    assert out["point"]["id"] and out["point"]["room"] == "room0"
    assert [p["id"] for p in (await _saved(engine))["points"]] == [out["point"]["id"]]
    assert engine.counts.get("calibration_point_added") == 1


# ── deleting a point and evicting an object ─────────────────────────────

async def test_a_point_is_deleted_by_its_id(database, tmp_path):
    """New: on the real store, the point goes from the database; an id that no point has answers ok false."""
    engine, cal = await _engine(database, tmp_path, points=[_point("cp_a", "m1"), _point("cp_b", "m1")])
    assert _result(await commands.run(engine, DELETE, {"point_id": " cp_a "})) == {"ok": True, "point_id": "cp_a"}
    assert _result(await commands.run(engine, DELETE, {"point_id": "cp_x"})) == {"ok": False, "point_id": "cp_x"}
    assert [p["id"] for p in (await _saved(engine))["points"]] == ["cp_b"]


async def test_an_object_is_evicted_from_the_solvers_smoothed_state(database, tmp_path):
    """New: the key goes to the solver's `clear_object_state`, stripped; with no solver the answer is the same."""
    engine, cal = await _engine(database, tmp_path)
    cleared: list[str] = []
    engine.data[DOMAIN]["presence_coordinator"] = SimpleNamespace(clear_object_state=cleared.append)
    key = "ble:02:00:00:5A:5A:41"
    assert _result(await commands.run(engine, EVICT, {"key": f" {key} "})) == {"ok": True, "key": key}
    assert cleared == [key]
    del engine.data[DOMAIN]["presence_coordinator"]
    assert _result(await commands.run(engine, EVICT, {"key": key})) == {"ok": True, "key": key}


# ── the beacon profiles, from tests/test_device_detail_fixes.py ─────────

def _hex(*body: int) -> str:
    return " ".join(f"0x{b:02X}" for b in body)


def _snapshot(engine: Engine, snap: dict) -> None:
    """The live snapshot in the cache where the engine's build puts it, so a command reads it as it reads a build."""
    engine.data[DOMAIN][_DATA_SNAPSHOT_CACHE] = (time.monotonic(), snap)


@pytest.mark.parametrize("payload,dtype", [(_hex(0x12, 0x19, 2 << 4, *[0x11] * 24), "Find My"),
                                           (_hex(0x06, 0x05, 1, 2, 3, 4, 5), "HomeKit")])
async def test_calibration_s_model_group_stays_what_it_was(database, tmp_path, payload, dtype):
    """compute_beacon_profiles groups by company and type. Taking Apple off the screen
    mustn't move a calibrated beacon to another group."""
    from padspan_engine import ble_enrichment as BE
    o = BE.enrich_object({"kind": "ble", "address": "02:00:00:5A:5A:21", "manufacturer_data": {"76": payload}})
    assert o["company_name"] is None and o["device_type"] == dtype
    engine, cal = await _engine(database, tmp_path)
    cal.compute_beacon_profiles = lambda snapshot_objects: {"objs": snapshot_objects}
    _snapshot(engine, {"objects": {"list": [o]}})
    out = _result(await commands.run(engine, PROFILES, {}))
    assert out["objs"][0]["company_name"] == "Apple" and o["company_name"] is None, "the live object isn't touched"


async def test_a_profile_that_fails_is_refused_with_its_reason(database, tmp_path):
    """New: the legacy handler's refusal `compute_failed`, with the error's text."""
    engine, cal = await _engine(database, tmp_path)
    cal.compute_beacon_profiles = MagicMock(side_effect=RuntimeError("no profiles"))
    _snapshot(engine, {"objects": {"list": []}})
    assert _refused(await commands.run(engine, PROFILES, {})) == ("compute_failed", "no profiles")


# ── the model, from tests/test_loo_off_the_loop.py and tests/test_rf_background.py ──

async def test_the_calibration_page_model_compares_them_in_the_executor(database, tmp_path):
    """From tests/test_loo_off_the_loop.py, with the engine's executor recorded."""
    from tests.engine.test_calibration_store import _random_points
    engine, cal = await _engine(database, tmp_path, points=_random_points(30, 22))
    jobs: list[str] = []
    real = engine.async_add_executor_job

    async def _job(fn, *args):
        jobs.append(getattr(fn, "__name__", repr(fn)))
        return await real(fn, *args)
    engine.async_add_executor_job = _job
    out = _result(await commands.run(engine, COMPUTE, {}))
    assert "_loo_knn" in jobs
    assert out["ok"] is True and out["model"]["loo_accuracy"]["algorithm"] == "knn"
    assert (await _saved(engine))["model"] == out["model"]


@pytest.mark.parametrize("algorithm", ["knn", "rf"])
async def test_the_retrain_command_trains_and_answers_under_either_setting(algorithm):
    """From tests/test_rf_background.py. The engine's form of the legacy case's house (tests/engine/test_rf_background.py)
    counts each training, so the command runs on it in place of an Engine."""
    from tests.engine.test_rf_background import _House, _store
    house = _House(algorithm)
    store = _store(house, 6)
    res = _result(await commands.run(house, RETRAIN, {}))
    assert res["ok"] and res["rf_trained"] is True and res["point_count"] == 6
    assert len(house.trainings) == 1 and not store.rf_stale


async def test_a_retrain_that_fails_is_refused_with_its_reason():
    """New: the legacy handler's refusal `retrain_failed`, with the error's text."""
    from tests.engine.test_rf_background import _House, _store
    house = _House("knn")
    store = _store(house, 6)
    store._async_train_rf = AsyncMock(side_effect=RuntimeError("no forest"))
    assert _refused(await commands.run(house, RETRAIN, {})) == ("retrain_failed", "no forest")


async def test_accuracy_is_the_active_algorithms_and_never_an_old_forests():
    """From tests/test_rf_background.py, on the engine's form of its house, as the case above."""
    from tests.engine.test_rf_background import _House, _point, _store
    house = _House("rf")
    house.hold = asyncio.Event()
    store = _store(house, 8)
    store.rf_train_if_used()
    await asyncio.sleep(0.01)
    # Still training: no forest accuracy is reported as today's.
    assert store.compute_model()["loo_accuracy"] is None
    house.hold.set()
    await house.settle()
    loo = store.compute_model()["loo_accuracy"]
    assert loo and loo["algorithm"] == "rf"
    # A point added: the forest learnt the old points. Compute waits for it.
    house.hold = asyncio.Event()
    await store.async_add_point(_point(8))
    await asyncio.sleep(0.01)
    assert store.compute_model()["loo_accuracy"] is None
    asked = asyncio.ensure_future(commands.run(house, COMPUTE, {}))
    await asyncio.sleep(0.01)
    assert not asked.done()
    house.hold.set()
    model = _result(await asyncio.wait_for(asked, 5.0))["model"]
    assert model["loo_accuracy"]["algorithm"] == "rf" and model["loo_accuracy"]["point_count"] >= 1
    # k-NN: its own accuracy, whatever the forest is doing.
    house.settings.data["positioning_algorithm"] = "knn"
    assert store.compute_model()["loo_accuracy"]["algorithm"] == "knn"


# ── the health check ────────────────────────────────────────────────────

def _reading(source: str, rssi: float) -> dict:
    return {"source": source, "rssi_samples": [rssi], "mean_rssi": rssi}


async def test_the_health_check_finds_old_points_a_deviant_receiver_and_thin_spots(database, tmp_path):
    """New: 100 days since the last point, two receivers 15 dB from their average, and a map whose points sit in
    one corner, on the real store."""
    old = (datetime.now(timezone.utc) - timedelta(days=100)).isoformat()
    points = [{"id": f"cp_{i}", "map_id": "m1", "x_frac": 0.1, "y_frac": 0.1, "x_m": 1.0, "y_m": 1.0,
               "collected_at": old, "scanner_readings": [_reading("s1", -50.0), _reading("s2", -80.0)]}
              for i in range(3)]
    engine, cal = await _engine(database, tmp_path, points=points, settings={"health_reminder_enabled": True},
                                extra={"maps": SimpleNamespace(data={"maps": [{"id": "m1", "name": "Ground floor"}]})})
    _snapshot(engine, {"ble": {"radios": [{"source": "s1", "name": "Kitchen receiver"}, {"source": "s2", "area": "Hall"}]}})
    out = _result(await commands.run(engine, HEALTH, {}))
    assert (out["enabled"], out["point_count"], out["stale_days"], out["has_issues"]) == (True, 3, 100, True)
    assert [(a["scanner"], a["deviation_db"], a["severity"]) for a in out["scanner_anomalies"]] == [
        ("s1", 15.0, "warning"), ("s2", -15.0, "warning")]
    assert out["scanner_anomalies"][1]["message"] == ("'s2' reads 15 dBm below the fleet average (3 calibration point(s)). "
                                                      "Consider re-running the walk-around near this scanner.")
    assert out["scanner_summary"] == [{"source": "s1", "name": "Kitchen receiver", "point_count": 3, "mean_rssi": -50.0},
                                      {"source": "s2", "name": "Hall", "point_count": 3, "mean_rssi": -80.0}]
    assert len(out["recommended_spots"]) == 3
    assert all(s["map_id"] == "m1" and s["map_name"] == "Ground floor" and s["coverage_score"] < 0.8
               for s in out["recommended_spots"])


async def test_the_health_check_with_no_store_and_no_points_finds_nothing(database, tmp_path):
    """New: with no calibration store the check reads no point and makes no store."""
    engine = Engine(database=database, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {}
    _snapshot(engine, {"ble": None})
    assert _result(await commands.run(engine, HEALTH, {})) == {
        "enabled": False, "point_count": 0, "stale_days": None, "scanner_anomalies": [], "scanner_summary": [],
        "recommended_spots": [], "has_issues": False}
    assert DATA_CALIBRATION not in engine.data[DOMAIN]


# ── Walk a room, from tests/test_room_walk.py ───────────────────────────

class _Model:
    def map_frac_to_metres(self, x, y, map_id):
        return (x * 10.0, y * 10.0)

    def metres_to_map_frac(self, x, y, map_id):
        return (x / 10.0, y / 10.0)

    def room_geometry_m(self):
        return {"Lounge": {"type": "poly", "floor_id": "ground",
                           "points_m": [[0, 0], [4, 0], [4, 2], [0, 2], [0, 0]]},
                "Office": {"type": "circle", "floor_id": "ground", "cx_m": 7.0, "cy_m": 1.0, "r_m": 1.0}}

    def room_meta(self):
        return {}

    def floor_base_elevations_m(self):
        return {"ground": 0.0}


def _pt(pid, room, readings, **extra):
    return {"id": pid, "map_id": "m", "x_frac": 0.2, "y_frac": 0.3, "x_m": 2.0, "y_m": 3.0,
            "floor_id": "ground", "room": room, "label": "", "device_id": "phone",
            "scanner_readings": [{"source": s, "name": s, "rssi_samples": [v] * 5, "mean_rssi": v,
                                  "std_rssi": 0.0, "sample_count": 5} for s, v in readings.items()],
            **extra}


EXISTING = [
    _pt("cp_kitchen", "Kitchen", {"a": -50.0, "b": -80.0}),
    _pt("cp_auto", "Office", {"a": -85.0, "b": -55.0}, label="[auto] tag"),
    _pt("cp_walk_office", "Office", {"a": -84.0, "b": -56.0}, source="room_walk", walk_id="rw_old"),
]


def _polls(base, n=90, seed=1):
    import random  # noqa: PLC0415
    rnd = random.Random(seed)
    return [{s: v + rnd.uniform(-3, 3) for s, v in base.items()} for _ in range(n)]


async def _walk_house(database, tmp_path, on: bool) -> tuple[Engine, CalibrationStore, SimpleNamespace]:
    """The legacy case's house: the setting, the model's rooms, a solver with a held-out score, and the real store."""
    coord = SimpleNamespace(_heldout={"knn": {"rooms_right_pc": 70, "spots": 30}}, heldout_cached=MagicMock(),
                            heldout_rerun=MagicMock(return_value=3), async_heldout=AsyncMock())
    engine, cal = await _engine(database, tmp_path, points=EXISTING, model={"k": 1},
                                settings={"calibration_room_walk": on},
                                extra={DATA_MODEL: _Model(), "presence_coordinator": coord})
    return engine, cal, coord


def _save_msg(**kw):
    """The fields as the bridge's schema gives them, with each default filled in."""
    return {"room": "Lounge", "map_id": "m", "device_id": "phone", "duration_s": 90,
            "polls": _polls({"a": -60.0}), "replace": False, **kw}


async def test_off_the_commands_do_nothing(database, tmp_path):
    for name, data in ((PREVIEW, {"room": "Lounge", "polls": []}), (WALK_SAVE, _save_msg())):
        engine, cal, _coord = await _walk_house(database, tmp_path, False)
        assert _refused(await commands.run(engine, name, data)) == ("off", "Walk a room is off in Settings")
        assert cal.data["points"] == EXISTING
        assert (await _saved(engine))["points"] == EXISTING


async def test_save_puts_the_walk_at_the_fabric_rooms_middle_and_never_waits_on_a_retest(database, tmp_path):
    engine, cal, coord = await _walk_house(database, tmp_path, True)
    r = _result(await commands.run(engine, WALK_SAVE, _save_msg()))
    assert r["ok"] and r["added"] == RW.WALK_SLICES and r["heldout_before"]["knn"]["rooms_right_pc"] == 70
    assert r["heldout_seq"] == 3
    assert cal.data["points"][:3] == EXISTING
    assert cal.data["room_walk"] == {"before": {"knn": {"rooms_right_pc": 70}}, "walk_id": r["walk_id"]}
    new = cal.data["points"][3:]
    assert all((p["x_m"], p["y_m"], p["floor_id"], p["map_id"]) == (2.0, 1.0, "ground", "m") for p in new)
    assert new[0]["x_frac"] == 0.2 and new[0]["y_frac"] == 0.1
    coord.heldout_rerun.assert_called_once_with()         # the re-test starts in the background
    coord.async_heldout.assert_not_called()             # and is never waited for
    assert (await _saved(engine))["room_walk"] == cal.data["room_walk"]


async def test_a_room_with_no_fabric_shape_is_refused(database, tmp_path):
    engine, cal, _coord = await _walk_house(database, tmp_path, True)
    assert _refused(await commands.run(engine, WALK_SAVE, _save_msg(room="Attic")))[0] == "no_room"
    assert cal.data["points"] == EXISTING


async def test_save_without_confirm_on_a_walked_room_asks_first(database, tmp_path):
    engine, cal, _coord = await _walk_house(database, tmp_path, True)
    assert _refused(await commands.run(engine, WALK_SAVE, _save_msg(room="Office")))[0] == "exists"
    assert cal.data["points"] == EXISTING


async def test_a_short_walk_is_not_saved(database, tmp_path):
    engine, cal, _coord = await _walk_house(database, tmp_path, True)
    assert _refused(await commands.run(engine, WALK_SAVE, _save_msg(polls=_polls({"a": -60.0}, n=3))))[0] == "too_short"
    assert cal.data["points"] == EXISTING


async def test_the_preview_is_the_summary_of_the_cleaned_walk_and_saves_nothing(database, tmp_path):
    """New: with the setting on, the preview is room_walk.summarize of the cleaned polls."""
    engine, cal, _coord = await _walk_house(database, tmp_path, True)
    polls = _polls({"a": -60.0, "b": -65.0})
    out = _result(await commands.run(engine, PREVIEW, {"room": "Lounge", "polls": polls}))
    excluded = cal.excluded_sources()
    assert out == RW.summarize(RW.clean_polls(polls, excluded), "Lounge", cal.list_points(), excluded)
    assert (await _saved(engine))["points"] == EXISTING


async def test_a_rooms_walk_is_removed_and_no_other_point(database, tmp_path):
    """New: only the room's room_walk points go, on the real store."""
    engine, cal, _coord = await _walk_house(database, tmp_path, True)
    assert _result(await commands.run(engine, WALK_REMOVE, {"room": "Kitchen"})) == {"ok": True, "removed": 0}
    assert _result(await commands.run(engine, WALK_REMOVE, {"room": "Office"})) == {"ok": True, "removed": 1}
    assert [p["id"] for p in (await _saved(engine))["points"]] == ["cp_kitchen", "cp_auto"]


# ── the automatic points of unpinned beacons, from tests/test_unpin_auto_points.py ──
#
# The legacy cases read what the Model tab offers through `calibration_get`, a read that stays with the bridge until
# its topic. Here they read it through `_unpinned`, the helper that gives that read its field `unpinned_auto`.

UNPIN_NOTE = "Before the automatic points of unpinned beacons were removed"
RECEIVER = "02:00:00:5A:5A:31"


def _upt(i, label, device="", x=1.0):
    return {"id": f"cp{i}", "label": label, "device_id": device, "x_m": x, "y_m": 2.0, "floor_id": "main",
            "scanner_readings": [{"source": "a", "mean_rssi": -60.0}]}


async def _pinned(database, tmp_path) -> SimpleNamespace:
    """The legacy fixture's house: the owner's points, a robot's, and the automatic points of three beacons, two of
    them pinned."""
    mine = [_upt(1, "by hand", "keys"), _upt(2, "Kitchen walk", "tag7"),
            _upt(3, "[robot] r1 Kitchen (tag 0.1 m above the floor)", "rt")]
    points = (mine + [_upt(10 + i, "[auto] Keys", "keys") for i in range(5)]
              + [_upt(20 + i, "[auto] [TV] Example TV", "tv") for i in range(4)]
              + [_upt(30 + i, "[auto] Bag", "bag") for i in range(3)])
    pins = {"keys": {"room": "Bedroom"}, "tv": {"room": "Living Room"}}
    mdl = SimpleNamespace(beacon_positions_m=lambda: dict(pins))
    engine, cal = await _engine(database, tmp_path, points=points, extra={DATA_MODEL: mdl})
    ok = {"backup": True}
    engine.bridge.handler = lambda _type, _data: messages.Result(ok=True, result=BACKUP_ID if ok["backup"] else None)
    return SimpleNamespace(engine=engine, cal=cal, pins=pins, mine=mine, ok=ok, mdl=mdl)


def _labels(h) -> list[str]:
    return sorted(p["label"] for p in h.cal.data["points"] if p["label"].startswith("[auto]"))


async def test_the_leftovers_of_beacons_unpinned_before_go_by_one_press(database, tmp_path):
    h = await _pinned(database, tmp_path)
    assert W._unpinned(h.cal, h.engine) == {"beacons": 1, "points": 3} and len(h.cal.data["points"]) == 15
    h.ok["backup"] = False
    assert _refused(await commands.run(h.engine, UNPINNED, {})) == ("backup_failed", REFUSAL)
    assert len(h.cal.data["points"]) == 15 and len((await _saved(h.engine))["points"]) == 15
    assert "unpinned_auto_removed" not in h.engine.counts
    h.ok["backup"] = True
    done = _result(await commands.run(h.engine, UNPINNED, {}))
    assert done == {"ok": True, "removed": 3, "unpinned_auto": {"beacons": 0, "points": 0}}
    assert [(r.type, r.data) for r in h.engine.bridge.asked] == _asked(UNPIN_NOTE) * 2
    # The pinned beacons' points stay, whatever they are called, and so do the owner's and the robot's.
    assert _labels(h) == ["[auto] Keys"] * 5 + ["[auto] [TV] Example TV"] * 4
    assert [p for p in h.cal.data["points"] if not p["label"].startswith("[auto]")] == h.mine
    assert len((await _saved(h.engine))["points"]) == 12 and h.engine.counts.get("unpinned_auto_removed") == 1
    again = _result(await commands.run(h.engine, UNPINNED, {}))
    assert again["removed"] == 0 and len(h.engine.bridge.asked) == 2                 # nothing to do: no backup made


async def test_pins_that_cannot_be_read_remove_nothing(database, tmp_path):
    """An unreadable pin list is not an empty one: nothing is offered and the press is refused, or every pinned
    beacon's points would go."""
    h = await _pinned(database, tmp_path)

    def _broken():
        raise RuntimeError("pins unreadable")
    h.mdl.beacon_positions_m = _broken
    assert W._unpinned(h.cal, h.engine) == {"beacons": 0, "points": 0}
    assert _refused(await commands.run(h.engine, UNPINNED, {})) == ("no_model", NOT_LOADED_MESSAGE)
    assert len(h.cal.data["points"]) == 15 and h.engine.bridge.asked == []


async def test_a_receivers_own_beacon_is_pinned_at_its_receiver_not_left_over(database, tmp_path):
    """With Receiver beacons on, each placed receiver's own beacon is a stored pin at the receiver, and the poll takes
    its automatic points (model_store.async_sync_receiver_beacon_pins). They count as pinned while the pin is stored,
    and as left over once the sync removes it."""
    from padspan_engine.receiver_beacons import receiver_beacon_key
    h = await _pinned(database, tmp_path)
    rb = receiver_beacon_key(RECEIVER)
    h.cal.data["points"] += [_upt(40 + i, "[auto] Kiosk - Example room", rb) for i in range(4)]
    h.pins[rb] = {"x_m": 3.0, "y_m": 4.0, "floor_id": "main", "kind": "receiver_beacon", "receiver": RECEIVER}
    assert W._unpinned(h.cal, h.engine) == {"beacons": 1, "points": 3}, "only the bag's points: the kiosk's beacon is pinned"
    done = _result(await commands.run(h.engine, UNPINNED, {}))
    assert done["removed"] == 3 and sum(p["device_id"] == rb for p in h.cal.data["points"]) == 4
    h.pins.pop(rb)
    assert W._unpinned(h.cal, h.engine) == {"beacons": 1, "points": 4}, "no pin stored now: they are left over"


# ── fields ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name,data", [
    (SAVE, {}), (SAVE, {"point": []}), (PREVIEW, {"room": "Lounge"}), (PREVIEW, {"polls": []}),
    (WALK_SAVE, {"polls": _polls({"a": -60.0})}), (WALK_SAVE, {"room": "Lounge"}), (WALK_REMOVE, {}),
    (WALK_REMOVE, {"room": 7}), (SWAP, {"old_source": "a"}), (SWAP, {"old_source": "a", "new_source": None}),
    (RELEARN, {"source": "a"}), (RELEARN, {"source": "a", "gain_db": "3"}), (RELEARN, {"source": "a", "gain_db": True}),
])
async def test_a_field_of_a_wrong_kind_fails_the_command_alone(database, tmp_path, name, data):
    """New: the bridge validates the fields. A field that the legacy schema requires, and that is missing or of a
    wrong kind, gets the reply `invalid_format`, and the store keeps its data."""
    engine, cal, _coord = await _walk_house(database, tmp_path, True)
    reply = await commands.run(engine, name, data)
    assert (reply.ok, reply.code) == (False, commands.INVALID)
    assert (await _saved(engine))["points"] == EXISTING


@pytest.mark.parametrize("name,refusal", [
    (DELETE, ("invalid_id", "Pick a calibration point first.")),
    (CLEAR_MAP, ("invalid_map_id", "Pick a floor plan first.")),
    (EVICT, ("invalid_key", "Pick a device first.")),
])
async def test_an_absent_field_that_the_schema_does_not_require_gets_the_legacy_handlers_own_answer(database, tmp_path,
                                                                                                    name, refusal):
    """New. The legacy schema names the point's id, the map's id and the key with a plain key, which the validation
    library takes as not required. So the legacy handler answered an absent one itself, and the engine's handler gives
    that answer, never `invalid_format`."""
    engine, cal = await _engine(database, tmp_path, points=EXISTING)
    assert _refused(await commands.run(engine, name, {})) == refusal
    assert engine.bridge.asked == [] and (await _saved(engine))["points"] == EXISTING


# ── a pack of beacons and its pinned points, from tests/test_shared_beacons.py ──
#
# The pack house of tests/engine/test_ws_objects.py: the engine's snapshot build, poll by poll, on the engine's
# database. The pack's id has a pin and a name, as in the legacy file's `_merged_house`.

def _auto_points(device: str, n: int, start: int = 0) -> list[dict]:
    return [{"id": f"cp_{device[-5:]}_{i}", "label": "[auto] Keys", "device_id": device, "x_m": 1.0, "y_m": 2.0,
             "floor_id": "main", "collected_at": f"2026-12-01T00:{start + i:02d}:00+00:00",
             "scanner_readings": [{"source": "kit", "mean_rssi": -60.0}]} for i in range(n)]


@pytest.fixture
def pack_house(monkeypatch, database, tmp_path):
    from tests.engine.test_ws_objects import _PackHouse
    made = []

    def _make(**kw):
        made.append(_PackHouse(monkeypatch, database, tmp_path / "data", **kw))
        return made[-1]
    yield _make
    for h in made:
        h.loop.close()


def _pinned_pack(pack_house, points: list[dict]):
    from padspan_engine.const import DATA_FABRIC
    from tests.engine import test_ws_objects as WO
    h = pack_house(labels={WO.PACK_ID: "Keys"})
    pins = h.engine.data[DOMAIN][DATA_FABRIC].data["beacon_positions_m"]
    pins[WO.PACK_ID] = {"x_m": 1.0, "y_m": 2.0, "floor_id": "main", "room": "Kitchen", "kind": "", "label": "Keys"}
    cal = CalibrationStore(h.engine)
    cal.data = {"points": points, "model": {}}
    h.engine.data[DOMAIN][DATA_CALIBRATION] = cal
    WO._pack(h.air, (WO.PA, WO.PB), said="public")
    objs = h.run(0, WO.PROVEN_BY)
    heir = next(k for k, o in WO._of(objs).items() if o.get("was_key"))
    assert set(pins) == {heir}
    return h, cal, heir, pins


def test_the_one_objects_points_are_still_a_pinned_beacons(pack_house) -> None:
    """The pin went to its beacon and the points kept the id they were taken
    under: 50 "from a beacon that is no longer pinned", with a button to
    delete them."""
    from padspan_engine.shared_beacons import pinned_keys
    from tests.engine.test_ws_objects import PACK_ID
    points = _auto_points(PACK_ID, 50) + _auto_points("ble:gone", 3)
    before = copy.deepcopy(points)
    h, cal, heir, pins = _pinned_pack(pack_house, points)
    assert cal.unpinned_auto(h.engine.data[DOMAIN][DATA_MODEL].beacon_positions_m()) == {"ble:gone": 3}
    assert W._unpinned(cal, h.engine) == {"beacons": 1, "points": 3}
    assert cal.data["points"] == before
    assert PACK_ID in pinned_keys(h.engine, pins) and heir in pinned_keys(h.engine, pins)


def test_those_points_are_safe_before_the_first_build_and_right_after_a_restore(pack_house) -> None:
    """The engine started, before any build has read which beacon has the pin; and in the seconds between a restore,
    which puts the pin back on the id, and the next build. The legacy case's restart is the engine's data without the
    record of the shared ids, which the database keeps. Its read of `calibration_get` stays with the bridge: here the
    press of the command reads the record first, and `_unpinned` reads it after."""
    from padspan_engine.const import DATA_SHARED_BEACONS
    from tests.engine import test_ws_objects as WO
    h, cal, heir, pins = _pinned_pack(pack_house, _auto_points(WO.PACK_ID, 50))
    stored.flush_all()
    dom = h.engine.data[DOMAIN]
    dom.pop(DATA_SHARED_BEACONS)
    dom.pop("shared_beacons_store", None)
    engine_bridge = h.engine.bridge
    engine_bridge.handler = lambda _type, _data: messages.Result(ok=True, result=BACKUP_ID)
    assert _result(h.loop.run_until_complete(commands.run(h.engine, UNPINNED, {})))["removed"] == 0
    assert DATA_SHARED_BEACONS in dom and engine_bridge.asked == []
    assert W._unpinned(cal, h.engine) == {"beacons": 0, "points": 0}
    h.run(WO.PROVEN_BY + 5, WO.PROVEN_BY + 10)
    cal.data["points"] += _auto_points(heir, 3, start=55)
    pins[WO.PACK_ID] = pins.pop(heir)          # the fabric as a backup had it
    assert W._unpinned(cal, h.engine) == {"beacons": 0, "points": 0}


# ── the read that the topic `calibration` gives, and the paged command for the points ──
# Each case is new. `calibration_points` is a command that the conversion adds (commands-added.json): the legacy read
# gave each point in one reply, and the plan file gives bulk data to a paged command.

POINTS = "padspan_ha/calibration_points"


async def test_the_read_gives_the_six_legacy_fields_from_the_store_and_the_solver(database, tmp_path):
    model = {"points": 3, "version": 7}
    heldout = {"n": 12, "median_m": 1.4}
    solver = SimpleNamespace(heldout_cached=lambda: heldout)
    engine, _cal = await _engine(database, tmp_path, points=_POINTS, model=model, extra={"presence_coordinator": solver})
    got = await W.calibration_get(engine)
    assert sorted(got) == ["auto_points", "heldout", "model", "points", "radio", "unpinned_auto"]
    assert [p["id"] for p in got["points"]] == ["a", "b", "c"] and got["model"] == model and got["heldout"] is heldout
    assert got["radio"] is None, "no radio model was made yet"
    assert got["unpinned_auto"] == {"beacons": 0, "points": 0} == got["auto_points"]
    # A solver that cannot give the result, and a result that fails, each give none: the tab never waits or fails.
    engine.data[DOMAIN]["presence_coordinator"] = SimpleNamespace()
    assert (await W.calibration_get(engine))["heldout"] is None

    def _fails():
        raise RuntimeError("no held-out run")
    engine.data[DOMAIN]["presence_coordinator"] = SimpleNamespace(heldout_cached=_fails)
    assert (await W.calibration_get(engine))["heldout"] is None


async def test_the_points_come_in_pages_with_the_place_of_the_next_one_and_the_revision(database, tmp_path):
    points = [_point(f"p{i}", "m1") for i in range(5)]
    engine, cal = await _engine(database, tmp_path, points=points)
    pages, after = [], 0
    while after is not None:
        got = _result(await commands.run(engine, POINTS, {"after": after, "limit": 2}))
        pages.append(([p["id"] for p in got["points"]], got["total"], got["next"], got["revision"]))
        after = got["next"]
    revision = cal.points_revision
    assert pages == [(["p0", "p1"], 5, 2, revision), (["p2", "p3"], 5, 4, revision), (["p4"], 5, None, revision)]
    # No field: the first 200 points. A place past the end, and a place below 0.
    assert [p["id"] for p in _result(await commands.run(engine, POINTS, {}))["points"]] == ["p0", "p1", "p2", "p3", "p4"]
    assert _result(await commands.run(engine, POINTS, {"after": 9})) == {"points": [], "total": 5, "next": None, "revision": revision}
    assert _result(await commands.run(engine, POINTS, {"after": -3, "limit": 1}))["points"][0]["id"] == "p0"
    # A change of the points gives each later page another revision, so a client that is between two pages starts again.
    cal.data["points"].append(_point("p5", "m1"))
    cal.rf_points_changed()
    later = _result(await commands.run(engine, POINTS, {"after": 4, "limit": 2}))
    assert ([p["id"] for p in later["points"]], later["total"], later["next"]) == (["p4", "p5"], 6, None)
    assert later["revision"] == revision + 1


async def test_a_page_holds_500_points_at_most_and_a_field_of_a_wrong_kind_is_refused(database, tmp_path):
    points = [{"id": f"p{i}"} for i in range(W.POINTS_PAGE_MAX + 20)]
    engine, _cal = await _engine(database, tmp_path, points=points)
    got = _result(await commands.run(engine, POINTS, {"limit": 100_000}))
    assert (len(got["points"]), got["next"], got["total"]) == (W.POINTS_PAGE_MAX, W.POINTS_PAGE_MAX, len(points))
    assert len(_result(await commands.run(engine, POINTS, {}))["points"]) == W.POINTS_PAGE == 200
    assert len(_result(await commands.run(engine, POINTS, {"limit": 0}))["points"]) == 1, "a page holds one point at least"
    # The bridge's schema gives both fields as whole numbers, so another kind is a fault of the bridge.
    for data in ({"after": "2"}, {"limit": 2.5}, {"after": True}, {"limit": None}):
        assert _refused(await commands.run(engine, POINTS, data))[0] == commands.INVALID, data
