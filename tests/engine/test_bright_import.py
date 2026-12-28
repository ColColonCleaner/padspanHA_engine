"""PadSpan Bright → PadSpan HA import (bright_import.py).

Guard 5 of the Bright plan: back up first, refuse a non-empty target, merge
never. Plus the mechanics — file to file through HA's Store, the map images,
the receipt stamped into settings, the licence carry-over, and the reload.
"""

from __future__ import annotations
import json
from pathlib import Path

import pytest

from padspan_engine import bright_import as bi
from padspan_engine.const import (
    DATA_FABRIC, DATA_MAPS, DATA_MODEL, DATA_SETTINGS, DOMAIN,
    FABRIC_STORE_KEY, HOUSE3D_STORE_KEY, MAPS_STORE_KEY, MODEL_STORE_KEY, SETTINGS_STORE_KEY,
)


# In the generated Bright edition the source and target domains are the same
# and the importer is inert by design (test_a_bright_build_imports_nothing
# proves the rule from the full side) — there is nothing here to exercise.
pytestmark = pytest.mark.skipif(bi.BRIGHT_DOMAIN == DOMAIN, reason="a Bright build has no importer")


# ── a hass with a real .storage on disk ──────────────────────────────────────

class _FileStore:
    """Enough of homeassistant.helpers.storage.Store to write the file."""
    def __init__(self, hass, version, key):
        self.path = Path(hass.config.path(".storage")) / key
        self.key = key
        self.version = version

    async def async_save(self, data):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"version": self.version, "minor_version": 1,
                                         "key": self.key, "data": data}), encoding="utf-8")

    async def async_load(self):
        if not self.path.is_file():
            return None
        return json.loads(self.path.read_text(encoding="utf-8")).get("data")


_HOUSE_FABRIC = {
    "floors": {"main": {"rooms": {"Kitchen": {"type": "poly", "points_m": [[0, 0], [4, 0], [4, 3], [0, 3]], "floor_id": "main"}}}},
    "light_positions_m": {"light.k": {"x_m": 1.0, "y_m": 1.5, "floor_id": "main"}},
    "rf_barriers_m": [{"id": "w1", "x1_m": 0, "y1_m": 0, "x2_m": 4, "y2_m": 0}],
    "history": [],
}
_HOUSE_MODEL = {"floors": [{"id": "main", "name": "Main", "level": 0}], "map_transforms": {"m1": {"scale": 1}}}
_HOUSE_MAPS = {"maps": [{"id": "m1", "name": "Main plan", "filename": "m1.png"}]}


@pytest.fixture(autouse=True)
def _file_store(monkeypatch):
    monkeypatch.setattr(bi, "Store", _FileStore)


# ── target_contents ───────────────────────────────────────────────────────────

def test_target_contents_names_what_is_there():
    assert bi.target_contents(None, None, None) == []
    assert bi.target_contents({"floors": {}}, {}, {"maps": []}) == []
    got = bi.target_contents(_HOUSE_FABRIC, _HOUSE_MODEL, _HOUSE_MAPS)
    assert got == ["1 floor", "1 room", "1 placed light", "1 wall", "1 map transform", "1 map"]
    # A floor with no rooms is still a floor someone made.
    assert bi.target_contents({"floors": {"main": {"rooms": {}}}}, {}, {}) == ["1 floor"]
    # Legacy: shapes in the model only.
    assert bi.target_contents({}, {"room_geometry_m": {"A": {}, "B": {}}}, {}) == ["2 room shapes (model)"]



# ── Live Aboard's furniture (P2) ──────────────────────────────────────────────

_FURNITURE = {"schema": 1, "pieces": {"fur_1a2b3c4d": {"id": "fur_1a2b3c4d", "recipe": {"kind": "sofa"}},
                                      "fur_00000001": {"id": "fur_00000001", "recipe": {"kind": "bed"}}}}


def test_target_contents_counts_the_furniture():
    assert bi.target_contents(None, None, None, _FURNITURE) == ["2 pieces of furniture"]
    one = {"pieces": {"fur_1a2b3c4d": {}}}
    assert bi.target_contents(_HOUSE_FABRIC, None, None, one)[-1] == "1 piece of furniture"
    assert bi.target_contents(None, None, None, {"schema": 1, "pieces": {}, "lights": {"light.a": {"z_m": 1}}}) == []
    assert bi.target_contents(None, None, None, {"schema": 2, "pieces": [{"id": "fur_1"}]}) == ["1 piece of furniture"]
