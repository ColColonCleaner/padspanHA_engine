# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Several beacons sending one iBeacon id are several objects; one device that
changes its address is one, always (beacon_identity.SharedBeacons).

A pack of cheap beacons nobody set up sends one factory id. Merged by that id
they were one object that jumped between them and lent its readings to the
named ones. Everything here goes through the REAL snapshot builder, poll by
poll, with the object history, the labels and the saved files it keeps.

The house is the engine's house of tests/engine/shared_beacons_house.py: the engine's stores on the engine's
database, and the engine's snapshot build. The bridge keeps the alert settings, so `h.alerts` is the bridge's copy,
`h.rules` is the engine's rule set, and the engine moves an alert through the request `alert_move`.
"""

from __future__ import annotations

import asyncio
import copy
from types import SimpleNamespace

import pytest

from padspan_engine import alert_rules
from padspan_engine import beacon_identity as BI
from padspan_engine import guest_tags
from padspan_engine.const import DATA_MODEL, DATA_SETTINGS, DOMAIN
from padspan_engine.storage import db, stored
from tests.engine.shared_beacons_house import FACTORY, POLL, ROOMS, T0, Air, House

OWN = "0a1b2c3d-0000-4000-8000-00000000beef"            # somebody's own
PACK_ID = f"ibeacon:{FACTORY}:5:6"
# One maker's prefix that also looks like a private address (top bits 01), as a
# quarter of all makers' do.
A, B, C, D = (f"48:00:00:00:0A:0{i}" for i in range(1, 5))
AT = {A: {"kit": -50, "hall": -80}, B: {"off": -52, "hall": -78}, C: {"hall": -55, "kit": -82}, D: {"bed": -58, "off": -85}}


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


@pytest.fixture
def house(monkeypatch, database, tmp_path):
    made = []

    def _make(**kw):
        made.append(House(monkeypatch, database, tmp_path / "data", **kw))
        return made[-1]
    yield _make
    for h in made:
        h.loop.close()


def _of(objs: dict, ident: str = PACK_ID) -> dict:
    """The objects of one beacon id, whatever their keys."""
    return {k: o for k, o in objs.items() if k == ident or k.startswith(ident + ":")}


def _pack(air: Air, macs=(A, B, C, D), ident=(FACTORY, 5, 6), **kw) -> None:
    for i, m in enumerate(macs):
        air.add(m, AT[m], ident, on=i * 0.13, **kw)


def _only_its_own(obj: dict, mac: str) -> None:
    assert obj["all_addresses"] == [mac]
    assert {s["source"]: s["rssi"] for s in obj["sources"]} == AT[mac]
    assert obj["rssi"] == max(AT[mac].values())
    assert obj["room"] == ROOMS[max(AT[mac], key=AT[mac].get)]


PROVEN_BY = 700.0       # seconds: ten minutes of both being heard, and a little


# ── (a) several beacons, one id ──────────────────────────────────────────────

@pytest.mark.parametrize("said", ["public", None])
def test_four_beacons_sharing_one_id_are_four_objects_with_their_own_readings(house, said) -> None:
    h = house()
    _pack(h.air, said=said)
    h.run(0, PROVEN_BY)

    def each(_t, objs):
        assert set(_of(objs)) == {f"{PACK_ID}:{m}" for m in (A, B, C, D)}
        for m in (A, B, C, D):
            _only_its_own(objs[f"{PACK_ID}:{m}"], m)
    h.run(PROVEN_BY + POLL, PROVEN_BY + 300, each)


def test_the_poll_gives_each_beacon_its_own_steady_room_and_spot(house) -> None:
    """Through the real poll (its smoothing, room vote and positions), in a
    drawn house: merged, the pack was one thing somewhere between its members,
    in whichever room was heard best just then."""
    from unittest.mock import MagicMock

    from padspan_engine import presence_coordinator as PC
    from padspan_engine.settings_store import DEFAULT_SETTINGS
    from tests.engine import room_speed_sim as sim

    spots = {A: (2.0, 2.0, "Kitchen"), B: (8.0, 2.0, "Office"), C: (2.0, 8.0, "Lounge"), D: (8.0, 6.0, "Bedroom")}
    h = house(rooms={s: v[2] for s, v in sim.SCANNERS.items()})
    for i, (mac, (x, y, _room)) in enumerate(spots.items()):
        at = {s: round(sim.mean_rssi(sim.TAG, x, y, v[0], v[1])) for s, v in sim.SCANNERS.items()}
        h.air.add(mac, at, on=i * 0.13, said="public")
    clock, box = sim.Clock(), [None]
    engine = MagicMock()
    engine.async_create_task = engine.async_create_background_task = lambda coro, *_a, **_kw: coro.close()       # background work is not what is tested
    engine.data = {DOMAIN: {DATA_SETTINGS: SimpleNamespace(data=dict(DEFAULT_SETTINGS)), DATA_MODEL: sim.FakeModel()}}
    with sim._patched(clock, engine, box):
        poll = PC.PresenceCoordinator(engine)
        t, seen = 0.0, {m: set() for m in spots}
        while t <= PROVEN_BY + 300:
            clock.t = t
            h.at(t)
            box[0] = h.snap
            got = h.loop.run_until_complete(poll._async_update_data())
            if t > PROVEN_BY + 60:
                assert PACK_ID not in got
                for m in spots:
                    seen[m].add(got[f"{PACK_ID}:{m}"]["room"])
            t += POLL
    assert seen == {m: {room} for m, (_x, _y, room) in spots.items()}
    for m, (x, y, _room) in spots.items():
        o = got[f"{PACK_ID}:{m}"]
        assert abs(o["x_m"] - x) < 2.5 and abs(o["y_m"] - y) < 2.5, (m, o["x_m"], o["y_m"])


def test_static_random_beacons_are_kept_apart_too(house) -> None:
    """Two tags on fixed random addresses (top bits 11) with different starts."""
    one, two = "C4:10:00:00:00:01", "E3:20:00:00:00:02"
    h = house()
    h.air.add(one, AT[A], said="random")
    h.air.add(two, AT[B], on=0.3, said="random")
    h.run(0, PROVEN_BY)
    h.run(PROVEN_BY + POLL, PROVEN_BY + 120,
          lambda _t, o: _of(o).keys() == {f"{PACK_ID}:{one}", f"{PACK_ID}:{two}"} or pytest.fail(str(list(_of(o)))))


def test_once_apart_they_stay_apart_whoever_goes_quiet(house) -> None:
    """The house this came from: one beacon at home, the others in a bag, a
    tent and a drawer. Alone on the air it was the whole pack again."""
    h = house()
    h.air.add(A, AT[A], said="public")
    h.air.add(B, AT[B], said="public", on=0.2, off=PROVEN_BY)
    h.air.add(C, AT[C], said="public", on=0.4, off=PROVEN_BY - 30)
    h.air.add(B, AT[B], said="public", on=6 * 3600.0, off=6 * 3600.0 + 20)      # back for a moment
    h.run(0, PROVEN_BY)

    def each(_t, objs):
        assert PACK_ID not in objs, "the pack is one object again"
        _only_its_own(objs[f"{PACK_ID}:{A}"], A)
    h.run(PROVEN_BY + POLL, PROVEN_BY + 400, each)                  # B and C fall silent
    h.run(3600, 7 * 3600, each, step=60)


def test_a_beacon_that_joins_the_pack_later_is_its_own_from_its_first_advert(house) -> None:
    h = house()
    _pack(h.air, (A, B), said="public")
    h.air.add(D, AT[D], on=2000.0, said="public")
    h.run(0, PROVEN_BY)
    objs = h.at(2003.0)
    assert set(_of(objs)) == {f"{PACK_ID}:{m}" for m in (A, B, D)}
    _only_its_own(objs[f"{PACK_ID}:{D}"], D)


def test_a_beacon_set_apart_before_it_is_proven_takes_only_its_own_readings(house) -> None:
    """A slow pair is told apart at first sight; the third, quiet for over a
    minute, kept the readings of all three."""
    h = house()
    h.air.add(A, AT[A], said="public")
    h.air.add(B, AT[B], said="public", on=0.2)
    h.air.add(C, AT[C], said="public", off=-60.0, on=-300.0)
    left = _of(h.at(10.0))[PACK_ID]
    assert left["all_addresses"] == [C] and {s["source"]: s["rssi"] for s in left["sources"]} == AT[C]
    assert left["rssi"] == max(AT[C].values())


def test_the_house_gives_each_receiver_its_room(house) -> None:
    """The house's `rooms` names the room of each receiver, and a beacon's room is its loudest receiver's."""
    h = house(rooms={"kit": "Den", "off": "Hall", "hall": "Hall", "bed": "Hall"})
    h.air.add(A, AT[A], said="public")
    assert h.at(5.0)[PACK_ID]["room"] == "Den"


