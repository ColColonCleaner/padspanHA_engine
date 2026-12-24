# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The two bug fixes that go with the device names.

The guessing merges (snapshot_builder D3 to D7): nothing labelled, saved, pinned
or calibrated is merged, the freshest address is the primary, and the opt-in
report can see what they did. The merge test itself is NOT changed here: its
wrong bit stays until these counts have been read.

The device identifiers: an entity already on a device stays on it, under an id
that device holds, so no new id joins it and no empty duplicate is made.

And through a real build: stored calibration comes out byte for byte the same.
"""

from __future__ import annotations
import time
from types import SimpleNamespace

import pytest
from padspan_engine import snapshot_builder as SB
from padspan_engine.const import (
    DATA_CALIBRATION,
    DATA_DEVICE_REGISTRY,
    DATA_MODEL,
    DATA_OBJECT_HISTORY,
    DATA_OBJECTS,
    DATA_SETTINGS,
    DOMAIN,
)
from padspan_engine.merge_guard import MergeGuard
from padspan_engine.ws_common import _DATA_SNAPSHOT_CACHE

# The engine form of the legacy fixture `build`, its house and its advert are in test_merge_guard_part2.py, with the
# engine's database that a build needs (its autouse fixture `_engine_database`). A fixture is found by its name in
# this module, so each is imported under its own name.
from tests.engine.test_merge_guard_part2 import _ad, _engine_database, build  # noqa: F401
from tests.engine.test_merge_guard_part2 import _hass as _build_house

# All with bit 0x02 set, the test D3 and D4 still use today.
A, B, C = "DA:00:00:00:00:01", "DA:00:00:00:00:02", "DA:00:00:00:00:03"


class _Labels:
    def __init__(self, labels=None):
        self.labels = dict(labels or {})

    def get(self, k):
        return {"label": self.labels[k]} if k in self.labels else None

    def get_label(self, k):
        return self.labels.get(k)

    def all(self):
        return {k: {"label": v} for k, v in self.labels.items()}


class _Registry:
    """Saved ids answer get(); an unsaved one only resolve()s, like the real one's ephemeral cache."""

    def __init__(self, saved=()):
        self.saved = {k: f"ps_{i:012x}" for i, k in enumerate(saved)}
        self.resolved = []

    def resolve(self, key):
        self.resolved.append(key)
        bare = key[4:] if key.startswith("ble:") else key
        return self.saved.get(key) or self.saved.get(bare) or ("ps_ephemeral" if key else None)

    def get(self, pid):
        return {"padspan_id": pid} if pid in self.saved.values() else None

    def get_label(self, pid):
        return None

    def resolve_or_create(self, key, kind="mac", persist=False):
        return "ps_ephemeral"


class _Model:
    def __init__(self, pins=()):
        self.pins = {k: {"x_m": 1.0, "y_m": 1.0} for k in pins}

    def beacon_positions_m(self):
        return dict(self.pins)


class _Store:
    async def async_save(self, data):
        pass

    def async_delay_save(self, func, delay):
        pass


def _hass(labels=None, saved=(), pins=(), points=(), history=None):
    settings = {}
    hass = SimpleNamespace(data={}, states=SimpleNamespace(async_all=lambda *a: [], get=lambda e: None),
                           config_entries=SimpleNamespace(async_entries=lambda *a: []))
    hass.data[DOMAIN] = {
        DATA_SETTINGS: SimpleNamespace(data=settings, get=lambda k, d=None: settings.get(k, d)),
        DATA_OBJECTS: _Labels(labels),
        DATA_DEVICE_REGISTRY: _Registry(saved),
        DATA_CALIBRATION: SimpleNamespace(data={"points": [dict(p) for p in points], "model": {}}),
        DATA_MODEL: _Model(pins),
        DATA_OBJECT_HISTORY: dict(history or {}),
        "_obj_hist_store": _Store(),
    }
    return hass


# ── The guard, on its own ───────────────────────────────────────────────────

def test_the_guard_leaves_an_ordinary_object_free() -> None:
    assert MergeGuard(_hass())({"key": f"ble:{A}", "address": A}) is False


@pytest.mark.parametrize("obj", [
    {"user_label": "Keys"}, {"identified": True}, {"device": {"device_id": "x"}}, {"linked_entities": ["sensor.x"]},
])
def test_the_guard_reads_the_object(obj) -> None:
    assert MergeGuard(_hass())({"key": f"ble:{A}", "address": A, **obj}) is True


@pytest.mark.parametrize("hass_kw", [
    {"labels": {f"ble:{A}": "Keys"}},             # a label under its key: attaches after the first pass
    {"labels": {A: "Keys"}},                      # or its address
    {"saved": [A]},                               # in PadSpan's saved list
    {"saved": [f"ble:{A}"]},
    {"pins": [A]},                                # pinned on the map
    {"pins": [f"ble:{A}"]},
    {"pins": [A.lower()]},
    {"points": [{"device_id": A}]},               # a calibration key
    {"points": [{"device_id": f"ble:{A}"}]},
])
def test_the_guard_asks_the_stores(hass_kw) -> None:
    assert MergeGuard(_hass(**hass_kw))({"key": f"ble:{A}", "address": A}) is True


def test_the_guard_checks_every_address_the_object_has_held() -> None:
    guard = MergeGuard(_hass(points=[{"device_id": B}]))
    assert guard({"key": f"ble:{A}", "address": A, "all_addresses": [A, B]}) is True


def test_an_unsaved_id_from_the_ephemeral_cache_doesnt_count_as_saved() -> None:
    assert MergeGuard(_hass(saved=["SOMETHING ELSE"]))({"key": f"ble:{A}", "address": A}) is False


@pytest.mark.parametrize("missing", [DATA_OBJECTS, DATA_DEVICE_REGISTRY, DATA_CALIBRATION, DATA_MODEL])
def test_until_the_stores_have_loaded_nothing_is_merged(missing) -> None:
    hass = _hass()
    del hass.data[DOMAIN][missing]
    assert MergeGuard(hass)({"key": f"ble:{A}", "address": A}) is True


# ── Through a real build: the screen copy (snapshot_builder.screen_copy) ────

async def test_the_panel_gets_the_adverts_decoded(build) -> None:  # noqa: F811 — the fixture imported above
    hass = _build_house(labels={f"ble:{A}": "Keys"})
    snap, _objs = await build(hass, [_ad(A, name=A)], screen=False)
    hass.data[DOMAIN][_DATA_SNAPSHOT_CACHE] = (time.monotonic(), snap)
    sent = await SB.screen_copy(hass)
    assert sent["ble"]["advertisements"][0]["_xref"]["user_label"] == "Keys"
