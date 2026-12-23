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


# ── the advertisement ─────────────────────────────────────────────────────────


def test_a_find_my_advertisement_is_read_in_every_shape_padspan_stores():
    sep = F.parse_findmy({"76": _separated(1, battery=2)})
    assert sep == {"separated": True, "status": 0x90, "device_type": 1, "battery": 2}
    near = F.parse_findmy({76: bytes([0x12, 0x02, _status(2), 0x01])})
    assert (near["separated"], near["device_type"]) == (False, 2)
    assert F.parse_findmy({"76": "1219" + f"{_status(3):02x}" + "00" * 24})["device_type"] == 3
    assert F.parse_findmy({"76": IPHONE}) is None
    assert F.parse_findmy({"76": "0x12"}) is None
    assert F.parse_findmy({"117": _separated(1)}) is None      # not Apple's
    assert F.DEVICE_TYPES[2] == "Find My accessory"


def test_only_a_static_random_address_can_be_a_find_my_key():
    assert F.is_findmy_address(KEYS_1) and F.is_findmy_address("FF:00:00:00:00:00")
    assert not F.is_findmy_address(PHONE_1) and not F.is_findmy_address("48:87:2D:00:00:01")
    assert not F.is_findmy_address("garbage")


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


def test_two_tags_and_an_iphone_each_keep_their_own_identity():
    """Keys (an AirTag, kitchen) and Bag (a Find My accessory, office) are
    labelled; an iPhone walks around. Keys changes address, then Bag — each
    carries on as itself; the iPhone never becomes either."""
    b = F.FindMyBridge()
    known = {KEYS_1: "ble:" + KEYS_1, BAG_1: "ble:" + BAG_1}
    _poll(b, 0, {KEYS_1: _rec(_separated(1), KITCHEN), BAG_1: _rec(_separated(2), OFFICE), PHONE_1: _rec(IPHONE, KITCHEN)}, known)
    _poll(b, 20, {KEYS_1: _rec(_separated(1), KITCHEN, age=21), KEYS_2: _rec(_separated(1, 0x22), KITCHEN),
                  BAG_1: _rec(_separated(2), OFFICE), PHONE_2: _rec(IPHONE, KITCHEN)}, known)
    r = _poll(b, 100, {KEYS_1: _rec(_separated(1), KITCHEN, age=101), KEYS_2: _rec(_separated(1, 0x22), KITCHEN),
                       BAG_1: _rec(_separated(2), OFFICE), PHONE_2: _rec(IPHONE, KITCHEN)}, known)
    assert r["linked"] == [("ble:" + KEYS_1, KEYS_1, KEYS_2)]
    assert r["map"][KEYS_2] == "ble:" + KEYS_1 and PHONE_2 not in r["map"]
    # Bag changes: its new address in the office is Bag, never Keys.
    _poll(b, 120, {KEYS_2: _rec(_separated(1, 0x22), KITCHEN), BAG_1: _rec(_separated(2), OFFICE, age=21),
                   BAG_2: _rec(_separated(2, 0x33), OFFICE)}, known)
    r = _poll(b, 200, {KEYS_1: _rec(_separated(1), KITCHEN, age=201), KEYS_2: _rec(_separated(1, 0x22), KITCHEN),
                       BAG_1: _rec(_separated(2), OFFICE, age=101), BAG_2: _rec(_separated(2, 0x33), OFFICE)}, known)
    assert r["linked"] == [("ble:" + BAG_1, BAG_1, BAG_2)]
    assert r["map"] == {KEYS_2: "ble:" + KEYS_1, BAG_2: "ble:" + BAG_1}


def test_a_tag_is_followed_through_change_after_change():
    b = F.FindMyBridge()
    k = KEYS_1          # as the snapshot keys it: the address it was first known by
    _change(b, KEYS_1, KEYS_2, _nearby(1), _nearby(1), KITCHEN, known={KEYS_1: k})
    r = _change(b, KEYS_2, KEYS_3, _nearby(1), _separated(1), KITCHEN, t0=1000.0)
    assert r["map"] == {KEYS_3: k}, "near-owner and separated advertisements are one tag"
    assert b.addresses_of(k) == [KEYS_1, KEYS_2, KEYS_3]


def test_a_lingering_labelled_old_address_never_pulls_the_identity_back():
    """Round 8: the old address stays in HA's list (up to 4 h) with its label;
    it used to re-seed and re-point the tag at the dead address."""
    b = F.FindMyBridge()
    known = {KEYS_1: "ble:" + KEYS_1}
    _change(b, KEYS_1, KEYS_2, _separated(1), _separated(1, 0x22), KITCHEN, known=known)
    for t in (120, 300, 3600):
        r = _poll(b, t, {KEYS_1: _rec(_separated(1), KITCHEN, age=t + 1), KEYS_2: _rec(_separated(1, 0x22), KITCHEN)}, known)
        assert r["map"] == {KEYS_2: "ble:" + KEYS_1}, t
    assert b.identity_of(KEYS_1) == "ble:" + KEYS_1


def test_two_tags_lying_together_that_change_together_are_not_guessed():
    """Separated tags all change at about 04:00 local: two in one drawer
    can't be told apart then — nothing is linked rather than a coin toss."""
    b = F.FindMyBridge()
    known = {KEYS_1: "ble:" + KEYS_1, BAG_1: "ble:" + BAG_1}
    near_k = {"kitchen": -56.0, "hall": -71.0, "office": -88.0}
    near_b = {"kitchen": -54.0, "hall": -73.0, "office": -87.0}
    _poll(b, 0, {KEYS_1: _rec(_separated(1), KITCHEN), BAG_1: _rec(_separated(1), KITCHEN)}, known)
    _poll(b, 20, {KEYS_2: _rec(_separated(1, 0x22), near_k), BAG_2: _rec(_separated(1, 0x33), near_b)}, known)
    r = _poll(b, 100, {KEYS_2: _rec(_separated(1, 0x22), near_k), BAG_2: _rec(_separated(1, 0x33), near_b)}, known)
    assert r["linked"] == [] and KEYS_2 not in r["map"] and BAG_2 not in r["map"]


