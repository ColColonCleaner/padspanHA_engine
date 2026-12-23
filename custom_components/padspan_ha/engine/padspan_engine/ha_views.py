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

Each view is read-only for the rules. `replace` takes the whole content of an
input message, as the contract's Input sends it. `States.get` and
`States.async_all` follow `StateMachine` in Home Assistant's `core.py`: an
entity id matches in lower case too, and a domain filter is one name or several.
"""
from __future__ import annotations

import datetime as dt
from typing import Any, Iterable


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
