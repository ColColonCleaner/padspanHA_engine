# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the devices and what a person set for them are upgraded (docs/07_UPGRADE.md, 7.6).

The pre-engine version knew a device by its keys, and its stores and its lists named different keys of one device. So this
part first collects all keys into devices, then gives each device its marks, and then creates the rows. The
identifiers have a module of their own (`upgrade_identifiers.py`).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from . import upgrade_identifiers, upgrade_rules, upgrade_viewer
from .upgrade_device_keys import ADDRESS, DeviceKey, identity_of, names_scanner, parse, shown
from .upgrade_readers import as_dict, as_list, as_word, dict_of, time_ms
from .upgrade_run import Run

SETTINGS = "padspan_ha.settings"
DEVICES = "padspan_ha.devices"
# The old version cut each name in its list for the room lights at this length.
LONGEST_NAME_FOR_LIGHTS = 80
# A scanner that sends a beacon of its own sends this UUID, with the end of its address as the major and the minor number.
SCANNER_BEACON_UUID = "fde3b150-2f64-43ba-aee9-867f75ee4a6f"
SCANNER_BEACON_MAJOR = 0x0100


@dataclass(slots=True, eq=False)
class OldDevice:
    """One device before it has a row: its keys in their order, and what a person set for it."""

    keys: list[DeviceKey] = field(default_factory=list)
    # The iBeacon identities in its keys. One can stand here more than once.
    identities: list[str] = field(default_factory=list)
    name: str | None = None
    created_ms: int | None = None
    tracking_choice: str | None = None
    stationary: bool = False
    guest_tag: bool = False
    switches_room_lights: bool = True
    alone_in_beacon_report: bool = False
    person_id: int | None = None
    expected_room_id: int | None = None
    # Whether a rule, an automation or an object names it.
    is_used: bool = False
    id: int = 0

    @property
    def is_known(self) -> bool:
        """Whether a person did something with the device, by those facts of the view `device_known` that are here. The
        choice for the room lights is not one of them, because the old version had it only for a device with a name."""
        return bool(
            self.name
            or self.tracking_choice
            or self.stationary
            or self.guest_tag
            or self.alone_in_beacon_report
            or self.person_id
            or self.expected_room_id
            or self.is_used
            or any(key.kind == "irk" for key in self.keys)
        )


@dataclass(slots=True)
class DeviceBook:
    """All devices of the home, by each key."""

    devices: list[OldDevice] = field(default_factory=list)
    by_key: dict[DeviceKey, OldDevice] = field(default_factory=dict)

    def find(self, text: object) -> OldDevice | None:
        key = parse(text)
        return self.by_key.get(key) if key is not None else None

    def get(self, text: object) -> OldDevice | None:
        """The device with a key, which the first call for the key creates. None: the text is no key of a device."""
        key = parse(text)
        if key is None or key.kind == "registry":
            return self.find(text)
        device = self.by_key.get(key)
        if device is None:
            device = OldDevice()
            self.devices.append(device)
            self.add_key(device, key)
        self.add_identity(device, text)
        return device

    def add_key(self, device: OldDevice, key: DeviceKey) -> None:
        """Gives a device one more key. A key that another device has stays there."""
        if key not in self.by_key:
            self.by_key[key] = device
            device.keys.append(key)

    def add_identity(self, device: OldDevice, text: object) -> None:
        identity = identity_of(text)
        if identity is not None:
            device.identities.append(identity)


def create(run: Run) -> None:
    """Creates the devices, their identifiers and the persons who carry them."""
    book = DeviceBook()
    _collect(run, book)
    _set_marks(run, book)
    _collect_rules(run, book)
    upgrade_identifiers.add_filter_rules(run, book)
    for device in book.devices:
        device.id = run.add(
            "device",
            at_ms=device.created_ms,
            name=device.name,
            tracking_choice=device.tracking_choice,
            stationary=int(device.stationary),
            guest_tag=int(device.guest_tag),
            switches_room_lights=int(device.switches_room_lights),
            alone_in_beacon_report=int(device.alone_in_beacon_report),
            person_id=device.person_id,
            expected_room_id=device.expected_room_id,
        )
    run.devices.update({key: device.id for key, device in book.by_key.items()})
    _add_scanner_beacons(run, book)
    upgrade_identifiers.create(run, book)


# -- which keys are one device ---------------------------------------------------------------------------------------------


def _collect(run: Run, book: DeviceBook) -> None:
    """Collects the keys of each device. The old device store comes first, because it joined keys that a person merged."""
    for registry_id, record in as_dict(run.stores.data("devices"), "devices").items():
        if isinstance(record, dict):
            _add_registered(run, book, str(registry_id), record)
    for key, label in run.stores.data("objects").items():
        name = _name(dict_of(label).get("label"))
        device = book.get(key) if name else book.find(key)
        if device is not None and name and device.name is None:
            device.name = name
            device.created_ms = device.created_ms or time_ms(label.get("tagged_at"))
    for phone in as_list(run.stores.data("settings"), "irk_devices"):
        if isinstance(phone, dict):
            book.get(f"irk:{re.sub(r'[^0-9A-Fa-f]', '', str(phone.get('irk_hex')))}")
    _add_shared_beacons(run, book)
    for store, part in (("findmy_bridge", "tags"), ("label_links", "links")):
        _named(run, book, f"padspan_ha.{store}", part, as_dict(run.stores.data(store), part))
    for key, row in run.stores.data("object_history").items():
        # An address that no other store names gets a row, and no device.
        found = parse(key)
        if found is not None and isinstance(row, dict) and found.kind not in ("address", "espresense"):
            book.get(key)


