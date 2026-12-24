# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The Companion app's phones as an engine rule reads them: the engine's part of the legacy module `ws_companion.py`.

This file holds the parts of the Companion app's phones that an engine rule reads: which sensor is a phone's BLE
Transmitter, the iBeacon identity that the sensor sends, and each phone's key with the device trackers of its device.
The states come from `engine.states` and the entity registry from the engine's view (ha_views.py). The commands of
the Companion app stay in the legacy file.
"""
from __future__ import annotations

import re
from typing import Any

from .context import Engine


def _is_ble_transmitter(entry: Any) -> bool:
    """A Companion App phone's BLE Transmitter sensor: platform mobile_app,
    a sensor, named *ble_transmitter* — the same rule companion_discover
    uses to find it. The only entity companion_follow may enable."""
    eid = str(getattr(entry, "entity_id", "") or "")
    return (getattr(entry, "platform", None) == "mobile_app"
            and eid.startswith("sensor.") and "ble_transmitter" in eid)


def transmitter_ids(attrs: dict[str, Any] | None, state: Any = None) -> tuple[str, int, int, str] | None:
    """The iBeacon identity a Companion App BLE Transmitter sensor sends: (uuid, major, minor, transmitting_id),
    the UUID in lower case with dashes.

    The app gives UUID, Major and Minor as separate attributes, or one combined
    "transmitting_id" or "id" attribute, or the state itself. Formats seen in
    the wild for the combined form:
      Dashes:      "XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX-Major-Minor"
      Underscores: "XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX_Major_Minor"
    A standard UUID is exactly 36 characters (8-4-4-4-12), so a longer string
    holds Major and Minor in its suffix.

    None when no UUID is found. ValueError when Major or Minor is a separate
    attribute that is not a number: read as 0, the key would name an id the
    phone never sends.
    """
    attrs = attrs or {}
    uuid_attr = ""
    major = 0
    minor = 0
    transmitting_id = ""
    if attrs.get("UUID") or attrs.get("uuid"):
        uuid_attr = str(attrs.get("UUID") or attrs.get("uuid") or "")
        try:
            major = int(attrs.get("Major", attrs.get("major", 0)))
            minor = int(attrs.get("Minor", attrs.get("minor", 0)))
        except (TypeError, ValueError) as err:
            raise ValueError("Major or Minor is not a number") from err
    else:
        transmitting_id = str(attrs.get("transmitting_id") or attrs.get("id") or "")
        if not transmitting_id and isinstance(state, str) and len(state) > 30:
            transmitting_id = state
        tid = transmitting_id.strip()
        if len(tid) > 36:
            nums = re.findall(r"\d+", tid[36:])   # e.g. "_100_40004" or "-100-40004"
            if len(nums) >= 2:
                major, minor, uuid_attr = int(nums[0]), int(nums[1]), tid[:36]
            elif len(nums) == 1:
                major, uuid_attr = int(nums[0]), tid[:36]
            else:
                uuid_attr = tid
        else:
            uuid_attr = tid
    if not uuid_attr:
        return None
    uuid_clean = uuid_attr.lower().strip().replace(" ", "")
    if len(uuid_clean) == 32:
        uuid_clean = f"{uuid_clean[:8]}-{uuid_clean[8:12]}-{uuid_clean[12:16]}-{uuid_clean[16:20]}-{uuid_clean[20:]}"
    return uuid_clean, major, minor, transmitting_id


def companion_phones(engine: Engine) -> dict[str, set[str]]:
    """Each Companion App phone's iBeacon key ("ibeacon:<uuid>:<major>:<minor>"), with the device trackers on the
    phone's Home Assistant device: the phones PadSpan hears by their BLE Transmitter (T0389). A transmitter with no
    readable id is left out. The entity registry is read only when a state names a BLE transmitter, so a house with
    none asks the registry nothing."""
    if not any("ble_transmitter" in st.entity_id for st in engine.states.async_all("sensor")):
        return {}
    from .ha_views import entity_registry as er  # noqa: PLC0415
    ent_reg = er.async_get(engine)
    trackers_of: dict[str, set[str]] = {}
    for ent in ent_reg.entities.values():
        if ent.device_id and str(ent.entity_id).startswith("device_tracker."):
            trackers_of.setdefault(ent.device_id, set()).add(ent.entity_id)
    out: dict[str, set[str]] = {}
    for ent in ent_reg.entities.values():
        if not _is_ble_transmitter(ent) or ent.disabled_by is not None:
            continue
        st = engine.states.get(ent.entity_id)
        if st is None:
            continue
        try:
            ids = transmitter_ids(dict(st.attributes or {}), st.state)
        except ValueError:
            continue
        if ids is None:
            continue
        out[f"ibeacon:{ids[0]}:{ids[1]}:{ids[2]}"] = set(trackers_of.get(ent.device_id or "", set()))
    return out
