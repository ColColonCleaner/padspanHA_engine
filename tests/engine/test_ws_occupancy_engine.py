# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The occupancy estimate in the engine (ws_occupancy.py), the Companion app's phones (ws_companion.py) and the
command `occupancy_train`. The cases of the topic `occupancy` are in tests/engine/test_topic_occupancy.py.

The ported cases came from the legacy files tests/test_occupancy_people.py, tests/test_companion_phone_occupancy.py,
tests/test_irk_bridge_occupancy.py, tests/test_occupancy_people_render.py, tests/test_person_home.py,
tests/test_device_names_review.py and tests/test_ripple.py. Each ported case keeps the assertions of its legacy case.

How a legacy state became an engine state:

- The legacy house of tests/test_occupancy_people.py is a stand-in object with the legacy names `data` and `states`.
  The splitter moved that file's helpers into tests/engine/test_occupancy_people.py, and a ported case that used the
  house uses those helpers, as the moved cases do.
- A legacy case that set Home Assistant's entity registry with a stand-in of `homeassistant.helpers` feeds the
  engine's views here (ha_views.py) with `ha_views.apply_input`, in the form of the contract's input messages.
- A legacy case of Ripple read the kinds from the bridge's rule `ripple.kinds`, which reads the registries and the
  licence. The engine reads the kinds from the input message `ripple` (ripple_kinds.py), so a case here sends the
  map that the bridge's rule gave for that house.
- The legacy command handler wrote its reply to a connection, with the request's id. The engine's handler returns
  the reply, and `commands.run` gives it. The id is the bridge's, so no case here reads it.

The other cases are new, and each docstring says so: the command with its field checks and its write on a started
engine, the estimate on the engine's views, the empty map of Ripple's kinds, and the text of the bridge's file.
"""
from __future__ import annotations

import ast
import asyncio
import json
import shutil
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from _pytest.monkeypatch import MonkeyPatch

from padspan_engine import commands, ha_views, ripple_kinds, start
from padspan_engine import snapshot_builder as SB
from padspan_engine import ws_companion, ws_occupancy
from padspan_engine import ws_occupancy as O
from padspan_engine.command_registry import INVALID
from padspan_engine.const import DATA_MODEL, DATA_SETTINGS, DOMAIN, NOT_LOADED_MESSAGE
from padspan_engine.context import Engine
from padspan_engine.private_ble_resolver import PrivateBLEResolver
from padspan_engine.storage import db, stored
from tests.engine import test_findmy_snapshot as FS
from tests.engine.test_occupancy_people import (GARMIN, LOGITECH, SCANNERS, _ad as _occ_ad, _estimate, _hass, _obj,
                                                _person, _state, _the_house, _tracker)

ROOT = Path(__file__).resolve().parents[2]
BRIDGE_FILE = ROOT / "custom_components" / "padspan_ha" / "ws_occupancy.py"
VIEWS = ROOT / "custom_components" / "padspan_ha" / "www" / "padspan-ha" / "views"
RENDER_SCRIPT = ROOT / "tests" / "js" / "occupancy_people.mjs"
PERSON_HOME_TABLE = ROOT / "tests" / "fixtures" / "person_home_cases.json"
NODE = shutil.which("node")
TRAIN = "padspan_ha/occupancy_train"

UUID = "5e5e5e5e-0000-4000-8000-000000000001"
PHONE = f"ibeacon:{UUID}:100:40004"
ALEX = {"device_tracker.alex_phone", "device_tracker.samplewatch25"}


@pytest.fixture
def opened():
    """Each database that a case opens, closed after the case."""
    held: list = []
    yield held
    stored.Store.waiting.clear()
    for connection in held:
        connection.close()


async def _engine(opened: list, folder: Path) -> Engine:
    """A new engine on its own database in `folder`, with the stores that the engine's start makes."""
    connection = db.open_database(folder / "data" / db.DATABASE_NAME)
    opened.append(connection)
    (folder / "config" / ".storage").mkdir(parents=True, exist_ok=True)
    engine = Engine(database=connection, data_dir=folder / "data", config_dir=folder / "config")
    started = await start.start(engine)
    assert started.failed == {}, started.failed
    return engine


