"""The engine form of the snapshot harness tests/golden_snapshot.py: one fixed house, written down whole.

The house, the adverts (HEARD), the receivers, the clock and the six moments of
the builds are the legacy harness's. What runs is the engine's code:

    the house   Home Assistant's side as the contract's input messages, and PadSpan's own stores with their
                content, on a real Engine (reference/build_replay.py, make_house). `inputs` gives the house in the
                form of the file `inputs.json` of the reference set `snapshot_builds`
    an advert   `_hear` puts it into the list of each receiver that heard it, and the bridge
                (room_speed_sim.Bridge) sends each reading as a record of the callback path, where Home
                Assistant's general callback handed it to the legacy feed
    a build     the engine's snapshot_builder._build_live_snapshot. When the build takes the feed's snapshot,
                the bridge first sends the input `receivers` and a read of the receivers' own lists where the
                legacy feed read them, and a tick after it, as reference/tools/capture.py writes them from the
                legacy feed

`_pinned` points each clock that the build and the feed read at the simulated
clock, and it gives the build the feed and the resolver of private addresses.
`run` makes the six builds and takes the legacy harness's record of each one.

Used by tests/engine/test_golden_snapshot_house.py, test_snapshot_merge_scale.py,
test_snapshot_masks_and_order_part2.py, test_rotating_name_crowd.py and
test_slow_cycle.py.
"""

from __future__ import annotations

import asyncio
import copy
import os
from contextlib import ExitStack, contextmanager
from pathlib import Path
from types import SimpleNamespace as NS
from typing import Any, Iterator
from unittest.mock import patch

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from padspan_engine import bluetooth_live as _bl
from padspan_engine import snapshot_builder as SB
from padspan_engine.const import DATA_BEACON_LAST_MACS, DATA_OBJECT_HISTORY, DOMAIN
from padspan_engine.ingest import Ingest
from padspan_engine.private_ble_resolver import PrivateBLEResolver
from padspan_engine.settings_store import DEFAULT_SETTINGS
from padspan_engine.storage import db
from tests.engine import room_speed_sim as sim
from tests.engine.reference import build_replay
from tests.engine.reference.recorder import plain

BUILD_AT = (0.0, 20.0, 90.0, 150.0, 400.0, 1300.0)      # seconds: when a snapshot is built
SNAPSHOT_SET = "snapshot_builds"

# ── Receivers ────────────────────────────────────────────────────────────────
KITCHEN, LOUNGE, OFFICE = "AA:00:00:00:00:01", "AA:00:00:00:00:02", "AA:00:00:00:00:03"
GONE = "AA:00:00:00:00:09"          # heard from, but Home Assistant lists no such scanner


class ESPHomeScanner:
    """A Bluetooth proxy as Home Assistant lists it."""

    def __init__(self, source: str, name: str, mode: str | None = "passive") -> None:
        self.source, self.name = source, name
        self.connectable, self.scanning, self.adapter = False, True, None
        self.current_mode = NS(value=mode) if mode else None
        self.requested_mode = NS(value=mode) if mode else None
        self.discovered_devices_and_advertisement_data: dict[str, tuple] = {}
        self.discovered_device_timestamps: dict[str, float] = {}


class HaScanner(ESPHomeScanner):
    """This machine's own adapter."""

    def __init__(self, source: str, name: str) -> None:
        super().__init__(source, name, "active")
        self.connectable, self.adapter = True, "hci0"


# ── The adverts ──────────────────────────────────────────────────────────────

def _ibeacon(uuid: str, major: int, minor: int, tx: int = -59) -> dict[int, bytes]:
    return {76: bytes([0x02, 0x15]) + bytes.fromhex(uuid.replace("-", ""))
            + major.to_bytes(2, "big") + minor.to_bytes(2, "big") + tx.to_bytes(1, "big", signed=True)}


def _findmy(key_byte: int) -> dict[int, bytes]:
    return {76: bytes([0x12, 0x19, 0x10] + [key_byte] * 22 + [0x01, 0x00])}


_IRK = bytes.fromhex("ec0234a357c8ad05341010a60a397d9b")     # Bluetooth Core Spec's own sample key


