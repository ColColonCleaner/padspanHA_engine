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

from custom_components.padspan_ha import findmy as F


def _status(device_type: int, battery: int = 0) -> int:
    return (battery << 6) | (device_type << 4)


def _separated(device_type: int, key_byte: int = 0x11, battery: int = 0) -> str:
    """A separated tag's Apple payload in bluetooth_live.py's "0x.." form."""
    body = [0x12, 0x19, _status(device_type, battery)] + [key_byte] * 22 + [0x01, 0x00]
    return " ".join(f"0x{b:02X}" for b in body)


def _nearby(device_type: int, battery: int = 0) -> str:
    return " ".join(f"0x{b:02X}" for b in (0x12, 0x02, _status(device_type, battery), 0x01))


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
OFFICE = {"kitchen": -86.0, "hall": -70.0, "office": -52.0}

KEYS_1, KEYS_2, KEYS_3 = "D1:11:11:11:11:11", "E2:22:22:22:22:22", "F3:33:33:33:33:33"
BAG_1, BAG_2 = "C4:44:44:44:44:44", "D5:55:55:55:55:55"
PHONE_1, PHONE_2 = "4A:AA:AA:AA:AA:AA", "5B:BB:BB:BB:BB:BB"   # resolvable private (iPhone)


# ── the house: two tags and an iPhone ─────────────────────────────────────────
#
# Timing, as Home Assistant reports it: a tag last heard at `last`, its next
# address first reported a few seconds later; the old address lingers in the
# list with a growing age (it is never removed at once). A link can only be
# made once the old address has been quiet for F.LIVE_S.

T0 = 1_000_000.0


def _poll(bridge, t, records, known=None, **kw):
    return bridge.step(T0 + t, records, known or {}, **kw)


def _change(bridge, old, new, payload_old, payload_new, place_old, place_new=None, known=None, t0=0.0):
    """old heard at t0; new first reported at t0+20; linked at t0+100."""
    _poll(bridge, t0, {old: _rec(payload_old, place_old)}, known)
    _poll(bridge, t0 + 20, {old: _rec(payload_old, place_old, age=21), new: _rec(payload_new, place_new or place_old)}, known)
    return _poll(bridge, t0 + 100, {old: _rec(payload_old, place_old, age=101), new: _rec(payload_new, place_new or place_old)}, known)


# ── wired into the snapshot ──────────────────────────────────────────────────


def _hass_for(labels=None, followed=None):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, MagicMock
    from custom_components.padspan_ha.const import DATA_OBJECTS, DATA_SETTINGS, DOMAIN
    labels = labels or {}
    settings = SimpleNamespace(data={"followed_addrs": list(followed or []), "mac_rotation_bridging": True},
                               async_set=AsyncMock())
    store = SimpleNamespace(async_delay_save=MagicMock())
    return SimpleNamespace(data={DOMAIN: {
        DATA_SETTINGS: settings,
        DATA_OBJECTS: SimpleNamespace(get_label=lambda a: labels.get(a)),
        "findmy_bridge": F.FindMyBridge(), "findmy_bridge_store": store}}), settings, store


async def test_every_address_a_moved_tag_used_maps_to_one_identity_and_follow_is_left_alone():
    from custom_components.padspan_ha import snapshot_builder as SB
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
    from custom_components.padspan_ha import snapshot_builder as SB
    hass, _s, _st = _hass_for()
    canon: dict = {}
    for t, recs in ((0, {KEYS_1: _rec(_separated(1), KITCHEN)}),
                    (20, {KEYS_1: _rec(_separated(1), KITCHEN, age=21), KEYS_2: _rec(_separated(1, 0x22), KITCHEN)}),
                    (100, {KEYS_1: _rec(_separated(1), KITCHEN, age=101), KEYS_2: _rec(_separated(1, 0x22), KITCHEN)})):
        await SB._findmy_step(hass, recs, canon, {}, {}, now_ts=T0 + t)
    from custom_components.padspan_ha.const import DOMAIN
    assert canon == {} and hass.data[DOMAIN]["findmy_bridge"].tags == {}