def _run_coro(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


# ── Ported: tests/test_occupancy_people.py ──────────────────────────────────

def test_training_records_the_estimate_beside_the_truth(monkeypatch):
    h = _the_house(monkeypatch)
    reply = _run_coro(commands.run(h, TRAIN, {"actual_count": 2}))
    assert reply.ok, reply.error
    payload = reply.result
    assert payload["ok"] is True and payload["total_observations"] == 1
    obs = payload["observation"]
    assert obs["actual"] == 2 and obs["estimated"] == 2 and obs["known"] == 2 and obs["unknown"] == 0
    assert "computed_multiplier" not in obs
    st = h.data[DOMAIN][DATA_SETTINGS]
    assert st.data["occupancy_training"] == [obs]
    st.store.async_save.assert_awaited_once()


# ── Ported: tests/test_companion_phone_occupancy.py ─────────────────────────

def test_companion_phones_reads_each_transmitter_and_its_device_trackers(monkeypatch) -> None:
    engine = SimpleNamespace(states=ha_views.States(), entities=ha_views.Entities())

    def ent(eid, platform="mobile_app", device="dev_phone", disabled=None):
        return {"entity_id": eid, "platform": platform, "device_id": device, "disabled_by": disabled}
    ha_views.apply_input(engine, "entities", {"entities": [
        ent("sensor.alex_phone_ble_transmitter"), ent("device_tracker.alex_phone"),
        ent("sensor.old_phone_ble_transmitter", device="dev_old", disabled="user"),
        ent("sensor.other_ble_transmitter", platform="template", device="dev_x")]})
    ha_views.apply_input(engine, "entity_states", {"states": [
        {"entity_id": "sensor.alex_phone_ble_transmitter", "state": "Transmitting", "attributes": {"id": f"{UUID}_100_40004"}}]})
    assert ws_companion.companion_phones(engine) == {PHONE: {"device_tracker.alex_phone"}}
    # A house with no BLE transmitter state asks the registry nothing.
    monkeypatch.setattr(ha_views.entity_registry, "async_get", staticmethod(lambda _e: pytest.fail("the registry was read")))
    ha_views.apply_input(engine, "entity_states", {"states": []})
    assert ws_companion.companion_phones(engine) == {}


def test_companion_phones_leaves_out_each_transmitter_that_is_no_phone_of_the_app() -> None:
    """New. The legacy case gave the disabled transmitter and the transmitter of another integration no state, so
    each rule that leaves a transmitter out is held here: a disabled entity, an entity of another platform, a
    transmitter whose Major is no number, and a transmitter with no readable id. Each of them has a state."""
    engine = SimpleNamespace(states=ha_views.States(), entities=ha_views.Entities())
    phone_id = {"id": f"{UUID}_100_40004"}
    ha_views.apply_input(engine, "entities", {"entities": [
        {"entity_id": "sensor.alex_phone_ble_transmitter", "platform": "mobile_app", "device_id": "dev_phone"},
        {"entity_id": "device_tracker.alex_phone", "platform": "mobile_app", "device_id": "dev_phone"},
        {"entity_id": "sensor.old_phone_ble_transmitter", "platform": "mobile_app", "device_id": "dev_old", "disabled_by": "user"},
        {"entity_id": "sensor.other_ble_transmitter", "platform": "template", "device_id": "dev_x"},
        {"entity_id": "sensor.bad_phone_ble_transmitter", "platform": "mobile_app", "device_id": "dev_bad"},
        {"entity_id": "sensor.mute_phone_ble_transmitter", "platform": "mobile_app", "device_id": "dev_mute"}]})
    ha_views.apply_input(engine, "entity_states", {"states": [
        {"entity_id": "sensor.alex_phone_ble_transmitter", "state": "Transmitting", "attributes": phone_id},
        {"entity_id": "sensor.old_phone_ble_transmitter", "state": "Transmitting",
         "attributes": {"id": "5e5e5e5e-0000-4000-8000-000000000003_1_2"}},
        {"entity_id": "sensor.other_ble_transmitter", "state": "Transmitting",
         "attributes": {"id": "5e5e5e5e-0000-4000-8000-000000000004_1_2"}},
        {"entity_id": "sensor.bad_phone_ble_transmitter", "state": "Transmitting",
         "attributes": {"uuid": "5e5e5e5e-0000-4000-8000-000000000005", "Major": "high"}},
        {"entity_id": "sensor.mute_phone_ble_transmitter", "state": "Transmitting", "attributes": {}},
        {"entity_id": "person.alex", "state": "home",
         "attributes": {"friendly_name": "Alex", "device_trackers": ["device_tracker.alex_phone", "device_tracker.samplewatch25"]}}]})
    assert ws_companion.companion_phones(engine) == {PHONE: {"device_tracker.alex_phone"}}
    # The estimate's owner of each phone: the person who has one of its trackers, with each tracker of that person.
    assert O._companion_owners(engine) == {PHONE: (set(ALEX), "Alex")}


def test_the_estimate_reads_the_companion_phones(monkeypatch) -> None:
    """The whole estimate, phones only: an unlabelled Companion App phone in the Office is its person,
    and the same key with no Companion App behind it counts nobody."""
    phone = _obj(PHONE, "ibeacon", room="Office")
    h = _hass(monkeypatch, objects={PHONE: phone}, settings={"occupancy_hybrid_enabled": False})
    monkeypatch.setattr(O, "_companion_owners", lambda _h: {PHONE: (set(ALEX), "Alex Morgan")})
    res = _estimate(h)
    assert [(p["name"], p["room"]) for p in res["people"]] == [("Alex Morgan", "Office")]
    assert res["total_estimate"] == 1
    monkeypatch.setattr(O, "_companion_owners", lambda _h: {})
    assert _estimate(h)["total_estimate"] == 0


# ── Ported: tests/test_irk_bridge_occupancy.py ──────────────────────────────

P_OLD, P_CUR, G = "4A:00:00:00:00:01", "4B:00:00:00:00:02", "5C:00:00:00:00:03"
IRK = {P_OLD, P_CUR}
NEARBY = {"76": "0x10 0x05 0x01 0x18 0x00 0x00 0x00"}


def _irk_ad(addr, src, rssi, age):
    return {"address": addr, "source": src, "rssi": rssi, "age_s": age, "name": "",
            "manufacturer_data": dict(NEARBY), "service_data": {}, "service_uuids": [], "connectable": True}


class _FakeResolver(PrivateBLEResolver):
    def __init__(self, engine):
        super().__init__(engine)
        self._devices = [{"canonical_id": "irk_alex", "name": "Alex iPhone", "irk_bytes": b"\0" * 16}]

    def resolve_address(self, address):
        if address.upper() in IRK:
            return {"canonical_id": "irk_alex", "name": "Alex iPhone", "kind": "private_ble"}
        return None


@pytest.fixture
def findmy_database(tmp_path):
    """The engine's database for the snapshot build of tests/engine/test_findmy_snapshot.py, as its own autouse
    fixture gives it to the cases of that file."""
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    FS._DATABASE[:] = [connection]
    yield
    stored.Store.waiting.clear()
    connection.close()


async def test_an_irk_phone_with_a_bridged_guest_address_is_still_a_person(monkeypatch, findmy_database):
    house = FS._make_house(monkeypatch, labels={}, followed=[])
    res = _FakeResolver(house.engine)

    async def _res(_h):
        return res
    monkeypatch.setattr(SB, "_get_ble_resolver", _res)
    await house.poll(0, [_irk_ad(P_OLD, "kit", -50, 1), _irk_ad(P_OLD, "off", -70, 1)])
    objs, _ = await house.poll(30, [_irk_ad(G, "off", -55, 0.5), _irk_ad(G, "kit", -72, 0.5),
                                    _irk_ad(P_CUR, "kit", -50, 1), _irk_ad(P_CUR, "off", -70, 1),
                                    _irk_ad(P_OLD, "kit", -50, 31)])
    irk = [o for o in objs.values() if o.get("canonical_id") == "irk_alex"]
    assert irk and not any(o.get("bridge_match") for o in irk)
    objects = [dict(o, room="Kitchen") for o in irk]
    people = []
    O._claim_objects(people, objects)
    O._irk_phones(objects, people)
    assert people, "IRK phone dropped from occupancy"


# ── Ported: tests/test_occupancy_people_render.py ───────────────────────────

@pytest.fixture(scope="module")
def render(tmp_path_factory) -> subprocess.CompletedProcess:
    if NODE is None:
        pytest.skip("node is not installed")
    mp = MonkeyPatch()
    try:
        estimate = _estimate(_the_house(mp))
    finally:
        mp.undo()
    payload = tmp_path_factory.mktemp("occupancy") / "estimate.json"
    payload.write_text(json.dumps(estimate), encoding="utf-8")
    return subprocess.run(
        [NODE, str(RENDER_SCRIPT), str(VIEWS), str(payload)],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )


def test_the_card_and_the_tab_say_people_and_never_undefined(render) -> None:
    if render.returncode != 0:
        pytest.fail(f"the occupancy surfaces failed when executed:\n{render.stdout}\n{render.stderr[-2000:]}")


def test_the_harness_ran_its_cases(render) -> None:
    lines = [json.loads(ln) for ln in render.stdout.splitlines() if ln.startswith("{")]
    summary = next((line for line in lines if line.get("summary")), None)
    assert summary and summary["cases"] >= 20 and summary["failed"] == 0, render.stdout


# ── Ported: tests/test_person_home.py, the occupancy cases ──────────────────

_SCANNERS = {"s1": ("Kitchen", "main"), "s2": ("Den", "main"), "s3": ("Office", "main")}
_ZONES = [_state(z["entity_id"], "0", **z["attributes"])
          for z in json.loads(PERSON_HOME_TABLE.read_text(encoding="utf-8"))["zones"] if z["entity_id"] != "zone.office_home"]


def _person_house(monkeypatch, persons, trackers=(), objects=None):
    return _hass(monkeypatch, persons=persons, trackers=list(trackers) + _ZONES, objects=objects or {}, scanners=_SCANNERS)


def test_occupancy_counts_a_person_whose_state_is_a_padspan_room(monkeypatch) -> None:
    """Linked to PadSpan's own tracker, as its guide says: the person reads the room."""
    h = _person_house(monkeypatch, [_person("person.ann", "Ann", "device_tracker.ann_phone", state="Kitchen")],
                      [_state("device_tracker.ann_phone", "Kitchen", friendly_name="Ann's phone", source_type="bluetooth_le")],
                      {"ble:ann": _obj("ble:ann", "ble", label="Ann's phone", room="Kitchen", linked=["device_tracker.ann_phone"])})
    res = _estimate(h)
    assert res["known"] == 1 and res["evidence"]["persons_home"] == ["Ann"]
    ann = res["people"][0]
    assert ann["room"] == "Kitchen" and not ann["assumed"]


def test_occupancy_counts_unknown_only_while_their_device_is_placed_in_the_house(monkeypatch) -> None:
    bob = _person("person.bob", "Bob", None, state="unknown")
    here = {"ble:bob": _obj("ble:bob", "ble", label="Bob", room="Den")}
    res = _estimate(_person_house(monkeypatch, [bob], objects=here))
    assert res["evidence"]["persons_home"] == ["Bob"] and res["people"][0]["room"] == "Den"
    # Nothing of his heard: not counted. Heard long ago (away): not counted.
    assert _estimate(_person_house(monkeypatch, [bob]))["known"] == 0
    gone = {"ble:bob": _obj("ble:bob", "ble", label="Bob", room="Den", age=4000.0)}
    assert _estimate(_person_house(monkeypatch, [bob], objects=gone))["known"] == 0
    # An HA entity's room (a tracker kept in its area for good) is not PadSpan placing him.
    cara = _person("person.cara", "Cara", "device_tracker.cara", state="unknown")
    ent = {"entity:device_tracker.cara": _obj("entity:device_tracker.cara", "entity", room="Den", age=None,
                                              linked=["device_tracker.cara"])}
    assert _estimate(_person_house(monkeypatch, [cara], [_tracker("device_tracker.cara", "Cara")], ent))["known"] == 0


def test_occupancy_counts_a_zone_inside_the_home_zone_and_never_one_elsewhere(monkeypatch) -> None:
    people = [_person("person.eve", "Eve", None, state="Garden"),
              _person("person.fay", "Fay", None, state="Office"),       # a zone 5 km away; also a room here
              _person("person.gus", "Gus", None, state="Workshop"),     # crosses the home zone's edge
              _person("person.hal", "Hal", None, state="not_home"),
              _person("person.ida", "Ida", None, state="Home")]         # the home zone, by its name
    res = _estimate(_person_house(monkeypatch, people))
    assert sorted(res["evidence"]["persons_home"]) == ["Eve", "Ida"]


def test_occupancy_still_counts_home_and_dedupes_a_shared_tracker(monkeypatch) -> None:
    people = [_person("person.remote", "remote", "device_tracker.pixel", state="Kitchen"),
              _person("person.pixel", "pixel", "device_tracker.pixel", state="Kitchen"),
              _person("person.sam", "Sam", "device_tracker.iphone")]
    res = _estimate(_person_house(monkeypatch, people, [_tracker("device_tracker.pixel", "Pixel"),
                                                        _tracker("device_tracker.iphone", "iPhone")]))
    assert res["known"] == 2


# ── Ported: tests/test_device_names_review.py, section 7 ────────────────────

def _recorded(monkeypatch):
    got = {}
    monkeypatch.setattr(ws_occupancy, "record_duration", lambda _h, m, v: got.__setitem__(m, v))
    return got


def _wearing(monkeypatch, company, *extra):
    ads = [_occ_ad("4F:49:7F:E7:CD:2B", "s1", -50, company=company), _occ_ad("4F:49:7F:E7:CD:2B", "s2", -60, company=company),
           *extra]
    return _hass(monkeypatch, ads=ads, scanners=SCANNERS)


def test_a_watch_on_a_charger_is_one_person_more(monkeypatch) -> None:
    got = _recorded(monkeypatch)
    assert _estimate(_wearing(monkeypatch, GARMIN))["total_estimate"] == 1
    assert got["occ_wear_gain"] == 1 and got["occ_wear_more"] == 1 and "occ_wear_fewer" not in got


def test_a_mouse_no_longer_counted_is_one_person_fewer(monkeypatch) -> None:
    got = _recorded(monkeypatch)
    assert _estimate(_wearing(monkeypatch, LOGITECH))["total_estimate"] == 0
    assert got["occ_wear_lost"] == 1 and got["occ_wear_fewer"] == 1 and "occ_wear_more" not in got


def test_a_watch_beside_its_owner_s_phone_moves_addresses_but_not_the_estimate(monkeypatch) -> None:
    got = _recorded(monkeypatch)
    phone = [_occ_ad("4A:49:7F:E7:CD:2B", "s1", -52, apple="Nearby Info"), _occ_ad("4A:49:7F:E7:CD:2B", "s2", -61, apple="Nearby Info")]
    assert _estimate(_wearing(monkeypatch, GARMIN, *phone))["total_estimate"] == 1
    assert got["occ_wear_gain"] == 1 and "occ_wear_more" not in got and "occ_wear_fewer" not in got


def test_a_house_it_doesnt_touch_reports_nothing_and_pays_for_nothing(monkeypatch) -> None:
    got = _recorded(monkeypatch)
    calls = []
    real = ws_occupancy._cluster
    monkeypatch.setattr(ws_occupancy, "_cluster", lambda *a: calls.append(1) or real(*a))
    phone = [_occ_ad("4A:49:7F:E7:CD:2B", "s1", -52, apple="Nearby Info"), _occ_ad("4A:49:7F:E7:CD:2B", "s2", -61, apple="Nearby Info")]
    _estimate(_hass(monkeypatch, ads=phone, scanners=SCANNERS))
    assert not {k for k in got if k.startswith("occ_wear")} and len(calls) == 1


# ── Ported: tests/test_ripple.py, the occupancy estimate ────────────────────

# Ripple's real shapes: the state attributes that its entities write. The entity ids are names of a house, and all
# three are motion.
RIPPLE_ROOM = _state("binary_sensor.kitchen_presence", "on", device_class="motion",
                     friendly_name="Ripple - Kitchen Motion", switches=["Kitchen switch"],
                     motion_from=["Kitchen switch"], detected_by=["Kitchen switch → Living room switch"],
                     trigger_mode="any", threshold=1, active_lines=1, total_lines=2)
RIPPLE_SWITCH = _state("binary_sensor.living_room_wall", "on", device_class="motion",
                       friendly_name="Living room switch Motion", detected_by=["Kitchen switch"],
                       last_line_on="Kitchen switch")
RIPPLE_LINE = _state("binary_sensor.living_room_wall_2", "on", device_class="motion",
                     friendly_name="Living room switch Motion from Kitchen switch", sender="Kitchen switch",
                     sender_ieee="0x00124b0029a1b2c3")
AREAS = {RIPPLE_ROOM.entity_id: "Kitchen", RIPPLE_SWITCH.entity_id: "Living Room", RIPPLE_LINE.entity_id: "Living Room"}
RIPPLE_SENSORS = [(s, AREAS[s.entity_id]) for s in (RIPPLE_ROOM, RIPPLE_SWITCH, RIPPLE_LINE)]
# What the bridge's rule ripple.kinds gave for the legacy house, with the add-on and the switch on: the input `ripple`.
RIPPLE_KINDS = {RIPPLE_ROOM.entity_id: ripple_kinds.ROOM, RIPPLE_SWITCH.entity_id: ripple_kinds.DEVICE,
                RIPPLE_LINE.entity_id: ripple_kinds.LINE}


def _ripple_house(monkeypatch, sensors=RIPPLE_SENSORS, kinds=None):
    h = _hass(monkeypatch, sensors=sensors)
    ripple_kinds.take_input(h, {"kinds": dict(RIPPLE_KINDS if kinds is None else kinds)})
    return h


def test_a_line_and_a_switch_are_not_motion_in_the_receivers_room(monkeypatch):
    """Someone in the kitchen: Ripple's kitchen room, the living-room switch and its line from the kitchen switch all
    turn on. Only the kitchen has motion; the living room, where the receiver hangs, has none."""
    res = _estimate(_ripple_house(monkeypatch))
    assert res["evidence"]["motion_rooms"] == ["Kitchen"]
    assert [r["room"] for r in res["rooms"]] == ["Kitchen"]
    assert [(p["room"], p["via"]) for p in res["people"]] == [("Kitchen", "motion")]


def test_a_ripple_room_is_motion_even_when_ha_calls_it_occupancy(monkeypatch):
    """Ripple measures motion, not someone sitting still: a room re-classed as occupancy in HA is still motion
    (it does not raise the floor of people the way an occupancy sensor does)."""
    room = _state(RIPPLE_ROOM.entity_id, "on", device_class="occupancy", friendly_name="Ripple - Kitchen Motion")
    ev = _estimate(_ripple_house(monkeypatch, sensors=[(room, "Kitchen")], kinds={room.entity_id: ripple_kinds.ROOM}))["evidence"]
    assert ev["occupancy_rooms"] == [] and ev["motion_rooms"] == ["Kitchen"]


def test_with_no_kinds_from_the_bridge_ripples_sensors_are_plain_motion(monkeypatch):
    """New. The bridge sends an empty map without Ripple, without the add-on or switched off: each of Ripple's
    sensors is then motion in the area that it sits in, as the legacy case of the gate asserted."""
    res = _estimate(_ripple_house(monkeypatch, kinds={}))
    assert res["evidence"]["motion_rooms"] == ["Kitchen", "Living Room"]


# ── New: the estimate on the engine's views ─────────────────────────────────

def _feed_den(engine: Engine, *, sensor_area: str | None = None) -> None:
    """A person at home, and an occupancy sensor whose device is in the area Den. The sensor has an area of its own
    only when `sensor_area` names one."""
    ha_views.apply_input(engine, "areas", {"areas": [{"id": "den", "name": "Den"}, {"id": "loft", "name": "Loft"}], "floors": []})
    ha_views.apply_input(engine, "devices", {"devices": [{"id": "dev_den", "area_id": "den"}]})
    ha_views.apply_input(engine, "entities", {"entities": [
        {"entity_id": "binary_sensor.den_occupancy", "device_id": "dev_den", "area_id": sensor_area},
        {"entity_id": "binary_sensor.orphan_occupancy", "device_id": None, "area_id": None}]})
    ha_views.apply_input(engine, "entity_states", {"states": [
        {"entity_id": "person.alex", "state": "home", "attributes": {"friendly_name": "Alex"}},
        {"entity_id": "binary_sensor.den_occupancy", "state": "on", "last_changed": time.time(),
         "attributes": {"device_class": "occupancy", "friendly_name": "Den occupancy"}},
        {"entity_id": "binary_sensor.orphan_occupancy", "state": "on", "last_changed": time.time(),
         "attributes": {"device_class": "occupancy", "friendly_name": "Orphan occupancy"}}]})


async def test_a_sensor_takes_its_devices_area_from_the_views_and_its_own_area_first(opened, tmp_path) -> None:
    """New. The legacy cases replaced the area lookup. Here the lookup reads the engine's views: an entity's own area,
    else its device's area, matched to the fabric's spelling of the room. An entity with neither is no room."""
    engine = await _engine(opened, tmp_path)
    engine.data[DOMAIN][DATA_MODEL].data["scanners"] = {"s1": {"room": "Den", "floor_id": "main"}}
    _feed_den(engine)
    assert O._entity_area_name(engine, "binary_sensor.den_occupancy") == "Den"
    assert O._entity_area_name(engine, "binary_sensor.orphan_occupancy") is None
    assert O._entity_area_name(engine, "binary_sensor.not_registered") is None
    res = await O.compute_occupancy_estimate(engine)
    assert res["evidence"]["occupancy_rooms"] == ["Den"] and res["known"] == 1 and res["total_estimate"] == 1
    assert [(p["name"], p["room"], p["via"], p["assumed"]) for p in res["people"]] == [
        ("Alex", "Den", "occupancy sensor (assumed)", True)]
    _feed_den(engine, sensor_area="loft")
    assert O._entity_area_name(engine, "binary_sensor.den_occupancy") == "Loft"


# ── New: the command occupancy_train ────────────────────────────────────────

async def test_the_command_checks_its_fields_and_refuses_with_no_settings(opened, tmp_path) -> None:
    """New. The bridge validates the schema. The engine reads the one required field with `field_of`, and a field
    of the wrong kind is the bridge's fault. With no settings store, the legacy refusal."""
    engine = await _engine(opened, tmp_path)
    for data in ({}, {"actual_count": True}, {"actual_count": "2"}, {"actual_count": None}):
        reply = await commands.run(engine, TRAIN, data)
        assert (reply.ok, reply.code, reply.error) == (False, INVALID, "the command needs the field actual_count"), data
    assert engine.data[DOMAIN][DATA_SETTINGS].data.get("occupancy_training") in (None, [])
    engine.data[DOMAIN].pop(DATA_SETTINGS)
    reply = await commands.run(engine, TRAIN, {"actual_count": 2})
    assert (reply.ok, reply.code, reply.error) == (False, "no_settings", NOT_LOADED_MESSAGE)


async def test_the_command_saves_the_headcount_and_keeps_the_last_100(opened, tmp_path) -> None:
    """New. On a started engine: the observation goes into the settings store and into the database, with the room
    stripped, and the list keeps the last 100 observations."""
    engine = await _engine(opened, tmp_path)
    st = engine.data[DOMAIN][DATA_SETTINGS]
    reply = await commands.run(engine, TRAIN, {"actual_count": 3, "room": "  Den  "})
    assert reply.ok, reply.error
    obs = reply.result["observation"]
    assert reply.result["ok"] is True and reply.result["total_observations"] == 1
    assert (obs["actual"], obs["room"], obs["estimated"], obs["low"], obs["high"], obs["known"], obs["unknown"]) == (3, "Den", 0, 0, 0, 0, 0)
    assert isinstance(obs["ts"], str) and obs["ts"].endswith("+00:00")
    reloaded = type(st)(engine)
    await reloaded.async_load()
    assert reloaded.data["occupancy_training"] == [obs]

    old = [{"actual": n, "estimated": n} for n in range(100)]
    await st.async_set(occupancy_training=old)
    reply = await commands.run(engine, TRAIN, {"actual_count": 1})
    training = st.data["occupancy_training"]
    assert reply.result["total_observations"] == 100 and len(training) == 100
    assert training[0] == old[1] and training[-1] == reply.result["observation"] and training[-1]["room"] == ""


# ── New: the bridge's file ──────────────────────────────────────────────────

def _handler(tree: ast.Module, name: str) -> ast.AsyncFunctionDef:
    return next(node for node in tree.body if isinstance(node, ast.AsyncFunctionDef) and node.name == name)


def test_the_bridge_forwards_the_training_and_reads_the_estimate_from_the_engine() -> None:
    """New. The bridge's file keeps the two handlers with their schemas. The training handler's body is the forward,
    and the estimate handler sends the result of the engine's function. The file defines no rule of the estimate."""
    text = BRIDGE_FILE.read_text(encoding="utf-8")
    tree = ast.parse(text)
    train = _handler(tree, "ws_occupancy_train")
    assert [ast.unparse(s) for s in train.body[1:]] == ["await forward(hass, connection, msg)"]
    assert any("admin_if_enhanced_security" in ast.unparse(d) for d in train.decorator_list)
    estimate = _handler(tree, "ws_occupancy_estimate")
    assert "await compute_occupancy_estimate(hass)" in ast.unparse(estimate)
    imported = {alias.name: node.module for node in tree.body if isinstance(node, ast.ImportFrom) for alias in node.names}
    assert imported["compute_occupancy_estimate"] == imported["_entity_area_name"] == "engine.padspan_engine.ws_occupancy"
    assert imported["forward"] == "engine_forward"
    defined = {node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    assert defined == {"ws_occupancy_estimate", "ws_occupancy_train"}
