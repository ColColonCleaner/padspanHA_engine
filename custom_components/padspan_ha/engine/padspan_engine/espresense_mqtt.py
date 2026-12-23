# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The engine's part of the legacy module `espresense_mqtt.py`: what an ESPresense id says of an address.

ESPresense names a device by an id. Some kinds of id are given to a random
address alone, and the snapshot build reads that as a sign of a private
address. The legacy file keeps the feed itself, which takes ESPresense's
messages from Home Assistant's MQTT integration.
"""
from __future__ import annotations

from typing import Any


# The ids ESPresense gives only an address that is not public (#91;
# BleFingerprint.cpp, the same since v3.0.0): a public address takes its own
# MAC as its id at priority 55 (ID_TYPE_PUBLIC_MAC), first, and an id of lower
# priority never replaces it. These are the generic ones that are only ever
# set below it: advertised services (10), service data (15), maker data (20),
# Microsoft CDP (40). Not "name:": the advert's name is 35, but a GATT query
# (NameModelHandler.cpp, ID_TYPE_QUERY_NAME) sets it at 160, on a public
# address too. One list: snapshot_builder._non_resolvable_private reads it.
RANDOM_KIND_IDS = ("ad:", "sd:", "md:", "msft:")


def random_kind_id(esp_id: Any) -> bool:
    """Whether an ESPresense id is one only a random address is given."""
    return isinstance(esp_id, str) and esp_id.startswith(RANDOM_KIND_IDS)
