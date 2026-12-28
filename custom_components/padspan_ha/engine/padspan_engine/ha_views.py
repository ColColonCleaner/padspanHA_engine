# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The facts of Home Assistant that the bridge sends, under the names that the legacy rules read (CONVERSION_PLAN.md, section 7).

A legacy rule reads an entity's state with `hass.states.get(...)` and an area
with the area registry. The engine has no Home Assistant. The bridge sends
those facts as input messages, and the classes below hold them with the same
method names and attribute names. So a rule that moves into the engine keeps
its lines, and it reads `engine.states` and `engine.areas`.

    States        as `hass.states`: get, async_all, async_entity_ids
    EntityState   as Home Assistant's State: entity_id, state, attributes, last_changed, last_updated, domain, name
    Areas         as the area registry: async_list_areas, async_get_area
    AreaEntry     as an area of the registry: id, name, floor_id
    Floors        as the floor registry: async_list_floors
    Devices       as the device registry: devices, async_get
    Entities      as the entity registry: entities, async_get
    ConfigEntries as `hass.config_entries`: async_entries and async_get_entry, with the few facts of an entry that
                  the contract allows

The four classes at the file's end, `area_registry`, `floor_registry`,
`device_registry` and `entity_registry`, stand for Home Assistant's helper
modules of those names, so a moved line such as `area_registry.async_get(x)`
keeps its shape.

Each view is read-only for the rules. `replace` takes the whole content of an
input message, as the contract's Input sends it. `States.get` and
`States.async_all` follow `StateMachine` in Home Assistant's `core.py`: an
entity id matches in lower case too, and a domain filter is one name or several.
"""
from __future__ import annotations

import datetime as dt
from typing import Any, Iterable

from .contract import messages


def _time(value: Any) -> dt.datetime | None:
    """A time of an input message: seconds since 1970, or ISO text. None when the message gives none."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return dt.datetime.fromtimestamp(float(value), tz=dt.timezone.utc)
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=dt.timezone.utc)


class EntityState:
    """The attributes of Home Assistant's State that the legacy rules read."""

    __slots__ = ("entity_id", "state", "attributes", "last_changed", "last_updated")

    def __init__(self, data: dict[str, Any]) -> None:
        self.entity_id = str(data.get("entity_id") or "")
        self.state = str(data.get("state") if data.get("state") is not None else "")
        self.attributes = dict(data.get("attributes") or {})
        self.last_changed = _time(data.get("last_changed"))
        self.last_updated = _time(data.get("last_updated")) or self.last_changed

    @property
    def domain(self) -> str:
        return self.entity_id.split(".", 1)[0]

    @property
    def object_id(self) -> str:
        return self.entity_id.split(".", 1)[-1]

    @property
    def name(self) -> str:
        """The friendly name, or the object id with spaces, as Home Assistant's State gives it."""
        return str(self.attributes.get("friendly_name") or self.object_id.replace("_", " "))


class States:
    """The entity states that the bridge sent, as `hass.states`."""

    def __init__(self) -> None:
        self._states: dict[str, EntityState] = {}

    def replace(self, states: Iterable[dict[str, Any]]) -> None:
        """The whole set of an input message of the kind `entity_states`."""
        self._states = {state.entity_id: state for state in (EntityState(item) for item in states if isinstance(item, dict))
                        if state.entity_id}

    def get(self, entity_id: str) -> EntityState | None:
        return self._states.get(entity_id) or self._states.get(str(entity_id).lower())

    def _of(self, domain_filter: str | Iterable[str] | None) -> list[EntityState]:
        if domain_filter is None:
            return list(self._states.values())
        domains = {domain_filter.lower()} if isinstance(domain_filter, str) else {str(d).lower() for d in domain_filter}
        return [state for state in self._states.values() if state.domain in domains]

    def async_all(self, domain_filter: str | Iterable[str] | None = None) -> list[EntityState]:
        return self._of(domain_filter)

    def async_entity_ids(self, domain_filter: str | Iterable[str] | None = None) -> list[str]:
        return [state.entity_id for state in self._of(domain_filter)]


class AreaEntry:
    """The attributes of an area of Home Assistant's registry that the legacy rules read."""

    __slots__ = ("id", "name", "floor_id")

    def __init__(self, data: dict[str, Any]) -> None:
        self.id = str(data.get("id") or "")
        self.name = str(data.get("name") or "")
        self.floor_id = data.get("floor_id")


class Areas:
    """The areas that the bridge sent, as Home Assistant's area registry."""

    def __init__(self) -> None:
        self._areas: dict[str, AreaEntry] = {}

    def replace(self, areas: Iterable[dict[str, Any]]) -> None:
        """The whole set of an input message of the kind `areas`."""
        self._areas = {area.id: area for area in (AreaEntry(item) for item in areas if isinstance(item, dict)) if area.id}

    def async_list_areas(self) -> list[AreaEntry]:
        return list(self._areas.values())

    def async_get_area(self, area_id: str) -> AreaEntry | None:
        return self._areas.get(str(area_id))


