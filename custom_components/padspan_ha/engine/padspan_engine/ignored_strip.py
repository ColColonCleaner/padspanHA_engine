# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""What `Ignore device` takes away: every place an ignored device holds (T0389).

An ignored device (settings `excluded_objects`) never becomes an object again (ingest_policy.py), but its
places stayed: a beacon on a plan kept showing on the Beacon Tune map, and its pin and its calibration
points stayed in the model. An ignored key now loses:

- its pin in metres, in the fabric's `beacon_positions_m`;
- its beacon on each plan (maps_store.py);
- its calibration points, each point whose `device_id` or `label` names it, after a backup of
  `padspan_ha.calibration`. With no backup, the points stay, and the other two still go.

The list holds keys in both forms, `ble:D0:AF:5A:5A:5A:15` and `D0:AF:5A:5A:5A:15`, and a plan or a point
can hold the other form, so a key matches with no regard to case and with or without the `ble:` prefix.
settings_set runs this for the whole list after each change to it, and the start runs it once, so a
device that was ignored before this rule loses its places too. A second run finds nothing to remove.

The module is in the engine, because each place that it clears is the engine's: the model, the plans and the
calibration points. The backup of the calibration points is the engine's request to the bridge (backups.py). The
engine's process runs the strip once after its start, as a task of its loop, because the request needs the frame
loop for its answer (start.strip_ignored, process.py).
"""

from __future__ import annotations

import logging
from typing import Any

_LOGGER = logging.getLogger(__name__)


def norm_key(key: Any) -> str:
    """A device key in one form: upper case, with no `ble:` prefix."""
    k = str(key or "").strip().upper()
    return k[4:] if k.startswith("BLE:") else k


def norm_keys(keys: Any) -> set[str]:
    """Each key in a list, in norm_key's form, without the empty ones."""
    return {n for n in (norm_key(k) for k in (keys or [])) if n}


def point_ids_for(points: list[dict[str, Any]], norms: set[str]) -> set[str]:
    """The id for each calibration point whose device_id or label names one key."""
    out: set[str] = set()
    for p in points or []:
        if not isinstance(p, dict) or not p.get("id"):
            continue
        if norm_key(p.get("device_id")) in norms or norm_key(p.get("label")) in norms:
            out.add(str(p["id"]))
    return out


async def async_strip_ignored(engine: Any, keys: Any) -> dict[str, int]:
    """Remove every place that the ignored keys hold. {"pins", "plan_beacons", "points"}: how many went."""
    from .const import CALIBRATION_STORE_KEY, DATA_CALIBRATION, DATA_MAPS, DATA_MODEL, DOMAIN  # noqa: PLC0415

    out = {"pins": 0, "plan_beacons": 0, "points": 0}
    norms = norm_keys(keys)
    if not norms:
        return out
    data = engine.data.get(DOMAIN, {})

    mdl = data.get(DATA_MODEL)
    if mdl is not None:
        for key in [k for k in (mdl.beacon_positions_m() or {}) if norm_key(k) in norms]:
            await mdl.async_remove_beacon_position_m(key)
            out["pins"] += 1

    maps = data.get(DATA_MAPS)
    if maps is not None:
        out["plan_beacons"] = await maps.async_remove_beacons(lambda b: norm_key(b.get("key")) in norms)

    cal = data.get(DATA_CALIBRATION)
    if cal is not None:
        ids = point_ids_for(cal.data.get("points", []), norms)
        if ids:
            from .backups import _auto_backup  # noqa: PLC0415
            if await _auto_backup(engine, "Before an ignored device's calibration points were removed", [CALIBRATION_STORE_KEY]):
                out["points"] = await cal.async_delete_points(ids)
            else:
                _LOGGER.warning("No backup of padspan_ha.calibration: %d points of ignored devices stay", len(ids))
    return out
