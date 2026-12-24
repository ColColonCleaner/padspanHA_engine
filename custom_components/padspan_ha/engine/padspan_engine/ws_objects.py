# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The object labels' and object history's commands of the engine's side: the engine's part of the legacy module
`ws_objects.py`.

- object_label_list: the stored object labels and the labels of the registry of device identities.
- object_names: the stored name for each key that the panel shows with no live object.
- device_how_known: the device window's "How we know".
- object_label_set / object_label_delete: a device's label, under each key of the device.
- findmy_unlink: "Not this tag", which undoes a Find My tag's last address link.
- label_link_answer / label_link_undo / label_link_hint_off: a person's answers to the name links on screen.
- objects_clear_history: the history cache without the devices that have no label and no Follow.

Each handler is the body of the legacy websocket handler of the same command (commands.py). The legacy file keeps
what the bridge needs: each command's schema and access rule.
"""

from __future__ import annotations

import logging
from typing import Any

from .beacon_identity import own_address
from .command_registry import CommandError, command, field_of
from .const import (DATA_DEVICE_REGISTRY, DATA_OBJECT_HISTORY, DATA_OBJECTS, DATA_SETTINGS, DOMAIN, NOT_LOADED_MESSAGE,
                    OBJECT_HISTORY_STORE_KEY)
from .context import Engine
from .device_detail import describe as _describe
from .quiet_errors import note as _quiet_error
from .report import bump as _bump
from .shared_beacons import is_shared_id, other_names_of
from .ws_common import _DEFAULT_IBEACON_UUIDS, _invalidate_snapshot_cache

_LOGGER = logging.getLogger(__name__)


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


@command("padspan_ha/object_label_set")
async def object_label_set(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Assign a user label to a BLE object (MAC, ibeacon key, or canonical_id).

    Labels are the primary way users "identify" BLE objects.  A labelled object
    gets "identified: true", which keeps it in history forever and surfaces it
    prominently in the UI.

    Key behavior:
      - Rotating MACs (RPAs) are resolved to a stable canonical_id via IRK so
        the label survives address rotation.
      - The label is cross-stored under ALL stable identity keys for the same
        physical device (canonical_id, iBeacon key, static MAC).  This prevents
        the device from splitting into labelled + unlabelled halves when one
        identity is seen in a snapshot but not another.
    """
    obj_store = engine.data.get(DOMAIN, {}).get(DATA_OBJECTS)
    if not obj_store:
        raise CommandError("no_object_store", NOT_LOADED_MESSAGE)
    addr = str(data.get("address") or "").strip()
    # Only uppercase plain MAC addresses; leave ibeacon/irk keys as-is
    if len(addr) == 17 and addr.count(":") == 5:
        addr = addr.upper()
    label = str(data.get("label") or "").strip()[:48]
    if not addr:
        raise CommandError("invalid_address", "Address is required")
    if not label:
        raise CommandError("invalid_label", "Label is required")

    # If the address is a rotating MAC (RPA), resolve to canonical_id so the
    # label survives BLE address rotation (iPhones, Android phones).
    store_addr = addr
    if len(addr) == 17 and addr.count(":") == 5 and not addr.startswith("irk:"):
        try:
            from .private_ble_resolver import get_resolver  # noqa: PLC0415
            resolver = await get_resolver(engine)
            resolved = resolver.resolve_address(addr)
            if resolved and resolved.get("canonical_id"):
                store_addr = resolved["canonical_id"]
                _LOGGER.debug(
                    "object_label_set: resolved rotating MAC %s → %s",
                    addr, store_addr,
                )
        except Exception:
            _quiet_error("ws_objects:label_set_resolver")
            pass

    await obj_store.async_set(store_addr, label)

    # ── Cross-store label under ALL stable identities ─────────────────
    # A device can broadcast as ble (MAC), ibeacon (key), private_ble
    # (canonical_id), or entity.  If we only store the label under one
    # key, the device splits into labelled + unlabelled when the merge
    # doesn't fire in a particular snapshot cycle.  Fix: find the device
    # in the object history cache and store the label under every key.
    _cross_stored: list[str] = [store_addr]
    for _other in other_names_of(obj_store, store_addr):
        await obj_store.async_set(_other, label)
        _cross_stored.append(_other)
    try:
        _dom = engine.data.get(DOMAIN, {})
        _cache = _dom.get(DATA_OBJECT_HISTORY) or {}

        # Find the object in cache that matches the address we just labelled
        _target = _cache.get(addr) or _cache.get(store_addr)

        # If not found by direct key, search by exact key/canonical matches
        # FIRST across the whole cache, then fall back to all_addresses.
        # all_addresses can over-claim (merged-era sibling entries listed each
        # other's MACs) — an exact match must always win over a claimed MAC.
        if not _target:
            addr_upper = addr.upper()
            store_upper = store_addr.upper()
            for _key, _obj in _cache.items():
                if _key.upper() == addr_upper or _key.upper() == store_upper:
                    _target = _obj
                    break
                if _obj.get("canonical_id") == store_addr or _obj.get("canonical_id") == addr:
                    _target = _obj
                    break
        if not _target:
            addr_upper = addr.upper()
            for _key, _obj in _cache.items():
                if is_shared_id(engine, _key):
                    continue   # the pack from before it was told apart: no device, and it claims them all
                _all = _obj.get("all_addresses") or []
                if any(str(a).upper() == addr_upper for a in _all):
                    _target = _obj
                    break

        if _target:
            # Collect all stable keys for this device
            _keys_to_label: set[str] = set()

            # canonical_id (private_ble identity)
            _cid = _target.get("canonical_id")
            if _cid:
                _keys_to_label.add(_cid)

            # iBeacon key
            _ib_key = _target.get("key", "")
            if _ib_key and _ib_key.startswith("ibeacon:"):
                _keys_to_label.add(_ib_key)
                _keys_to_label.add(_ib_key.upper())

            # Build ibeacon key from metadata if available.
            # NEVER for split objects or factory-default UUIDs: the unsplit
            # group key is shared by every beacon in a multi-pack, so storing
            # a label under it stamps the whole pack with one beacon's name
            # (and resurrects the merged-ghost problem on every rename).
            _t_key = str(_target.get("key") or "")
            _t_is_split = _t_key.startswith("ibeacon:") and len(_t_key.split(":")) > 4
            _ib_uuid = _target.get("ibeacon_uuid")
            _uuid_is_default = str(_ib_uuid or "").lower() in _DEFAULT_IBEACON_UUIDS
            if _ib_uuid is not None and not _t_is_split and not _uuid_is_default:
                _ib_major = _target.get("ibeacon_major", 0)
                _ib_minor = _target.get("ibeacon_minor", 0)
                _ib_k = f"ibeacon:{_ib_uuid}:{_ib_major}:{_ib_minor}"
                _keys_to_label.add(_ib_k)
                _keys_to_label.add(_ib_k.upper())

            # Static MAC address (non-rotating — starts with non-random prefix)
            _obj_addr = _target.get("address", "")
            if _obj_addr and len(_obj_addr) == 17 and _obj_addr.count(":") == 5:
                # Only store under MAC if it's not a rotating random address
                _first_byte = int(_obj_addr[:2], 16) if _obj_addr[:2].replace(":", "") else 0
                if not (_first_byte & 0x02):  # bit 1 clear = globally unique (not random)
                    _keys_to_label.add(_obj_addr.upper())

            # Remove keys we already stored under
            _keys_to_label.discard(store_addr)
            _keys_to_label.discard(store_addr.upper() if store_addr == store_addr.upper() else store_addr)

            for _xk in _keys_to_label:
                if _xk and not obj_store.get(_xk):
                    await obj_store.async_set(_xk, label)
                    _cross_stored.append(_xk)

            if len(_cross_stored) > 1:
                _LOGGER.info(
                    "object_label_set: cross-stored '%s' under %d keys: %s",
                    label, len(_cross_stored), _cross_stored,
                )
    except Exception as _xs_err:
        _quiet_error("ws_objects:label_set_cross")
        _LOGGER.debug("object_label_set cross-store: %s", _xs_err)

    # ── DeviceRegistry: persist label on stable padspan_id ──────────────
    _padspan_id = None
    try:
        from .const import DATA_DEVICE_REGISTRY
        _dev_reg = engine.data.get(DOMAIN, {}).get(DATA_DEVICE_REGISTRY)
        if _dev_reg:
            # Resolve or create persistent device entry
            _kind = "ibeacon" if store_addr.startswith("ibeacon:") else "irk" if store_addr.startswith("irk:") else "mac"
            _padspan_id = _dev_reg.resolve_or_create(store_addr, kind=_kind, persist=True)

            # Link all known identities to this padspan_id
            if addr != store_addr:
                _ak = "ibeacon" if addr.startswith("ibeacon:") else "irk" if addr.startswith("irk:") else "mac"
                await _dev_reg.async_add_identity(_padspan_id, _ak, addr)
            for _xk in _cross_stored:
                if _xk != store_addr and _xk != addr:
                    _xkind = "ibeacon" if _xk.startswith("ibeacon:") else "irk" if _xk.startswith("irk:") else "mac"
                    await _dev_reg.async_add_identity(_padspan_id, _xkind, _xk)

            # Set the label on the padspan_id
            await _dev_reg.async_set_label(_padspan_id, label)
            _LOGGER.debug("DeviceRegistry: labeled %s as '%s' (padspan_id=%s)", store_addr, label, _padspan_id)
    except Exception as _dr_err:
        _quiet_error("ws_objects:label_set_registry")
        _LOGGER.debug("DeviceRegistry label_set: %s", _dr_err)

    # Warn when another DEVICE already uses this label.  Labels drive HA
    # entity/device naming downstream, so two devices sharing a label end
    # up merged into one HA device with doubled sensors.
    _dup_keys: list[str] = []
    try:
        _cross_set = {str(k).upper() for k in _cross_stored}
        for _ok, _oe in (obj_store.all() or {}).items():
            if str(_oe.get("label") or "").strip() == label and str(_ok).upper() not in _cross_set:
                _dup_keys.append(_ok)
    except Exception:
        _quiet_error("ws_objects:label_set_cross_keys")
        pass

    _result: dict[str, Any] = {
        "ok": True, "address": store_addr, "label": label,
        "cross_stored": _cross_stored,
        "padspan_id": _padspan_id,
    }
    if _dup_keys:
        _result["duplicate_label_keys"] = _dup_keys
        _result["warning"] = (
            f"Label '{label}' is already used by {len(_dup_keys)} other device(s). "
            "Devices sharing a label merge into one HA device — use unique names."
        )
    _invalidate_snapshot_cache(engine)
    return _result


