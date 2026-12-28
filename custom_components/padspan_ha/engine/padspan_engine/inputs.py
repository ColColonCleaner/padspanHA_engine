# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Each input message of the contract reaches the engine module that holds its fact (CONVERSION_PLAN.md, section 7).

    areas, entity_states, devices, entities   the views of Home Assistant's state machine and registries (ha_views.py)
    receivers                                 the Bluetooth feed's ingest (ingest.py)
    ripple                                    the kinds of Ripple's motion sensors (ripple_kinds.py)
    home                                      Home Assistant's own settings: `engine.home`, and the time zone of the
                                              engine's clock (clock.py)
    phone_keys                                the phone keys that Home Assistant holds, for the resolver of private
                                              addresses (private_ble_resolver.py)
    alert_rules                               the rule of each Follow alert, with no address (alert_rules.py)
    bridge_settings                           the config entry's values, for the holder under the key `coordinator`
                                              (coordinator.py)
    features                                  which gated features are open: the tier and the add-ons, and whether
                                              the install holds a licence key, with no licence key (licence.py)
    robots                                    the link of each robot vacuum to a map of the house, with no address
                                              and no sign-in data (robot_links.py)

NOT_YET names each kind of the contract that no engine module takes yet. A test
holds the two lists to the contract's INPUT_KINDS, so a new kind cannot stay
with no decision.
"""
from __future__ import annotations

from typing import Any

from . import alert_rules, clock, coordinator, ha_views, licence, private_ble_resolver, ripple_kinds, robot_links, settings_store
from .contract import messages

NOT_YET = ()
TAKEN = (*messages.VIEW_LISTS, "receivers", "ripple", "home", "phone_keys", "alert_rules", "bridge_settings", "features", "robots")


def take_home(engine: Any, data: dict[str, Any]) -> None:
    """Home Assistant's own settings, from the Init message and from each input of the kind `home`. A key that the
    message does not hold keeps its value. A time zone that is no zone leaves the clock's zone as it was. The input
    `home` can also hold `started_at` and `country`, which the Init message does not."""
    for key in messages.HOME_INPUT_KEYS:
        if key in data:
            engine.home[key] = data[key]
    if "time_zone" in data:
        clock.set_time_zone(data["time_zone"])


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
    if kind == "home":
        take_home(engine, data if isinstance(data, dict) else {})
        return True
    if kind == "phone_keys":
        private_ble_resolver.take_input(engine, data)
        return True
    if kind == "alert_rules":
        alert_rules.take_input(engine, data)
        return True
    if kind == "bridge_settings":
        coordinator.take_input(engine, data)
        return True
    if kind == "features":
        licence.take_input(engine, data)
        # The answer on the licence key can make the Live Aboard default due to run (settings_store.py).
        settings_store.free_basics_3d_start(engine)
        return True
    if kind == "robots":
        robot_links.take_input(engine, data)
        return True
    return False
