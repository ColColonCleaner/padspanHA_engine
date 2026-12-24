# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The object labels' and object history's commands of the engine's side: the engine's part of the legacy module
`ws_objects.py`.

- object_label_list: the stored object labels and the labels of the registry of device identities.
- object_names: the stored name for each key that the panel shows with no live object.
- device_how_known: the device window's "How we know".

Each handler is the body of the legacy websocket handler of the same command (commands.py). The legacy file keeps
what the bridge needs: each command's schema and access rule. It also keeps the whole handler of each other command
of the file, until the engine package holds each name that its body needs.
"""

from __future__ import annotations

from typing import Any

from .commands import command, field_of
from .const import DATA_DEVICE_REGISTRY, DATA_OBJECTS, DATA_SETTINGS, DOMAIN
from .context import Engine
from .device_detail import describe as _describe
from .quiet_errors import note as _quiet_error


@command("padspan_ha/object_label_list")
async def object_label_list(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Return all stored object labels from ObjectStore + DeviceRegistry."""
    obj_store = engine.data.get(DOMAIN, {}).get(DATA_OBJECTS)
    labels = obj_store.all() if obj_store else {}
    # Enrich with DeviceRegistry data
    _reg_labels = {}
    try:
        from .const import DATA_DEVICE_REGISTRY
        _dev_reg = engine.data.get(DOMAIN, {}).get(DATA_DEVICE_REGISTRY)
        if _dev_reg:
            for pid, dev in _dev_reg.all_labeled().items():
                _reg_labels[pid] = {
                    "label": dev.get("label", ""),
                    "padspan_id": pid,
                    "identities": len(dev.get("identities", [])),
                    "source": "device_registry",
                }
    except Exception:
        _quiet_error("ws_objects:object_label_list")
        pass
    return {
        "labels": labels,
        "registry_labels": _reg_labels,
    }


def stored_name(obj_store: Any, dev_reg: Any, key: str, ha_names: dict[str, str] | None = None) -> str | None:
    """The name stored for a device's key: its object label (object_store.py), else its
    PadSpan device's label (device_registry.py), else the Home Assistant device name for
    its Bluetooth address (ha_names_by_address). The key may carry a `ble:` prefix and
    any letter case. None when no store names it (T0389)."""
    raw = str(key or "").strip()
    if not raw:
        return None
    tries = [raw]
    if raw.lower().startswith("ble:"):
        tries.append(raw[4:])
    for k in tries:
        entry = obj_store.get(k) if obj_store else None
        if entry and entry.get("label"):
            return str(entry["label"])
    if dev_reg:
        for k in tries:
            pid = dev_reg.resolve(k)
            dev = dev_reg.get(pid) if pid else None
            if dev and dev.get("label"):
                return str(dev["label"])
    for k in tries:
        name = (ha_names or {}).get(k.upper())
        if name:
            return name
    return None


def ha_names_by_address(devices: Any) -> dict[str, str]:
    """{Bluetooth address, upper case: Home Assistant device name} for each device with a
    `bluetooth` connection, as the snapshot builds it (snapshot_builder.py): the owner's
    name, else the device's own. PadSpan's own device never takes an address from another
    integration's (device_detail.takes_address), and a name that is only an address is
    left out. An ignored device has no object, so this is its only name source (T0389)."""
    from .device_detail import takes_address  # noqa: PLC0415
    from .object_store import is_address_label  # noqa: PLC0415

    held: dict[str, dict[str, Any]] = {}
    for dev in devices or []:
        for ctype, cid in (getattr(dev, "connections", None) or set()):
            if str(ctype) != "bluetooth" or not isinstance(cid, str):
                continue
            entry = {"device_id": dev.id, "name": dev.name_by_user or dev.name or "",
                     "manufacturer": dev.manufacturer or "", "model": dev.model or ""}
            if takes_address(held.get(cid.upper()), entry):
                held[cid.upper()] = entry
    return {a: str(e["name"]) for a, e in held.items() if e["name"] and not is_address_label(e["name"])}


@command("padspan_ha/object_names")
async def object_names(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """The stored name for each key the panel shows with no live object, such as an
    ignored device or a beacon that is not heard now: {"names": {key: name}}. A key
    that no store names is left out, so the panel keeps its own fallback (T0389)."""
    dom = engine.data.get(DOMAIN, {})
    obj_store = dom.get(DATA_OBJECTS)
    dev_reg = dom.get(DATA_DEVICE_REGISTRY)
    try:
        from .ha_views import device_registry as _ha_dr  # noqa: PLC0415
        from .util import ha_devices  # noqa: PLC0415
        ha_names = ha_names_by_address(ha_devices(_ha_dr.async_get(engine)))
    except Exception:
        _quiet_error("ws_objects:object_names_ha")
        ha_names = {}
    names: dict[str, str] = {}
    for key in field_of(data, "keys", list):
        try:
            name = stored_name(obj_store, dev_reg, key, ha_names)
        except Exception:
            _quiet_error("ws_objects:object_names")
            name = None
        if name:
            names[key] = name
    return {"names": names}


# What describe() reads from a snapshot object, and the kind of value each
# field holds there. The window sends the object back; a field of another kind
# is not one the snapshot made, and is left out.
_HOW_KNOWN_FIELDS: dict[str, type] = {
    "company_name": str, "maker_source": str, "service_owner": str, "maker_guess": str, "broadcast_name": str,
    "name": str, "user_label": str, "espresense_id": str, "private_ble_name": str, "kind": str, "entity_id": str,
    "address_type": str, "address": str, "device": dict, "manufacturer_data": dict, "service_data": dict,
    "service_uuids": list, "all_addresses": list,
}


@command("padspan_ha/device_how_known")
async def device_how_known(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """The device window's "How we know": left off the snapshot, which goes to every
    screen every 5 s, and worked out from the fields the window already has."""
    st = engine.data[DOMAIN].get(DATA_SETTINGS)
    obj = {k: v for k, v in field_of(data, "object", dict).items() if isinstance(v, _HOW_KNOWN_FIELDS.get(k, ()))}
    return {"how_known": _describe(obj, bool(st and st.get("apple_auto_classify")))["how_known"]}