# ── (b), (c) one device, many addresses ──────────────────────────────────────

def _rotating(air: Air, ident, *, every: float, hours: float, said, overlap: float = 0.0, period: float = 3.7,
              first_byte=lambda n: 0x40 + n % 64) -> list[str]:
    macs, n, t = [], 0, 0.0
    while t < hours * 3600:
        # A new random address each time, all of it: no two share a maker's prefix.
        macs.append(f"{first_byte(n):02X}:{(n * 37 + 11) % 256:02X}:{(n * 91 + 5) % 256:02X}:{n // 256:02X}:{n % 256:02X}:7E")
        air.add(macs[-1], {"kit": -60, "off": -70}, ident, on=t, off=t + every + overlap, period=period, said=said)
        t, n = t + every, n + 1
    return macs


@pytest.mark.parametrize("ident", [(OWN, 100, 40004), (FACTORY, 5, 6)], ids=["its own id", "a factory id"])
@pytest.mark.parametrize("overlap", [0.0, 4.0], ids=["clean", "both addresses heard at the change"])
@pytest.mark.parametrize("said", ["random", None])
def test_a_phone_that_changes_its_address_is_one_object_at_every_poll(house, ident, overlap, said) -> None:
    """An Android phone changes every eight minutes. Both addresses sit in the
    last minute's adverts at each change, each heard again and again, and that
    was read as two devices: a ghost object at every change."""
    h = house()
    key = f"ibeacon:{ident[0]}:{ident[1]}:{ident[2]}"
    _rotating(h.air, ident, every=487.0, hours=0.6, said=said, overlap=overlap)
    h.run(0, 0.6 * 3600, lambda t, o: _of(o, key).keys() == {key} or pytest.fail(f"{t}: {list(_of(o, key))}"))