def _private_address(prand: int) -> str:
    """The address a phone with _IRK shows for this random part (the spec's ah())."""
    r = prand.to_bytes(3, "big")
    enc = Cipher(algorithms.AES(_IRK), modes.ECB()).encryptor()
    h = (enc.update(b"\x00" * 13 + r) + enc.finalize())[13:]
    return ":".join(f"{b:02X}" for b in r + h)


UUID_BIKE = "0a1b2c3d-0000-4000-8000-00000000cafe"
UUID_ROTATES = "0a1b2c3d-0000-4000-8000-00000000beef"
UUID_FACTORY = "fda50693-a4e2-4fb1-afcf-c6eb07647825"       # a maker's default, shared by many beacons
TILE, BIKE = "C4:00:00:00:00:21", "C4:00:00:00:00:22"
ROT_A, ROT_B = "D6:00:00:00:00:31", "E7:00:00:00:00:32"
TWIN_A, TWIN_B = "C4:00:00:00:00:41", "C4:00:00:00:00:42"
PHONE_A, PHONE_B = _private_address(0x708194), _private_address(0x4A1B2C)
STRANGER_A, STRANGER_B = "5B:11:22:33:44:55", "6C:11:22:33:44:66"
KEYS_A, KEYS_B = "D1:11:11:11:11:11", "E2:22:22:22:22:22"
CAR_A, CAR_B = "DA:00:00:00:00:51", "DA:00:00:00:00:52"
BARE = ("F2:00:00:00:00:61", "F2:00:00:00:00:62", "F2:00:00:00:00:63")
WATCH, LAPTOP, URL_BEACON, EXPOSURE = "C4:00:00:00:00:71", "7A:00:00:00:00:72", "C4:00:00:00:00:73", "4D:00:00:00:00:74"
TV, SIGN, HIDDEN_BEACON = "C4:00:00:00:00:81", "C4:00:00:00:00:82", "C4:00:00:00:00:83"
OLD_TAG, DOG = "C4:00:00:00:00:91", "C4:00:00:00:00:92"
# Heard at exactly the same instants as each other (_together): pairs the
# guessing merges take for one device, and two lamps that are plainly two.
ECHO = ("F6:00:00:00:00:A1", "F6:00:00:00:00:A2")           # say nothing at all
BANDS = ("E6:00:00:00:00:B1", "E6:00:00:00:00:B2")          # no name, one service
PODS = ("EA:00:00:00:00:C1", "EA:00:00:00:00:C2")           # one kind of Apple message
LAMPS = ("C8:00:00:00:00:D2", "C8:00:00:00:00:D1")
_HEART_RATE = "0000180d-0000-1000-8000-00805f9b34fb"
UUID_HIDDEN = "0a1b2c3d-0000-4000-8000-00000000d00d"
_NEARBY = {76: bytes.fromhex("1005031c6b2f1e")}
_TILE_UUID = "0000feed-0000-1000-8000-00805f9b34fb"
_EDDYSTONE = "0000feaa-0000-1000-8000-00805f9b34fb"
_EXPOSURE_UUID = "0000fd6f-0000-1000-8000-00805f9b34fb"


def _h(t: float, addr: str, heard_by: dict[str, int], name: str = "", manuf: dict | None = None,
       svc: dict | None = None, uuids: tuple = (), tx: int | None = None, connectable: bool = False) -> dict:
    return {"t": t, "address": addr, "heard_by": heard_by, "name": name, "manufacturer_data": manuf or {},
            "service_data": svc or {}, "service_uuids": list(uuids), "tx_power": tx, "connectable": connectable}


_devices_so_far = [0]


def _each(times: tuple, addr: str, heard_by: dict[str, int], **kw) -> list[dict]:
    """One device's adverts at these times, each device a few hundredths of
    a second after the one before (and each receiver a thousandth after the
    last, in _hear), so no two of them are heard at the same instant."""
    _devices_so_far[0] += 1
    late = 0.013 * _devices_so_far[0]
    return [_h(t + late, addr, {s: r - i for s, r in heard_by.items()}, **kw) for i, t in enumerate(times)]


def _together(times: tuple, addr: str, heard_by: dict[str, int], **kw) -> list[dict]:
    """One device's adverts at exactly these times: every device given the
    same times is heard at the same instants, so their adverts have the same
    age to the last digit and only their addresses put them in order."""
    return [_h(t, addr, {s: r - i for s, r in heard_by.items()}, **kw) for i, t in enumerate(times)]


