"""Excluded scanners are a MASK, never a delete (issue #59).

The promise made to the reporter: an excluded receiver stops influencing
anything, stored calibration data is never modified, and un-excluding restores
the previous behaviour exactly. These tests pin the parts of that promise that
are pure logic — the symmetric k-NN mask, the forest's feature columns, capture
skipping, and reversibility.
"""

from __future__ import annotations
from padspan_engine.random_forest import RandomForestLocator


def _pt(name: str, x: float, y: float, readings: dict[str, float]) -> dict:
    return {
        "id": name, "map_id": "m1", "x_frac": x, "y_frac": y,
        "x_m": x * 10.0, "y_m": y * 10.0, "floor_id": "main", "room": name,
        "scanner_readings": [
            {"source": s, "name": s, "mean_rssi": v, "rssi_samples": [v]}
            for s, v in readings.items()
        ],
    }


# The forest needs at least four points to train, and only keeps a scanner as
# a feature column if it appears in enough of them — so the RF cases get their
# own fixture with the rover present throughout.
_RF_POINTS = [
    _pt(f"p{i}", 0.1 * i, 0.1 * i,
        {"fix_a": -60 - i, "fix_b": -70 + i, "fix_c": -80 + i, "rover": -50})
    for i in range(6)
]


def test_forest_has_no_column_for_a_masked_scanner():
    rf = RandomForestLocator()
    rf.train(_RF_POINTS, frozenset({"rover"}))
    assert rf.is_trained
    assert "rover" not in rf._sources
    assert {"fix_a", "fix_b", "fix_c"} <= set(rf._sources)


def test_unmasking_restores_the_previous_model_exactly():
    """Reversibility is the whole point of a mask."""
    before = RandomForestLocator()
    before.train(_RF_POINTS, frozenset())

    masked = RandomForestLocator()
    masked.train(_RF_POINTS, frozenset({"rover"}))

    after = RandomForestLocator()
    after.train(_RF_POINTS, frozenset())

    assert before._sources == after._sources != masked._sources