@pytest.mark.parametrize("first_byte", [lambda n: n % 64, lambda n: 0x40 + n % 64], ids=["non-resolvable", "resolvable"])
def test_a_keypad_changing_every_second_is_one_object(house, first_byte) -> None:
    """#63's keypad: a new address every 1.3 seconds."""
    h = house()
    _rotating(h.air, (FACTORY, 5, 6), every=1.3, hours=0.1, said="random", first_byte=first_byte)
    h.run(5, 0.1 * 3600, lambda t, o: _of(o).keys() == {PACK_ID} or pytest.fail(f"{t}: {len(_of(o))} objects"))


def test_a_tag_that_starts_on_a_new_fixed_address_is_the_same_tag(house) -> None:
    """A static random address changes when the battery does: it never goes back."""
    h = house()
    for i, m in enumerate(("C4:10:00:00:00:01", "E3:20:00:00:00:02", "D7:30:00:00:00:03")):
        h.air.add(m, AT[A], (OWN, 1, 2), on=i * 3000.0, off=i * 3000.0 + 2995, said="random")
    key = f"ibeacon:{OWN}:1:2"
    h.run(0, 8900, lambda t, o: _of(o, key).keys() == {key} or pytest.fail(f"{t}: {list(_of(o, key))}"), step=10)


def test_a_phone_sending_the_packs_id_is_one_object_beside_the_pack(house) -> None:
    """The id is proven shared, and one sender of it changes its address: it
    must not make an object at every change."""
    h = house()
    _pack(h.air, (A, B), said="public")
    _rotating(h.air, (FACTORY, 5, 6), every=487.0, hours=1.5, said="random")
    h.run(0, PROVEN_BY)
    h.run(PROVEN_BY + POLL, 5000,
          lambda t, o: _of(o).keys() == {f"{PACK_ID}:{x}" for x in (A, B, BI.CHANGING)} or pytest.fail(f"{t}: {list(_of(o))}"))
    _only_its_own(_of(h.at(5000))[f"{PACK_ID}:{A}"], A)


# ── (d) what a person made ───────────────────────────────────────────────────