_ALWAYS = (-4.0, 17.0, 86.0, 146.0, 396.0, 1296.0)
HEARD: list[dict] = sorted([
    # A named tag Home Assistant knows as a device of its own.
    *_each(_ALWAYS, TILE, {KITCHEN: -58, LOUNGE: -80}, name="Tile Keys", uuids=(_TILE_UUID,), connectable=True),
    # An iBeacon with a label and a pin, on one address.
    *_each(_ALWAYS, BIKE, {KITCHEN: -70, OFFICE: -66}, manuf=_ibeacon(UUID_BIKE, 1, 2)),
    # An iBeacon that changes address between the second and third build.
    *_each(_ALWAYS[:2], ROT_A, {LOUNGE: -61}, manuf=_ibeacon(UUID_ROTATES, 7, 9, -65)),
    *_each(_ALWAYS[2:], ROT_B, {LOUNGE: -63, KITCHEN: -82}, manuf=_ibeacon(UUID_ROTATES, 7, 9, -65)),
    # Two beacons still on their maker's default id, in different rooms.
    *_each(_ALWAYS, TWIN_A, {KITCHEN: -55}, manuf=_ibeacon(UUID_FACTORY, 10011, 19641)),
    *_each(_ALWAYS, TWIN_B, {OFFICE: -57}, manuf=_ibeacon(UUID_FACTORY, 10011, 19641)),
    # A phone whose private address resolves, before and after it changes.
    *_each(_ALWAYS[:2], PHONE_A, {LOUNGE: -52, KITCHEN: -71}, manuf=_NEARBY, connectable=True),
    *_each(_ALWAYS[2:], PHONE_B, {OFFICE: -50, LOUNGE: -77}, manuf=_NEARBY, connectable=True),
    # Someone else's phone: private addresses that resolve to nothing.
    *_each(_ALWAYS[:3], STRANGER_A, {KITCHEN: -88}, manuf={76: bytes.fromhex("1006411e9c0a5b30")}),
    *_each(_ALWAYS[3:], STRANGER_B, {KITCHEN: -86}, manuf={76: bytes.fromhex("1006411e9c0a5b30")}),
    # A Find My tag, named and followed on its first address, then on its next.
    *_each(_ALWAYS[:2], KEYS_A, {KITCHEN: -50, OFFICE: -88}, manuf=_findmy(0x11)),
    *_each((18.0, 86.0, 146.0, 396.0, 1296.0), KEYS_B, {KITCHEN: -51, OFFICE: -87}, manuf=_findmy(0x22)),
    # One car, two random addresses with the same name.
    *_each(_ALWAYS, CAR_A, {LOUNGE: -75}, name="EX90"),
    *_each(_ALWAYS[1:], CAR_B, {LOUNGE: -74}, name="EX90"),
    # Three random addresses that say nothing at all, heard by one receiver.
    *[h for a in BARE for h in _each(_ALWAYS[:3], a, {OFFICE: -90})],
    # Makers and services the name tables know.
    *_each(_ALWAYS, WATCH, {LOUNGE: -64}, name="Galaxy Watch", manuf={117: bytes.fromhex("420401802060")}, tx=-7),
    *_each(_ALWAYS, LAPTOP, {OFFICE: -60}, manuf={6: bytes.fromhex("0109200222b4c8d1")}),
    *_each(_ALWAYS, URL_BEACON, {KITCHEN: -77}, svc={_EDDYSTONE: bytes.fromhex("10ee02676f6f2e676c00")},
           uuids=(_EDDYSTONE,)),
    *_each(_ALWAYS[:5], EXPOSURE, {GONE: -81}, svc={_EXPOSURE_UUID: bytes.fromhex("aa" * 20)}, uuids=(_EXPOSURE_UUID,)),
    # Three the settings hide (by its address in the simple list, by an
    # address rule, by its beacon id); heard once and never again; labelled
    # and steady.
    *_each(_ALWAYS, TV, {LOUNGE: -45}, name="[TV] Lounge"),
    *_each(_ALWAYS, SIGN, {LOUNGE: -48}, name="Shop sign"),
    *_each(_ALWAYS, HIDDEN_BEACON, {OFFICE: -59}, manuf=_ibeacon(UUID_HIDDEN, 3, 4)),
    *_each(_ALWAYS[:1], OLD_TAG, {OFFICE: -72}, name="Old tag"),
    *_each(_ALWAYS, DOG, {KITCHEN: -62, LOUNGE: -66, OFFICE: -83}, name="PetTag", tx=-59),
    # Heard at the same instants, with the same signal: two random addresses
    # that say nothing, two with one service and no name, two sending the same
    # kind of Apple message (each pair is merged: its receivers, signal and
    # age are the same to the last digit); and two named lamps, which stay two.
    *[h for a in ECHO for h in _together(_ALWAYS[:3], a, {KITCHEN: -84})],
    *[h for a in BANDS for h in _together(_ALWAYS, a, {LOUNGE: -69, OFFICE: -79}, uuids=(_HEART_RATE,))],
    *_together(_ALWAYS, PODS[0], {OFFICE: -68}, manuf={76: bytes.fromhex("0906031c0a000001")}),
    *_together(_ALWAYS, PODS[1], {OFFICE: -68}, manuf={76: bytes.fromhex("0906031c0a000002")}),
    *_together(_ALWAYS, LAMPS[0], {LOUNGE: -56}, name="Lamp right"),
    *_together(_ALWAYS, LAMPS[1], {LOUNGE: -56}, name="Lamp left"),
], key=lambda h: (h["t"], h["address"]))