@command("padspan_ha/object_label_delete")
async def object_label_delete(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Remove the user label for a BLE MAC address."""
    obj_store = engine.data.get(DOMAIN, {}).get(DATA_OBJECTS)
    if not obj_store:
        raise CommandError("no_object_store", NOT_LOADED_MESSAGE)
    addr = str(data.get("address") or "").strip()
    # Only uppercase plain MAC addresses; leave ibeacon/irk keys as-is
    if len(addr) == 17 and addr.count(":") == 5:
        addr = addr.upper()
    # Resolve rotating MAC → canonical_id (same as label_set)
    if addr and len(addr) == 17 and addr.count(":") == 5 and not addr.startswith("irk:"):
        try:
            from .private_ble_resolver import get_resolver  # noqa: PLC0415
            resolver = await get_resolver(engine)
            resolved = resolver.resolve_address(addr)
            if resolved and resolved.get("canonical_id"):
                addr = resolved["canonical_id"]
        except Exception:
            _quiet_error("ws_objects:label_delete_resolver")
            pass
    if addr:
        # Get the label before deleting so we can find cross-stored copies
        _entry = obj_store.get(addr)
        _del_label = (_entry.get("label", "") if _entry else "").strip()
        _others = other_names_of(obj_store, addr)
        await obj_store.async_delete(addr)
        for _other in _others:
            await obj_store.async_delete(_other)

        # Also delete cross-stored copies under other identity keys
        _cross_deleted: list[str] = [addr]
        if _del_label:
            try:
                _all_labels = obj_store.all()
                for _key, _val in list(_all_labels.items()):
                    if _key == addr.upper() or _key == addr:
                        continue
                    if _val.get("label", "").strip() == _del_label:
                        # Verify it belongs to the same device by checking
                        # the object history cache for cross-references
                        _dom = engine.data.get(DOMAIN, {})
                        _cache = _dom.get(DATA_OBJECT_HISTORY) or {}
                        _obj_for_key = _cache.get(_key)
                        _obj_for_addr = _cache.get(addr)
                        # If both point to the same canonical_id or same
                        # ibeacon key, they're the same device
                        _same = False
                        if _obj_for_key and _obj_for_addr:
                            cid1 = _obj_for_key.get("canonical_id")
                            cid2 = _obj_for_addr.get("canonical_id")
                            if cid1 and cid2 and cid1 == cid2:
                                _same = True
                            k1 = _obj_for_key.get("key", "")
                            k2 = _obj_for_addr.get("key", "")
                            if k1 and k2 and k1 == k2:
                                _same = True
                        # Also same if one key is an ibeacon variant of the other
                        if _key.upper() == addr.upper():
                            _same = True
                        if _key.startswith("ibeacon:") or _key.startswith("IBEACON:"):
                            if addr.startswith("ibeacon:") or addr.startswith("IBEACON:"):
                                if _key.lower() == addr.lower():
                                    _same = True
                        if _same:
                            await obj_store.async_delete(_key)
                            _cross_deleted.append(_key)
            except Exception as _xd_err:
                _quiet_error("ws_objects:label_delete_cross")
                _LOGGER.debug("object_label_delete cross-delete: %s", _xd_err)

        # Clear identified/user_label from object history cache so the ghost
        # doesn't linger indefinitely after label deletion
        try:
            _dom = engine.data.get(DOMAIN, {})
            _hist_cache = _dom.get(DATA_OBJECT_HISTORY) or {}
            for _del_key in _cross_deleted:
                _hobj = _hist_cache.get(_del_key)
                if _hobj:
                    _hobj.pop("identified", None)
                    _hobj.pop("user_label", None)
            # Also scan cache for any entry with the deleted label
            if _del_label:
                for _hk, _hv in _hist_cache.items():
                    if _hv.get("user_label") == _del_label:
                        _hv.pop("identified", None)
                        _hv.pop("user_label", None)
        except Exception:
            _quiet_error("ws_objects:label_delete_stores")
            pass

    # ── DeviceRegistry: clear label on stable padspan_id ──────────────
    try:
        from .const import DATA_DEVICE_REGISTRY
        _dev_reg = engine.data.get(DOMAIN, {}).get(DATA_DEVICE_REGISTRY)
        if _dev_reg and addr:
            for _pid in {_dev_reg.resolve(_k) for _k in (addr, *_others, own_address(addr)) if _k} - {None}:
                await _dev_reg.async_delete_label(_pid)
                _LOGGER.debug("DeviceRegistry: cleared label for %s (padspan_id=%s)", addr, _pid)
    except Exception as _dr_err:
        _quiet_error("ws_objects:label_delete_registry")
        _LOGGER.debug("DeviceRegistry label_delete: %s", _dr_err)

    _invalidate_snapshot_cache(engine)
    return {"ok": True, "address": addr}


@command("padspan_ha/findmy_unlink")
async def findmy_unlink(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """"Not this tag": undo a Find My tag's last address link (findmy.py
    FindMyBridge.unlink). `key` is the object's key (ble:<first address>) or
    its canonical_id. `address`: the address the person is looking at —
    only that one is unlinked (round 10)."""
    import time as _time  # noqa: PLC0415
    from .snapshot_builder import _FINDMY_STORE, _findmy_bridge, _findmy_forget_in_history  # noqa: PLC0415
    key = str(data.get("key") or "").strip()
    if key.lower().startswith("ble:"):
        key = key[4:]
    key = key.upper()
    address = str(data["address"]).upper() if data.get("address") else None
    bridge = await _findmy_bridge(engine)
    tag = bridge.tags.get(key) or {}
    if address and tag.get("past") and tag.get("addr") != address:
        raise CommandError("not_current",
                       "That isn't the address PadSpan links to this tag now — nothing was changed")
    res = bridge.unlink(key, _time.time(), address)
    if res is None:
        raise CommandError("not_linked", "That tag hasn't been carried to another address")
    _findmy_forget_in_history(engine.data.get(DOMAIN, {}), key, res[0])
    _bump(engine, "findmy_not_this_tag")
    store = engine.data.get(DOMAIN, {}).get(_FINDMY_STORE)
    if store is not None:
        store.async_delay_save(bridge.to_state, 1)
    _invalidate_snapshot_cache(engine)
    return {"unlinked": res[0], "back_to": res[1]}


async def _name_links_root(engine: Engine, data: dict[str, Any]) -> tuple[Any, str]:
    """The screen's name links and the device's first address, from its row's key."""
    from .snapshot_builder import _label_links  # noqa: PLC0415
    key = str(data.get("key") or "").strip().upper()
    return await _label_links(engine), key[4:] if key.startswith("BLE:") else key