def test_a_name_a_follow_and_a_pin_on_each_beacon_stay_with_it(house) -> None:
    """Names by address and by the beacon's own key, as both exist in a house."""
    pin = {"x_m": 1.0, "y_m": 2.0, "floor_id": "main", "room": "Hall", "kind": "ibeacon", "label": "Tent"}
    h = house(labels={A: "Toolbox", f"{PACK_ID}:{B}": "Wash bag", f"{PACK_ID}:{C}": "Tent"},
              followed=[A, f"{PACK_ID}:{B}".upper()], pins={f"{PACK_ID}:{C}": pin})
    before = copy.deepcopy((h.labels, h.settings["followed_addrs"], h.pins))
    _pack(h.air, said="public")
    objs = h.run(0, PROVEN_BY)
    assert {objs[f"{PACK_ID}:{m}"].get("user_label") for m in (A, B, C)} == {"Toolbox", "Wash bag", "Tent"}
    assert objs[f"{PACK_ID}:{A}"]["user_label"] == "Toolbox"
    assert not objs[f"{PACK_ID}:{D}"].get("user_label")
    assert (h.labels, h.settings["followed_addrs"], h.pins) == before


def test_beacons_a_person_named_apart_are_apart_from_the_first_poll(house) -> None:
    """Two of one maker's beacons, named as two things: nobody has to wait ten
    minutes, or for both to be at home. Only A is on the air here, the others
    known from the history an earlier version kept as one object."""
    row = {"key": PACK_ID, "kind": "ibeacon", "address": PACK_ID, "name": "iBeacon e2c56db5", "identified": True,
           "ibeacon_uuid": FACTORY, "ibeacon_major": 5, "ibeacon_minor": 6, "all_addresses": [A, B, C, D],
           "sources": [{"source": "off", "rssi": -40, "age_s": 3.0}], "rssi": -40, "age_s": 3.0,
           "_first_seen": T0 - 9e5, "_last_seen_ts": T0 - 60}
    h = house(labels={A: "Toolbox", f"{PACK_ID}:{B}": "Wash bag", PACK_ID: "iBeacon e2c56db5"},
              followed=[PACK_ID.upper(), A], history={PACK_ID: row})
    h.air.add(A, AT[A], said="public")

    def each(_t, objs):
        assert PACK_ID not in objs
        _only_its_own(objs[f"{PACK_ID}:{A}"], A)
        assert objs[f"{PACK_ID}:{A}"]["user_label"] == "Toolbox"
    h.run(0, 120, each)
    # C and D have no name; the marks on the one object are kept for one of
    # them, with the name it was shown by, for when it is heard again.
    assert h.settings["followed_addrs"] == [f"{PACK_ID}:{C}".upper(), A]
    h.air.add(C, AT[C], said="public", on=125.0)
    assert h.at(130.0)[f"{PACK_ID}:{C}"]["user_label"] == "iBeacon e2c56db5"


def test_names_prove_nothing_about_addresses_that_change(house) -> None:
    """A phone's old address named once and its next one named again: one phone."""
    h = house()
    macs = _rotating(h.air, (OWN, 1, 2), every=487.0, hours=0.6, said="random")
    h.labels.update({macs[0]: {"label": "My phone"}, macs[1]: {"label": "Pixel"}})
    key = f"ibeacon:{OWN}:1:2"
    h.run(0, 0.6 * 3600, lambda t, o: _of(o, key).keys() == {key} or pytest.fail(f"{t}: {list(_of(o, key))}"))


def _merged_house(house, **kw):
    """A pack PadSpan showed as one object, with a person's marks on it."""
    return house(labels={PACK_ID: "Keys", **kw.pop("labels", {})}, followed=[PACK_ID.upper()],
                 pins={PACK_ID: {"x_m": 1.0, "y_m": 2.0, "floor_id": "main", "room": "Kitchen", "kind": "", "label": "Keys"}},
                 alerts={PACK_ID: {"email": "", "on_arrive": True}}, **kw)