def test_a_rival_just_past_the_limit_still_counts():
    """Round 8: a rival at 10.4 dB was ignored because only pairs under
    MAX_DB were compared — Keys took Bag's address at 9.8 dB."""
    b = F.FindMyBridge()
    here = {"kitchen": -55.0, "hall": -72.0}
    _poll(b, 0, {KEYS_1: _rec(_separated(1), here)}, {KEYS_1: "ble:" + KEYS_1})
    a = {"kitchen": -45.2, "hall": -72.0}      # 9.8 dB away
    c = {"kitchen": -44.6, "hall": -72.0}      # 10.4 dB away
    _poll(b, 20, {KEYS_2: _rec(_separated(1, 0x22), a), BAG_2: _rec(_separated(1, 0x33), c)})
    r = _poll(b, 100, {KEYS_2: _rec(_separated(1, 0x22), a), BAG_2: _rec(_separated(1, 0x33), c)})
    assert r["linked"] == []


def test_the_same_two_tags_apart_are_each_linked():
    b = F.FindMyBridge()
    known = {KEYS_1: "ble:" + KEYS_1, BAG_1: "ble:" + BAG_1}
    _poll(b, 0, {KEYS_1: _rec(_separated(1), KITCHEN), BAG_1: _rec(_separated(1), OFFICE)}, known)
    _poll(b, 20, {KEYS_2: _rec(_separated(1, 0x22), KITCHEN), BAG_2: _rec(_separated(1, 0x33), OFFICE)})
    r = _poll(b, 100, {KEYS_2: _rec(_separated(1, 0x22), KITCHEN), BAG_2: _rec(_separated(1, 0x33), OFFICE)})
    assert sorted(r["linked"]) == sorted([("ble:" + KEYS_1, KEYS_1, KEYS_2), ("ble:" + BAG_1, BAG_1, BAG_2)])


def test_a_live_tag_reported_late_has_not_stopped():
    """Round 8: a passive proxy's repeats reach PadSpan only at each reseed
    (30-60 s). A tag reported 60 s ago is live — a same-type tag put down
    next to it is not its next address."""
    b = F.FindMyBridge()
    _poll(b, 0, {KEYS_1: _rec(_separated(1), KITCHEN)}, {KEYS_1: "ble:" + KEYS_1})
    for t in (20, 40, 60):
        r = _poll(b, t, {KEYS_1: _rec(_separated(1), KITCHEN, age=t + 1 if t < 60 else 60),
                         KEYS_2: _rec(_separated(1, 0x22), KITCHEN)})
        assert r["linked"] == [], t
    r = _poll(b, 70, {KEYS_1: _rec(_separated(1), KITCHEN, age=2), KEYS_2: _rec(_separated(1, 0x22), KITCHEN)})
    assert r["linked"] == [] and r["map"] == {KEYS_1: "ble:" + KEYS_1}


def test_a_visitors_tag_arriving_after_the_tag_left_is_not_it():
    """Round 8: Keys goes out of range at the door; a visitor's AirTag
    arrives at the door a minute later — not a hand-over."""
    b = F.FindMyBridge()
    door = {"hall": -60.0, "kitchen": -80.0}
    _poll(b, 0, {KEYS_1: _rec(_separated(1), door)}, {KEYS_1: "ble:" + KEYS_1})
    _poll(b, 60, {KEYS_1: _rec(_separated(1), door, age=61), BAG_1: _rec(_separated(1), door)})
    r = _poll(b, 120, {KEYS_1: _rec(_separated(1), door, age=121), BAG_1: _rec(_separated(1), door)})
    assert r["linked"] == []


def test_a_neighbours_tag_that_was_there_all_along_is_not_a_hand_over():
    b = F.FindMyBridge()
    k = "ble:" + KEYS_1
    _poll(b, 0, {KEYS_1: _rec(_separated(1), KITCHEN), BAG_1: _rec(_separated(1), KITCHEN)}, {KEYS_1: k})
    _poll(b, 300, {KEYS_1: _rec(_separated(1), KITCHEN), BAG_1: _rec(_separated(1), KITCHEN)})
    r = _poll(b, 400, {KEYS_1: _rec(_separated(1), KITCHEN, age=100), BAG_1: _rec(_separated(1), KITCHEN)})
    assert r["linked"] == [], "the neighbour's tag started long before Keys went quiet"


def test_after_a_restart_nothing_already_in_range_looks_new():
    """Round 8: first_seen is in memory only — after a restart every address
    looked newly arrived for a moment."""
    b = F.FindMyBridge()
    _poll(b, 0, {KEYS_1: _rec(_separated(1), KITCHEN)}, {KEYS_1: "ble:" + KEYS_1})
    again = F.FindMyBridge(b.to_state())
    _poll(again, 5, {KEYS_1: _rec(_separated(1), KITCHEN, age=6), BAG_1: _rec(_separated(1), KITCHEN)})
    r = _poll(again, 100, {KEYS_1: _rec(_separated(1), KITCHEN, age=101), BAG_1: _rec(_separated(1), KITCHEN)})
    assert r["linked"] == []


def test_a_different_kind_of_find_my_device_is_never_linked():
    """AirPods and Macs send Find My too (types 3 and 0)."""
    b = F.FindMyBridge()
    r = _change(b, KEYS_1, KEYS_2, _separated(1), _separated(3), KITCHEN, known={KEYS_1: "ble:" + KEYS_1})
    assert r["linked"] == []
    b = F.FindMyBridge()
    r = _change(b, KEYS_1, KEYS_2, _separated(1), _separated(0), KITCHEN, known={KEYS_1: "ble:" + KEYS_1})
    assert r["linked"] == []


