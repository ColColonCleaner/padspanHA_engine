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

from tests.engine.feed_fakes import live_feed

KEYS_1, KEYS_2, KEYS_3 = "D1:11:11:11:11:11", "E2:22:22:22:22:22", "F3:33:33:33:33:33"


def test_a_replayed_advert_keeps_its_real_age(monkeypatch):
    """Round 11: registering a callback makes HA replay its cached history;
    _on_adv stamped those 'now', so a 400 s-old address read as live."""
    import time
    from types import SimpleNamespace
    mono = time.monotonic()
    live = SimpleNamespace(rssi=-50, manufacturer_data={76: bytes([0x12, 0x19, 0x10] + [0x22] * 22 + [1, 0])},
                           service_data={}, service_uuids=[], tx_power=None, local_name=None)
    scanner = SimpleNamespace(source="kit",
                              discovered_devices_and_advertisement_data={KEYS_2: (SimpleNamespace(address=KEYS_2, name=None), live)},
                              discovered_device_timestamps={KEYS_2: mono - 1.0})
    BL, bl = live_feed(monkeypatch, SimpleNamespace(async_current_scanners=lambda: [scanner]))
    replayed = SimpleNamespace(address=KEYS_1, name=None, source="kit", rssi=-50, time=mono - 400.0,
                               manufacturer_data={76: bytes([0x12, 0x19, 0x10] + [0x11] * 22 + [1, 0])},
                               service_data={}, service_uuids=[], tx_power=None, connectable=True)
    bl._on_adv(replayed)
    bl._seed_from_discovered()
    ages = {a["address"]: a["age_s"] for a in bl.get_snapshot(max_ads=5000, max_age_s=14400)["advertisements"]}
    assert 395 <= ages[KEYS_1] <= 410, ages
    assert ages[KEYS_2] < 5, ages


def _bl(monkeypatch):
    from types import SimpleNamespace
    return live_feed(monkeypatch, SimpleNamespace(async_current_scanners=lambda: []))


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
    import time
    from types import SimpleNamespace

    HOST ="00:1A:7D:DA:71:13"          # a real scanner's source is its adapter's MAC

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
        # The engine's reseed keeps this rule for a manager that gives a last advertisement. The engine's own copy
        # of the lists gives none, because the bridge puts that time into the entry (receiver_lists.py).
        BL, bl = live_feed(monkeypatch, mgr)
        bl._on_adv(_adv(KEYS_1, -60, mono - 300.0, source=HOST))                # first heard 5 min ago
        bl._seed_from_discovered()
        return (BL._now() - bl._seen_by_source[KEYS_1][HOST].seen).total_seconds()

    assert seeded(HOST) < 5
    # A passive proxy holds the overall record; the host adapter is the
    # connectable one that heard it.
    assert seeded("AA:BB:CC:DD:EE:01", connectable_source=HOST) < 5
    assert 295 <= seeded("AA:BB:CC:DD:EE:01") <= 305, "another scanner's advert is not this one's reading"