def test_marks_on_the_one_object_go_to_the_one_beacon_without_a_name(house) -> None:
    h = _merged_house(house, labels={A: "Toolbox"})
    h.settings.update({"atlas_3d_carries": {"person.sam": [f"ble:{C}", PACK_ID]}, "locate_self_key": "irk:ab",
                       "padspan_automations": [{"trigger": "arrive", "device_key": PACK_ID, "entity_id": "light.hall"}]})
    _pack(h.air, (A, B), said="public")
    objs = h.run(0, PROVEN_BY)
    mine = f"{PACK_ID}:{B}"
    assert h.settings["atlas_3d_carries"] == {"person.sam": [f"ble:{C}", mine]} and h.settings["locate_self_key"] == "irk:ab"
    assert h.settings["padspan_automations"] == [{"trigger": "arrive", "device_key": mine, "entity_id": "light.hall"}]
    assert objs[mine]["user_label"] == "Keys" and objs[mine]["was_key"] == PACK_ID
    assert objs[f"{PACK_ID}:{A}"]["user_label"] == "Toolbox" and "was_key" not in objs[f"{PACK_ID}:{A}"]
    assert h.settings["followed_addrs"] == [mine.upper()]
    assert h.pins[mine]["room"] == "Kitchen" and PACK_ID not in h.pins
    assert set(h.alerts) == {mine} and h.alerts[mine]["on_arrive"] is True
    assert h.labels[mine.upper()]["label"] == "Keys" and PACK_ID.upper() not in h.labels


def test_after_an_alert_moved_the_engines_rules_are_the_rules_of_the_bridges_settings(house) -> None:
    """The house's bridge sends no rules between two starts, so the engine's rule set after a move is the engine's
    own edit (shared_beacons._move_alert): the rule is under the beacon's key, and no rule stays under the pack's id."""
    h = _merged_house(house, labels={A: "Toolbox"})
    assert set(h.rules) == {PACK_ID}
    _pack(h.air, (A, B), said="public")
    h.run(0, PROVEN_BY)
    mine = f"{PACK_ID}:{B}"
    assert set(h.alerts) == {mine}
    assert h.rules == {rule["key"]: rule for rule in alert_rules.rules_of(h.alerts)}
    assert h.rules[mine]["on_arrive"] is True


def test_marks_go_to_the_beacon_that_already_wears_the_name(house) -> None:
    """A name on the pack's id and on one beacon of it is that beacon's."""
    h = _merged_house(house, labels={A: "Keys"})
    _pack(h.air, (A, B), said="public")
    objs = h.run(0, PROVEN_BY)
    assert objs[f"{PACK_ID}:{A}"]["was_key"] == PACK_ID
    assert not objs[f"{PACK_ID}:{B}"].get("user_label")
    assert f"{PACK_ID}:{A}".upper() in h.settings["followed_addrs"]


def test_with_every_beacon_named_the_old_name_and_pin_stay_where_they_are(house) -> None:
    h = _merged_house(house, labels={A: "Toolbox", B: "Wash bag"})
    _pack(h.air, (A, B), said="public")
    objs = h.run(0, PROVEN_BY)
    assert {o["user_label"] for o in _of(objs).values()} == {"Toolbox", "Wash bag"}
    assert set(h.pins) == {PACK_ID} and h.labels[PACK_ID.upper()]["label"] == "Keys"
    assert not any("was_key" in o for o in _of(objs).values())
    # What only watches the device goes to the one heard last.
    last = h.settings["followed_addrs"]
    assert len(last) == 1 and last[0].lower()[:-18] == PACK_ID and set(h.alerts) == {f"{PACK_ID}:{last[0][-17:]}"}


def test_a_saved_id_and_the_label_on_it_go_with_the_beacon(house) -> None:
    """The label only in the device list, as older versions kept it: the saved
    id is what its Home Assistant device and its guest tag go by."""
    h = house()
    h.registry["ps_00000000000a"] = {"padspan_id": "ps_00000000000a", "label": "Keys", "identities": [
        {"kind": "ibeacon", "value": PACK_ID}, {"kind": "ibeacon", "value": PACK_ID.upper()}]}
    h.start()
    _pack(h.air, (A, B), said="public")
    h.run(0, PROVEN_BY)
    objs = h.run(PROVEN_BY + 5, PROVEN_BY + 10)
    heir = next(k for k, o in _of(objs).items() if o.get("was_key"))
    assert objs[heir]["user_label"] == "Keys" and objs[heir]["padspan_id"] == "ps_00000000000a"
    assert [k for k, o in _of(objs).items() if o.get("user_label")] == [heir]
    assert {i["value"] for i in h.registry["ps_00000000000a"]["identities"]} == {heir}


