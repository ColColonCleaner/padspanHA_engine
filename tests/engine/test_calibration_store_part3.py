"""Unit tests for pure helper/math functions in calibration_store.py.

The cases of the commands of ws_calibration.py that this file held are in tests/engine/test_ws_calibration.py: the
clear of a map's points, the swap and the relearn of a receiver, the refusal of a point with no metre scale, and a
clear on purpose that moves the report's marker.
"""

from __future__ import annotations
from unittest.mock import AsyncMock, MagicMock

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


# ---------------------------------------------------------------------------
# Tests: async_clear_map dirty-check (detached points must persist)
# ---------------------------------------------------------------------------


class TestClearMap:
    """Tests for CalibrationStore.async_clear_map()."""

    async def test_detached_points_are_persisted(self) -> None:
        """When every point on the map has metres (detach, not delete), the
        map_id='' mutation must still be saved and coverage invalidated."""
        pt = _make_point(map_id="mapA", readings={"s1": -50.0})
        pt["x_m"] = 3.0
        pt["y_m"] = 4.0
        store = _make_store(points=[pt])
        store.data["model"] = {"coverage_by_map": {"mapA": {"grid": []}}}

        removed = await store.async_clear_map("mapA")

        assert removed == 0  # detached, not deleted
        assert store.data["points"][0]["map_id"] == ""
        store.store.async_save.assert_awaited_once()
        assert "mapA" not in store.data["model"]["coverage_by_map"]

    async def test_untouched_map_does_not_save(self) -> None:
        """Clearing a map with no points must not persist or retrain."""
        pt = _make_point(map_id="mapA", readings={"s1": -50.0})
        store = _make_store(points=[pt])

        removed = await store.async_clear_map("mapZ")

        assert removed == 0
        store.store.async_save.assert_not_awaited()

    async def test_clear_button_deletes_metre_points(self) -> None:
        """Settings' per-map Clear asks to delete the points; detaching kept
        them in k-NN while hiding them from the map, and reported 0."""
        pt = _make_point(map_id="mapA", readings={"s1": -50.0})
        pt["x_m"] = 3.0
        other = _make_point(map_id="mapB", readings={"s1": -60.0})
        other["x_m"] = 1.0
        store = _make_store(points=[pt, other])

        removed = await store.async_clear_map("mapA", delete=True)

        assert removed == 1
        assert [p["map_id"] for p in store.data["points"]] == ["mapB"]