LABELS = {"ibeacon:" + UUID_BIKE + ":1:2": "Bike", KEYS_A: "Keys", DOG: "Dog collar", "C4:00:00:00:00:99": "Spare tag"}
SETTINGS = {
    "mac_rotation_bridging": True, "apple_auto_classify": True,
    "followed_addrs": [KEYS_A, PHONE_A],
    "excluded_objects": [TV, "ibeacon:" + UUID_HIDDEN + ":3:4"],
    "ingest_rules": [{"match": {"addrs": [SIGN]}, "action": "mask", "reason": "a sign"}],
    "scanner_offsets": {OFFICE: -3},
    "lost_radios": {GONE: {"marked_at": "2026-09-20T10:00:00+00:00"}},
}
# What the history file holds when the first build loads it: a labelled tag
# not heard for an hour, as an older version stored it.
HISTORY_ON_DISK = {
    "ble:C4:00:00:00:00:99": {
        "key": "ble:C4:00:00:00:00:99", "kind": "ble", "address": "C4:00:00:00:00:99", "name": "Spare tag",
        "user_label": "Spare tag", "identified": True, "room": "Office", "rssi": -70, "age_s": 5.0,
        "sources": [{"source": OFFICE, "rssi": -70, "age_s": 5.0}], "manufacturer_data": {}, "service_data": {},
        "service_uuids": [], "_first_seen": sim.Clock.EPOCH0 - 86400.0, "_last_seen_ts": sim.Clock.EPOCH0 - 3600.0,
    },
}


# ── Home Assistant's side ────────────────────────────────────────────────────

def _device(did: str, name: str, **kw: Any) -> NS:
    base = dict(id=did, name=name, name_by_user=None, model="", manufacturer="", sw_version="",
                connections=set(), identifiers=set(), area_id=None, via_device_id=None,
                config_entries=set(), config_entry_id=None, primary_config_entry=None,
                disabled_by=None, entry_type=None)
    base.update(kw)
    if base["config_entry_id"] is None and base["config_entries"]:
        base["config_entry_id"] = sorted(base["config_entries"])[0]
    return NS(**base)


def _entity(eid: str, device_id: str | None = None, platform: str = "x", entry: str | None = None,
            area_id: str | None = None, unique_id: str = "") -> NS:
    return NS(entity_id=eid, device_id=device_id, platform=platform, config_entry_id=entry, area_id=area_id,
              unique_id=unique_id or eid, disabled_by=None)


def _state(eid: str, state: str, **attrs: Any) -> NS:
    return NS(entity_id=eid, state=state, attributes=attrs, name=attrs.get("friendly_name", eid))


AREAS = [NS(id="a_kitchen", name="Kitchen", floor_id="ground"), NS(id="a_lounge", name="Lounge", floor_id="ground"),
         NS(id="a_office", name="Office", floor_id="upper"), NS(id="a_garden", name="Garden", floor_id=None)]
