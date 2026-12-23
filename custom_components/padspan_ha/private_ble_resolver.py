# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The phone keys that Home Assistant holds: the bridge's part of the legacy module `private_ble_resolver.py`.

A phone hides behind a private address that changes about each 15 minutes. Its
key, the IRK, resolves each such address to one identity. The resolver, its
cache and the key that a person adds in PadSpan are in the engine package's
`private_ble_resolver.py`.

This file reads each key that Home Assistant or its host holds, in the legacy
order of the sources:

    private_ble_device   the config entries of the Private BLE Device integration, each with its device's friendly name
    bluetooth_bond       the Bluetooth bonds of the host system (_read_system_bluetooth_irks)
    mobile_app           the config entries of the Companion app, and its webhook registrations
    companion_sensor     the attributes of each BLE Transmitter sensor of the Companion app

`async_phone_keys` gives the data of the input message `phone_keys` for the
engine: each key with its name and its source, and two facts for the status
that the Settings card shows. It sends the key alone. A config entry's other
data, such as a Companion app's webhook id and its secret, stays here.
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.core import HomeAssistant
from .quiet_errors import note as _quiet_error

_LOGGER = logging.getLogger(__name__)


def _key_text(irk_raw: Any) -> str:
    """A key as text for the message: the hex of a key in bytes, and a key in text as it is. The engine parses it."""
    return bytes(irk_raw).hex() if isinstance(irk_raw, (bytes, bytearray)) else str(irk_raw)


async def async_phone_keys(hass: HomeAssistant) -> dict[str, Any]:
    """The data of the input message `phone_keys`: {"keys", "has_private_ble_integration", "mobile_apps"}."""
    keys: list[dict[str, str]] = []
    has_integration = False
    mobile_apps: list[str] = []

    def _found(irk_raw: Any, name: str, source: str, entry_id: str = "", entity_id: str = "") -> None:
        keys.append({"irk": _key_text(irk_raw), "name": name, "source": source, "entry_id": entry_id, "entity_id": entity_id})

    try:
        # 1) private_ble_device entries (the standard HA integration)
        # Prefer the device-registry friendly name (name_by_user) — HA
        # keeps the config-entry TITLE as the original MAC-ish string
        # forever, which made users' own phones look like anonymous junk
        # rows in the IRK table (issue #57's root UX trigger).
        _dev_reg = None
        try:
            from homeassistant.helpers import device_registry as _dr  # noqa: PLC0415
            _dev_reg = _dr.async_get(hass)
        except Exception:
            _quiet_error("resolver:load_registry")
            pass
        for entry in hass.config_entries.async_entries("private_ble_device"):
            has_integration = True
            irk_raw = (entry.data or {}).get("irk")
            if not irk_raw:
                continue
            _disp = entry.title or entry.entry_id
            if _dev_reg is not None:
                try:
                    from homeassistant.helpers import device_registry as _dr  # noqa: PLC0415
                    for _dev in _dr.async_entries_for_config_entry(_dev_reg, entry.entry_id):
                        _friendly = _dev.name_by_user or _dev.name
                        if _friendly and isinstance(_friendly, str):
                            _disp = _friendly
                            break
                except Exception:
                    _quiet_error("resolver:load_device_name")
                    pass
            _found(irk_raw, _disp, "private_ble_device", entry.entry_id)

        # 2) System Bluetooth bonded devices — reads IRKs from the host OS
        #    Linux: /var/lib/bluetooth/<adapter>/<device>/info has [IdentityResolvingKey] Key=...
        #    HAOS/containers mount this path; works on all HA Linux installs.
        try:
            _sys_irks = await hass.async_add_executor_job(_read_system_bluetooth_irks)
            for si in _sys_irks:
                _found(si["irk_bytes"], si["name"], "bluetooth_bond")
        except Exception as _sys_err:
            _quiet_error("resolver:load_system_irks")
            _LOGGER.debug("System Bluetooth IRK scan: %s", _sys_err)

        # 3) mobile_app entries — companion app config entry data
        #    Also check deeper: webhook data, app_data, device attributes
        for entry in hass.config_entries.async_entries("mobile_app"):
            mobile_apps.append(entry.title or entry.entry_id)
            data = entry.data or {}
            # Check all possible IRK key names (varies by app version/platform)
            irk_raw = (
                data.get("ble_irk")
                or data.get("irk")
                or data.get("identity_resolving_key")
                or data.get("bluetooth_irk")
                or (data.get("app_data") or {}).get("irk")
                or (data.get("app_data") or {}).get("ble_irk")
            )
            if not irk_raw:
                # Check webhook registration data (deeper storage)
                try:
                    webhook_id = data.get("webhook_id")
                    if webhook_id and "mobile_app" in hass.data:
                        for reg in hass.data["mobile_app"].values():
                            if hasattr(reg, "data") and reg.data.get("webhook_id") == webhook_id:
                                irk_raw = (
                                    reg.data.get("ble_irk")
                                    or reg.data.get("irk")
                                    or reg.data.get("identity_resolving_key")
                                )
                                if irk_raw:
                                    break
                except Exception:
                    _quiet_error("resolver:load_mobile_app_irk")
                    pass
            if not irk_raw:
                continue
            _found(irk_raw, entry.title or entry.entry_id, "mobile_app", entry.entry_id)

        # 3b) BLE Transmitter sensor attributes — companion app exposes IRK
        #     as a sensor attribute on sensor.*_ble_transmitter entities.
        try:
            for state in hass.states.async_all("sensor"):
                eid = state.entity_id or ""
                if "ble_transmitter" not in eid:
                    continue
                attrs = state.attributes or {}
                irk_raw = (
                    attrs.get("IRK")
                    or attrs.get("irk")
                    or attrs.get("identity_resolving_key")
                    or attrs.get("ble_irk")
                )
                if not irk_raw:
                    continue
                # Derive name from entity_id
                _name = eid.replace("sensor.", "").replace("_ble_transmitter", "").replace("_", " ").title()
                _found(str(irk_raw), _name, "companion_sensor", entity_id=eid)
        except Exception as _bt_err:
            _quiet_error("resolver:load_ble_transmitter")
            _LOGGER.debug("BLE Transmitter sensor IRK scan: %s", _bt_err)
    except Exception as err:
        _LOGGER.warning("PrivateBLEResolver load failed: %s", err)
    return {"keys": keys, "has_private_ble_integration": has_integration, "mobile_apps": mobile_apps}


