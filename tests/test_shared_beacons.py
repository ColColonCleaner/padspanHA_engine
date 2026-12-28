# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Several beacons sending one iBeacon id are several objects; one device that
changes its address is one, always (beacon_identity.SharedBeacons).

A pack of cheap beacons nobody set up sends one factory id. Merged by that id
they were one object that jumped between them and lent its readings to the
named ones. Everything here goes through the REAL snapshot builder, poll by
poll, with the object history, the labels and the saved files it keeps.

Three cases that name a beacon through the commands `object_label_set` and `object_label_delete` are in
tests/engine/test_ws_objects.py: `test_a_name_on_the_address_and_on_the_key_is_one_name`,
`test_naming_one_beacon_never_names_the_pack` and
`test_a_beacon_on_a_private_looking_address_joins_the_pack_once_it_has_kept_it`. The case
`test_on_a_new_machine_the_marks_stay_with_the_beacon_that_has_them` names a beacon too, and it stays here: it makes
and restores a backup through `ws_backup.py`, which the engine package does not hold.

Two cases of the pinned beacon's own points are in tests/engine/test_ws_calibration.py:
`test_the_one_objects_points_are_still_a_pinned_beacons`, which reads the helper `_unpinned` of the command
`calibration_unpinned_auto_remove`, and `test_those_points_are_safe_before_the_first_build_and_right_after_a_restore`,
which runs that command.

The case `test_unpinning_it_takes_those_points_too` runs the command `fabric_beacon_remove`, and it is in
tests/engine/test_ws_fabric_beacons.py.

The cases of the snapshot build, the walk, the carry of what a person made, the restart, the record of the shared
ids, the cap of the calibration points and the clock are in tests/engine/test_shared_beacons_part2.py, on the house
of tests/engine/shared_beacons_house.py. The cases here wait for legacy modules that the engine package does not
hold: the backup cases for `ws_backup.py`, the sensor cases for `sensor.py`, and the factory reset for
`ws_factory_reset.py`.
"""

from __future__ import annotations

import asyncio
import copy
import time
from types import SimpleNamespace

import pytest

from custom_components.padspan_ha import guest_tags
from custom_components.padspan_ha import snapshot_builder as SB
from custom_components.padspan_ha.alert_store import AlertStore
from custom_components.padspan_ha.const import (
    ALERTS_STORE_KEY, DATA_ALERTS, DATA_DEVICE_REGISTRY, DATA_FABRIC, DATA_MODEL, DATA_OBJECTS,
    DATA_SETTINGS, DOMAIN, FABRIC_STORE_KEY, OBJECT_HISTORY_STORE_KEY, OBJECT_STORE_KEY, SETTINGS_STORE_KEY,
)
from custom_components.padspan_ha.device_registry import DEVICE_REGISTRY_STORE_KEY, DeviceRegistry
from custom_components.padspan_ha.object_store import ObjectStore
from custom_components.padspan_ha.private_ble_resolver import PrivateBLEResolver
from custom_components.padspan_ha.settings_store import DEFAULT_SETTINGS

T0 = 1_800_000_000.0
POLL = 5.0
FACTORY = "e2c56db5-dffb-48d2-b060-d0f5a71096e0"        # a maker's default, shared by many beacons
OWN = "0a1b2c3d-0000-4000-8000-00000000beef"            # somebody's own
PACK_ID = f"ibeacon:{FACTORY}:5:6"
# One maker's prefix that also looks like a private address (top bits 01), as a
# quarter of all makers' do.
A, B, C, D = (f"48:00:00:00:0A:0{i}" for i in range(1, 5))
ROOMS = {"kit": "Kitchen", "off": "Office", "hall": "Hall", "bed": "Bedroom"}
AT = {A: {"kit": -50, "hall": -80}, B: {"off": -52, "hall": -78}, C: {"hall": -55, "kit": -82}, D: {"bed": -58, "off": -85}}


def _ib(uuid: str, major: int, minor: int, tx: int = -59) -> str:
    raw = bytes([2, 0x15]) + bytes.fromhex(uuid.replace("-", "")) + major.to_bytes(2, "big") + minor.to_bytes(2, "big")
    return " ".join(f"0x{b:02X}" for b in raw + tx.to_bytes(1, "big", signed=True))


class Disk:
    """Home Assistant's Store; what was saved is what a later run loads."""

    files: dict = {}
    saves: dict = {}

    def __init__(self, _hass, _version, key, *_a, **_kw) -> None:
        self.key = key

    async def async_load(self):
        return copy.deepcopy(Disk.files.get(self.key))

    async def async_save(self, data) -> None:
        Disk.files[self.key] = copy.deepcopy(data)
        Disk.saves[self.key] = Disk.saves.get(self.key, 0) + 1

    def async_delay_save(self, fn, delay=0) -> None:
        Disk.files[self.key] = copy.deepcopy(fn())
        Disk.saves[self.key] = Disk.saves.get(self.key, 0) + 1

    async def async_remove(self) -> None:
        Disk.files.pop(self.key, None)