def _name_links_saved(engine: Engine, links: Any) -> None:
    from .snapshot_builder import _label_links_save  # noqa: PLC0415
    _label_links_save(engine, links, 1)
    _invalidate_snapshot_cache(engine)


@command("padspan_ha/label_link_answer")
async def label_link_answer(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """"This looks like <label>: same device?" answered (label_follow.py). Yes moves
    the name on screen and nothing else; No is remembered, and stops the questions
    about that device for a week."""
    import time as _time  # noqa: PLC0415
    links, root = await _name_links_root(engine, data)
    if not links.answer(root, str(field_of(data, "address")).upper(), field_of(data, "same", bool), _time.time()):
        raise CommandError("not_open", "That question isn't open any more")
    if data["same"]:
        _bump(engine, "label_link_yes")
    else:
        _bump(engine, "label_link_no")
    _name_links_saved(engine, links)
    return {"same": data["same"], "current": links.current(root)}


@command("padspan_ha/label_link_undo")
async def label_link_undo(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """One click removes a link: the name goes back to the device's first address."""
    import time as _time  # noqa: PLC0415
    links, root = await _name_links_root(engine, data)
    if not links.undo(root, _time.time()):
        raise CommandError("not_linked", "That device isn't linked to another address")
    _bump(engine, "label_link_undone")
    _name_links_saved(engine, links)
    return {"current": root}


@command("padspan_ha/label_link_hint_off")
async def label_link_hint_off(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """The pointer to a device's IRK, dismissed for good."""
    links, root = await _name_links_root(engine, data)
    links.dismiss_hint(root)
    _name_links_saved(engine, links)
    return {"ok": True}


@command("padspan_ha/objects_clear_history")
async def objects_clear_history(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Purge untagged/unfollowed objects from the 7-day history cache.

    WHY: Over time the cache accumulates hundreds of transient neighbour
    devices.  This lets the user declutter without losing their labelled
    or followed devices.  Tagged and followed objects are always preserved.
    Forces an immediate disk save so the purge survives restarts.
    """
    _dom = engine.data.get(DOMAIN, {})
    _cache: dict | None = _dom.get(DATA_OBJECT_HISTORY)
    if not _cache:
        return {"ok": True, "removed": 0, "kept": 0}

    obj_store = _dom.get(DATA_OBJECTS)
    labelled_keys: set[str] = set()
    if obj_store:
        for addr, entry in (obj_store.all() or {}).items():
            if entry.get("label"):
                labelled_keys.add(addr)

    # Also preserve followed objects
    followed_set: set[str] = set()
    st = _dom.get(DATA_SETTINGS)
    if st:
        for fa in (st.data.get("followed_addrs") or []):
            followed_set.add(str(fa).upper())

    # What the snapshot remembered about the rows (snapshot_builder): gone with them.
    from .snapshot_builder import forget_history_memos  # noqa: PLC0415
    forget_history_memos(_dom)
    removed = 0
    kept = 0
    for key in list(_cache.keys()):
        cached = _cache[key]
        has_label = cached.get("user_label") or key in labelled_keys
        addr = (cached.get("address") or "").upper()
        if addr and addr in labelled_keys:
            has_label = True
        # Also keep if followed
        if not has_label:
            ck = key.upper()
            if ck in followed_set or addr in followed_set:
                has_label = True
        if has_label:
            kept += 1
        else:
            del _cache[key]
            removed += 1

    # Force immediate save
    from .storage.stored import Store as _Store
    _hist_store = _dom.get("_obj_hist_store")
    if _hist_store is None:
        _hist_store = _Store(engine.database, OBJECT_HISTORY_STORE_KEY)
        _dom["_obj_hist_store"] = _hist_store
    _save_data = {}
    for _k, _v in _cache.items():
        _sv = dict(_v)
        _sv.pop("_smoothed", None)
        _sv.pop("_stale", None)
        _save_data[_k] = _sv
    await _hist_store.async_save(_save_data)

    _LOGGER.info("Object history cleared: removed %d, kept %d tagged", removed, kept)
    _invalidate_snapshot_cache(engine)
    return {"ok": True, "removed": removed, "kept": kept}