class FloorEntry:
    """The attributes of a floor of Home Assistant's registry that the legacy rules read."""

    __slots__ = ("floor_id", "name", "level")

    def __init__(self, data: dict[str, Any]) -> None:
        self.floor_id = str(data.get("floor_id") or "")
        self.name = str(data.get("name") or "")
        self.level = data.get("level")


class Floors:
    """The floors that the bridge sent, as Home Assistant's floor registry."""

    def __init__(self) -> None:
        self._floors: dict[str, FloorEntry] = {}

    def replace(self, floors: Iterable[dict[str, Any]]) -> None:
        """The floors of an input message of the kind `areas`."""
        self._floors = {floor.floor_id: floor for floor in (FloorEntry(item) for item in floors if isinstance(item, dict))
                        if floor.floor_id}

    def async_list_floors(self) -> list[FloorEntry]:
        return list(self._floors.values())


def _pairs(value: Any) -> set[tuple[str, str]]:
    """Identifiers or connections of a device: a set of pairs. A message carries each pair as a list of two texts."""
    return {(str(pair[0]), str(pair[1])) for pair in value or () if isinstance(pair, (list, tuple)) and len(pair) == 2}


class DeviceEntry:
    """The attributes of a device of Home Assistant's registry that the legacy rules read."""

    __slots__ = ("id", "name", "name_by_user", "area_id", "effective_area_id", "identifiers", "connections", "via_device_id",
                 "manufacturer", "model", "sw_version", "hw_version", "config_entries", "config_entry_id", "disabled_by")

    def __init__(self, data: dict[str, Any]) -> None:
        self.id = str(data.get("id") or "")
        self.name = data.get("name")
        self.name_by_user = data.get("name_by_user")
        self.area_id = data.get("area_id")
        # The area of a child device's parent, where the child has no area of its own. The bridge reads it with
        # Home Assistant's device_registry.async_get_effective_area_id, and no legacy rule reads it by this name.
        self.effective_area_id = data.get("effective_area_id")
        self.identifiers = _pairs(data.get("identifiers"))
        self.connections = _pairs(data.get("connections"))
        self.via_device_id = data.get("via_device_id")
        self.manufacturer = data.get("manufacturer")
        self.model = data.get("model")
        self.sw_version = data.get("sw_version")
        self.hw_version = data.get("hw_version")
        self.config_entries ={str(entry) for entry in data.get("config_entries") or ()}
        # Home Assistant 2026.9 and newer give a device one config entry of its own. util.ha_device_config_entries
        # reads it first, so it is a text only where the bridge sent one.
        self.config_entry_id = data.get("config_entry_id")
        # The word of Home Assistant's DeviceEntryDisabler, or None for an enabled device. The starter house counts
        # the enabled devices of an area.
        self.disabled_by = data.get("disabled_by") or None


class Devices:
    """The devices that the bridge sent, as Home Assistant's device registry."""

    def __init__(self) -> None:
        self.devices: dict[str, DeviceEntry] = {}

    def replace(self, devices: Iterable[dict[str, Any]]) -> None:
        """The whole set of an input message of the kind `devices`."""
        self.devices = {device.id: device for device in (DeviceEntry(item) for item in devices if isinstance(item, dict)) if device.id}

    def async_get(self, device_id: str) -> DeviceEntry | None:
        return self.devices.get(str(device_id))


class EntityEntry:
    """The attributes of an entity of Home Assistant's registry that the legacy rules read."""

    __slots__ = ("entity_id", "device_id", "area_id", "platform", "config_entry_id", "unique_id", "disabled_by")

    def __init__(self, data: dict[str, Any]) -> None:
        self.entity_id = str(data.get("entity_id") or "")
        self.device_id = data.get("device_id")
        self.area_id = data.get("area_id")
        self.platform = data.get("platform")
        self.config_entry_id = data.get("config_entry_id")
        self.unique_id = data.get("unique_id")
        # The word of Home Assistant's RegistryEntryDisabler, such as "user", or None for an enabled entity.
        self.disabled_by = data.get("disabled_by") or None


class Entities:
    """The entities that the bridge sent, as Home Assistant's entity registry."""

    def __init__(self) -> None:
        self.entities: dict[str, EntityEntry] = {}

    def replace(self, entities: Iterable[dict[str, Any]]) -> None:
        """The whole set of an input message of the kind `entities`."""
        self.entities = {entity.entity_id: entity for entity in (EntityEntry(item) for item in entities if isinstance(item, dict))
                         if entity.entity_id}

    def async_get(self, entity_id: str) -> EntityEntry | None:
        return self.entities.get(str(entity_id))


