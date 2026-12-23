"""Unit tests for pure helper/math functions in calibration_store.py."""

from __future__ import annotations
from unittest.mock import AsyncMock, MagicMock

import pytest

from padspan_engine.calibration_store import (
    CalibrationStore,
    GRID_N,
    KNN_K,
    SIGMA_CELLS,
    _gaussian,
    _mean,
    _std,
    _summarize_room_confusion,
)
from padspan_engine.random_forest import RandomForestLocator


# ---------------------------------------------------------------------------
# Inline helpers — self-contained, no conftest dependency
# ---------------------------------------------------------------------------


def _make_store(points: list[dict] | None = None) -> CalibrationStore:
    """Create a CalibrationStore backed by mocks with optional seed data."""
    hass = MagicMock()
    store = CalibrationStore.__new__(CalibrationStore)
    store.engine = hass
    store.store = AsyncMock()
    store.store.async_load = AsyncMock(return_value=None)
    store.store.async_save = AsyncMock()
    store.data = {"points": list(points or []), "model": {}}
    store._rf = RandomForestLocator()
    store._model = None
    return store


def _make_point(
    *,
    map_id: str = "map1",
    x_frac: float = 0.5,
    y_frac: float = 0.5,
    x_m: float | None = None,
    y_m: float | None = None,
    room: str = "living",
    readings: dict[str, float] | None = None,
) -> dict:
    """Build a calibration point dict with scanner_readings from a {source: rssi} map."""
    scanner_readings = []
    for src, rssi in (readings or {}).items():
        scanner_readings.append({
            "source": src,
            "name": src,
            "rssi_samples": [rssi],
            "mean_rssi": rssi,
            "std_rssi": 0.0,
            "sample_count": 1,
        })
    out = {
        "id": f"cp_{x_frac}_{y_frac}",
        "map_id": map_id,
        "x_frac": x_frac,
        "y_frac": y_frac,
        "floor_id": "floor1",
        "room": room,
        "label": "",
        "device_id": "dev1",
        "collected_at": "2026-01-15T12:00:00+00:00",
        "duration_s": 15,
        "scanner_readings": scanner_readings,
    }
    # Points are metre-native now. Synthetic fixtures derive metres from the
    # fraction they were written with (10 m map) unless told otherwise, so a
    # test that only cares about RSSI still gets a locatable point.
    out["x_m"] = x_m if x_m is not None else round(x_frac * 10.0, 3)
    out["y_m"] = y_m if y_m is not None else round(y_frac * 10.0, 3)
    return out


def _remap_point(x_m: float, y_m: float, map_id: str = "map1", x_frac: float = 0.5, y_frac: float = 0.5) -> dict:
    p = _make_point(map_id=map_id, x_frac=x_frac, y_frac=y_frac)
    p["x_m"] = x_m
    p["y_m"] = y_m
    return p


# ---------------------------------------------------------------------------
# End-to-end chain repro (issue #56): a 3D-alignment-style save demotes the
# master map, the transform recompute rebases the origin from stack offsets,
# and the calibration remap — driven by the REAL ModelStore math, not a stub —
# must refuse to destroy the points.
# ---------------------------------------------------------------------------

from padspan_engine.model_store import ModelStore  # noqa: E402


def _real_model(transform: dict) -> ModelStore:
    m = ModelStore.__new__(ModelStore)
    m.engine = MagicMock()
    m.store = AsyncMock()
    m.store.async_save = AsyncMock()
    m.data = {"map_transforms": {"map1": dict(transform)}}
    return m


