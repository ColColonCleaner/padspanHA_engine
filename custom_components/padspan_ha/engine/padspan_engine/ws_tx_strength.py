# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The commands for each device's own strength at 1m (tx_strength.py): the engine's part of the legacy module
`ws_tx_strength.py`.

The values live in the calibration store as "tx_1m": {"devices": {key: dBm}, "types": {type: dB}}, beside the points
they calibrate, so a backup and a factory reset take them as they take the points. A pinned device's value is worked
out from its pin and shown; the owner keeps it with a set, as ESPresense Companion's "Accept New Calibration" does
(Projects T0389).

Each handler is the body of the legacy websocket handler of the same command (commands.py). The legacy file keeps
what the bridge needs: each command's schema, with the range of each value, and its access rule.
"""

from __future__ import annotations

import math
from typing import Any

from . import tx_strength as txs
from .command_registry import CommandError, command, field_of
from .const import (DATA_CALIBRATION, DATA_MODEL, DATA_SETTINGS, DEFAULT_PATH_LOSS_EXP, DEFAULT_REF_POWER, DOMAIN,
                    NOT_LOADED_MESSAGE)
from .context import Engine


def _tx_1m(cal: Any) -> dict[str, Any]:
    v = cal.data.setdefault("tx_1m", {})
    v.setdefault("devices", {})
    v.setdefault("types", {})
    return v


def _settings(engine: Engine) -> tuple[float, float]:
    d = getattr(engine.data.get(DOMAIN, {}).get(DATA_SETTINGS), "data", None) or {}
    try:
        return float(d.get("ref_power", DEFAULT_REF_POWER)), float(d.get("path_loss_exp", DEFAULT_PATH_LOSS_EXP))
    except (TypeError, ValueError):
        return DEFAULT_REF_POWER, DEFAULT_PATH_LOSS_EXP


def _state(cal: Any) -> dict[str, Any]:
    v = (cal.data.get("tx_1m") or {}) if cal is not None else {}
    own = v.get("types") or {}
    return {"devices": dict(v.get("devices") or {}), "types": {t: own.get(t, d) for t, d in txs.TYPE_DB.items()},
            "type_defaults": dict(txs.TYPE_DB), "types_set": sorted(own)}


def _number_or_none(data: dict[str, Any], name: str) -> float | None:
    """A value that the command sets, or None where the command clears it. The bridge's schema gives a number in the
    value's range or null."""
    if data.get(name) is None:
        return None
    return float(field_of(data, name, (int, float)))


@command("padspan_ha/tx_strength_get")
async def tx_strength_get(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Each device's own value, and each type's amount (as set in the panel, else ESPresense's)."""
    return _state(engine.data.get(DOMAIN, {}).get(DATA_CALIBRATION))


@command("padspan_ha/tx_strength_device_set")
async def tx_strength_device_set(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """A device's strength at 1m in dBm; null clears it, so the device takes its iBeacon's, type's or the house's."""
    cal = engine.data.get(DOMAIN, {}).get(DATA_CALIBRATION)
    if cal is None:
        raise CommandError("not_loaded", NOT_LOADED_MESSAGE)
    key, rssi_1m = field_of(data, "key"), _number_or_none(data, "rssi_1m")
    devices = _tx_1m(cal)["devices"]
    if rssi_1m is None:
        devices.pop(key, None)
    else:
        devices[key] = round(rssi_1m, 1)
    await cal.store.async_save(cal.data)
    return _state(cal)


@command("padspan_ha/tx_strength_type_set")
async def tx_strength_type_set(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """A type's amount against the house's strength in dB; null gives it back its default."""
    cal = engine.data.get(DOMAIN, {}).get(DATA_CALIBRATION)
    if cal is None:
        raise CommandError("not_loaded", NOT_LOADED_MESSAGE)
    device_type, amount_db = field_of(data, "device_type"), _number_or_none(data, "amount_db")
    types = _tx_1m(cal)["types"]
    if amount_db is None:
        types.pop(device_type, None)
    else:
        types[device_type] = round(amount_db, 1)
    await cal.store.async_save(cal.data)
    return _state(cal)


def pin_value(coord: Any, pin: dict[str, Any], readings: dict[str, float], house: float, n_exp: float,
              dev_h: float = 1.0) -> float | None:
    """A pinned device's strength at 1m from the receivers on its floor, at their distances from its pin."""
    fl = str(pin.get("floor_id") or "")
    z = (coord._floor_bases.get(fl, 0.0) + (float(pin["z_m"]) if isinstance(pin.get("z_m"), (int, float)) else dev_h))
    dist, recv = {}, {}
    for s in readings:
        pos = coord._scanner_positions.get(s)
        if not pos or pos[2] != fl:
            continue
        dz = coord._scanner_abs_z.get(s, 2.4) - z
        dist[s] = math.sqrt((float(pin["x_m"]) - pos[0]) ** 2 + (float(pin["y_m"]) - pos[1]) ** 2 + dz * dz)
        fit = (coord._pl_fits or {}).get(s) or {}
        recv[s] = (float(fit.get("rssi_1m", house)), float(fit.get("n", n_exp)))
    return txs.from_pin(readings, dist, recv, house)


@command("padspan_ha/tx_strength_from_pin")
async def tx_strength_from_pin(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """A pinned device's strength at 1m, worked out from what its receivers read now at their distances from its pin.
    Shown, not kept: the owner keeps it with tx_strength_device_set."""
    dom = engine.data.get(DOMAIN, {})
    coord, mdl = dom.get("presence_coordinator"), dom.get(DATA_MODEL)
    key = field_of(data, "key")
    pin = ((mdl.beacon_positions_m() if mdl is not None else {}) or {}).get(key)
    if coord is None or not isinstance(pin, dict) or not isinstance(pin.get("x_m"), (int, float)):
        return {"rssi_1m": None, "why": "not_pinned"}
    # The smoothed readings are kept under the address the solve used (an iBeacon's is its key).
    addr = (getattr(coord, "_kalman_addr_key", {}) or {}).get(key, key)
    readings = dict((getattr(coord, "_ema_rssi", {}) or {}).get(addr) or {})
    house, n_exp = _settings(engine)
    v = pin_value(coord, pin, readings, house, n_exp)
    return {"rssi_1m": v, "why": None if v is not None else "too_few_receivers", "receivers": len(readings)}