DEVICES = [
    _device("d_kitchen", "Kitchen Proxy", manufacturer="Espressif", model="ESP32", sw_version="2026.10.1",
            connections={("bluetooth", KITCHEN), ("mac", "aa:00:00:00:00:f1")}, area_id="a_kitchen",
            config_entries={"esphome1"}),
    _device("d_lounge", "lounge-proxy", name_by_user="Lounge Proxy", connections={("bluetooth", LOUNGE)},
            area_id="a_lounge", config_entries={"esphome2"}),
    _device("d_office", "Office Proxy", connections={("bluetooth", OFFICE)}, area_id="a_office",
            config_entries={"esphome3"}),
    _device("d_tile", "Tile Keys", manufacturer="Tile", model="Mate", connections={("bluetooth", TILE)},
            config_entries={"ble1"}),
    _device("d_bermuda_phone", "Phone", config_entries={"bermuda1"}),
    _device("d_bermuda_scanner", "Bermuda Kitchen scanner", manufacturer="Bermuda", model="Scanner",
            config_entries={"bermuda1"}),
]
ENTITIES = {e.entity_id: e for e in (
    _entity("device_tracker.tile_keys", "d_tile", "ble_tracker", "ble1"),
    _entity("sensor.phone_area", "d_bermuda_phone", "bermuda", "bermuda1"),
    _entity("sensor.phone_area_last_seen", "d_bermuda_phone", "bermuda", "bermuda1"),
    _entity("sensor.phone_distance_to_kitchen", "d_bermuda_phone", "bermuda", "bermuda1"),
    _entity("sensor.kitchen_proxy_ip_address", "d_kitchen", "esphome", "esphome1"),
    _entity("sensor.kitchen_proxy_wifi_signal", "d_kitchen", "esphome", "esphome1"),
    _entity("sensor.kitchen_proxy_ssid", "d_kitchen", "esphome", "esphome1"),
    _entity("sensor.office_proxy_ip_address", None, "esphome", "esphome3"),
    _entity("sensor.dog_collar_area", None, DOMAIN, None, unique_id="dog__area"),
    _entity("sensor.beacon1_room", None, "template", None),
    _entity("binary_sensor.kitchen_motion", None, "zha", None, area_id="a_kitchen"),
    _entity("sensor.kitchen_voltage", None, "zha", None, area_id="a_kitchen"),
)}
STATES = [
    _state("device_tracker.tile_keys", "Kitchen", friendly_name="Tile Keys", source_type="bluetooth_le", rssi=-58),
    _state("sensor.phone_area", "Lounge", friendly_name="Phone Area", area_id="a_lounge", area_name="Lounge"),
    _state("sensor.phone_area_last_seen", "Lounge", friendly_name="Phone Area Last Seen", area_name="Lounge"),
    _state("sensor.phone_distance_to_kitchen", "4.1", friendly_name="Phone Distance to Kitchen",
           area_id="a_kitchen", area_name="Kitchen", area_scanner_name="Kitchen Proxy"),
    _state("sensor.kitchen_proxy_ip_address", "192.0.2.10"),
    _state("sensor.kitchen_proxy_wifi_signal", "-61"),
    _state("sensor.kitchen_proxy_ssid", "ExampleNet"),
    _state("sensor.office_proxy_ip_address", "192.0.2.12"),
    _state("sensor.dog_collar_area", "Kitchen", friendly_name="Dog collar Area"),
    _state("sensor.beacon1_room", "Office", friendly_name="Beacon 1 room"),
    _state("binary_sensor.kitchen_motion", "on", friendly_name="Kitchen motion", device_class="motion"),
    _state("sensor.kitchen_voltage", "231", friendly_name="Kitchen voltage"),
    _state("person.alex", "home", friendly_name="Alex"),
]
CONFIG_ENTRIES = [NS(domain="bermuda", entry_id="bermuda1"), NS(domain="esphome", entry_id="esphome1")]
CONFIG = NS(country="CA", latitude=50.0, longitude=-125.0, time_zone="UTC")

# ── PadSpan's own stores ─────────────────────────────────────────────────────
DEVICE_REGISTRY = {"ps_00000000d06c": {"padspan_id": "ps_00000000d06c", "label": "Dog collar",
                                       "identities": [{"kind": "mac", "value": DOG}]}}