class ConfigEntry:
    """The few facts of a config entry of Home Assistant that the legacy rules read: its id, its domain, its title,
    and of its data only the keys that the contract names for its domain.

    A config entry's whole data holds secrets, such as a Companion app's webhook id or a phone key. The bridge does
    not send them, and this class drops each key that the contract does not name, so a fault on the other side
    brings no secret into the engine's memory.
    """

    __slots__ = ("entry_id", "domain", "title", "data")

    def __init__(self, data: dict[str, Any]) -> None:
        self.entry_id = str(data.get("entry_id") or "")
        self.domain = str(data.get("domain") or "")
        self.title = str(data.get("title") or "")
        held = data.get("data") if isinstance(data.get("data"), dict) else {}
        self.data = {key: held[key] for key in messages.CONFIG_ENTRY_DATA.get(self.domain, ()) if key in held}


class ConfigEntries:
    """The config entries that the bridge sent, as `hass.config_entries` for the two calls that the rules make."""

    def __init__(self) -> None:
        self._entries: dict[str, ConfigEntry] = {}

    def replace(self, entries: Iterable[dict[str, Any]]) -> None:
        """The whole set of an input message of the kind `config_entries`. An entry of a domain that the contract
        does not name is left out."""
        found = (ConfigEntry(item) for item in entries if isinstance(item, dict))
        self._entries = {entry.entry_id: entry for entry in found if entry.entry_id and entry.domain in messages.CONFIG_ENTRY_DATA}

    def async_entries(self, domain: str | None = None) -> list[ConfigEntry]:
        return [entry for entry in self._entries.values() if domain is None or entry.domain == domain]

    def async_get_entry(self, entry_id: str) -> ConfigEntry | None:
        return self._entries.get(str(entry_id))


def apply_input(engine: Any, kind: str, data: dict[str, Any]) -> bool:
    """Puts an input message of the contract into its view. True when the kind is one that a view holds.

    The contract's VIEW_LISTS names the lists of each kind. A list that the message does not hold becomes empty,
    because each message is whole.
    """
    def items(key: str) -> list[Any]:
        value = data.get(key) if isinstance(data, dict) else None
        return value if isinstance(value, list) else []

    if kind == "areas":
        engine.areas.replace(items("areas"))
        engine.floors.replace(items("floors"))
    elif kind == "entity_states":
        engine.states.replace(items("states"))
    elif kind == "devices":
        engine.devices.replace(items("devices"))
    elif kind == "entities":
        engine.entities.replace(items("entities"))
    elif kind == "config_entries":
        engine.config_entries.replace(items("entries"))
    else:
        return False
    return True


# The legacy code reaches a registry through a helper module of Home Assistant: `area_registry.async_get(hass)`. Each
# class below stands for one such module, with the functions that the legacy rules call. A moved line changes its
# import alone: `from .ha_views import area_registry` for `from homeassistant.helpers import area_registry`.

class area_registry:  # noqa: N801 - the name of Home Assistant's module
    @staticmethod
    def async_get(engine: Any) -> Areas:
        return engine.areas


class floor_registry:  # noqa: N801 - the name of Home Assistant's module
    @staticmethod
    def async_get(engine: Any) -> Floors:
        return engine.floors


class device_registry:  # noqa: N801 - the name of Home Assistant's module
    @staticmethod
    def async_get(engine: Any) -> Devices:
        return engine.devices

    @staticmethod
    def async_entries_for_area(registry: Devices, area_id: str) -> list[DeviceEntry]:
        """The devices whose effective area is the area, as Home Assistant 2026.12 gives them: a child device with
        no area of its own counts for its parent's area."""
        return [device for device in registry.devices.values() if (device.area_id or device.effective_area_id) == area_id]


    @staticmethod
    def async_entries_for_config_entry(registry: Devices, config_entry_id: str) -> list[DeviceEntry]:
        """The devices of one config entry."""
        return [device for device in registry.devices.values()
                if config_entry_id == device.config_entry_id or config_entry_id in device.config_entries]


class entity_registry:  # noqa: N801 - the name of Home Assistant's module
    @staticmethod
    def async_get(engine: Any) -> Entities:
        return engine.entities

    @staticmethod
    def async_entries_for_area(registry: Entities, area_id: str) -> list[EntityEntry]:
        return [entity for entity in registry.entities.values() if entity.area_id == area_id]

    @staticmethod
    def async_entries_for_device(registry: Entities, device_id: str, include_disabled_entities: bool = False) -> list[EntityEntry]:
        """The entities of a device. A disabled entity counts only on request, as in Home Assistant."""
        return [entity for entity in registry.entities.values()
                if entity.device_id == device_id and (include_disabled_entities or not entity.disabled_by)]
