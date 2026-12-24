# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The device registry's commands of the engine's side: the engine's part of the legacy module `ws_devices.py`.

Each handler is the body of the legacy websocket handler of the same command (commands.py). The legacy file keeps
what the bridge needs: each command's schema and access rule, and the command `espresense_companion_import`, which
is a command of the bridge's side.
"""

from __future__ import annotations

from typing import Any

from .command_registry import CommandError, command, field_of
from .const import DATA_DEVICE_REGISTRY, DATA_OBJECTS, DOMAIN, NOT_LOADED_MESSAGE
from .context import Engine


def _registry(engine: Engine) -> Any:
    """The registry of device identities, or the legacy refusal where the engine holds none."""
    dev_reg = engine.data.get(DOMAIN, {}).get(DATA_DEVICE_REGISTRY)
    if not dev_reg:
        raise CommandError("no_device_registry", NOT_LOADED_MESSAGE)
    return dev_reg


@command("padspan_ha/device_registry_list")
async def device_registry_list(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Return all devices in the Device Registry."""
    dev_reg = _registry(engine)
    devices = dev_reg.all_devices()
    return {
        "devices": devices,
        "count": len(devices),
        "labeled": len(dev_reg.all_labeled()),
    }


@command("padspan_ha/device_registry_migrate")
async def device_registry_migrate(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Trigger migration from ObjectStore to DeviceRegistry."""
    dev_reg = _registry(engine)
    obj_store = engine.data.get(DOMAIN, {}).get(DATA_OBJECTS)
    if not obj_store:
        raise CommandError("no_object_store", NOT_LOADED_MESSAGE)
    stats = await dev_reg.async_migrate_from_object_store(obj_store)
    return {
        "ok": True,
        "migrated": stats["migrated"],
        "merged": stats["merged"],
        "skipped": stats["skipped"],
        "total_devices": dev_reg.device_count(),
    }


@command("padspan_ha/device_registry_merge")
async def device_registry_merge(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Merge two devices in the Device Registry. absorb_id is removed."""
    dev_reg = _registry(engine)
    keep_id = str(field_of(data, "keep_id")).strip()
    absorb_id = str(field_of(data, "absorb_id")).strip()
    if not keep_id or not absorb_id:
        raise CommandError("invalid_ids", "Pick both devices to merge.")
    ok = await dev_reg.async_merge(keep_id, absorb_id)
    if not ok:
        raise CommandError("merge_failed", "One or both devices not found")
    return {
        "ok": True,
        "kept": keep_id,
        "absorbed": absorb_id,
        "device": dev_reg.get(keep_id),
    }


@command("padspan_ha/device_registry_label_set")
async def device_registry_label_set(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Set label on a device by padspan_id."""
    dev_reg = _registry(engine)
    pid = str(field_of(data, "padspan_id")).strip()
    label = str(field_of(data, "label")).strip()[:48]
    await dev_reg.async_set_label(pid, label)
    # Also sync to ObjectStore for backwards compat
    obj_store = engine.data.get(DOMAIN, {}).get(DATA_OBJECTS)
    if obj_store:
        dev = dev_reg.get(pid)
        if dev:
            for ident in (dev.get("identities") or []):
                val = ident.get("value", "")
                if val:
                    await obj_store.async_set(val, label)
    return {
        "ok": True,
        "padspan_id": pid,
        "label": label,
        "device": dev_reg.get(pid),
    }


@command("padspan_ha/device_registry_add_identity")
async def device_registry_add_identity(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Link an additional volatile key to an existing device."""
    dev_reg = _registry(engine)
    pid = str(field_of(data, "padspan_id")).strip()
    kind = str(field_of(data, "kind")).strip()
    value = str(field_of(data, "value")).strip()
    await dev_reg.async_add_identity(pid, kind, value)
    return {
        "ok": True,
        "padspan_id": pid,
        "device": dev_reg.get(pid),
    }


@command("padspan_ha/device_registry_delete")
async def device_registry_delete(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Delete a device from the Device Registry."""
    dev_reg = _registry(engine)
    pid = str(field_of(data, "padspan_id")).strip()
    if not dev_reg.get(pid):
        raise CommandError("not_found", "That device isn't known to PadSpan any more.")
    await dev_reg.async_delete(pid)
    return {"ok": True, "padspan_id": pid}
