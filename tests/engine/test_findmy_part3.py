# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Apple Find My tags across address changes (findmy.py).

2026-09-23: "make sure that works in padspan" — a Find My tag (an
AirTag, or a "works with Find My" tag like his LAPONC) changes its address
every 15 minutes near its owner and daily when separated. Before this, a
labelled tag became a new, nameless object at every change: PadSpan's bridge
only looked at resolvable private addresses (first byte 0x40-0x7F), and a
Find My address is a static random one (0xC0-0xFF), so it was never bridged
at all — while the bridge's fingerprint (company | services | connectable)
was identical for every Apple device, iPhones and AirPods included.
"""

from __future__ import annotations

from padspan_engine import findmy as F


def _status(device_type: int, battery: int = 0) -> int:
    return (battery << 6) | (device_type << 4)


def _separated(device_type: int, key_byte: int = 0x11, battery: int = 0) -> str:
    """A separated tag's Apple payload in bluetooth_live.py's "0x.." form."""
    body = [0x12, 0x19, _status(device_type, battery)] + [key_byte] * 22 + [0x01, 0x00]
    return " ".join(f"0x{b:02X}" for b in body)


IPHONE = "0x10 0x05 0x01 0x18 0x12 0x34 0x56"     # Nearby Info — not Find My


def _rec(payload: str, sources: dict[str, float], age: float = 1.0) -> dict:
    """One address's record as snapshot_builder merges it: `findmy_separated`
    when a report heard within LIVE_S carries the separated payload."""
    rec = {"age_s": age, "manufacturer_data": {"76": payload},
           "sources": {s: {"rssi": r, "age_s": age} for s, r in sources.items()}}
    adv = F.parse_findmy(rec["manufacturer_data"])
    if adv is not None and adv["separated"] and age <= F.LIVE_S:
        rec["findmy_separated"] = True
    return rec


KITCHEN = {"kitchen": -55.0, "hall": -72.0, "office": -88.0}

KEYS_1, KEYS_2, KEYS_3 = "D1:11:11:11:11:11", "E2:22:22:22:22:22", "F3:33:33:33:33:33"
PHONE_1, PHONE_2 = "4A:AA:AA:AA:AA:AA", "5B:BB:BB:BB:BB:BB"   # resolvable private (iPhone)


# ── the house: two tags and an iPhone ─────────────────────────────────────────
#
# Timing, as Home Assistant reports it: a tag last heard at `last`, its next
# address first reported a few seconds later; the old address lingers in the
# list with a growing age (it is never removed at once). A link can only be
# made once the old address has been quiet for F.LIVE_S.

T0 = 1_000_000.0


# ── wired into the snapshot ──────────────────────────────────────────────────


def _hass_for(labels=None, followed=None):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, MagicMock
    from padspan_engine.const import DATA_OBJECTS, DATA_SETTINGS, DOMAIN
    labels = labels or {}
    settings = SimpleNamespace(data={"followed_addrs": list(followed or []), "mac_rotation_bridging": True},
                               async_set=AsyncMock())
    store = SimpleNamespace(async_delay_save=MagicMock())
    return SimpleNamespace(data={DOMAIN: {
        DATA_SETTINGS: settings,
        DATA_OBJECTS: SimpleNamespace(get_label=lambda a: labels.get(a)),
        "findmy_bridge": F.FindMyBridge(), "findmy_bridge_store": store}}), settings, store


async def test_every_address_a_moved_tag_used_maps_to_one_identity_and_follow_is_left_alone():
    from padspan_engine import snapshot_builder as SB
    hass, settings, store = _hass_for({KEYS_1: "Keys"}, followed=[KEYS_1])
    canon = {}
    await SB._findmy_step(hass, {KEYS_1: _rec(_separated(1), KITCHEN), PHONE_1: _rec(IPHONE, KITCHEN)}, canon, {}, {}, now_ts=T0)
    assert canon == {}, "on its first address a tag is an ordinary object"
    canon = {}
    await SB._findmy_step(hass, {KEYS_1: _rec(_separated(1), KITCHEN, age=21), KEYS_2: _rec(_separated(1, 0x22), KITCHEN)},
                          canon, {}, {}, now_ts=T0 + 20)
    assert canon == {}
    canon = {}
    linked = await SB._findmy_step(hass, {KEYS_1: _rec(_separated(1), KITCHEN, age=101), KEYS_2: _rec(_separated(1, 0x22), KITCHEN),
                                          PHONE_2: _rec(IPHONE, KITCHEN)}, canon, {}, {}, now_ts=T0 + 100)
    assert linked == [(KEYS_1, KEYS_1, KEYS_2)]
    # BOTH addresses — the lingering first one too — are the one tag.
    assert canon[KEYS_1] is canon[KEYS_2]
    assert canon[KEYS_2]["key"] == "ble:" + KEYS_1 and canon[KEYS_2]["canonical_id"] == KEYS_1
    assert PHONE_2 not in canon
    assert settings.data["followed_addrs"] == [KEYS_1], "open panels hold their own copy: never rewritten"
    settings.async_set.assert_not_called()
    store.async_delay_save.assert_called_once()
    # Later polls: the mapping holds while the old address lingers, labelled.
    for t in (120, 600):
        canon = {}
        await SB._findmy_step(hass, {KEYS_1: _rec(_separated(1), KITCHEN, age=t + 1), KEYS_2: _rec(_separated(1, 0x22), KITCHEN)},
                              canon, {}, {}, now_ts=T0 + t)
        assert canon[KEYS_2]["key"] == "ble:" + KEYS_1 and canon[KEYS_1] is canon[KEYS_2], t


async def test_an_unknown_tag_is_never_given_an_identity():
    from padspan_engine import snapshot_builder as SB
    hass, _s, _st = _hass_for()
    canon: dict = {}
    for t, recs in ((0, {KEYS_1: _rec(_separated(1), KITCHEN)}),
                    (20, {KEYS_1: _rec(_separated(1), KITCHEN, age=21), KEYS_2: _rec(_separated(1, 0x22), KITCHEN)}),
                    (100, {KEYS_1: _rec(_separated(1), KITCHEN, age=101), KEYS_2: _rec(_separated(1, 0x22), KITCHEN)})):
        await SB._findmy_step(hass, recs, canon, {}, {}, now_ts=T0 + t)
    from padspan_engine.const import DOMAIN
    assert canon == {} and hass.data[DOMAIN]["findmy_bridge"].tags == {}