def test_a_new_address_somewhere_else_is_not_the_tag():
    b = F.FindMyBridge()
    r = _change(b, KEYS_1, KEYS_2, _separated(1), _separated(1, 0x22), KITCHEN, OFFICE, known={KEYS_1: "ble:" + KEYS_1})
    assert r["linked"] == []


def test_a_scanner_only_one_side_hears_never_makes_two_places_alike():
    """Round 8: a strong one-sided scanner added 8 dB, below MAX_DB, so it
    lowered the average — a kitchen tag linked to an office address."""
    kitchen = {"kitchen": -55.0, "hall": -70.0}
    office = {"office": -50.0, "hall": -85.0}
    assert F.place_difference(kitchen, office) > F.MAX_DB


def test_too_long_a_gap_is_not_a_hand_over():
    b = F.FindMyBridge()
    _poll(b, 0, {KEYS_1: _rec(_separated(1), KITCHEN)}, {KEYS_1: "ble:" + KEYS_1})
    t = F.HANDOVER_WINDOW_S + 30
    _poll(b, t - 20, {KEYS_2: _rec(_separated(1, 0x22), KITCHEN)})
    r = _poll(b, t, {KEYS_2: _rec(_separated(1, 0x22), KITCHEN)})
    assert r["linked"] == []


def test_the_links_survive_a_restart_through_their_saved_state():
    b = F.FindMyBridge()
    _change(b, KEYS_1, KEYS_2, _separated(1), _separated(1, 0x22), KITCHEN, known={KEYS_1: "ble:" + KEYS_1})
    again = F.FindMyBridge(b.to_state())
    r = _poll(again, 200, {KEYS_1: _rec(_separated(1), KITCHEN, age=201), KEYS_2: _rec(_separated(1, 0x22), KITCHEN)},
              {KEYS_1: "ble:" + KEYS_1})
    assert r["map"] == {KEYS_2: "ble:" + KEYS_1}
    assert again.identity_of(KEYS_1) == again.identity_of(KEYS_2) == "ble:" + KEYS_1


def test_a_tag_not_heard_for_days_is_forgotten():
    b = F.FindMyBridge()
    _poll(b, 0, {KEYS_1: _rec(_separated(1), KITCHEN)}, {KEYS_1: "ble:" + KEYS_1})
    r = _poll(b, F.FORGET_S + 10, {})
    assert r["map"] == {} and b.tags == {}


def test_place_difference_counts_a_strong_scanner_the_other_never_heard():
    assert F.place_difference({"a": -50.0}, {"a": -54.0}) == 4.0
    assert F.place_difference({"a": -50.0, "b": -60.0}, {"a": -50.0}) == F.UNSHARED_PENALTY_DB / 2
    assert F.place_difference({"a": -50.0, "b": -95.0}, {"a": -50.0}) == 0.0
    assert F.place_difference({"a": -50.0}, {"b": -50.0}) is None


def test_a_wrong_link_can_be_undone_and_never_comes_back():
    """Round 9: a visitor's tag linked as Keys stayed Keys for days (FORGET_S)
    and relabelling it renamed Keys itself. 'Not this tag' undoes the link."""
    b = F.FindMyBridge()
    k = KEYS_1
    _change(b, KEYS_1, KEYS_2, _separated(1), _separated(1, 0x22), KITCHEN, known={KEYS_1: k})
    assert b.tags[k]["addr"] == KEYS_2
    assert b.unlink(k, T0 + 150) == (KEYS_2, KEYS_1)
    assert b.unlink(k, T0 + 151) is None, "nothing left to undo"
    for t in (160, 260, 400):
        r = _poll(b, t, {KEYS_1: _rec(_separated(1), KITCHEN, age=t + 1), KEYS_2: _rec(_separated(1, 0x22), KITCHEN)})
        assert r["linked"] == [] and KEYS_2 not in r["map"], t
    assert b.identity_of(KEYS_2) is None and b.identity_of(KEYS_1) == k
    # Kept through a restart.
    assert F.FindMyBridge(b.to_state()).tags[k]["refused"] == [KEYS_2]


# ── review round 12 ──────────────────────────────────────────────────────────


def _heard(payload, place, built, heard):
    """A record as the snapshot hands it over: last heard at `heard`, its age
    measured when the BLE snapshot was taken (`built`), a moment before the
    bridge's step reads it."""
    from datetime import datetime, timezone
    r = _rec(payload, place, age=built - heard)
    r["last_seen"] = datetime.fromtimestamp(T0 + heard, tz=timezone.utc).isoformat()
    return r


def test_one_unchanged_report_never_confirms_a_return():
    """Round 12: the return rule took 'now - age' as when an address was
    heard. The ages are measured when the BLE snapshot is taken and the
    bridge steps a varying moment later, so ONE report (a replayed one)
    looked a little newer on every poll and confirmed itself."""
    b = F.FindMyBridge()
    k = KEYS_1
    _change(b, KEYS_1, KEYS_2, _separated(1), _separated(1, 0x22), KITCHEN, known={KEYS_1: k})
    for now in (202.0, 204.5, 207.0):
        r = _poll(b, now, {KEYS_1: _heard(_separated(1), KITCHEN, 202.0, 200.0),
                           KEYS_2: _heard(_separated(1, 0x22), KITCHEN, 202.0, 201.0)})
        assert r["unlinked"] == [], now
    assert b.tags[k]["addr"] == KEYS_2


