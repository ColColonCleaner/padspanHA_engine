# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Ripple's motion as room evidence: what the engine holds of the legacy module `ripple.py`.

Ripple (the ripple_presence integration) makes three shapes of motion sensor: a
room, a switch (a device) and a line. A switch's or a line's motion can be
someone in another room, so only a room is room evidence, and the two others
are kept out.

The legacy module tells the shapes apart from Home Assistant's entity registry,
its device registry, each sensor's state, the list of loaded integrations and
the licence's word for the add-on. It stays with the bridge, whole. The bridge
sends its result as the input message `ripple`: {entity id: room, device or
line} while PadSpan reads Ripple, and an empty map in each other case.

This module holds the three words, the rule for what is kept out, and the read
of that map under the legacy name `kinds`. A moved rule that imported
`KEPT_OUT`, `ROOM` or `kinds` from `ripple` imports it from here, and its other
lines stay. The legacy module takes the words from here too, so each one has
one place.
"""
from __future__ import annotations

from typing import Any

from .const import DOMAIN as _PADSPAN

ROOM, DEVICE, LINE = "room", "device", "line"
KEPT_OUT = (DEVICE, LINE)          # may be someone in another room: never the area's evidence
DATA_KEY = "ripple_kinds"


def take_input(engine: Any, data: dict[str, Any]) -> None:
    """The input message of the kind `ripple`. An entry whose kind is none of the three words is left out."""
    found = data.get("kinds") if isinstance(data, dict) else None
    engine.data.setdefault(_PADSPAN, {})[DATA_KEY] = {
        str(entity_id): kind for entity_id, kind in (found.items() if isinstance(found, dict) else ()) if kind in (ROOM, DEVICE, LINE)}


def kinds(engine: Any) -> dict[str, str]:
    """{entity id: room, device or line} for Ripple's binary sensors while PadSpan reads Ripple; else {}, and every
    caller reads them as any other motion sensor."""
    return dict((getattr(engine, "data", None) or {}).get(_PADSPAN, {}).get(DATA_KEY) or {})