CALIBRATION = {"points": [{"id": "cp_1", "device_id": WATCH, "label": "", "room": "Lounge"}], "model": {}}
BEACON_POSITIONS_M = {"ibeacon:" + UUID_BIKE + ":1:2": {"x_m": 2.0, "y_m": 3.0, "floor_id": "ground", "room": "Kitchen"}}
COORDINATOR_DATA = {"__scanner_health__": {KITCHEN: {"reliability": 1.0, "agree_pct": 100, "polls": 30, "room": "Kitchen"}}}
# The phone key of the resolver of private addresses in `run`.
PHONE_KEYS = [{"canonical_id": "irk:" + _IRK.hex(), "name": "Private phone", "irk_bytes": _IRK}]

# The keys of the contract's input messages that the house gives, as reference/tools/capture_house.py reads them.
DEVICE_KEYS = ("id", "name", "name_by_user", "area_id", "via_device_id", "manufacturer", "model", "sw_version", "config_entry_id")
ENTITY_KEYS = ("entity_id", "device_id", "area_id", "platform", "config_entry_id", "unique_id", "disabled_by")
HOME_KEYS = ("country", "latitude", "longitude", "time_zone")
# The house has no folder, and a write into the folder fails. The engine's database is in memory, and the three
# stores of the build are objects in memory (build_replay.Disk).
NO_FOLDER = Path(os.devnull)


def _pairs(value: Any) -> list[list[str]]:
    """A device's identifiers or connections as a sorted list of pairs, because the house holds them as sets."""
    return sorted([str(item) for item in pair] for pair in (value or ()))


def inputs() -> dict[str, Any]:
    """The house in the form of the file `inputs.json` of the reference set `snapshot_builds`: Home Assistant's
    side with the keys of the contract's input messages, and each store with its content. The names of this module
    are read at the call, so a test that changes one changes the house."""
    devices = []
    for device in DEVICES:
        row = {key: getattr(device, key, None) for key in DEVICE_KEYS}
        row["identifiers"], row["connections"] = _pairs(device.identifiers), _pairs(device.connections)
        row["config_entries"] = sorted(str(entry) for entry in (device.config_entries or ()))
        devices.append(row)
    return plain({
        "clock": {"monotonic_at_0": sim.Clock.MONO0, "wall_at_0": sim.Clock.EPOCH0},
        "settings": {**copy.deepcopy(DEFAULT_SETTINGS), **copy.deepcopy(SETTINGS)},
        "home": {key: getattr(CONFIG, key, None) for key in HOME_KEYS},
        "areas": [{"id": area.id, "name": area.name, "floor_id": area.floor_id} for area in AREAS],
        "devices": devices,
        "entities": [{key: getattr(entity, key, None) for key in ENTITY_KEYS} for entity in ENTITIES.values()],
        "states": [{"entity_id": state.entity_id, "state": state.state, "attributes": dict(state.attributes),
                    "name": state.name} for state in STATES],
        "config_entries": [{"entry_id": entry.entry_id, "domain": entry.domain} for entry in CONFIG_ENTRIES],
        "labels": {key.upper(): {"label": label} for key, label in LABELS.items()},
        "device_registry": DEVICE_REGISTRY,
        "calibration": CALIBRATION,
        "model": {"beacon_positions_m": BEACON_POSITIONS_M},
        "object_history_file": HISTORY_ON_DISK,
        "coordinator_data": COORDINATOR_DATA,
        "phone_keys": [{"canonical_id": key["canonical_id"], "name": key["name"], "irk": bytes(key["irk_bytes"]).hex()}
                       for key in PHONE_KEYS],
    })


def _house() -> tuple[Any, dict[str, Any]]:
    """A real Engine with the house of `inputs`, and the file of each of its three stores by name."""
    return build_replay.make_house(inputs(), NO_FOLDER, database=db.open_database(Path(":memory:")))


# ── The bridge ───────────────────────────────────────────────────────────────