def test_a_real_return_is_confirmed_at_a_passive_proxys_pace():
    """Round 12: a passive proxy's repeats of a steady advert reach PadSpan
    only at each 30-60 s reseed, and the rule dropped the first report once
    it was 10 s old — a tag back on its day key was never followed there.
    The second report, 35 s later, confirms it."""
    b = F.FindMyBridge()
    k = KEYS_1
    _change(b, KEYS_1, KEYS_2, _separated(1), _separated(1, 0x22), KITCHEN, known={KEYS_1: k})
    for now in range(301, 346, 5):
        heard = 300.0 if now < 335 else 335.0
        r = _poll(b, float(now), {KEYS_1: _heard(_separated(1), KITCHEN, now, heard),
                                  KEYS_2: _heard(_separated(1, 0x22), KITCHEN, now, 290.0)})
        if b.tags[k]["addr"] == KEYS_1:
            break
    assert b.tags[k]["addr"] == KEYS_1 and r["unlinked"] == [(k, KEYS_2, KEYS_1)], (now, b.tags[k])
    assert now == 336, "confirmed by the second report, not before"


# ── review round 13 ──────────────────────────────────────────────────────────


def test_a_pending_return_does_not_outlive_its_link():
    """Round 13: "Not this tag" left a pending return in place. After the tag
    was re-linked, ONE fresh report of its old address confirmed against
    that stale entry and moved the tag back — what the two-report rule
    exists to prevent."""
    b = F.FindMyBridge()
    k = KEYS_1
    A, B, C, D = KEYS_1, KEYS_2, KEYS_3, BAG_1
    _change(b, A, B, _separated(1), _separated(1, 0x22), KITCHEN, known={A: k})
    _change(b, B, C, _separated(1, 0x22), _separated(1, 0x33), KITCHEN, t0=200.0)
    assert b.tags[k]["addr"] == C
    _poll(b, 320.0, {A: _heard(_separated(1), KITCHEN, 320.0, 319.0),        # A heard once: pending
                     C: _heard(_separated(1, 0x33), KITCHEN, 320.0, 318.0)})
    assert b.unlink(k, T0 + 330.0, address=C) == (C, B)
    _change(b, B, D, _separated(1, 0x22), _separated(1, 0x44), KITCHEN, t0=400.0)
    assert b.tags[k]["addr"] == D
    r = _poll(b, 520.0, {A: _heard(_separated(1), KITCHEN, 520.0, 519.0),    # ONE report of A
                         D: _heard(_separated(1, 0x44), KITCHEN, 520.0, 518.0)})
    assert r["unlinked"] == [] and b.tags[k]["addr"] == D, b.tags[k]
    r = _poll(b, 530.0, {A: _heard(_separated(1), KITCHEN, 530.0, 529.0),    # a second, newer one
                         D: _heard(_separated(1, 0x44), KITCHEN, 530.0, 518.0)})
    assert b.tags[k]["addr"] == A and (k, D, A) in r["unlinked"], (r, b.tags[k])


# ── how well it works: what the opt-in report counts ─────────────────────────
# 2026-09-27: "make sure the opt-in records how well tools for this
# feature actually work". step() says how each tag's hand-over window ended:
# a link (and how long after the old address's last report), or — once, as
# the window closes — the strongest reason no link was made.


def test_a_link_says_how_long_it_took_and_is_never_also_a_miss():
    b = F.FindMyBridge()
    k = "ble:" + KEYS_1
    r = _change(b, KEYS_1, KEYS_2, _separated(1), _separated(1, 0x22), KITCHEN, known={KEYS_1: k})
    assert r["linked"] == [(k, KEYS_1, KEYS_2)] and r["linked_after_s"] == [101.0] and r["missed"] == []
    for t in (200, 400, 700):
        r = _poll(b, t, {KEYS_1: _rec(_separated(1), KITCHEN, age=t + 1), KEYS_2: _rec(_separated(1, 0x22), KITCHEN)})
        assert r["missed"] == [] and r["linked_after_s"] == [], t
    # A link that lands a poll into the window (the new address first heard
    # only by a scanner the old one never was) ends the window as a link.
    b = F.FindMyBridge()
    _poll(b, 0, {KEYS_1: _rec(_separated(1), KITCHEN)}, {KEYS_1: k})
    _poll(b, 20, {KEYS_1: _rec(_separated(1), KITCHEN, age=21), KEYS_2: _rec(_separated(1, 0x22), {"garage": -60.0})})
    r = _poll(b, 90, {KEYS_1: _rec(_separated(1), KITCHEN, age=91), KEYS_2: _rec(_separated(1, 0x22), {"garage": -60.0})})
    assert r["linked"] == [] and k in b._waiting, "the fixture no longer opens the window before the link"
    r = _poll(b, 130, {KEYS_1: _rec(_separated(1), KITCHEN, age=131), KEYS_2: _rec(_separated(1, 0x22), KITCHEN)})
    assert r["linked"] == [(k, KEYS_1, KEYS_2)] and r["linked_after_s"] == [131.0] and r["missed"] == []


def test_a_tag_heard_again_on_its_own_address_was_never_handed_over():
    """Quiet for a while (out of range, a proxy's slow reseed), then back on
    the same address: no change happened, so nothing was missed."""
    b = F.FindMyBridge()
    k = "ble:" + KEYS_1
    _poll(b, 0, {KEYS_1: _rec(_separated(1), KITCHEN)}, {KEYS_1: k})
    missed = _poll(b, 150, {KEYS_1: _rec(_separated(1), KITCHEN, age=151)})["missed"]
    assert k in b._waiting, "the fixture no longer opens a window"
    for t in (200, 400, 900):
        missed += _poll(b, t, {KEYS_1: _rec(_separated(1), KITCHEN)})["missed"]
    assert missed == []