def test_marks_are_carried_once(house) -> None:
    """Unfollowed or renamed afterwards, it stays so: after a restart too."""
    h = _merged_house(house)
    _pack(h.air, (A, B), said="public")
    h.run(0, PROVEN_BY)
    heir = next(k for k, o in _of(h.at(PROVEN_BY)).items() if o.get("was_key"))
    h.settings["followed_addrs"].remove(heir.upper())
    h.labels[heir.upper()]["label"] = "Spare keys"
    del h.alerts[heir]
    h.start()
    objs = h.run(PROVEN_BY + 60, PROVEN_BY + 90)
    assert heir.upper() not in h.settings["followed_addrs"] and heir not in h.alerts
    assert objs[heir]["user_label"] == "Spare keys"


# ── (e) a restart ────────────────────────────────────────────────────────────

def test_a_restart_does_not_merge_them_again(house) -> None:
    h = house(labels={B: "Wash bag"})
    _pack(h.air, (A, B, C), said="public")
    h.run(0, PROVEN_BY)
    h.air.senders = []
    # After the restart A and B are heard by their other frame first, the same
    # from every beacon of the pack, and C not at all.
    h.air.add(A, AT[A], on=800.0, said="public", eddystone_first=12.0)
    h.air.add(B, AT[B], on=800.2, said="public", eddystone_first=12.0)
    h.start()

    def each(_t, objs):
        assert PACK_ID not in objs and not any(k.startswith("ble:48:") for k in objs), list(objs)
        for m in (A, B):
            _only_its_own(objs[f"{PACK_ID}:{m}"], m)
    h.run(802, 1000, each)


def test_a_proof_right_before_a_restart_is_known_after_it(house) -> None:
    """The house's restart writes each save that waits, as the engine's stop does. The record of the shared ids
    waits five seconds before its save, so a read right after a restart that follows the proving build finds the
    record only by that write."""
    from padspan_engine.shared_beacons import async_shared_beacons
    h = house()
    _pack(h.air, (A, B), said="public")
    t = 0.0
    h.at(t)
    while not h.shared.is_shared(PACK_ID) and t < 2 * PROVEN_BY:
        t += POLL
        h.at(t)
    assert h.shared.is_shared(PACK_ID)
    h.start()
    assert h.loop.run_until_complete(async_shared_beacons(h.engine)).is_shared(PACK_ID)


def test_the_proof_is_saved_once_not_at_every_poll(house) -> None:
    h = house()
    _pack(h.air, said="public")
    h.run(0, PROVEN_BY + 1800)
    assert h.saves["padspan_ha.shared_beacons"] <= 3


# ── (f) houses with none ─────────────────────────────────────────────────────

def test_a_house_without_a_shared_id_keeps_its_keys_and_writes_no_file(house) -> None:
    """Beacons with ids of their own, two from one maker, a phone and a plain
    tag: the same objects at every poll, and nothing saved about them."""
    h = house(labels={f"ibeacon:{OWN}:1:1": "Dog"}, followed=[f"IBEACON:{OWN.upper()}:1:1"])
    h.air.add(A, AT[A], (OWN, 1, 1), said="public")
    h.air.add(B, AT[B], (OWN, 1, 2), said="public")
    h.air.add(C, AT[C], (FACTORY, 7, 7), said="public")
    _rotating(h.air, (OWN, 100, 1), every=487.0, hours=0.5, said="random")
    h.air.add(D, AT[D], None, said="public", name="Scale")
    want = {f"ibeacon:{OWN}:1:1", f"ibeacon:{OWN}:1:2", f"ibeacon:{FACTORY}:7:7", f"ibeacon:{OWN}:100:1", f"ble:{D}"}
    objs = h.run(0, 1800, lambda t, o: set(o) == want or pytest.fail(f"{t}: {sorted(o)}"))
    assert objs[f"ibeacon:{OWN}:1:1"]["user_label"] == "Dog"
    assert h.file("padspan_ha.shared_beacons") is None
    assert not any("was_key" in o for o in objs.values())


# ── Everything that names the one object ─────────────────────────────────────

