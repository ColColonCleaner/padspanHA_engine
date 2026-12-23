
from __future__ import annotations
import random
from collections import OrderedDict
from types import SimpleNamespace as NS
from padspan_engine.const import DATA_OBJECT_HISTORY, DOMAIN
from padspan_engine.device_registry import DeviceRegistry
from padspan_engine.merge_guard import MergeGuard
from padspan_engine.object_store import ObjectStore


# ── MergeGuard.quick: the same answer, quicker ───────────────────────────────

def _guard_house(rnd: random.Random):
    macs = ["%02X:%02X:00:00:00:%02X" % (rnd.choice((0xC4, 0x10, 0x4A)), i % 7, i) for i in range(60)]

    def spell(a: str) -> str:
        return rnd.choice((a, a.lower(), "ble:" + a, "BLE:" + a.lower(), " " + a + " ", "ble: " + a,
                           "ibeacon:0000-1:2:3", "irk:" + a.replace(":", "").lower()))
    labels = ObjectStore.__new__(ObjectStore)
    labels._data = {spell(a).upper(): {"label": rnd.choice(("x", ""))} for a in rnd.sample(macs, 12)}
    reg = DeviceRegistry.__new__(DeviceRegistry)
    reg._devices, reg._index, reg._ephemeral, reg._dirty = {}, {}, OrderedDict(), False
    for i, a in enumerate(rnd.sample(macs, 10)):
        reg._devices[f"ps_{i:012x}"] = {"padspan_id": f"ps_{i:012x}", "identities": [{"kind": "mac", "value": spell(a)}]}
    reg._rebuild_index()
    for a in rnd.sample(macs, 8):
        reg.resolve_or_create(spell(a))          # ephemeral: no saved device
    settings = {"followed_addrs": [spell(a) for a in rnd.sample(macs, 5)]}
    hass = NS(data={DOMAIN: {
        "objects": labels, "device_registry": reg, "settings": NS(data=settings),
        "calibration": NS(data={"points": [{"device_id": spell(a)} for a in rnd.sample(macs, 4)]}),
        "model": NS(beacon_positions_m=lambda: {spell(a): {} for a in macs[:3]}),
    }})
    objs = []
    for a in macs:
        for _ in range(4):
            objs.append({"key": spell(a), "address": rnd.choice((a, a.lower(), "", None)),
                         "canonical_id": rnd.choice((None, spell(a))),
                         "all_addresses": rnd.sample([spell(a), spell(rnd.choice(macs))], rnd.randint(0, 2))})
    return hass, objs


def test_quick_gives_the_guards_answer_for_every_spelling():
    from padspan_engine import const as C
    assert (C.DATA_OBJECTS, C.DATA_DEVICE_REGISTRY, C.DATA_SETTINGS, C.DATA_CALIBRATION, C.DATA_MODEL) == (
        "objects", "device_registry", "settings", "calibration", "model")
    trues = 0
    for seed in range(40):
        hass, objs = _guard_house(random.Random(seed))
        guard = MergeGuard(hass)
        assert guard.ready
        for o in objs:
            want = guard(o)
            assert guard.quick(o) == want, (seed, o)
            trues += want
    assert trues > 500                    # the stores did name a good share of them