def test_a_tag_that_left_range_is_no_candidate_once():
    """Keys goes quiet and no new AirTag address appears: the tag most likely
    left range — not a matcher failure. A neighbour's AirTag there all along
    and a pair of AirPods arriving are no candidates (either would make it
    "no_match" if it were)."""
    b = F.FindMyBridge()
    k = "ble:" + KEYS_1
    nb = {BAG_1: _rec(_separated(1), KITCHEN)}
    for t in (-20, 0):      # watching since before Keys stopped
        _poll(b, t, {KEYS_1: _rec(_separated(1), KITCHEN), **nb}, {KEYS_1: k})
    missed = []
    for t in (20, 100, 200, 290):
        r = _poll(b, t, {KEYS_1: _rec(_separated(1), KITCHEN, age=t + 1), KEYS_2: _rec(_separated(3, 0x22), KITCHEN), **nb})
        missed += r["missed"]
    assert missed == [], "still inside the window"
    assert F.LIVE_S < 290 + 1 <= F.HANDOVER_WINDOW_S < 310 + 1, "the fixture no longer spans the window"
    r = _poll(b, 310, {KEYS_1: _rec(_separated(1), KITCHEN, age=311), **nb})
    assert r["missed"] == [(k, "no_candidate")]
    for t in (320, 900):
        assert _poll(b, t, {KEYS_1: _rec(_separated(1), KITCHEN, age=t + 1), **nb})["missed"] == [], t


def test_what_came_closest_to_a_link_is_the_reason_it_missed():
    """Keys (last reported at -1) goes quiet; one new AirTag address appears
    (first heard at the first poll from `at` on). At the hand-over moment
    but somewhere else: "elsewhere" — another device's change, or Keys
    carried off as it changed, can't be told apart. Where Keys was, after
    the timing rule allows but no later than a real hand-over can be first
    heard on this install (a reseed + the gap between polls + an advert):
    "late" — the timing rule turned it down. Any later, or somewhere else:
    someone else's, and Keys most likely left range.

    Review: "late" used to be anything up to LIVE_S — at the defaults (30 s
    reseed, polls every 5-10 s) a real hand-over is first heard within 42 s,
    inside APPEAR_AFTER_S, so it caught only other tags ARRIVING where Keys
    had been, counted against the matcher; and with polls 80 s apart a real
    hand-over it turned down was "left range"."""
    k = "ble:" + KEYS_1
    for name, place, at, reseed, every, want in (
            ("somewhere else", OFFICE, 20, None, 10, "elsewhere"),
            ("no scanner heard both", {"garage": -60.0}, 20, None, 10, "elsewhere"),
            ("where it was, a minute late: someone else's arriving", KITCHEN, 60, None, 10, "no_candidate"),
            ("where it was, a minute late, 60 s reseed", KITCHEN, 60, 60.0, 10, "late"),
            ("where it was, later than a 60 s reseed reports", KITCHEN, 80, 60.0, 10, "no_candidate"),
            ("somewhere else, a minute late, 60 s reseed", OFFICE, 60, 60.0, 10, "no_candidate"),
            ("polled every 80 s: a real change first heard 80 s on", KITCHEN, 2, None, 80, "late")):
        b = F.FindMyBridge()
        kw = {} if reseed is None else {"reseed_s": reseed}
        missed = []
        for t in range(-2 * every, 401, every):
            recs = {KEYS_1: _rec(_separated(1), KITCHEN, age=max(1, t + 1))}
            if t >= at:
                recs[KEYS_2] = _rec(_separated(1, 0x22), place)
            r = _poll(b, t, recs, {KEYS_1: k}, **kw)
            assert r["linked"] == [], name
            missed += r["missed"]
        assert missed == [(k, want)], name
    assert 30 + 10 + F.ADVERT_S < F.APPEAR_AFTER_S < 60 <= 60 + 10 + F.ADVERT_S < 80, \
        "the fixture no longer brackets the late band"


def test_another_devices_routine_change_after_the_tag_left_is_not_a_miss():
    """Review: a housemate's AirTag near its owner changes address every 15
    minutes. Keys left range at 0; the housemate's changed 150 s later in
    the office, or 200 s later in the kitchen — each was counted as a miss
    against the matcher, so in a house of Find My devices nearly every tag
    carried out the door lowered the follow rate."""
    k = "ble:" + KEYS_1
    mate_1, mate_2 = "C8:88:88:88:88:88", "E9:99:99:99:99:99"

    def run(change_at, place):
        b = F.FindMyBridge()
        for t in (-20, -10, 0):
            _poll(b, t, {KEYS_1: _rec(_separated(1), KITCHEN), mate_1: _rec(_nearby(1), place)}, {KEYS_1: k})
        missed = []
        for t in range(10, 700, 10):
            recs = {KEYS_1: _rec(_separated(1), KITCHEN, age=t + 1)}
            if t < change_at:
                recs[mate_1] = _rec(_nearby(1), place)
            else:
                recs[mate_1] = _rec(_nearby(1), place, age=t - change_at + 1)
                recs[mate_2] = _rec(_nearby(1), place)
            r = _poll(b, t, recs)
            assert r["linked"] == []
            missed += r["missed"]
        return missed

    assert run(10 ** 9, OFFICE) == [(k, "no_candidate")]
    assert run(150, OFFICE) == [(k, "no_candidate")]
    assert run(200, KITCHEN) == [(k, "no_candidate")]