class Air:
    """Who sends what, and when: `period` seconds apart from `on` until `off`."""

    def __init__(self) -> None:
        self.senders: list[dict] = []

    def add(self, mac, at, ident=(FACTORY, 5, 6), *, on=0.0, off=1e12, period=1.0, said=None, name="", eddystone_first=0.0):
        self.senders.append({"mac": mac, "at": at, "ident": ident, "on": on, "off": off, "period": period,
                             "said": said, "name": name, "eddy": eddystone_first})
        return self.senders[-1]

    def adverts(self, t: float) -> list[dict]:
        out = []
        for s in self.senders:
            last_t = min(t, s["off"])
            if last_t < s["on"]:
                continue
            age = t - (s["on"] + ((last_t - s["on"]) // s["period"]) * s["period"])
            if age > 14400:
                continue
            sent_id = t - s["on"] >= s["eddy"]
            for source, rssi in s["at"].items():
                out.append({"address": s["mac"], "source": source, "rssi": rssi, "age_s": age, "name": s["name"],
                            "manufacturer_data": {"76": _ib(*s["ident"])} if sent_id and s["ident"] else {},
                            "service_data": {} if sent_id else {"0000feaa-0000-1000-8000-00805f9b34fb": _UID_FRAME},
                            "service_uuids": [], "connectable": False, "address_type": s["said"]})
        newest: dict = {}       # one row for each address and receiver, as Home Assistant keeps them
        for a in sorted(out, key=lambda a: a["age_s"]):
            newest.setdefault((a["address"], a["source"]), a)
        return list(newest.values())


# An Eddystone-UID frame, the same from every beacon of the pack.
_UID_FRAME = " ".join(["0x00", "0xE8"] + ["0x41"] * 10 + ["0x42"] * 6)


class House:
    """PadSpan's stores as they are, loaded from what was saved (Disk)."""

    def __init__(self, monkeypatch, *, labels=None, followed=(), pins=None, alerts=None, history=None, rooms=None) -> None:
        self.air, self.rooms = Air(), rooms or ROOMS
        # Seconds since the start, and how far Home Assistant's clock has been put forward or back since.
        self.t, self.put = 0.0, 0.0
        monkeypatch.setattr(time, "time", lambda: T0 + self.t + self.put)
        monkeypatch.setattr(time, "monotonic", lambda: 1000.0 + self.t)
        monkeypatch.setattr("homeassistant.helpers.storage.Store", Disk)
        monkeypatch.setattr(guest_tags, "Store", Disk)
        self.monkeypatch, self.hass = monkeypatch, None
        for key, data in ((OBJECT_STORE_KEY, {k.upper(): {"label": v} for k, v in (labels or {}).items()}),
                          (SETTINGS_STORE_KEY, {**DEFAULT_SETTINGS, "mac_rotation_bridging": True,
                                                "followed_addrs": list(followed)}),
                          (FABRIC_STORE_KEY, {"beacon_positions_m": pins or {}}), (ALERTS_STORE_KEY, alerts or {}),
                          (DEVICE_REGISTRY_STORE_KEY, {"devices": {}}), (OBJECT_HISTORY_STORE_KEY, history)):
            if data is not None:
                Disk.files.setdefault(key, copy.deepcopy(data))
        self.loop = asyncio.new_event_loop()
        self.start()

    labels = property(lambda self: self.hass.data[DOMAIN][DATA_OBJECTS]._data)
    settings = property(lambda self: self.hass.data[DOMAIN][DATA_SETTINGS].data)
    pins = property(lambda self: self.hass.data[DOMAIN][DATA_FABRIC].data.setdefault("beacon_positions_m", {}))
    alerts = property(lambda self: self.hass.data[DOMAIN][DATA_ALERTS].data)
    registry = property(lambda self: self.hass.data[DOMAIN][DATA_DEVICE_REGISTRY]._devices)
    shared = property(lambda self: self.hass.data[DOMAIN]["shared_beacons"])

    def start(self) -> None:
        """Home Assistant (re)started: memory is gone, the files are not."""
        if self.hass is not None:
            for key, data in ((OBJECT_STORE_KEY, self.labels), (SETTINGS_STORE_KEY, self.settings),
                              (FABRIC_STORE_KEY, {"beacon_positions_m": self.pins}), (ALERTS_STORE_KEY, self.alerts),
                              (DEVICE_REGISTRY_STORE_KEY, {"devices": self.registry})):
                Disk.files[key] = copy.deepcopy(data)
        hass = self.hass = SimpleNamespace(
            data={}, states=SimpleNamespace(async_all=lambda *a: [], get=lambda e: None),
            config_entries=SimpleNamespace(async_entries=lambda *a: []))

        async def _job(fn, *args):
            return fn(*args)
        hass.async_add_executor_job = _job
        hass.config = SimpleNamespace(path=lambda *a: "/nowhere/" + "/".join(a))
        objects = ObjectStore.__new__(ObjectStore)
        objects.hass, objects._data, objects._store = hass, {}, Disk(hass, 1, OBJECT_STORE_KEY)
        reg = DeviceRegistry.__new__(DeviceRegistry)
        reg.hass, reg._devices, reg._index, reg._dirty, reg._store = hass, {}, {}, False, Disk(hass, 1, DEVICE_REGISTRY_STORE_KEY)
        reg._ephemeral = __import__("collections").OrderedDict()
        alerts = AlertStore.__new__(AlertStore)
        alerts.hass, alerts.store, alerts.data = hass, Disk(hass, 1, ALERTS_STORE_KEY), {}
        for store in (objects, reg, alerts):
            self.loop.run_until_complete(store.async_load())
        settings = SimpleNamespace(data=copy.deepcopy(Disk.files[SETTINGS_STORE_KEY]))
        settings.get = lambda k, d=None: settings.data.get(k, d)

        async def _set(**kw):
            settings.data = {**settings.data, **kw}
            Disk.files[SETTINGS_STORE_KEY] = copy.deepcopy(settings.data)
        settings.async_set = _set
        fabric = SimpleNamespace(data=copy.deepcopy(Disk.files[FABRIC_STORE_KEY]))
        model = SimpleNamespace(beacon_positions_m=lambda: dict(self.pins))

        async def _pin(key, x_m, y_m, floor_id, room="", kind="", label="", map_id=None, **_kw):
            if self.pin_fails:
                raise OSError("the disk is full")
            self.pins[key] = {"x_m": x_m, "y_m": y_m, "floor_id": floor_id, "room": room, "kind": kind, "label": label}

        async def _unpin(key):
            self.pins.pop(key, None)
        self.pin_fails = False
        model.async_set_beacon_position_m, model.async_remove_beacon_position_m = _pin, _unpin
        hass.data[DOMAIN] = {DATA_SETTINGS: settings, DATA_OBJECTS: objects, DATA_DEVICE_REGISTRY: reg,
                             DATA_FABRIC: fabric, DATA_MODEL: model, DATA_ALERTS: alerts}
        resolver = PrivateBLEResolver(hass)

        async def _res(_h):
            return resolver
        bl = SimpleNamespace(
            known_type=lambda _a: None,
            get_snapshot=lambda max_ads=5000, max_age_s=14400: {
                "radios": [{"source": s, "name": s, "area_name": r} for s, r in self.rooms.items()],
                "advertisements": self.heard(max_age_s), "diag": {"ok": True, "errors": []}})
        self.monkeypatch.setattr(SB, "get_bluetooth_live", lambda _h: bl)
        self.monkeypatch.setattr(SB, "_get_ble_resolver", _res)

    # What an advert's age reads after the clock was put right: worked out again from the receiver's own
    # count (True), or from the clock time it was noted at, so wrong by the step (False).
    recounted = True
    put_at = 0.0

    def heard(self, max_age_s: float) -> list[dict]:
        rows = self.air.adverts(self.t)
        for r in rows:
            if not self.recounted and self.t - r["age_s"] < self.put_at:
                r["age_s"] += self.put
        return sorted((r for r in rows if r["age_s"] <= max_age_s), key=lambda r: r["age_s"])

    def at(self, t: float) -> dict:
        """One poll at `t` seconds: {object key: object}."""
        self.t = t
        self.snap = self.loop.run_until_complete(SB._build_live_snapshot(self.hass))
        self.diag = self.snap["objects"]["summary"]["resolver"]
        assert not self.diag["errors"], self.diag["errors"]
        return {o["key"]: o for o in self.snap["objects"]["list"]}

    def run(self, start: float, end: float, each=None, step: float = POLL) -> dict:
        t, objs = start, {}
        while t <= end:
            objs = self.at(t)
            if each:
                each(t, objs)
            t += step
        return objs


@pytest.fixture(autouse=True)
def _files():
    Disk.files, Disk.saves = {}, {}


@pytest.fixture
def house(monkeypatch):
    made = []

    def _make(**kw):
        made.append(House(monkeypatch, **kw))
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


PROVEN_BY = 700.0       # seconds: ten minutes of both being heard, and a little


def _merged_house(house, **kw):
    """A pack PadSpan showed as one object, with a person's marks on it."""
    return house(labels={PACK_ID: "Keys", **kw.pop("labels", {})}, followed=[PACK_ID.upper()],
                 pins={PACK_ID: {"x_m": 1.0, "y_m": 2.0, "floor_id": "main", "room": "Kitchen", "kind": "", "label": "Keys"}},
                 alerts={PACK_ID: {"email": "", "on_arrive": True}}, **kw)


def _label(h: House, monkeypatch, address: str, label: str | None) -> None:
    """The panel's own command: name a device, or (None) take its name away."""
    from unittest.mock import MagicMock

    from custom_components.padspan_ha import ws_objects as WO

    async def _res(_h):
        return SimpleNamespace(resolve_address=lambda _a: None)
    monkeypatch.setattr("custom_components.padspan_ha.private_ble_resolver.get_resolver", _res)
    conn = MagicMock()
    h.loop.run_until_complete(
        WO.ws_object_label_set(h.hass, conn, {"id": 1, "address": address, "label": label}) if label
        else WO.ws_object_label_delete(h.hass, conn, {"id": 1, "address": address}))
    conn.send_result.assert_called_once()


# ── Backups ──────────────────────────────────────────────────────────────────
#
# Through the panel's own commands (ws_backup), on the stores as they are.

KEYS_PIN = {"x_m": 1.0, "y_m": 2.0, "floor_id": "main", "room": "Kitchen", "kind": "", "label": "Keys"}


def _ws(h: House, command, **msg) -> dict:
    from unittest.mock import MagicMock
    conn = MagicMock()
    h.loop.run_until_complete(command(h.hass, conn, {"id": 1, **msg}))
    assert not conn.send_error.called, conn.send_error.call_args
    return conn.send_result.call_args[0][1]


def _backup(h: House, monkeypatch) -> str:
    from custom_components.padspan_ha import ws_backup

    async def _written(_h, key):
        return key in Disk.files
    monkeypatch.setattr(ws_backup, "_store_file_written", _written)
    return _ws(h, ws_backup.ws_store_backup_create)["backup_id"]


def _restore(h: House, backup_id: str, **msg) -> None:
    from custom_components.padspan_ha import ws_backup
    _ws(h, ws_backup.ws_store_backup_restore, backup_id=backup_id, **msg)


def _wears_the_marks(h: House, objs: dict, key: str, name: str = "Keys") -> None:
    """The name, follow, pin and alert made on the one object are this beacon's, and no other's."""
    assert objs[key]["user_label"] == name
    assert [f for f in h.settings["followed_addrs"] if f.startswith(PACK_ID.upper())] == [key.upper()]
    assert {k: v["room"] for k, v in h.pins.items()} == {key: "Kitchen"} and set(h.alerts) == {key}
    for other in _of(objs):
        assert other == key or objs[other].get("user_label") not in ("Keys", name)


def test_a_backup_from_before_the_split_gives_its_marks_to_the_same_beacon(house, monkeypatch) -> None:
    """Restored, they came back under the bare id, which is no object any
    more, and nothing carried them again: the name, pin, follow and alert were
    gone from every screen."""
    h = _merged_house(house)
    _pack(h.air, (A, B), said="public")
    h.run(0, 60)
    before = _backup(h, monkeypatch)
    objs = h.run(65, PROVEN_BY)
    heir = next(k for k, o in _of(objs).items() if o.get("was_key"))
    _wears_the_marks(h, objs, heir)
    _restore(h, before)
    # The other beacon is the last one heard now: it must not be what decides.
    h.air.senders[0 if heir.endswith(A) else 1]["off"] = PROVEN_BY
    _wears_the_marks(h, h.run(PROVEN_BY + 5, PROVEN_BY + 20), heir)
    h.start()
    _wears_the_marks(h, h.run(PROVEN_BY + 60, PROVEN_BY + 80), heir)


@pytest.mark.parametrize("store", [OBJECT_STORE_KEY, SETTINGS_STORE_KEY, FABRIC_STORE_KEY, ALERTS_STORE_KEY])
def test_restoring_one_store_carries_what_came_back_with_it(house, monkeypatch, store) -> None:
    h = _merged_house(house)
    _pack(h.air, (A, B), said="public")
    h.run(0, 60)
    before = _backup(h, monkeypatch)
    objs = h.run(65, PROVEN_BY)
    heir = next(k for k, o in _of(objs).items() if o.get("was_key"))
    _restore(h, before, store_keys=[store])
    _wears_the_marks(h, h.run(PROVEN_BY + 5, PROVEN_BY + 20), heir)


def _a_new_machine(h: House, house) -> House:
    """Only the backups come with it; the same beacons are around."""
    kept = {"padspan_ha.backups": Disk.files["padspan_ha.backups"]}
    air = h.air
    Disk.files = copy.deepcopy(kept)
    new = house()
    new.air = air
    return new


@pytest.mark.parametrize("with_the_file", [True, False])
def test_on_a_new_machine_the_marks_stay_with_the_beacon_that_has_them(house, monkeypatch, with_the_file) -> None:
    """Renamed since, its name is no longer the pack's old one: the next proof
    gave "Keys", its follow and its alert to the other beacon."""
    h = _merged_house(house)
    _pack(h.air, (A, B), said="public")
    objs = h.run(0, PROVEN_BY)
    heir = next(k for k, o in _of(objs).items() if o.get("was_key"))
    _label(h, monkeypatch, heir, "Spare keys")
    h.run(PROVEN_BY + 5, PROVEN_BY + 10)
    after = _backup(h, monkeypatch)
    if not with_the_file:
        del Disk.files["padspan_ha.backups"]["backups"][0]["stores"]["padspan_ha.shared_beacons"]
    h = _a_new_machine(h, house)
    h.at(PROVEN_BY + 20)
    _restore(h, after)
    if with_the_file:
        assert PACK_ID not in h.at(PROVEN_BY + 25), "known from the backup: nobody waits ten minutes again"
    objs = h.run(PROVEN_BY + 30, 2 * PROVEN_BY + 60)
    assert PACK_ID not in objs
    _wears_the_marks(h, objs, heir, "Spare keys")


def test_an_older_backup_does_not_make_a_pack_one_again(house, monkeypatch) -> None:
    """Its file knows one shared id; another was told apart since."""
    h = house()
    _pack(h.air, (A, B), said="public")
    h.run(0, PROVEN_BY)
    before = _backup(h, monkeypatch)
    _pack(h.air, (C, D), (OWN, 5, 6), said="public")
    h.run(PROVEN_BY + 5, 2 * PROVEN_BY + 20)
    other = f"ibeacon:{OWN}:5:6"
    assert h.shared.is_shared(other)
    _restore(h, before)
    objs = h.run(2 * PROVEN_BY + 25, 2 * PROVEN_BY + 30)
    assert PACK_ID not in objs and other not in objs
    h.start()
    objs = h.run(2 * PROVEN_BY + 60, 2 * PROVEN_BY + 70)
    assert PACK_ID not in objs and other not in objs


# ── The sensors ──────────────────────────────────────────────────────────────

def _entities(monkeypatch, obj: dict, registered: dict[str, str]) -> list:
    """The sensors made for one object, with these unique ids registered."""
    import sys
    from unittest.mock import MagicMock

    from homeassistant.helpers import entity_registry as er

    from custom_components.padspan_ha import sensor as S
    monkeypatch.setattr(sys.modules["homeassistant.components.sensor"], "SensorStateClass",
                        SimpleNamespace(MEASUREMENT="measurement"), raising=False)
    reg = SimpleNamespace(async_get_entity_id=lambda _d, _p, uid: registered.get(uid), async_get=lambda _e: None)
    monkeypatch.setattr(er, "async_get", lambda _h: reg, raising=False)
    coord = MagicMock()
    coord.data = {obj["key"]: obj}
    devices = SimpleNamespace(get=lambda pid: {"padspan_id": pid} if pid == "ps_0123456789ab" else None, resolve=lambda _k: None)
    coord.hass = MagicMock()
    coord.hass.data = {DOMAIN: {DATA_SETTINGS: SimpleNamespace(data={}), DATA_DEVICE_REGISTRY: devices,
                                "presence_coordinator": coord}}
    added: list = []
    asyncio.run(S.async_setup_entry(coord.hass, MagicMock(), added.extend))
    return [e.unique_id for e in added if e.unique_id.endswith("__area")]


def _uid(key: str) -> str:
    return f"padspan_ha__{key.replace(':', '_')}__area"


def test_the_one_objects_sensors_stay_with_the_beacon_that_took_its_name(monkeypatch) -> None:
    obj = {"key": f"{PACK_ID}:{B}", "kind": "ibeacon", "address": f"{PACK_ID}:{B}", "user_label": "Keys", "age_s": 1,
           "was_key": PACK_ID, "ibeacon_shared": True}
    assert _entities(monkeypatch, obj, {_uid(PACK_ID): "sensor.keys_area"}) == [_uid(PACK_ID)]
    # It had its own already: those stay.
    both = {_uid(PACK_ID): "sensor.keys_area_2", _uid(obj["key"]): "sensor.keys_area"}
    assert _entities(monkeypatch, obj, both) == [_uid(obj["key"])]


def test_a_beacon_whose_sensors_exist_twice_keeps_the_first_ones(monkeypatch) -> None:
    """Merged and split in turn, a beacon named by its address got a second set:
    sensor.toolbox_area, by its saved id, and sensor.toolbox_area_3, by its
    key. The one without a number is the one in people's automations."""
    obj = {"key": f"{PACK_ID}:{A}", "kind": "ibeacon", "address": f"{PACK_ID}:{A}", "user_label": "Toolbox", "age_s": 1,
           "padspan_id": "ps_0123456789ab", "ibeacon_shared": True}
    twice = {_uid("ps_0123456789ab"): "sensor.toolbox_area", _uid(obj["key"]): "sensor.toolbox_area_3"}
    assert _entities(monkeypatch, obj, twice) == [_uid("ps_0123456789ab")]
    # Nothing changes for a beacon with an id of its own.
    alone = {**obj, "key": f"ibeacon:{OWN}:1:2", "address": f"ibeacon:{OWN}:1:2"}
    del alone["ibeacon_shared"]
    twice = {_uid("ps_0123456789ab"): "sensor.toolbox_area", _uid(alone["key"]): "sensor.toolbox_area_3"}
    assert _entities(monkeypatch, alone, twice) == [_uid(alone["key"])]


# ── The factory reset ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_a_factory_reset_forgets_them(monkeypatch) -> None:
    from unittest.mock import MagicMock

    from custom_components.padspan_ha.shared_beacons import async_shared_beacons
    from custom_components.padspan_ha.ws_factory_reset import ws_factory_reset
    from tests.test_telemetry import _hass
    monkeypatch.setattr("homeassistant.helpers.storage.Store", Disk)
    Disk.files["padspan_ha.shared_beacons"] = {"ids": {PACK_ID: {"why": "x", "since": T0, "macs": {A: T0, B: T0}}}}
    hass = _hass()
    assert (await async_shared_beacons(hass)).is_shared(PACK_ID)
    await ws_factory_reset(hass, MagicMock(), {"id": 1, "confirm": "FACTORY RESET"})
    assert not (await async_shared_beacons(hass)).is_shared(PACK_ID)