def _everywhere(h: House) -> None:
    h.settings.update({
        "atlas_3d_director_people": [{"key": f"beacon:{PACK_ID}", "rooms": ["Kitchen"]}, {"key": "person.sam", "rooms": []}],
        "beacon_tune_disabled": ["ble:x", PACK_ID], "room_tag_map": {"Kitchen": [PACK_ID]}})
    h.engine.data[DOMAIN]["coordinator"] = SimpleNamespace(room_tag_map={"Kitchen": [PACK_ID, "ble:x"]})
    h.write_file("padspan_ha.guests", {"sessions": {}, "tags": {"ps_00000000000a": {
        "pid": "ps_00000000000a", "label": "Keys", "key": PACK_ID, "keys": [PACK_ID, A, B], "kind": "ibeacon"}}})


def _named_everywhere(h: House, key: str) -> None:
    assert h.settings["atlas_3d_director_people"] == [{"key": f"beacon:{key}", "rooms": ["Kitchen"]},
                                                      {"key": "person.sam", "rooms": []}]
    assert h.settings["beacon_tune_disabled"] == ["ble:x", key] and h.settings["room_tag_map"] == {"Kitchen": [key]}
    assert h.engine.data[DOMAIN]["coordinator"].room_tag_map == {"Kitchen": [key, "ble:x"]}
    tag = h.file("padspan_ha.guests")["tags"]["ps_00000000000a"]
    assert tag["key"] == key and PACK_ID not in tag["keys"]
    mac = key[-17:]
    assert not {A, B} - {mac} & set(tag["keys"]), "another beacon of the pack is not this guest's tag"


def test_everything_that_named_the_one_object_names_its_beacon(house) -> None:
    h = _merged_house(house, labels={A: "Toolbox"})
    assert guest_tags.STORE_KEY == "padspan_ha.guests"
    _everywhere(h)
    _pack(h.air, (A, B), said="public")
    h.run(0, PROVEN_BY)
    _named_everywhere(h, f"{PACK_ID}:{B}")


def test_a_pin_that_cannot_be_saved_holds_nothing_else_back_and_is_tried_again(house) -> None:
    """The pin's failure skipped the follow, the settings and the alert, and
    all of it counted as done."""
    h = _merged_house(house)
    _everywhere(h)
    _pack(h.air, (A, B), said="public")
    h.pin_fails = True
    objs = h.run(0, PROVEN_BY)
    heir = next(k for k, o in _of(objs).items() if o.get("user_label") == "Keys")
    assert set(h.pins) == {PACK_ID} and set(h.alerts) == {heir}
    assert h.settings["followed_addrs"] == [heir.upper()]
    _named_everywhere(h, heir)
    h.pin_fails = False
    h.run(PROVEN_BY + 5, PROVEN_BY + 900, step=20)
    assert {k: v["room"] for k, v in h.pins.items()} == {heir: "Kitchen"}


# ── The pinned beacon's own points ───────────────────────────────────────────

def _auto_points(device: str, n: int, start: int = 0) -> list[dict]:
    return [{"id": f"cp_{device[-5:]}_{i}", "label": "[auto] Keys", "device_id": device, "x_m": 1.0, "y_m": 2.0,
             "floor_id": "main", "collected_at": f"2026-12-01T00:{start + i:02d}:00+00:00",
             "scanner_readings": [{"source": "kit", "mean_rssi": -60.0}]} for i in range(n)]


def _pinned_house(house, points: list[dict]) -> tuple[House, object, str]:
    from unittest.mock import AsyncMock

    from padspan_engine.calibration_store import CalibrationStore
    from padspan_engine.const import DATA_CALIBRATION
    h = _merged_house(house)
    cal = CalibrationStore.__new__(CalibrationStore)
    cal.engine, cal.store, cal.data = h.engine, SimpleNamespace(async_save=AsyncMock()), {"points": points, "model": {}}
    cal.rf_points_changed = lambda: None
    h.engine.data[DOMAIN][DATA_CALIBRATION] = cal
    _pack(h.air, (A, B), said="public")
    objs = h.run(0, PROVEN_BY)
    heir = next(k for k, o in _of(objs).items() if o.get("was_key"))
    assert set(h.pins) == {heir}
    return h, cal, heir