async def test_issue56_chain_origin_rebase_cannot_destroy_calibration() -> None:
    """Replays erkr's #56 damage steps against real transform math.

    Ground map measured as master: origin (0,0), 10m x 8m.  Points recorded
    in metres well inside the map.  The 3D alignment save flips is_master
    off and leaves stack offsets, after which the recompute path derives
    origin = offset * scale — here (6.0, 4.0) — so most points re-derive to
    negative fracs.  Pre-0.22.3 the remap clamped them all to (0,0); now it
    must abort and leave every frac untouched.
    """
    model = _real_model({
        "origin_x_m": 0.0, "origin_y_m": 0.0,
        "scale_x_m": 10.0, "scale_y_m": 8.0,
        "rotation_rad": 0.0, "floor_id": "main",
    })
    pts = [
        _remap_point(2.0, 2.0, x_frac=0.2, y_frac=0.25),
        _remap_point(3.0, 3.2, x_frac=0.3, y_frac=0.4),
        _remap_point(5.0, 4.0, x_frac=0.5, y_frac=0.5),
    ]
    cal = _make_store(pts)
    cal._model = model

    # Sanity: with the healthy transform the remap is a faithful no-op-ish
    # rewrite (fracs re-derive to their stored values).
    count = await cal.async_remap_from_metres("map1")
    assert count == 3
    assert cal.data["points"][0]["x_frac"] == pytest.approx(0.2)

    # The 3D-save consequence: origin rebased from stack offsets
    # (model_store.async_recompute_transform_for_map non-master branch:
    # origin = x_offset * scale) — is_master flipped off with offsets 0.6/0.5.
    model.data["map_transforms"]["map1"]["origin_x_m"] = 0.6 * 10.0
    model.data["map_transforms"]["map1"]["origin_y_m"] = 0.5 * 8.0

    # All three points now re-derive negative (e.g. (2-6)/10 = -0.4) —
    # exactly the condition that used to clamp the whole floor to (0,0).
    fx, fy = model.metres_to_map_frac(2.0, 2.0, "map1")
    assert fx < -0.05 and fy < -0.05

    count = await cal.async_remap_from_metres("map1")
    assert count == 0  # aborted as degenerate
    for p, (ox, oy) in zip(cal.data["points"], [(0.2, 0.25), (0.3, 0.4), (0.5, 0.5)]):
        assert p["x_frac"] == pytest.approx(ox)
        assert p["y_frac"] == pytest.approx(oy)
        assert (p["x_frac"], p["y_frac"]) != (0.0, 0.0)


# ---------------------------------------------------------------------------
# Re-anchor: the explicit, guarded way to change a map's world pose
# ---------------------------------------------------------------------------


async def test_reanchor_repairs_corrupted_origin() -> None:
    """The #56 recovery: metres are truth, an explicit re-anchor to the
    correct origin re-derives the pins back to consistency."""
    model = _real_model({
        "origin_x_m": 6.0, "origin_y_m": 4.0,        # corrupted by 3D-save flip
        "scale_x_m": 10.0, "scale_y_m": 8.0,
        "rotation_rad": 0.0, "floor_id": "main",
    })
    pts = [
        _remap_point(2.0, 2.0, x_frac=0.2, y_frac=0.25),
        _remap_point(3.0, 3.2, x_frac=0.3, y_frac=0.4),
        _remap_point(5.0, 4.0, x_frac=0.5, y_frac=0.5),
    ]
    cal = _make_store(pts)
    cal._model = model

    res = await model.async_reanchor_map(
        "map1", {"stack": {}}, cal,
        origin_x_m=0.0, origin_y_m=0.0, rotation_rad=0.0,
    )
    assert res["ok"] is True
    assert res["cal_points_remapped"] == 3
    t = model.data["map_transforms"]["map1"]
    assert t["origin_x_m"] == 0.0 and t["origin_y_m"] == 0.0
    assert t["origin_anchored"] is True
    # Pins re-derive to fracs consistent with their metres again.
    assert cal.data["points"][0]["x_frac"] == pytest.approx(0.2)
    assert cal.data["points"][0]["y_frac"] == pytest.approx(0.25)
    assert cal.data["points"][2]["x_frac"] == pytest.approx(0.5)
    # Metres untouched (write-once).
    assert cal.data["points"][0]["x_m"] == 2.0