def _add_registered(run: Run, book: DeviceBook, registry_id: str, record: Mapping[str, Any]) -> None:
    device = OldDevice(name=_name(record.get("label")), created_ms=time_ms(record.get("created_at")))
    for identity in as_list(record, "identities"):
        text = identity.get("value") if isinstance(identity, dict) else None
        key = parse(text)
        if key is None:
            run.notes.add(DEVICES, "device", "device_key_not_readable", shown(text or registry_id), name=device.name)
            continue
        book.add_key(device, key)
        book.add_identity(device, text)
    if device.keys:
        book.devices.append(device)
        for old_id in filter(None, (registry_id, *map(as_word, as_list(record, "merged_from")))):
            book.add_key(device, DeviceKey("registry", old_id))
    elif device.name:
        run.notes.add(DEVICES, "device", "device_with_no_key", registry_id, name=device.name)


def _name(label: Any) -> str | None:
    """A name that a person gave. The old version also filled in an address, or a word with the start of a UUID."""
    name = label.strip() if isinstance(label, str) else ""
    if not name or ADDRESS.fullmatch(name.upper().replace("-", ":")) or re.fullmatch(r"iBeacon [0-9a-f]{8}", name):
        return None
    return name


def _add_shared_beacons(run: Run, book: DeviceBook) -> None:
    """Each sender of an identity that several beacons send is a device. What a person made on the identity while it was one
    device belongs to one of them, and the old store says to which one."""
    for text, record in as_dict(run.stores.data("shared_beacons"), "ids").items():
        if not isinstance(record, dict):
            continue
        for address in as_dict(record, "macs"):
            book.get(f"{text}:{address}")
        for old_key, heir in ((text, record.get("heir")), (f"{text}:changing", record.get("lasted"))):
            key, device = parse(old_key), book.find(f"{text}:{heir}") if heir else None
            if key is not None and device is not None and key not in book.by_key:
                book.by_key[key] = device


# -- what a person set -----------------------------------------------------------------------------------------------------


def _set_marks(run: Run, book: DeviceBook) -> None:
    settings = run.stores.data("settings")
    for device, _ in _named(run, book, SETTINGS, "followed_addrs", as_list(settings, "followed_addrs")):
        device.tracking_choice = "followed"
    pinned = [key for key in as_dict(run.stores.data("fabric"), "beacon_positions_m") if not is_scanner_beacon(key)]
    placed = [device for device, _ in _named(run, book, "padspan_ha.fabric", "beacon_positions_m", pinned)]
    still = _named(run, book, SETTINGS, "distance_stationary_devices", as_list(settings, "distance_stationary_devices"))
    for device in (*placed, *(device for device, _ in still)):
        device.stationary = True
    alone = [
        key for key, group in as_dict(settings, "beacon_group_overrides").items() if str(group).startswith("solo:")
    ]
    for device, _ in _named(
        run, book, SETTINGS, "beacon_tune_disabled", [*as_list(settings, "beacon_tune_disabled"), *alone]
    ):
        device.alone_in_beacon_report = True
    tags = as_dict(run.stores.data("guests"), "tags")
    tag_keys = [_tag_key(book, key, tag) for key, tag in tags.items()]
    for device, _ in _named(run, book, "padspan_ha.guests", "tags", tag_keys):
        device.guest_tag = True
    _set_lights(run, book, as_dict(settings, "lights_follow_people"))
    _set_persons(run, book, as_dict(settings, "atlas_3d_carries"))
    for device in book.devices:
        # A device that something carries can move, and the person's list is the newer choice.
        if device.stationary and (device.person_id or device.guest_tag):
            run.notes.add(SETTINGS, "device", "carried_device_is_not_stationary", _key_of(device), name=device.name)
            device.stationary = False
    _set_expected_rooms(run, book, as_dict(settings, "room_tag_map"), placed)


def _named(run: Run, book: DeviceBook, store: str, list_name: str, keys: Iterable[Any]) -> list[tuple[OldDevice, str]]:
    """The devices that a list in a store names. A text that is no key goes to the report."""
    found = []
    for key in keys:
        device = book.get(key)
        if device is None:
            run.notes.add(store, list_name, "device_key_not_readable", shown(key))
        else:
            found.append((device, shown(key)))
    return found


def _tag_key(book: DeviceBook, registry_id: str, tag: Any) -> str:
    """A key for a guest tag: its id in the old device store, or else one of its other keys."""
    others = [dict_of(tag).get("key"), *as_list(dict_of(tag), "keys")]
    return next(
        (str(key) for key in (registry_id, *others) if book.find(key) is not None), str(others[0] or registry_id)
    )