def test_the_merged_object_keeps_the_key_it_was_first_known_by():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha" / "snapshot_builder.py").read_text(encoding="utf-8")
    assert '"key": canonical.get("key") or cid,' in src
    # The Apple display classifier reads "0x.." payloads through findmy's parser.
    i = src.index("def _apple_classes(")         # the Apple Device Classification pass's helper
    assert "bytes.fromhex" not in src[i:i + 2000] and 'parse_findmy(_o.get("manufacturer_data"))' in src[i:i + 2000]


def test_a_moved_tags_room_follows_its_live_address():
    """Round 9: the object keeps the address it was named by (the first);
    the room tracker smoothed THAT — silent since the change — and the tag's
    room froze where it was. It reads current_address now."""
    from tests.test_poll_level import make_coordinator, run_poll
    radios = [{"source": "kit", "area_name": "Kitchen"}, {"source": "off", "area_name": "Office"}]
    kitchen, office = {"kit": -50.0, "off": -90.0}, {"kit": -90.0, "off": -50.0}
    ads = lambda addr, vec, age=1.0: [{"address": addr, "source": s, "rssi": r, "age_s": age} for s, r in vec.items()]  # noqa: E731
    snap = lambda objs, adv: {"objects": {"list": objs}, "ble": {"advertisements": adv, "radios": radios}}  # noqa: E731
    coord = make_coordinator()
    key = "ble:" + KEYS_1
    for _ in range(12):
        r = run_poll(coord, snap([{"key": key, "kind": "ble", "address": KEYS_1, "name": "Keys"}], ads(KEYS_1, kitchen)))
    assert r[key].get("room") == "Kitchen"
    for _ in range(40):
        o = {"key": key, "kind": "private_ble", "address": KEYS_1, "canonical_id": KEYS_1, "all_addresses": [KEYS_2, KEYS_1],
             "current_address": KEYS_2, "findmy": True, "bridge_match": True, "name": "Keys", "room": "Office"}
        r = run_poll(coord, snap([o], ads(KEYS_1, kitchen, age=400) + ads(KEYS_2, office)))
    assert r[key].get("room") == "Office"


