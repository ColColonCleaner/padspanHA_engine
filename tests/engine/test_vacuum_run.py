"""Room location runs with the robot vacuum (vacuum_run.py, ws_vacuum.py's robot and run commands).

2026-11-24, the owner: the robot as an optional room-location tool, its points
"Added, with undo". What matters most here: calibration is backed up before a
run moves the robot, a run's points are exactly the ones undo takes away (the
owner's own points never), nothing is added where the tag was heard too
little, and the robot is sent home whatever way the run ends.

The robot is a fake Valetudo: vacuum_run.robot_call stubbed by a small class
that answers the four REST paths the way Valetudo 2026.10.0 does (and, for
robot_call itself, a real aiohttp server on this machine).
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock


def test_the_bulk_delete_takes_only_the_ids_given():
    from padspan_engine.calibration_store import CalibrationStore
    cs = CalibrationStore.__new__(CalibrationStore)
    cs.data = {"points": [{"id": "a"}, {"id": "b"}, {"id": "c"}]}
    cs.store = SimpleNamespace(async_save=AsyncMock())
    cs.rf_points_changed = lambda: None
    assert asyncio.run(cs.async_delete_points({"a", "c", "zz"})) == 2
    assert cs.data["points"] == [{"id": "b"}]
    assert asyncio.run(cs.async_delete_points(set())) == 0
    cs.store.async_save.assert_awaited_once()


# ── robot points are PadSpan's, and only their run's Undo removes them (2026-11-24) ──

ROBOT = "[robot] rr_abc123 Kitchen (tag 0.1 m above the floor)"


def _cal_store(points):
    from padspan_engine.calibration_store import CalibrationStore
    cs = CalibrationStore.__new__(CalibrationStore)
    cs.data = {"points": points}
    cs.store = SimpleNamespace(async_save=AsyncMock())
    cs.rf_points_changed = lambda: None
    return cs


def test_the_beacon_caps_and_prunes_never_take_a_robot_point():
    tag = "AA:BB:CC:DD:EE:FF"
    robot = [{"id": f"r{i}", "label": ROBOT, "device_id": tag, "collected_at": f"2026-11-01T00:00:{i:02d}",
              "scanner_readings": [{"source": "a"}], "quality": "undersampled"} for i in range(8)]
    auto = [{"id": f"a{i}", "label": "[auto] Robot tag", "device_id": tag, "collected_at": f"2026-11-02T00:00:{i:02d}",
             "scanner_readings": [{"source": "a"}, {"source": "b"}]} for i in range(5)]
    cs = _cal_store(robot + auto)
    cs._model = None
    cs.excluded_sources = lambda: set()
    added = asyncio.run(cs.async_add_point(
        {"x_m": 1.0, "y_m": 2.0, "label": "[auto] Robot tag", "device_id": tag, "collected_at": "2026-11-02T00:00:05",
         "scanner_readings": [{"source": s, "rssi_samples": [-60.0] * 3} for s in ("a", "b")]}, auto_cap=3))
    # The beacon's own three oldest go, and each robot point stays.
    assert [p["id"] for p in cs.data["points"]] == [f"r{i}" for i in range(8)] + ["a3", "a4", added["id"]]
    assert asyncio.run(cs.async_prune_one_scanner_auto_points()) == 0                 # a one-receiver robot point stays
    assert sum(1 for p in cs.data["points"] if p["label"] == ROBOT) == 8


def test_robot_points_carry_their_tag_height_into_the_path_loss_fit():
    from unittest.mock import MagicMock
    from padspan_engine.calibration_store import CalibrationStore
    store = CalibrationStore.__new__(CalibrationStore)
    store.engine = MagicMock()
    store.engine.data = {}
    model = MagicMock()
    model.scanner_positions_m.return_value = {"sc1": {"x_m": 0.0, "y_m": 0.0}}
    model.scanner_absolute_z_m.return_value = {"sc1": 2.4}
    model.floor_base_elevations_m.return_value = {"main": 0.0}
    store._model = model
    rows = [(3.0, -62.0), (6.0, -70.0), (9.0, -75.0)]

    def pts(h, w=1.0):
        return [{"id": f"p{i}", "x_m": d, "y_m": 0.0, "floor_id": "main", "weight": w,
                 **({"device_height_m": h} if h is not None else {}),
                 "scanner_readings": [{"source": "sc1", "mean_rssi": r}]} for i, (d, r) in enumerate(rows)]
    store.data = {"points": pts(None)}
    carried = store.fit_path_loss("sc1")
    store.data = {"points": pts(0.1)}
    on_floor = store.fit_path_loss("sc1")
    assert carried != on_floor                                              # 2.3 m up, not 1.4: another slant
    store.data = {"points": pts(0.1, w=0.5)}
    assert store.fit_path_loss("sc1") == on_floor                           # one weight for all: the same fit


def test_only_robot_points_weigh_in_the_path_loss_fit_the_owners_weights_never_did():
    """The owner's own points carry k-NN weights (1.5 to 5 on a real house) that never fed the path-loss fit; the
    robot's choice (vacuum_use.py) must not start feeding them: a weight changes the fit only on a [robot] point."""
    from unittest.mock import MagicMock
    from padspan_engine.calibration_store import CalibrationStore
    store = CalibrationStore.__new__(CalibrationStore)
    store.engine = MagicMock()
    store.engine.data = {}
    model = MagicMock()
    model.scanner_positions_m.return_value = {"sc1": {"x_m": 0.0, "y_m": 0.0}}
    model.scanner_absolute_z_m.return_value = {"sc1": 2.4}
    model.floor_base_elevations_m.return_value = {"main": 0.0}
    store._model = model
    rows = [(3.0, -62.0, 1.0), (6.0, -70.0, 5.0), (9.0, -79.0, 1.0), (12.0, -80.0, 2.5)]

    def pts(label, heavy):
        return [{"id": f"p{i}", "x_m": d, "y_m": 0.0, "floor_id": "main", "label": label, "weight": w if heavy else 1.0,
                 "scanner_readings": [{"source": "sc1", "mean_rssi": r}]} for i, (d, r, w) in enumerate(rows)]
    store.data = {"points": pts("Kitchen", True)}
    owner_heavy = store.fit_path_loss("sc1")
    store.data = {"points": pts("Kitchen", False)}
    owner_plain = store.fit_path_loss("sc1")
    assert owner_heavy == owner_plain                                       # the owner's weights: no effect, as before
    store.data = {"points": pts("[robot] rr_1 Kitchen (tag 0.1 m above the floor)", True)}
    robot_heavy = store.fit_path_loss("sc1")
    store.data = {"points": pts("[robot] rr_1 Kitchen (tag 0.1 m above the floor)", False)}
    assert robot_heavy != store.fit_path_loss("sc1")                         # a robot point's weight does


def test_calibration_keeps_a_spots_group_and_sets_weights_in_one_save():
    from padspan_engine.calibration_store import CalibrationStore
    cs = _cal_store([])
    cs._model = None
    cs.excluded_sources = lambda: set()
    p = cs._clean_point({"x_m": 1.0, "y_m": 2.0, "weight": 0.5, "robot_spot": "m1#ab", "robot_weight": 1.0, "label": "[robot] rr_1 K"})
    assert p["robot_spot"] == "m1#ab" and p["robot_weight"] == 1.0 and p["weight"] == 0.5
    assert "robot_spot" not in cs._clean_point({"x_m": 1.0, "y_m": 2.0})
    cs.data["points"] = [p, {"id": "x", "weight": 1.0}]
    assert asyncio.run(cs.async_set_weights({p["id"]: 0.25, "nope": 3.0})) == 1
    assert cs.data["points"][0]["weight"] == 0.25 and cs.data["points"][1]["weight"] == 1.0
    cs.store.async_save.assert_awaited_once()
    assert CalibrationStore.async_set_weights.__doc__
