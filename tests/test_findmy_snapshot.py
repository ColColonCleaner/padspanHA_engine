# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Find My tags through the REAL snapshot builder, history cache included.

Review round 10: every earlier Find My test fed hand-built snapshots, and
missed the object-history cache — which replays objects from earlier polls,
with their old fields, on every poll. A tag's next address is its own object
for the ~75 s before the link lands; the cache went on replaying that ghost
(claiming the live address), replayed the tag with an unlinked address, and
the Unlink button refused a different address than the one on screen.
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from custom_components.padspan_ha import findmy as F
from custom_components.padspan_ha import snapshot_builder as SB
from custom_components.padspan_ha import ws_objects as WO
from custom_components.padspan_ha.const import DATA_OBJECT_HISTORY, DATA_OBJECTS, DATA_SETTINGS, DOMAIN
from custom_components.padspan_ha.private_ble_resolver import PrivateBLEResolver

A = "D1:11:11:11:11:11"          # the address Keys was named and followed by
B = "E2:22:22:22:22:22"          # its next address
RADIOS = [{"source": "kit", "name": "kit", "area_name": "Kitchen"},
          {"source": "off", "name": "off", "area_name": "Office"}]
KITCHEN = {"kit": -50.0, "off": -88.0}


def _sep(key_byte=0x11):
    body = [0x12, 0x19, 1 << 4] + [key_byte] * 22 + [0x01, 0x00]
    return " ".join(f"0x{b:02X}" for b in body)


def _ads(addr, place, age=1.0, key_byte=0x11):
    return [{"address": addr, "source": s, "rssi": r, "age_s": age, "name": "",
             "manufacturer_data": {"76": _sep(key_byte)}, "service_data": {}, "service_uuids": [],
             "connectable": False} for s, r in place.items()]


class _Store:
    def __init__(self):
        self.saved = None

    async def async_load(self):
        return self.saved

    async def async_save(self, data):
        self.saved = data

    def async_delay_save(self, fn, delay):
        self.saved = fn()


class _ObjStore:
    def __init__(self, labels):
        self.labels = dict(labels)

    def get_label(self, k):
        return self.labels.get(str(k).upper())

    def get(self, k):
        k = str(k).upper()
        return {"label": self.labels[k]} if k in self.labels else None

    def all(self):
        return {k: {"label": v} for k, v in self.labels.items()}


def _make_house(monkeypatch, labels=None, followed=None):
    labels = {A: "Keys"} if labels is None else labels
    followed = [A] if followed is None else followed
    settings = {"mac_rotation_bridging": True, "followed_addrs": list(followed)}
    clock = {"t": 1_800_000_000.0}
    monkeypatch.setattr(time, "time", lambda: clock["t"])
    hass = SimpleNamespace(data={}, states=SimpleNamespace(async_all=lambda *a: [], get=lambda e: None),
                           config_entries=SimpleNamespace(async_entries=lambda *a: []))
    live = {"ads": []}
    bl = SimpleNamespace(get_snapshot=lambda max_ads=5000, max_age_s=14400: {
        "radios": [dict(r) for r in RADIOS],
        "advertisements": sorted([dict(a) for a in live["ads"] if a["age_s"] <= max_age_s], key=lambda a: a["age_s"]),
        "diag": {"ok": True, "errors": []}})
    bridge = F.FindMyBridge()
    hass.data[DOMAIN] = {
        DATA_SETTINGS: SimpleNamespace(data=settings, get=lambda k, d=None: settings.get(k, d)),
        DATA_OBJECTS: _ObjStore(labels), DATA_OBJECT_HISTORY: {},
        "_obj_hist_store": _Store(), "findmy_bridge": bridge, "findmy_bridge_store": _Store(),
    }
    resolver = PrivateBLEResolver(hass)

    async def _res(_h):
        return resolver

    monkeypatch.setattr(SB, "get_bluetooth_live", lambda _h: bl)
    monkeypatch.setattr(SB, "_get_ble_resolver", _res)

    async def poll(at, ads):
        clock["t"] = 1_800_000_000.0 + at
        live["ads"] = ads
        snap = await SB._build_live_snapshot(hass)
        SB.ensure_ads_enriched(hass, snap)    # the build as a screen gets it (ws_live_snapshot, T0389 A188)
        objs = {o["key"]: o for o in snap["objects"]["list"]}
        xref = {ad["address"].upper(): ad.get("_xref") for ad in snap["ble"]["advertisements"]}
        return objs, xref

    return SimpleNamespace(hass=hass, bridge=bridge, poll=poll)


@pytest.fixture
def house(monkeypatch):
    return _make_house(monkeypatch)


async def _hand_over(house):
    """Keys on A; A goes quiet and B starts; the link lands ~100 s later."""
    await house.poll(0, _ads(A, KITCHEN))
    await house.poll(20, _ads(A, KITCHEN, age=21) + _ads(B, KITCHEN, key_byte=0x22))
    return await house.poll(100, _ads(A, KITCHEN, age=101) + _ads(B, KITCHEN, key_byte=0x22))


def _claimants(objs, addr):
    return sorted(k for k, o in objs.items()
                  if addr in {o.get("address"), o.get("current_address"), *(o.get("all_addresses") or [])})