def _receiver(scanner: Any) -> dict[str, Any]:
    """A scanner of Home Assistant's list as an item of the input `receivers`, as reference/tools/capture.py writes
    it. The stand-in scanners carry no device info of an ESPHome proxy, and the house's config entries carry no
    runtime data, so no receiver has a firmware version."""
    connectable, scanning, adapter = scanner.connectable, scanner.scanning, scanner.adapter
    return {"source": str(scanner.source or ""), "name": str(scanner.name or ""),
            "connectable": bool(connectable) if connectable is not None else None,
            "scanning": bool(scanning) if scanning is not None else None,
            "scan_mode": scanner.current_mode.value if scanner.current_mode else None,
            "requested_scan_mode": scanner.requested_mode.value if scanner.requested_mode else None,
            "adapter": str(adapter) if adapter is not None else None,
            "class_name": type(scanner).__name__, "esphome_version": None}


def receivers_input(scanners: list) -> dict[str, Any]:
    """The input `receivers` for Home Assistant's scanner list. The values `callbacks` and `per_address` are False,
    as each line `receivers` of the reference set's script holds them."""
    return {"receivers": [_receiver(scanner) for scanner in scanners], "callbacks": False, "per_address": False}


class FeedClock:
    """The feed's clock while `_pinned` holds: the simulated clock. Each batch of the bridge carries the readings of
    that clock, and `set` stops the run when a batch carries other readings. `sets` counts the calls of `set`, because
    a feed that reads the simulated clock does not show an ingest that sets no clock."""

    def __init__(self, clock: sim.Clock) -> None:
        self.clock = clock
        self.sets = 0

    def set(self, now: float, wall: float) -> None:
        self.sets += 1
        if (now, wall) != (self.clock.monotonic(), self.clock.time()):
            raise AssertionError(f"a batch at ({now}, {wall}) while the clock reads "
                                 f"({self.clock.monotonic()}, {self.clock.time()})")

    def monotonic(self) -> float:
        return self.clock.monotonic()

    def time(self) -> float:
        return self.clock.time()


class Pinned:
    """What `_hear` and the feed's snapshot read while `_pinned` holds: the clock, Home Assistant's Bluetooth manager
    and scanner list, and one bridge for each feed."""

    def __init__(self, clock: sim.Clock, manager: Any, scanners: list, scenario: str) -> None:
        self.clock, self.manager, self.scanners, self.scenario = clock, manager, scanners, scenario
        self.feed_clock = FeedClock(clock)
        self._bridges: dict[int, tuple[Any, sim.Bridge]] = {}

    def bridge(self, live: Any) -> sim.Bridge:
        """The bridge that feeds `live`, made at its first use."""
        held = self._bridges.get(id(live))
        if held is None:
            held = self._bridges[id(live)] = (live, sim.Bridge(Ingest(live), self.clock, self.manager, self.scenario))
        return held[1]


_PINNED: list[Pinned] = []


def _current() -> Pinned:
    if not _PINNED:
        raise RuntimeError("an advert or a snapshot of the feed outside _pinned")
    return _PINNED[-1]


@contextmanager
def _pinned(clock: sim.Clock, manager: Any, scanners: list, bl_box: list, resolver_box: list,
            scenario: str = "") -> Iterator[Pinned]:
    """Every clock the build and the feed read is `clock`. The build takes the feed at bl_box[0] and the resolver at
    resolver_box[0]. The bridge gives the feed Home Assistant's side: the input `receivers` for `scanners`, and the
    lists of the scanners of `manager`."""
    pinned = Pinned(clock, manager, list(scanners), scenario)
    real_snapshot = _bl.BluetoothLive.get_snapshot

    def _snapshot(live: Any, max_ads: int = 1000, max_age_s: int = 900) -> dict[str, Any]:
        # Before each snapshot the bridge sends the input `receivers`, and the read of the receivers' own lists when
        # one is due. The tick line comes after the snapshot, as capture.py writes it.
        bridge = pinned.bridge(live)
        bridge.receivers(receivers_input(pinned.scanners))
        if bridge.lists_due():
            bridge.read_lists()
        bounds = {"max_ads": max_ads, "max_age_s": max_age_s, "cache_age_s": live.cache_age_s,
                  "cache_max_addrs": live.cache_max_addrs}
        result = real_snapshot(live, max_ads=max_ads, max_age_s=max_age_s)
        bridge._line("tick", {**bridge._clocks(), **bounds})
        return result

    async def _resolver(_engine):
        return resolver_box[0]

    _PINNED.append(pinned)
    try:
        with ExitStack() as stack:
            for target, name, stand_in in (
                (_bl, "time", pinned.feed_clock),
                (_bl.BluetoothLive, "get_snapshot", _snapshot),
                (SB, "time", clock),
                (SB.dt_util, "utcnow", clock.now),
                (SB, "get_bluetooth_live", lambda _engine: bl_box[0]),
                (SB, "_get_ble_resolver", _resolver),
            ):
                stack.enter_context(patch.object(target, name, stand_in))
            stack.enter_context(patch("time.time", clock.time))
            yield pinned
    finally:
        _PINNED.remove(pinned)