def test_a_pairing_too_close_to_call_is_ambiguous_even_after_the_candidates_go():
    """Two tags in one drawer change together: refused rather than guessed.
    Each window reports the strongest reason it came to — the candidates are
    gone by the time it closes, and it is still "ambiguous", not "no_candidate"."""
    b = F.FindMyBridge()
    known = {KEYS_1: "ble:" + KEYS_1, BAG_1: "ble:" + BAG_1}
    near_k = {"kitchen": -56.0, "hall": -71.0, "office": -88.0}
    near_b = {"kitchen": -54.0, "hall": -73.0, "office": -87.0}
    for t in (-20, 0):
        _poll(b, t, {KEYS_1: _rec(_separated(1), KITCHEN), BAG_1: _rec(_separated(1), KITCHEN)}, known)
    missed = []
    for t in (20, 100, 200, 290, 310, 400):
        recs = {KEYS_2: _rec(_separated(1, 0x22), near_k), BAG_2: _rec(_separated(1, 0x33), near_b)} if t <= 100 else {}
        r = _poll(b, t, recs)
        assert r["linked"] == [], t
        missed += r["missed"]
    assert sorted(missed) == [("ble:" + BAG_1, "ambiguous"), ("ble:" + KEYS_1, "ambiguous")]


def test_a_candidate_rightly_linked_to_another_tag_is_not_a_rival():
    """Review: Keys changes address at the moment Bag, a few metres away, is
    carried out of range. Keys' new address is rightly Keys'; it was also
    Bag's only candidate, and Bag's window was filed "ambiguous" — a miss
    against the matcher — when Bag simply left."""
    b = F.FindMyBridge()
    known = {KEYS_1: KEYS_1, BAG_1: BAG_1}
    near = {"kitchen": -63.0, "hall": -80.0, "office": -80.0}        # 8 dB from the kitchen
    assert F.MARGIN_DB <= F.place_difference(near, KITCHEN) <= F.MAX_DB, "the fixture no longer makes Bag a near rival"
    missed, linked = [], []
    for t in range(-20, 401, 10):
        recs = {KEYS_1: _rec(_separated(1), KITCHEN, age=max(1, t + 1)),
                BAG_1: _rec(_separated(1), near, age=max(1, t + 1))}
        if t > 0:
            recs[KEYS_2] = _rec(_separated(1, 0x22), KITCHEN)
        r = _poll(b, t, recs, known)
        missed += r["missed"]
        linked += r["linked"]
    assert linked == [(KEYS_1, KEYS_1, KEYS_2)]
    assert missed == [(BAG_1, "elsewhere")]


def test_a_restart_neither_counts_a_window_twice_nor_trips_on_old_state():
    k = KEYS_1
    # A window open when the bridge restarts: the old instance never closed
    # it, and the new one saw only part of it — reported by neither.
    b1 = F.FindMyBridge()
    _poll(b1, 0, {KEYS_1: _rec(_separated(1), KITCHEN)}, {KEYS_1: k})
    assert _poll(b1, 100, {KEYS_1: _rec(_separated(1), KITCHEN, age=101)})["missed"] == []
    assert k in b1._waiting, "the fixture no longer opens a window before the restart"
    # The state file as 0.38.80 wrote it (tags only) loads and steps.
    state = b1.to_state()
    assert set(state) == {"tags"}
    assert set(state["tags"][k]) <= {"addr", "type", "rssi", "last_ts", "past", "refused", "linked_ts"}
    b2 = F.FindMyBridge(state)
    missed = []
    for t in (150, 200, 310, 350):
        missed += _poll(b2, t, {KEYS_1: _rec(_separated(1), KITCHEN, age=t + 1)})["missed"]
    assert missed == []
    # A window it saw whole is reported as usual.
    _poll(b2, 400, {KEYS_1: _rec(_separated(1), KITCHEN)})
    for t in (500, 600, 710):
        missed += _poll(b2, t, {KEYS_1: _rec(_separated(1), KITCHEN, age=t - 399)})["missed"]
    assert missed == [(k, "no_candidate")]


def test_a_hand_over_the_bridge_saw_only_part_of_is_never_reported():
    """Review: HA restarts 10 s after Keys changes address. The new bridge
    takes the next address, already on the air at its first poll, for a
    neighbour's there all along — Keys is lost (as before: a link needs the
    new address to appear around the old one's last report) — and the window
    was filed "left range". Bridging switched off while Keys changed: the
    next address is first seen when it comes back on, too late for the
    timing rule, and the window was filed "late" — against the matcher."""
    k = KEYS_1

    def keys(t):
        return {KEYS_1: _rec(_nearby(1), KITCHEN, age=max(1, t - 4)),
                **({KEYS_2: _rec(_nearby(1), KITCHEN)} if t >= 10 else {})}

    b1 = F.FindMyBridge()
    for t in (-30, -20, -10, 0, 10):
        _poll(b1, t, keys(t), {KEYS_1: k})
    b2 = F.FindMyBridge(b1.to_state())                 # the restart, 10 s after the change
    missed = []
    for t in range(20, 501, 10):
        r = _poll(b2, t, keys(t))
        assert r["linked"] == [], t
        missed += r["missed"]
    assert missed == []

    b = F.FindMyBridge()
    missed = []
    for t in range(-30, 501, 10):
        if 10 <= t <= 50:
            b.unwatched(T0 + t)                        # bridging off: a poll the bridge was not in
            continue
        r = _poll(b, t, keys(t), {KEYS_1: k})
        assert r["linked"] == [], t
        missed += r["missed"]
    assert missed == []
    # Watched throughout, the same arrival 55 s after Keys' last report —
    # later than a real hand-over is first heard at the defaults — is
    # someone else's.
    b = F.FindMyBridge()
    missed = []
    for t in range(-30, 501, 10):
        recs = keys(t) if t >= 60 else {KEYS_1: keys(t)[KEYS_1]}
        missed += _poll(b, t, recs, {KEYS_1: k})["missed"]
    assert missed == [(k, "no_candidate")]