async def test_reanchor_refuses_stranding_pose() -> None:
    """A pose that lands most pins off the map is refused with NO writes."""
    model = _real_model({
        "origin_x_m": 0.0, "origin_y_m": 0.0,
        "scale_x_m": 10.0, "scale_y_m": 8.0,
        "rotation_rad": 0.0, "floor_id": "main",
    })
    pts = [
        _remap_point(2.0, 2.0, x_frac=0.2, y_frac=0.25),
        _remap_point(5.0, 4.0, x_frac=0.5, y_frac=0.5),
    ]
    cal = _make_store(pts)
    cal._model = model

    res = await model.async_reanchor_map(
        "map1", {"stack": {}}, cal,
        origin_x_m=100.0, origin_y_m=100.0, rotation_rad=0.0,
    )
    assert res["ok"] is False
    assert res["error"] == "points_out_of_range"
    assert res["out_of_range"] == 2
    # Rolled back in memory, nothing persisted, fracs untouched.
    t = model.data["map_transforms"]["map1"]
    assert t["origin_x_m"] == 0.0 and t["origin_y_m"] == 0.0
    model.store.async_save.assert_not_awaited()
    cal.store.async_save.assert_not_awaited()
    assert cal.data["points"][0]["x_frac"] == pytest.approx(0.2)


async def test_reanchor_with_no_pose_moves_nothing_and_still_re_derives() -> None:
    """With NO field stated this is a no-op that still runs the guard.

    It used to derive the pose from the stack — "make the world match the
    display", with `(0,0)` for whichever map carried the master flag. There is
    no display-only copy to match: the stack is derived from this record, so
    reading it here would be the record being re-derived from itself. The pins
    still re-derive, which is what makes this the idempotence path.
    """
    model = _real_model({
        "origin_x_m": 0.0, "origin_y_m": 0.0,
        "scale_x_m": 10.0, "scale_y_m": 8.0,
        "rotation_rad": 0.0, "floor_id": "main",
    })
    pts = [_remap_point(2.0, 2.0, x_frac=0.9, y_frac=0.9)]  # frac stale
    cal = _make_store(pts)
    cal._model = model

    res = await model.async_reanchor_map("map1", {"stack": {}}, cal)
    assert res["ok"] is True
    t = model.data["map_transforms"]["map1"]
    assert t["origin_x_m"] == 0.0 and t["origin_y_m"] == 0.0
    assert cal.data["points"][0]["x_frac"] == pytest.approx(0.2)  # repaired
    assert cal.data["points"][0]["y_frac"] == pytest.approx(0.25)


async def test_reanchor_unmeasured_map_errors() -> None:
    """No transform (or no scale) → nothing to re-anchor."""
    model = _real_model({"floor_id": "main"})
    res = await model.async_reanchor_map("map1", {"stack": {}}, None)
    assert res == {"ok": False, "error": "not_measured"}


async def test_reanchor_with_rotation_repairs_pins() -> None:
    """The rotation half of the pose works through the repair path: pins
    re-derive through the rotated frame and round-trip back to their metres."""
    import math as _math
    model = _real_model({
        "origin_x_m": 6.0, "origin_y_m": 4.0,        # corrupt
        "scale_x_m": 10.0, "scale_y_m": 8.0,
        "rotation_rad": 0.0, "floor_id": "main",
    })
    rot = _math.pi / 6                                # re-anchor to 30°
    # Pins whose metres sit inside the ROTATED frame at origin (1, 1).
    def _world(fx, fy):
        dx, dy = fx * 10.0, fy * 8.0
        return (1.0 + dx * _math.cos(rot) - dy * _math.sin(rot),
                1.0 + dx * _math.sin(rot) + dy * _math.cos(rot))
    targets = [(0.2, 0.25), (0.5, 0.5), (0.8, 0.4)]
    pts = [_remap_point(*_world(fx, fy), x_frac=0.9, y_frac=0.9)
           for fx, fy in targets]
    cal = _make_store(pts)
    cal._model = model

    res = await model.async_reanchor_map(
        "map1", {"stack": {}}, cal,
        origin_x_m=1.0, origin_y_m=1.0, rotation_rad=rot,
    )
    assert res["ok"] is True
    assert res["cal_points_remapped"] == 3
    t = model.data["map_transforms"]["map1"]
    assert t["rotation_rad"] == pytest.approx(rot, abs=1e-6)
    for p, (fx, fy) in zip(cal.data["points"], targets):
        assert p["x_frac"] == pytest.approx(fx, abs=1e-3)
        assert p["y_frac"] == pytest.approx(fy, abs=1e-3)