def test_the_bluetooth_tab_knows_a_moved_tag_by_its_live_address():
    """Round 9: the tab indexed objects by o.address only — the moved tag drew
    as its raw live MAC, vanished in quiet mode, and the Monitor list called
    it IRK-resolved with no Find My badge."""
    import json
    import shutil
    import subprocess
    from pathlib import Path
    node = shutil.which("node")
    if node is None:
        import pytest
        pytest.skip("node is not installed")
    root = Path(__file__).resolve().parents[1]
    r = subprocess.run([node, str(root / "tests" / "js" / "bt_findmy.mjs"), str(root).replace("\\", "/")],
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr[-2000:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out == {"named": True, "quietShown": True, "findMyBadge": True, "irk": False,
                   "unlinkOnLive": True, "unlinkOnNamed": False}, out


async def test_the_unlink_command_answers_for_the_objects_key():
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from custom_components.padspan_ha import ws_objects as WO
    from custom_components.padspan_ha.const import DOMAIN
    b = F.FindMyBridge()
    _change(b, KEYS_1, KEYS_2, _separated(1), _separated(1, 0x22), KITCHEN, known={KEYS_1: KEYS_1})
    store = SimpleNamespace(async_delay_save=MagicMock())
    hass = SimpleNamespace(data={DOMAIN: {"findmy_bridge": b, "findmy_bridge_store": store}})
    sent = {}
    conn = SimpleNamespace(send_result=lambda i, r: sent.update(result=r), send_error=lambda i, c, m: sent.update(error=c))
    await WO.ws_findmy_unlink(hass, conn, {"id": 1, "key": "ble:" + KEYS_1.lower()})
    assert sent["result"] == {"unlinked": KEYS_2, "back_to": KEYS_1}
    store.async_delay_save.assert_called_once()
    await WO.ws_findmy_unlink(hass, conn, {"id": 2, "key": "ble:" + KEYS_1})
    assert sent["error"] == "not_linked"


def test_a_replayed_advert_keeps_its_real_age(monkeypatch):
    """Round 11: registering a callback makes HA replay its cached history;
    _on_adv stamped those 'now', so a 400 s-old address read as live."""
    import sys
    import time
    from types import SimpleNamespace
    from custom_components.padspan_ha import bluetooth_live as BL
    from custom_components.padspan_ha.const import DOMAIN
    mono = time.monotonic()
    live = SimpleNamespace(rssi=-50, manufacturer_data={76: bytes([0x12, 0x19, 0x10] + [0x22] * 22 + [1, 0])},
                           service_data={}, service_uuids=[], tx_power=None, local_name=None)
    scanner = SimpleNamespace(source="kit",
                              discovered_devices_and_advertisement_data={KEYS_2: (SimpleNamespace(address=KEYS_2, name=None), live)},
                              discovered_device_timestamps={KEYS_2: mono - 1.0})
    monkeypatch.setitem(sys.modules, "habluetooth",
                        SimpleNamespace(get_manager=lambda: SimpleNamespace(async_current_scanners=lambda: [scanner])))
    bl = BL.BluetoothLive(SimpleNamespace(data={DOMAIN: {}}))
    replayed = SimpleNamespace(address=KEYS_1, name=None, source="kit", rssi=-50, time=mono - 400.0,
                               manufacturer_data={76: bytes([0x12, 0x19, 0x10] + [0x11] * 22 + [1, 0])},
                               service_data={}, service_uuids=[], tx_power=None, connectable=True)
    bl._on_adv(replayed)
    bl._seed_from_discovered()
    ages = {a["address"]: a["age_s"] for a in bl.get_snapshot(max_ads=5000, max_age_s=14400)["advertisements"]}
    assert 395 <= ages[KEYS_1] <= 410, ages
    assert ages[KEYS_2] < 5, ages


# ── review round 12 ──────────────────────────────────────────────────────────


def _heard(payload, place, built, heard):
    """A record as the snapshot hands it over: last heard at `heard`, its age
    measured when the BLE snapshot was taken (`built`), a moment before the
    bridge's step reads it."""
    from datetime import datetime, timezone
    r = _rec(payload, place, age=built - heard)
    r["last_seen"] = datetime.fromtimestamp(T0 + heard, tz=timezone.utc).isoformat()
    return r


def _bl(monkeypatch):
    import sys
    from types import SimpleNamespace
    from custom_components.padspan_ha import bluetooth_live as BL
    from custom_components.padspan_ha.const import DOMAIN
    monkeypatch.setitem(sys.modules, "habluetooth",
                        SimpleNamespace(get_manager=lambda: SimpleNamespace(async_current_scanners=lambda: [])))
    return BL, BL.BluetoothLive(SimpleNamespace(data={DOMAIN: {}}))


def _adv(addr, rssi, stamp, status=0x10, source="kit"):
    from types import SimpleNamespace
    return SimpleNamespace(address=addr, name=None, source=source, rssi=rssi, time=stamp,
                           manufacturer_data={76: bytes([0x12, 0x19, status] + [0x11] * 22 + [1, 0])},
                           service_data={}, service_uuids=[], tx_power=None, connectable=True)


def test_a_report_from_before_this_boot_keeps_its_real_age(monkeypatch):
    """Round 12: habluetooth restores its stored history with monotonic
    stamps from before this boot — NEGATIVE ones when the report is older
    than the host's uptime. Only positive stamps were aged, so those replayed
    as heard just now."""
    import time
    BL, bl = _bl(monkeypatch)
    monkeypatch.setattr(time, "monotonic", lambda: 100.0)       # up 100 s
    bl._on_adv(_adv(KEYS_1, -50, -500.0))                       # heard 600 s ago
    age = (BL._now() - bl._seen_by_source[KEYS_1]["kit"].seen).total_seconds()
    assert 595 <= age <= 605, age


def test_a_live_advert_lands_after_the_clock_steps_back(monkeypatch):
    """Round 12: 'an older report never replaces a newer one' was judged by
    the wall clock alone — after the clock stepped back (an NTP correction)
    every live advert was 'older' than the last and was dropped, freezing
    the readings for as long as the step. A replayed report still never
    replaces a newer one."""
    import datetime as dt
    import time
    BL, bl = _bl(monkeypatch)
    bl._on_adv(_adv(KEYS_1, -50, time.monotonic()))
    real_now = BL._now
    monkeypatch.setattr(BL, "_now", lambda: real_now() - dt.timedelta(seconds=300))
    bl._on_adv(_adv(KEYS_1, -70, time.monotonic(), status=0x50))   # HA passes on only a changed payload
    assert bl._seen_by_source[KEYS_1]["kit"].record["rssi"] == -70
    bl._on_adv(_adv(KEYS_1, -90, time.monotonic() - 400.0))    # replayed history
    assert bl._seen_by_source[KEYS_1]["kit"].record["rssi"] == -70


def test_a_steady_advert_heard_only_by_the_hosts_own_adapter_stays_fresh(monkeypatch):
    """Rounds 13-14: when HA runs its own adapter through bleak (Bluetooth
    "degraded mode"), that scanner keeps no per-device timestamps, and HA
    passes an unchanged advert to no callback — so a steady device heard
    there (a Find My tag's constant payload) aged from its first report
    while it was still advertising, and a tag back on its day key was never
    followed there. The manager's last advert for the address dates it —
    overall, or among connectable scanners when a passive proxy holds the
    overall record — only when this scanner is the one it came from."""
    import sys
    import time
    from types import SimpleNamespace
    from custom_components.padspan_ha import bluetooth_live as BL
    from custom_components.padspan_ha.const import DOMAIN

    HOST = "00:1A:7D:DA:71:13"          # a real scanner's source is its adapter's MAC

    def seeded(last_source, connectable_source=None):
        mono = time.monotonic()
        adv = SimpleNamespace(rssi=-60, manufacturer_data={76: bytes([0x12, 0x19, 0x10] + [0x11] * 22 + [1, 0])},
                              service_data={}, service_uuids=[], tx_power=None, local_name=None)
        host = SimpleNamespace(source=HOST, discovered_device_timestamps={},       # as bleak's HaScanner
                               discovered_devices_and_advertisement_data={KEYS_1: (SimpleNamespace(address=KEYS_1, name=None), adv)})
        last = {False: SimpleNamespace(source=last_source, time=mono - 2.0),
                True: SimpleNamespace(source=connectable_source, time=mono - 3.0) if connectable_source else None}
        mgr = SimpleNamespace(async_current_scanners=lambda: [host],
                              async_last_service_info=lambda a, connectable: last[connectable] if a == KEYS_1 else None)
        monkeypatch.setitem(sys.modules, "habluetooth", SimpleNamespace(get_manager=lambda: mgr))
        bl = BL.BluetoothLive(SimpleNamespace(data={DOMAIN: {}}))
        bl._on_adv(_adv(KEYS_1, -60, mono - 300.0, source=HOST))                # first heard 5 min ago
        bl._seed_from_discovered()
        return (BL._now() - bl._seen_by_source[KEYS_1][HOST].seen).total_seconds()

    assert seeded(HOST) < 5
    # A passive proxy holds the overall record; the host adapter is the
    # connectable one that heard it.
    assert seeded("AA:BB:CC:DD:EE:01", connectable_source=HOST) < 5
    assert 295 <= seeded("AA:BB:CC:DD:EE:01") <= 305, "another scanner's advert is not this one's reading"


def _day_key_day(b, back_on, known=None):
    """A separated tag on its day key D (KEYS_1) in the kitchen; its owner
    comes home and it takes near-owner keys N1, N2 (KEYS_2, KEYS_3), each
    followed; then it is heard on `back_on` again, twice, while N2 lingers."""
    _change(b, KEYS_1, KEYS_2, _separated(1), _nearby(1), KITCHEN, known=known)
    _change(b, KEYS_2, KEYS_3, _nearby(1), _nearby(1), KITCHEN, t0=1000.0)
    payload = _separated(1) if back_on == KEYS_1 else _nearby(1)
    out = []
    for t in (2000, 2035):
        out.append(_poll(b, t, {back_on: _rec(payload, KITCHEN), KEYS_3: _rec(_nearby(1), KITCHEN, age=t - 1100)}))
    return out


async def test_the_outcomes_are_counted_for_the_opt_in_report():
    """Through the real wiring: A -> B (slow), B -> C, A heard again (both
    links undone by themselves), then A goes quiet with no new address."""
    from custom_components.padspan_ha import snapshot_builder as SB
    from custom_components.padspan_ha import telemetry as T
    from custom_components.padspan_ha.const import DOMAIN
    hass, settings, _store = _hass_for({KEYS_1: "Keys"}, followed=[KEYS_1])
    settings.data["telemetry_enabled"] = True
    A, B, C = KEYS_1, KEYS_2, KEYS_3

    async def step(t, recs):
        await SB._findmy_step(hass, recs, {}, {}, {}, now_ts=T0 + t)

    await step(0, {A: _rec(_separated(1), KITCHEN)})
    await step(20, {A: _rec(_separated(1), KITCHEN, age=21), B: _rec(_separated(1, 0x22), KITCHEN)})
    await step(130, {A: _rec(_separated(1), KITCHEN, age=131), B: _rec(_separated(1, 0x22), KITCHEN)})
    await step(150, {B: _rec(_separated(1, 0x22), KITCHEN)})
    await step(170, {B: _rec(_separated(1, 0x22), KITCHEN, age=21), C: _rec(_separated(1, 0x33), KITCHEN)})
    await step(250, {B: _rec(_separated(1, 0x22), KITCHEN, age=101), C: _rec(_separated(1, 0x33), KITCHEN)})
    assert hass.data[DOMAIN]["findmy_bridge"].tags[A]["addr"] == C
    await step(300, {A: _rec(_separated(1), KITCHEN), C: _rec(_separated(1, 0x33), KITCHEN)})
    await step(310, {A: _rec(_separated(1), KITCHEN), C: _rec(_separated(1, 0x33), KITCHEN)})
    assert hass.data[DOMAIN]["findmy_bridge"].tags[A]["addr"] == A
    for t in (400, 500, 620):
        await step(t, {A: _rec(_separated(1), KITCHEN, age=t - 309), C: _rec(_separated(1, 0x33), KITCHEN)})
    assert hass.data[DOMAIN][T._DATA_COUNTERS] == {
        "findmy_linked": 2, "findmy_linked_slow": 1,
        "findmy_moved_back": 1, "findmy_moved_back_addrs": 2,
        "findmy_missed_no_candidate": 1,
    }


async def test_each_miss_reason_is_counted_under_its_own_name():
    from types import SimpleNamespace
    from custom_components.padspan_ha import snapshot_builder as SB
    from custom_components.padspan_ha import telemetry as T
    from custom_components.padspan_ha.const import DOMAIN
    hass, settings, _store = _hass_for()
    canned = {"map": {}, "linked": [], "linked_after_s": [], "unlinked": [],
              "missed": [("x", "ambiguous"), ("y", "late"), ("z", "late"), ("v", "elsewhere"), ("w", "no_candidate")]}
    hass.data[DOMAIN]["findmy_bridge"] = SimpleNamespace(step=lambda *a: canned, tags={}, identity_of=lambda a: None)
    await SB._findmy_step(hass, {}, {}, {}, {}, now_ts=T0)
    assert T._DATA_COUNTERS not in hass.data[DOMAIN], "nothing is counted while the report is off"
    settings.data["telemetry_enabled"] = True
    await SB._findmy_step(hass, {}, {}, {}, {}, now_ts=T0)
    assert hass.data[DOMAIN][T._DATA_COUNTERS] == {
        "findmy_missed_ambiguous": 1, "findmy_missed_late": 2, "findmy_missed_elsewhere": 1,
        "findmy_missed_no_candidate": 1}


async def test_a_day_key_return_is_counted_apart_from_wrong_links_undone():
    from custom_components.padspan_ha import snapshot_builder as SB
    from custom_components.padspan_ha import telemetry as T
    from custom_components.padspan_ha.const import DOMAIN
    D, N1, N2 = KEYS_1, KEYS_2, KEYS_3
    for back_on, want in ((D, {"findmy_linked": 2, "findmy_back_on_day_key": 1}),
                          (N1, {"findmy_linked": 2, "findmy_moved_back": 1, "findmy_moved_back_addrs": 1})):
        hass, settings, _store = _hass_for({D: "Keys"}, followed=[D])
        settings.data["telemetry_enabled"] = True

        async def step(t, recs):
            await SB._findmy_step(hass, recs, {}, {}, {}, now_ts=T0 + t)

        for t0, old, new, p_old in ((0, D, N1, _separated(1)), (1000, N1, N2, _nearby(1))):
            await step(t0, {old: _rec(p_old, KITCHEN)})
            await step(t0 + 20, {old: _rec(p_old, KITCHEN, age=21), new: _rec(_nearby(1), KITCHEN)})
            await step(t0 + 100, {old: _rec(p_old, KITCHEN, age=101), new: _rec(_nearby(1), KITCHEN)})
        payload = _separated(1) if back_on == D else _nearby(1)
        for t in (2000, 2035):
            await step(t, {back_on: _rec(payload, KITCHEN), N2: _rec(_nearby(1), KITCHEN, age=t - 1100)})
        assert hass.data[DOMAIN]["findmy_bridge"].tags[D]["addr"] == back_on
        assert hass.data[DOMAIN][T._DATA_COUNTERS] == want, back_on


async def test_not_this_tag_is_counted_only_when_it_undid_a_link():
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from custom_components.padspan_ha import telemetry as T
    from custom_components.padspan_ha import ws_objects as WO
    from custom_components.padspan_ha.const import DATA_SETTINGS, DOMAIN
    b = F.FindMyBridge()
    _change(b, KEYS_1, KEYS_2, _separated(1), _separated(1, 0x22), KITCHEN, known={KEYS_1: KEYS_1})
    hass = SimpleNamespace(data={DOMAIN: {"findmy_bridge": b,
                                          "findmy_bridge_store": SimpleNamespace(async_delay_save=MagicMock()),
                                          DATA_SETTINGS: SimpleNamespace(data={"telemetry_enabled": True})}})
    sent = {}
    conn = SimpleNamespace(send_result=lambda i, r: sent.update(result=r), send_error=lambda i, c, m: sent.update(error=c))
    await WO.ws_findmy_unlink(hass, conn, {"id": 1, "key": "ble:" + KEYS_1, "address": KEYS_1})
    assert sent.get("error") == "not_current" and T._DATA_COUNTERS not in hass.data[DOMAIN]
    await WO.ws_findmy_unlink(hass, conn, {"id": 2, "key": "ble:" + KEYS_1, "address": KEYS_2})
    assert sent["result"] == {"unlinked": KEYS_2, "back_to": KEYS_1}
    await WO.ws_findmy_unlink(hass, conn, {"id": 3, "key": "ble:" + KEYS_1})
    assert sent["error"] == "not_linked"
    assert hass.data[DOMAIN][T._DATA_COUNTERS] == {"findmy_not_this_tag": 1}