def test_an_undone_link_is_not_a_missed_hand_over():
    """The tag's link undone — by itself (heard on its earlier address again)
    or by a person — while it was waiting on its next address: its window
    ends there, never as a miss."""
    k = KEYS_1
    for how in ("moved back", "not this tag"):
        b = F.FindMyBridge()
        _change(b, KEYS_1, KEYS_2, _separated(1), _separated(1, 0x22), KITCHEN, known={KEYS_1: k})
        _poll(b, 200, {KEYS_2: _rec(_separated(1, 0x22), KITCHEN, age=100), KEYS_1: _rec(_separated(1), KITCHEN)})
        assert k in b._waiting, "the fixture no longer has the tag waiting when it is undone"
        missed = []
        if how == "moved back":
            r = _poll(b, 210, {KEYS_2: _rec(_separated(1, 0x22), KITCHEN, age=110), KEYS_1: _rec(_separated(1), KITCHEN)})
            assert r["unlinked"] == [(k, KEYS_2, KEYS_1)], how
            missed += r["missed"]
        else:
            assert b.unlink(k, T0 + 205, KEYS_2) == (KEYS_2, KEYS_1)
        for t in (220, 520, 900):
            missed += _poll(b, t, {KEYS_2: _rec(_separated(1, 0x22), KITCHEN, age=t - 100)})["missed"]
        assert missed == [], how


def test_a_link_undone_by_a_person_is_one_hand_over_not_also_a_miss():
    """Review: Keys' earlier address lingers in HA's list after "Not this
    tag" (as every used address does, for hours), and the next poll put Keys
    back in the window the wrong link had closed — one hand-over came out as
    a link, the undo AND a miss. A window it opens later is still reported."""
    b = F.FindMyBridge()
    k, visitor = KEYS_1, BAG_1
    _poll(b, 0, {KEYS_1: _rec(_separated(1), KITCHEN)}, {KEYS_1: k})
    _poll(b, 20, {KEYS_1: _rec(_separated(1), KITCHEN, age=21), visitor: _rec(_separated(1, 0x22), KITCHEN)})
    r = _poll(b, 100, {KEYS_1: _rec(_separated(1), KITCHEN, age=101), visitor: _rec(_separated(1, 0x22), KITCHEN)})
    assert r["linked"] == [(k, KEYS_1, visitor)]
    assert b.unlink(k, T0 + 120, visitor) == (visitor, KEYS_1)
    missed = []
    for t in (130, 200, 290, 310, 400, 700):
        r = _poll(b, t, {KEYS_1: _rec(_separated(1), KITCHEN, age=t + 1), visitor: _rec(_separated(1, 0x22), KITCHEN)})
        assert r["linked"] == [], t
        missed += r["missed"]
        if t == 130:
            assert k in b._waiting, "the fixture no longer puts Keys back in the window"
    assert missed == []
    # Keys heard again on its address, then quiet: a new window, reported.
    _poll(b, 800, {KEYS_1: _rec(_separated(1), KITCHEN), visitor: _rec(_separated(1, 0x22), KITCHEN)})
    for t in (900, 1000, 1110):
        missed += _poll(b, t, {KEYS_1: _rec(_separated(1), KITCHEN, age=t - 799),
                               visitor: _rec(_separated(1, 0x22), KITCHEN)})["missed"]
    assert missed == [(k, "no_candidate")]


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


def test_a_tag_back_on_its_day_key_is_not_a_wrong_link():
    """Review: a separated tag near its owner for a while, then separated
    again the same day, goes back to its day key — every link in between was
    right, and the report called them wrong links undone. Coming back to a
    separated key from a near-owner one is the schedule; coming back to a
    near-owner key (never used twice) is a wrong link undone."""
    k = KEYS_1
    b = F.FindMyBridge()
    r1, r2 = _day_key_day(b, KEYS_1, known={KEYS_1: k})
    assert r1["unlinked"] == [] and b.tags[k]["addr"] == KEYS_1
    assert r2["unlinked"] == [(k, KEYS_2, KEYS_1), (k, KEYS_3, KEYS_1)]
    assert r2["back_on_day_key"] == [k]
    # The same return to a near-owner key: a wrong link undone.
    b = F.FindMyBridge()
    r1, r2 = _day_key_day(b, KEYS_2, known={KEYS_1: k})
    assert r2["unlinked"] == [(k, KEYS_3, KEYS_2)] and r2["back_on_day_key"] == []
    # And from one separated key back to another (a separated key changes
    # only to the next day's): a wrong link undone.
    b = F.FindMyBridge()
    _change(b, KEYS_1, KEYS_2, _separated(1), _separated(1, 0x22), KITCHEN, known={KEYS_1: k})
    r = {}
    for t in (300, 335):
        r = _poll(b, t, {KEYS_1: _rec(_separated(1), KITCHEN), KEYS_2: _rec(_separated(1, 0x22), KITCHEN, age=t - 100)})
    assert r["unlinked"] == [(k, KEYS_2, KEYS_1)] and r["back_on_day_key"] == []


def test_a_day_key_return_is_known_by_what_the_links_were_onto():
    """Whether the tag was near its owner is read when each link is made —
    at a return, the key it left has stopped, and a stopped address's record
    says nothing: it may be gone from the list (a short ble_max_age_s, a
    restart), and a separated one no longer reads separated (no report of it
    is live). Review: the return was filed as a wrong link undone whenever
    the near-owner key was no longer in the list."""
    k = KEYS_1
    b = F.FindMyBridge()
    _change(b, KEYS_1, KEYS_2, _separated(1), _nearby(1), KITCHEN, known={KEYS_1: k})
    _change(b, KEYS_2, KEYS_3, _nearby(1), _nearby(1), KITCHEN, t0=1000.0)
    r = [_poll(b, t, {KEYS_1: _rec(_separated(1), KITCHEN)}) for t in (2000, 2035)][-1]
    assert r["unlinked"] == [(k, KEYS_2, KEYS_1), (k, KEYS_3, KEYS_1)] and r["back_on_day_key"] == [k]
    # Linked onto a visitor's SEPARATED key, which then left: Keys back on
    # its own key is that link undone, whatever the visitor's record says now.
    b = F.FindMyBridge()
    _change(b, KEYS_1, KEYS_2, _separated(1), _separated(1, 0x22), KITCHEN, known={KEYS_1: k})
    r = [_poll(b, t, {KEYS_1: _rec(_separated(1), KITCHEN), KEYS_2: _rec(_separated(1, 0x22), KITCHEN, age=t - 150)})
         for t in (400, 435)][-1]
    assert r["unlinked"] == [(k, KEYS_2, KEYS_1)] and r["back_on_day_key"] == []