async def test_reanchor_partial_explicit_pose_keeps_other_fields() -> None:
    """Giving only origin_x_m selects the explicit branch; the unspecified
    fields come from the stored transform, not the stack."""
    model = _real_model({
        "origin_x_m": 6.0, "origin_y_m": 4.0,
        "scale_x_m": 10.0, "scale_y_m": 8.0,
        "rotation_rad": 0.25, "floor_id": "main",
    })
    res = await model.async_reanchor_map(
        "map1", {"stack": {"is_master": True, "rotation": 90}}, None,
        origin_x_m=2.0,
    )
    assert res["ok"] is True
    t = model.data["map_transforms"]["map1"]
    assert t["origin_x_m"] == 2.0                    # explicit
    assert t["origin_y_m"] == 4.0                    # from stored, NOT stack
    assert t["rotation_rad"] == pytest.approx(0.25)  # from stored, NOT stack


async def test_reanchor_does_not_adopt_orphans() -> None:
    """Re-anchor must not adopt foreign orphan pins (map_id='') — a wrong
    pose would claim them and the guard would then refuse the corrective
    re-anchor: a one-way ratchet (lean-review finding)."""
    model = _real_model({
        "origin_x_m": 0.0, "origin_y_m": 0.0,
        "scale_x_m": 10.0, "scale_y_m": 8.0,
        "rotation_rad": 0.0, "floor_id": "main",
    })
    pts = [
        _remap_point(5.0, 4.0, x_frac=0.5, y_frac=0.5),                # owned
        _remap_point(12.0, 12.0, map_id="", x_frac=0.1, y_frac=0.1),   # orphan
    ]
    cal = _make_store(pts)
    cal._model = model

    # Wrong pose (4,4): owned pin still in range, orphan lands in range too.
    res = await model.async_reanchor_map(
        "map1", {"stack": {}}, cal,
        origin_x_m=4.0, origin_y_m=4.0, rotation_rad=0.0,
    )
    assert res["ok"] is True
    assert cal.data["points"][1]["map_id"] == ""      # NOT adopted
    # The corrective re-anchor back to (0,0) is therefore still possible.
    res2 = await model.async_reanchor_map(
        "map1", {"stack": {}}, cal,
        origin_x_m=0.0, origin_y_m=0.0, rotation_rad=0.0,
    )
    assert res2["ok"] is True
    assert cal.data["points"][0]["x_frac"] == pytest.approx(0.5)      # restored
    # Normal map-save remap still adopts (behavior unchanged elsewhere).
    n = await cal.async_remap_from_metres("map1")
    assert cal.data["points"][1]["map_id"] == ""       # 12,12 out of range anyway
    assert n >= 1


async def test_reanchor_rolls_back_on_remap_failure() -> None:
    """A downstream save failure must not leave the new pose persisted over
    old fracs — full rollback of transform + calibration (codex review)."""
    model = _real_model({
        "origin_x_m": 6.0, "origin_y_m": 4.0,
        "scale_x_m": 10.0, "scale_y_m": 8.0,
        "rotation_rad": 0.0, "floor_id": "main",
    })
    pts = [_remap_point(2.0, 2.0, x_frac=0.9, y_frac=0.9)]
    cal = _make_store(pts)
    cal._model = model
    cal.store.async_save = AsyncMock(side_effect=OSError("disk full"))

    res = await model.async_reanchor_map(
        "map1", {"stack": {}}, cal,
        origin_x_m=0.0, origin_y_m=0.0, rotation_rad=0.0,
    )
    assert res["ok"] is False
    assert res["error"] == "remap_failed"
    t = model.data["map_transforms"]["map1"]
    assert t["origin_x_m"] == 6.0 and t["origin_y_m"] == 4.0   # rolled back
    assert cal.data["points"][0]["x_frac"] == pytest.approx(0.9)  # restored