def test_the_cap_counts_the_one_objects_points_with_its_beacons(house) -> None:
    """Fifty a beacon, the oldest going: it started again from none."""
    h, cal, heir = _pinned_house(house, _auto_points(PACK_ID, 50))
    new = _auto_points(heir, 2, start=55)
    cal.data["points"] += new
    assert cal._trim_auto_points(50) == 2
    kept = cal.data["points"]
    assert len(kept) == 50 and all(p in kept for p in new)
    assert min(p["collected_at"] for p in kept) == "2026-12-01T00:02:00+00:00"


def test_two_first_readers_share_one_record(house) -> None:
    """A build and the Calibration screen asking at once: what one proves, the other must know."""
    from padspan_engine.shared_beacons import async_shared_beacons
    h = house()

    async def both():
        return await asyncio.gather(async_shared_beacons(h.engine), async_shared_beacons(h.engine))

    class Slow(stored.Store):
        async def async_load(self):
            await asyncio.sleep(0)
            return await super().async_load()
    h.monkeypatch.setattr(stored, "Store", Slow)
    one, two = h.loop.run_until_complete(both())
    assert one is two is h.shared


# ── The clock, the other frames, and memory ──────────────────────────────────

@pytest.mark.parametrize("recounted", [True, False], ids=["ages worked out again", "ages wrong by the step"])
@pytest.mark.parametrize("step", [6 * 3600.0, -6 * 3600.0, 90.0, -90.0])
@pytest.mark.parametrize("said", ["random", None])
def test_a_clock_put_right_proves_nothing(house, step, recounted, said) -> None:
    """A Pi without a clock of its own starts with the wrong time and is put
    right minutes later: a phone's old and new address then seemed to have been
    in use together for six hours, and it was two beacons for good."""
    h = house()
    key = f"ibeacon:{OWN}:100:1"
    _rotating(h.air, (OWN, 100, 1), every=487.0, hours=0.8, said=said)
    seen = lambda t, o: _of(o, key).keys() == {key} or pytest.fail(f"{t}: {list(_of(o, key))}")     # noqa: E731
    h.run(0, 1200, seen)
    h.put, h.put_at, h.recounted = step, 1200.0, recounted
    h.run(1202, 2800, seen)
    assert not h.shared.is_shared(key)


def test_a_pack_is_still_told_apart_after_the_clock_was_put_right(house) -> None:
    h = house()
    _pack(h.air, (A, B), said="public")
    h.run(0, 300)
    h.put, h.put_at = 6 * 3600.0, 300.0
    h.run(305, 300 + PROVEN_BY + 60)
    assert h.shared.is_shared(PACK_ID)


def test_a_beacon_that_stopped_sending_the_id_is_not_listed_under_it_for_ever(house) -> None:
    """Its other frame was given the pack's id, and that counted as having
    sent it: five days on it was still one of the pack."""
    h = house()
    _pack(h.air, (A, B), said="public")
    h.run(0, PROVEN_BY)
    h.air.senders[0]["off"] = PROVEN_BY
    h.air.add(A, AT[A], said="public", on=PROVEN_BY + 1, eddystone_first=1e12, name="Scale")
    assert _of(h.at(PROVEN_BY + 3600))[f"{PACK_ID}:{A}"]["age_s"] < 60
    objs = h.run(PROVEN_BY + 7200, PROVEN_BY + 4 * 86400, step=3600)
    assert objs[f"ble:{A}"]["age_s"] < 60
    assert f"{PACK_ID}:{A}" not in objs or objs[f"{PACK_ID}:{A}"]["age_s"] > 86400
    assert objs[f"{PACK_ID}:{B}"]["age_s"] < 60


def test_a_beacon_given_an_id_of_its_own_leaves_the_pack(house) -> None:
    """The way out the manual gives: its own minor, in the maker's app. Its
    other frames are not taken for the old id for ever."""
    h = house(labels={A: "Toolbox"})
    _pack(h.air, (A, B), said="public")
    h.run(0, PROVEN_BY)
    h.air.senders[0]["off"] = PROVEN_BY
    h.air.add(A, AT[A], (FACTORY, 5, 7), said="public", on=PROVEN_BY + 10)
    objs = h.run(PROVEN_BY + 10, PROVEN_BY + 60)
    assert objs[f"ibeacon:{FACTORY}:5:7"]["user_label"] == "Toolbox"
    shared = h.engine.data[DOMAIN]["shared_beacons"]
    assert shared.id_of(A, T0 + 86400) and shared.id_of(A, T0 + 4 * 86400) is None