def test_a_wrong_link_onto_a_device_still_on_the_air_is_not_a_day_key_return():
    """Review: Keys, separated on its day key D, is unheard in the garage for
    a while; a housemate's AirTag near its owner there changes key (M1 ->
    M2), and Keys is linked onto M2 — wrong. Keys is heard on D again while
    M2 is still on the air: two addresses heard at once are two devices, so
    that is a wrong link undone — it was filed as Keys back on its day key
    after time near its owner (expected), and the follow rate stayed 100%."""
    k, D, M1, M2 = KEYS_1, KEYS_1, BAG_1, KEYS_2
    b = F.FindMyBridge()
    out = []
    for t in range(-20, 241, 10):
        recs = {D: _rec(_separated(1), OFFICE, age=max(1, t + 1) if t < 200 else 1)}
        recs[M1] = _rec(_nearby(1), OFFICE, age=max(1, t - 19))
        if t >= 20:
            recs[M2] = _rec(_nearby(1), OFFICE)
        out.append(_poll(b, t, recs, {D: k}))
    assert [x for r in out for x in r["linked"]] == [(k, D, M2)], "the fixture no longer makes the wrong link"
    unlinked = [x for r in out for x in r["unlinked"]]
    assert unlinked == [(k, M2, D)]
    assert [x for r in out for x in r["back_on_day_key"]] == []
    # M2's last report stamped the same moment as D's first (a passive
    # proxy's reseed stamps both at once): heard together, two devices. Once
    # M2 has stopped before D's first report, the return reads as the
    # schedule — a real one is two adverts (ADVERT_S) apart.
    for m2_last, want in ((199, []), (189, [k])):
        b = F.FindMyBridge()
        out = []
        for t in range(-20, 241, 10):
            recs = {D: _rec(_separated(1), OFFICE, age=max(1, t + 1) if t < 200 else 1)}
            recs[M1] = _rec(_nearby(1), OFFICE, age=max(1, t - 19))
            if t >= 20:
                recs[M2] = _rec(_nearby(1), OFFICE, age=1 if t <= m2_last else t - m2_last)
            out.append(_poll(b, t, recs, {D: k}))
        assert [x for r in out for x in r["unlinked"]] == [(k, M2, D)], m2_last
        assert [x for r in out for x in r["back_on_day_key"]] == want, m2_last


def test_an_address_is_separated_when_any_live_report_says_so():
    """Each scanner's row is the last advert THAT scanner caught: one can be
    another moment's payload. Review: the report read the separated flag off
    one row — whichever came first — and the bridge off another."""
    def ads(*rows):
        return [{"address": KEYS_1, "source": s, "age_s": age, "manufacturer_data": {"76": p}} for s, p, age in rows]

    assert F.on_air(ads(("kit", _nearby(1), 1), ("off", _separated(1), 5)))["separated"]["airtag"] == 1
    assert F.on_air(ads(("kit", _nearby(1), 1), ("edge", _separated(1), F.LIVE_S + 1)))["separated"]["airtag"] == 0
    assert F.on_air(ads(("kit", _separated(1), 1), ("edge", _nearby(1), 9000)))["separated"]["airtag"] == 1
    assert F.separated_report({"76": _separated(1)}, 5)
    assert not F.separated_report({"76": _separated(1)}, F.LIVE_S + 1)
    assert not F.separated_report({"76": _nearby(1)}, 1) and not F.separated_report({"76": IPHONE}, 1)
    assert not F.separated_report({"76": _separated(1)}, None)


def test_what_the_report_counts_about_the_tags_themselves():
    b = F.FindMyBridge()
    _change(b, KEYS_1, KEYS_2, _separated(1), _separated(1, 0x22), KITCHEN, known={KEYS_1: KEYS_1, BAG_1: BAG_1})
    _poll(b, 110, {KEYS_2: _rec(_separated(1, 0x22), KITCHEN), BAG_1: _rec(_separated(2), OFFICE)}, {BAG_1: BAG_1})
    assert b.stats(T0 + 110) == {"tracked": {"apple": 0, "airtag": 1, "accessory": 1, "airpods": 0},
                                 "tracked_live": 2, "tracked_carried": 1}
    assert b.stats(T0 + 1000)["tracked_live"] == 0
    ads = [{"address": a, "source": s, "age_s": age, "manufacturer_data": {"76": p}}
           for a, p, age in ((KEYS_2, _separated(1, 0x22), 2), (BAG_1, _separated(2), 5), (BAG_2, _nearby(3), 30),
                             (KEYS_3, _nearby(1), F.LIVE_S + 1), ("C0:12:34:56:78:9A", IPHONE, 1),
                             (PHONE_1, _separated(1), 1))
           for s in ("kitchen", "office")]
    assert F.on_air(ads) == {"on_air": {"apple": 0, "airtag": 1, "accessory": 1, "airpods": 1},
                             "separated": {"apple": 0, "airtag": 1, "accessory": 1, "airpods": 0}}
    assert F.on_air(None) == F.on_air([]) == {"on_air": dict.fromkeys(F.TYPE_KEYS.values(), 0),
                                              "separated": dict.fromkeys(F.TYPE_KEYS.values(), 0)}
