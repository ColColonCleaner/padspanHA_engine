
from __future__ import annotations
from types import SimpleNamespace as NS
from padspan_engine.const import DATA_OBJECT_HISTORY, DOMAIN
from padspan_engine.merge_guard import MergeGuard


def test_quick_asks_the_guard_when_a_store_cannot_list_its_keys():
    asked = []
    store = NS(get=lambda k: None)                      # no all(): no quick no
    reg = NS(resolve=lambda k: asked.append(k), get=lambda p: None)
    hass = NS(data={DOMAIN: {"objects": store, "device_registry": reg, "settings": NS(data={}),
                             "calibration": NS(data={}), "model": NS(beacon_positions_m=dict)}})
    assert MergeGuard(hass).quick({"key": "ble:C4:00:00:00:00:01", "address": "C4:00:00:00:00:01"}) is False
    assert asked