async def test_an_unlink_sticks_through_the_history_cache(house):
    await _hand_over(house)
    sent = {}
    conn = SimpleNamespace(send_result=lambda i, r: sent.update(result=r),
                           send_error=lambda i, c, m: sent.update(error=c))
    # The row on screen is the tag's live address B.
    await WO.ws_findmy_unlink(house.hass, conn, {"id": 1, "key": "ble:" + A, "address": B})
    assert sent["result"] == {"unlinked": B, "back_to": A}
    cached = house.hass.data[DOMAIN][DATA_OBJECT_HISTORY].get("ble:" + A) or {}
    assert B not in (cached.get("all_addresses") or []) and "current_address" not in cached
    for t in (160, 400):
        objs, xref = await house.poll(t, _ads(A, KITCHEN, age=t + 1) + _ads(B, KITCHEN, key_byte=0x22))
        assert "ble:" + B in objs and _claimants(objs, B) == ["ble:" + B], t
        assert (xref[B] or {}).get("key") == "ble:" + B


async def test_unlink_refuses_only_the_address_on_screen(house):
    await _hand_over(house)
    sent = {}
    conn = SimpleNamespace(send_result=lambda i, r: sent.update(result=r),
                           send_error=lambda i, c, m: sent.update(error=c))
    await WO.ws_findmy_unlink(house.hass, conn, {"id": 1, "key": "ble:" + A, "address": A})
    assert sent.get("error") == "not_current" and house.bridge.tags[A]["addr"] == B


# ── review round 11 ──────────────────────────────────────────────────────────

C = "F3:33:33:33:33:33"


# ── review, 2026-09-27: what the opt-in report reads ─────────────────────────

N1, N2 = "C6:66:66:66:66:66", "C7:77:77:77:77:77"      # near-owner keys


def _near_ads(addr, place, age=1.0):
    near = " ".join(f"0x{b:02X}" for b in (0x12, 0x02, 1 << 4, 0x01))
    return [dict(a, manufacturer_data={"76": near}) for a in _ads(addr, place, age=age)]


def _edge(addr, age):
    """One weak scanner's row: the last advert IT caught, hours ago, with the
    short (near-owner) payload."""
    return dict(_near_ads(addr, {"edge": -102.0}, age=age)[0])


async def test_a_separated_tag_reads_separated_whatever_one_scanner_last_caught(house):
    """The house's own AirTag, on one address for hours (its separated day
    key): every scanner's row carries the separated payload but one weak
    scanner's, its 0x02 from hours ago. Merging the rows into one record per
    address wrote each older row's payload INTO the freshest row —
    get_snapshot's rows share their dicts with bluetooth_live's cache — so the
    oldest won everywhere: the report said the tag was near its owner, and
    its day-key return was filed as a wrong link undone."""
    from custom_components.padspan_ha import telemetry as T
    house.hass.data[DOMAIN][DATA_SETTINGS].data["telemetry_enabled"] = True
    ads = _ads(A, KITCHEN) + [_edge(A, 9000)]
    await house.poll(0, ads)
    assert F.parse_findmy(ads[0]["manufacturer_data"])["separated"], "the merge wrote into a scanner's own row"
    assert F.on_air(ads)["separated"]["airtag"] == 1
    # Near its owner (N1, N2 — each followed), then separated again: back on A.
    for t, rows in ((20, _ads(A, KITCHEN, age=21) + _near_ads(N1, KITCHEN)),
                    (100, _ads(A, KITCHEN, age=101) + _near_ads(N1, KITCHEN)),
                    (1000, _near_ads(N1, KITCHEN)),
                    (1020, _near_ads(N1, KITCHEN, age=21) + _near_ads(N2, KITCHEN)),
                    (1100, _near_ads(N1, KITCHEN, age=101) + _near_ads(N2, KITCHEN)),
                    (2000, _ads(A, KITCHEN) + _near_ads(N2, KITCHEN, age=900)),
                    (2035, _ads(A, KITCHEN) + _near_ads(N2, KITCHEN, age=935))):
        await house.poll(t, rows + [_edge(A, 9000 + t)])
        if t == 1100:
            assert house.bridge.tags[A]["addr"] == N2, "the fixture no longer follows the tag onto N2"
    assert house.bridge.tags[A]["addr"] == A
    counters = house.hass.data[DOMAIN][T._DATA_COUNTERS]
    assert counters.get("findmy_back_on_day_key") == 1 and "findmy_moved_back" not in counters, counters


async def test_bridging_off_during_a_hand_over_is_never_reported(house):
    """Review: bridging switched off while Keys changed address. Back on, its
    next address is first seen too late for the timing rule (Keys is lost, as
    before), and the window was filed "late" — a miss counted against the
    matcher, which never saw the hand-over."""
    from custom_components.padspan_ha import telemetry as T
    settings = house.hass.data[DOMAIN][DATA_SETTINGS].data
    settings["telemetry_enabled"] = True
    for t in range(-30, 401, 10):
        settings["mac_rotation_bridging"] = not 10 <= t <= 50
        await house.poll(t, _ads(A, KITCHEN, age=max(1, t + 1)) + (_ads(B, KITCHEN, key_byte=0x22) if t >= 10 else []))
    assert house.bridge.tags[A]["addr"] == A
    counters = house.hass.data[DOMAIN].get(T._DATA_COUNTERS) or {}
    assert not [k for k in counters if k.startswith("findmy_")], counters


L1, L2 = "4C:65:A8:00:00:01", "4C:65:A8:00:00:02"


def _sensor(addr, age):
    return [{"address": addr, "source": "off", "rssi": -60.0, "age_s": age, "name": addr,
             "manufacturer_data": {"911": "0x01 0x02 0x03"}, "service_data": {}, "service_uuids": [],
             "connectable": False}]