def _read_system_bluetooth_irks() -> list[dict[str, Any]]:
    """Read IRKs from Linux Bluetooth bonded device info files.

    On HAOS / Debian / Ubuntu, bonded device info is stored at:
        /var/lib/bluetooth/<adapter_mac>/<device_mac>/info

    The [IdentityResolvingKey] section contains:
        Key=AABBCCDDEEFF00112233445566778899  (32 hex chars)

    This runs in the executor (blocking I/O).
    """
    import os
    import re as _re

    results: list[dict[str, Any]] = []
    bt_base = "/var/lib/bluetooth"

    if not os.path.isdir(bt_base):
        return results

    try:
        for adapter in os.listdir(bt_base):
            adapter_dir = os.path.join(bt_base, adapter)
            if not os.path.isdir(adapter_dir):
                continue
            for device in os.listdir(adapter_dir):
                device_dir = os.path.join(adapter_dir, device)
                info_file = os.path.join(device_dir, "info")
                if not os.path.isfile(info_file):
                    continue
                try:
                    with open(info_file, "r", encoding="utf-8", errors="replace") as f:
                        content = f.read()

                    # Parse [IdentityResolvingKey] section
                    irk_match = _re.search(
                        r"\[IdentityResolvingKey\]\s*\n(?:.*\n)*?Key=([0-9A-Fa-f]{32})",
                        content,
                    )
                    if not irk_match:
                        continue

                    irk_hex = irk_match.group(1)
                    irk_bytes = bytes.fromhex(irk_hex)

                    # Try to get device name from [General] section
                    name_match = _re.search(r"\[General\]\s*\n(?:.*\n)*?Name=(.+)", content)
                    name = name_match.group(1).strip() if name_match else device

                    results.append({
                        "irk_bytes": irk_bytes,
                        "name": name,
                        "device_mac": device,
                        "adapter": adapter,
                    })
                    _LOGGER.debug(
                        "System BT IRK found: %s (%s) adapter=%s",
                        name, device, adapter,
                    )
                except Exception as _fe:
                    _quiet_error("resolver:system_irks_file")
                    _LOGGER.debug("Error reading BT info %s: %s", info_file, _fe)
    except Exception as _de:
        _quiet_error("resolver:system_irks_scan")
        _LOGGER.debug("Error scanning %s: %s", bt_base, _de)

    return results
