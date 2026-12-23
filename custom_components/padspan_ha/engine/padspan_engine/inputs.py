# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Each input message of the contract reaches the engine module that holds its fact (CONVERSION_PLAN.md, section 7).

    areas, entity_states, devices, entities   the views of Home Assistant's state machine and registries (ha_views.py)
    receivers                                 the Bluetooth feed's ingest (ingest.py)
    ripple                                    the kinds of Ripple's motion sensors (ripple_kinds.py)

NOT_YET names each kind of the contract that no engine module takes yet. A test
holds the two lists to the contract's INPUT_KINDS, so a new kind cannot stay
with no decision.
"""
from __future__ import annotations

from typing import Any

from . import ha_views, ripple_kinds
from .contract import messages

NOT_YET = ("home", "phone_keys", "bridge_settings", "features")
TAKEN = (*messages.VIEW_LISTS, "receivers", "ripple")


def apply(engine: Any, kind: str, data: dict[str, Any], ingest: Any = None) -> bool:
    """One input message. True when an engine module took it.

    `ingest` is the Bluetooth feed's Ingest. The kind `receivers` is for it, and with no ingest that kind is not
    taken.
    """
    if ha_views.apply_input(engine, kind, data):
        return True
    if kind == "receivers" and ingest is not None:
        ingest.receivers(data if isinstance(data, dict) else {})
        return True
    if kind == "ripple":
        ripple_kinds.take_input(engine, data)
        return True
    return False