def _set_lights(run: Run, book: DeviceBook, choices: Mapping[str, Any]) -> None:
    """The lights follow each device that is no guest tag. The old version named the others by their names."""
    for name, follows in choices.items():
        devices = [d for d in book.devices if (d.name or "").lower()[:LONGEST_NAME_FOR_LIGHTS] == name]
        if follows is False:
            for device in devices:
                device.switches_room_lights = False
        if not devices or (follows is True and any(device.guest_tag for device in devices)):
            reason = "lights_choice_for_no_device" if not devices else "lights_do_not_follow_a_guest_tag"
            run.notes.add(SETTINGS, "lights_follow_people", reason, str(name), name=str(name))


def _set_persons(run: Run, book: DeviceBook, lists: Mapping[str, Any]) -> None:
    """The person who carries each device. For a person with no list, the old version used the devices with that person's
    name."""
    for entity, keys in lists.items():
        person = run.person(str(entity))
        if person is None:
            run.notes.add(SETTINGS, "atlas_3d_carries", "entity_id_not_readable", str(entity))
            continue
        for device, key in _named(run, book, SETTINGS, "atlas_3d_carries", keys if isinstance(keys, list) else []):
            if device.guest_tag or device.person_id not in (None, person):
                reason = "guest_tag_has_no_person" if device.guest_tag else "device_has_another_person"
                run.notes.add(SETTINGS, "atlas_3d_carries", reason, key, name=device.name, old_value=str(entity))
            else:
                device.person_id = person
    for entity, name in run.facts.persons.items():
        for device in book.devices:
            has_name = (device.name or "").lower() == name.lower()
            if entity not in lists and has_name and not device.guest_tag and device.person_id is None:
                device.person_id = run.person(entity)


def _set_expected_rooms(run: Run, book: DeviceBook, rooms: Mapping[str, Any], placed: list[OldDevice]) -> None:
    """The room in which each device belongs. The place of a stationary device says it already."""
    for room, keys in rooms.items():
        for device, key in _named(run, book, SETTINGS, "room_tag_map", keys if isinstance(keys, list) else []):
            if device.stationary and device in placed:
                continue  # its place gives its room
            if device.expected_room_id is not None:
                run.notes.add(
                    SETTINGS, "room_tag_map", "device_has_another_room", key, name=device.name, old_value=room
                )
                continue
            device.expected_room_id = run.house.room_of_the_past(run, str(room))


def _key_of(device: OldDevice) -> str:
    return "irk" if device.keys[0].kind == "irk" else device.keys[0].value


def _collect_rules(run: Run, book: DeviceBook) -> None:
    """The devices that a rule, an automation, the director or a design in the 3D house names. A rule can have an address that a phone no longer
    uses, and then the id in the old device store names the phone."""
    for key, rule in run.stores.data("follow_alerts").items():
        if upgrade_rules.is_kept(rule):
            address, registered = parse(key), book.find(rule.get("padspan_id"))
            if address is not None and registered is not None:
                book.by_key.setdefault(address, registered)
            for device, _ in _named(run, book, "padspan_ha.follow_alerts", "notification_rule", [key]):
                device.is_used = True
    for rule in as_list(run.stores.data("settings"), "padspan_automations"):
        found = book.get(rule.get("device_key")) if upgrade_rules.can_run(rule) else None
        if found is not None:
            found.is_used = True
    settings = run.stores.data("settings")
    followed = [upgrade_viewer.director_device(subject) for subject in as_list(settings, "atlas_3d_director_people")]
    for text in (settings.get("locate_self_key"), *followed):
        found = book.get(text)
        if found is not None:
            found.is_used = True
    for key, look in as_dict(run.stores.data("house3d"), "devices").items():
        if as_dict(dict_of(look), "recipe") and not names_scanner(key):
            for device, _ in _named(run, book, "padspan_ha.house3d", "look", [key]):
                device.is_used = True


# -- the beacon that a scanner sends ---------------------------------------------------------------------------------------


def is_scanner_beacon(key: object) -> bool:
    return (identity_of(key) or "").startswith(SCANNER_BEACON_UUID)


def _add_scanner_beacons(run: Run, book: DeviceBook) -> None:
    """Gives each scanner the device that is its own beacon. Two scanners with one identity give none."""
    senders: dict[str, list[int]] = {}
    for source, scanner_id in run.scanners.items():
        if ADDRESS.fullmatch(source.upper()):
            third, fourth, fifth = (int(part, 16) for part in source.split(":")[3:])
            identity = f"{SCANNER_BEACON_UUID}:{SCANNER_BEACON_MAJOR + third}:{fourth * 256 + fifth}"
            senders.setdefault(identity, []).append(scanner_id)
    for identity, scanners in senders.items():
        device = book.by_key.get(DeviceKey("ibeacon", identity))
        if device is not None and len(scanners) == 1:
            run.db.execute("UPDATE scanner SET device_id = ? WHERE id = ?", (device.id, scanners[0]))
