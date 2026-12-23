# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Several beacons sending one iBeacon id are several objects; one device that
changes its address is one, always (beacon_identity.SharedBeacons).

A pack of cheap beacons nobody set up sends one factory id. Merged by that id
they were one object that jumped between them and lent its readings to the
named ones. Everything here goes through the REAL snapshot builder, poll by
poll, with the object history, the labels and the saved files it keeps.
"""

from __future__ import annotations

import pytest

from padspan_engine import beacon_identity as BI

T0 = 1_800_000_000.0
FACTORY = "e2c56db5-dffb-48d2-b060-d0f5a71096e0"        # a maker's default, shared by many beacons
OWN = "0a1b2c3d-0000-4000-8000-00000000beef"            # somebody's own
PACK_ID = f"ibeacon:{FACTORY}:5:6"
# One maker's prefix that also looks like a private address (top bits 01), as a
# quarter of all makers' do.
A, B, C, D = (f"48:00:00:00:0A:0{i}" for i in range(1, 5))


def test_the_rule_needs_both_addresses_over_the_same_ten_minutes() -> None:
    """The rule by itself: the same hearings one after the other prove nothing,
    and a private address needs three hours."""
    def hears(s: BI.SharedBeacons, mac: str, at: float, said: str) -> None:
        s.tick(T0 + at, at)
        s.hear(PACK_ID, mac, 0.0, said)
    for said, need in (("public", BI.SHARED_S), ("random", BI.SHARED_MAY_ROTATE_S)):
        s = BI.SharedBeacons()
        for i in range(int(need / 60)):
            hears(s, A, i * 60.0, said)
            hears(s, B, i * 60.0 + 5, said)
            assert not s.prove(PACK_ID, {}, {}) or i * 60.0 >= need
        hears(s, A, need + 60, said)
        hears(s, B, need + 65, said)
        assert s.prove(PACK_ID, {}, {}) and s.is_shared(PACK_ID)
    s = BI.SharedBeacons()
    for i in range(2000):
        hears(s, A if i < 1000 else B, i * 5.0, "public")
    assert not s.prove(PACK_ID, {}, {})


@pytest.mark.parametrize("said", ["random", None])
@pytest.mark.parametrize("every, sent", [(1.3, 1), (60.0, 12)], ids=["every second", "every minute"])
def test_a_beacon_on_ever_new_addresses_is_not_remembered_for_days(said, every, sent) -> None:
    """Fully random addresses, half of which look like ones that keep: 27,000
    a day, each for a week."""
    import random
    rng = random.Random(1)
    s, t, n, most = BI.SharedBeacons(), 0.0, 0, 0
    while t < 86400:
        mac = ":".join(f"{rng.randrange(256):02X}" for _ in range(6))
        for i in range(sent):
            s.tick(T0 + t + i * every / sent, t + i * every / sent)
            s.hear(PACK_ID, mac, 0.0, said)
        t, n = t + every, n + 1
        most = max(most, len(s._use.get(PACK_ID, ())))
    assert n > 1400 and most < 1200 and not s.prove(PACK_ID, {}, {})


def test_passing_beacons_with_ids_of_their_own_are_forgotten_too() -> None:
    """Every car in the street has an id of its own."""
    s = BI.SharedBeacons()
    for i in range(50_000):
        s.tick(T0 + i * 5.0, i * 5.0)
        s.hear(f"ibeacon:{OWN}:{i // 65536}:{i % 65536}", f"C4:{i % 256:02X}:{i // 256 % 256:02X}:{i // 65536:02X}:00:01", 0.0, "public")
    assert len(s._use) < 1500


def test_a_damaged_file_is_an_empty_one() -> None:
    for bad in (None, [], {"ids": []}, {"ids": {PACK_ID: None, "x": {"macs": 3}}},
                {"ids": {PACK_ID: {"macs": {A: "yesterday"}}, "ibeacon:u:one:2": {"macs": {A: T0}}}}):
        s = BI.SharedBeacons(bad)
        assert not s.ids and s.key_for(PACK_ID, A) == PACK_ID