def _hear(h: dict, clock: sim.Clock, scanners: dict[str, Any], bl: Any) -> None:
    """One advert, as each receiver that heard it reports it: an entry of that receiver's own list, and a reading of
    Home Assistant's general callback, which the bridge sends to the feed."""
    bridge = _current().bridge(bl)
    for n, (source, rssi) in enumerate(h["heard_by"].items()):
        clock.t = h["t"] + 0.001 * n
        mono = clock.monotonic()
        fields = dict(rssi=rssi, tx_power=h["tx_power"], service_uuids=list(h["service_uuids"]),
                      service_data=dict(h["service_data"]), manufacturer_data=dict(h["manufacturer_data"]))
        sc = scanners.get(source)
        if sc is not None:
            sc.discovered_devices_and_advertisement_data[h["address"]] = (
                NS(address=h["address"], name=h["name"], details={}), NS(local_name=h["name"], **fields))
            sc.discovered_device_timestamps[h["address"]] = mono
        bridge.callback(h["address"], source, rssi, mono, sim.callback_content(
            h["name"], h["tx_power"], fields["manufacturer_data"], fields["service_data"], fields["service_uuids"],
            h["connectable"]))


def run(script: list[str] | None = None) -> list[dict[str, Any]]:
    """The six builds, one record each. `script` takes the lines that the bridge sent, in the form of a reference
    set's script.jsonl."""
    clock = sim.Clock()
    scanners = {KITCHEN: ESPHomeScanner(KITCHEN, "Kitchen Proxy", "active"),
                LOUNGE: ESPHomeScanner(LOUNGE, "lounge-proxy"),
                OFFICE: HaScanner(OFFICE, "hci0 (" + OFFICE + ")")}
    manager = sim.FakeManager(list(scanners.values()))
    engine, stores = _house()
    resolver = PrivateBLEResolver(engine)
    resolver._devices = [dict(key) for key in PHONE_KEYS]
    bl_box: list = [None]
    records: list[dict[str, Any]] = []
    loop = asyncio.new_event_loop()
    engine.bound_loop = loop
    try:
        with _pinned(clock, manager, list(scanners.values()), bl_box, [resolver], scenario=SNAPSHOT_SET) as pinned:
            bl = bl_box[0] = _bl.BluetoothLive(engine)
            todo = list(HEARD)
            for at in BUILD_AT:
                while todo and todo[0]["t"] <= at:
                    _hear(todo.pop(0), clock, scanners, bl)
                clock.t = at
                snap = loop.run_until_complete(SB._build_live_snapshot(engine))
                SB.ensure_ads_enriched(engine, snap)    # the build as a screen gets it
                dom = engine.data[DOMAIN]
                records.append(plain({
                    "at_s": at,
                    "snapshot": snap,
                    "kept_for_the_next_build": {
                        "object_history": dom.get(DATA_OBJECT_HISTORY),
                        "beacon_last_addresses": dom.get(DATA_BEACON_LAST_MACS),
                        "find_my_links": dom[SB._FINDMY].to_state(),
                        "name_links": dom[SB._LABEL_LINKS].to_state(),
                        "saved_files": {name: {"saves": d.saves, "saved": d.saved} for name, d in stores.items()},
                    },
                }))
            if script is not None:
                script[:] = pinned.bridge(bl).script
    finally:
        loop.close()
        engine.database.close()
    return records


def counts(records: list[dict[str, Any]]) -> dict[str, Any]:
    objs = [len(r["snapshot"]["objects"]["list"]) for r in records]
    return {"builds": len(records), "objects_per_build": objs,
            "adverts_per_build": [len(r["snapshot"]["ble"]["advertisements"]) for r in records],
            "object_keys": len({o["key"] for r in records for o in r["snapshot"]["objects"]["list"]})}


def label(record: dict[str, Any]) -> str:
    return f'(the build at {record["at_s"]:.0f} s)'
