# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The unique id of PadSpan's tracker entity for a thing: two functions of the legacy entity file `device_tracker.py`.

The entity file stays with the bridge. These two functions read PadSpan's own
device registry alone, and an engine rule calls them too: the opt-in report's
phone count matches a person's trackers by the unique id (phone_report.py).
So they are here, each as the legacy file had it, and the entity file takes
them from here. The unique id of an entity must not change, so no line of
either function changed.
"""
from __future__ import annotations

from typing import Any

from .const import DATA_DEVICE_REGISTRY, DOMAIN
from .context import Engine


def _stable_uid_key(engine: Engine, key: str, obj: dict[str, Any]) -> str:
    """Return the identity string used to build entity unique_ids.

    irk:/ibeacon:/entity: keys are already stable — keep the key-based scheme
    so entities registered under it are not orphaned.  Plain ble:/MAC keys
    rotate across restarts (labelled phones without a registered IRK,
    random-static MACs, degraded-mode IRK devices), minting _2/_3 orphan
    entities — for those, prefer the persistent padspan_id from the
    DeviceRegistry, then canonical_id, falling back to the key itself.
    """
    if key.startswith(("irk:", "ibeacon:", "entity:")):
        return key
    dev_reg = engine.data.get(DOMAIN, {}).get(DATA_DEVICE_REGISTRY)
    if dev_reg:
        # Only trust persistent registry entries — ephemeral padspan_ids are
        # regenerated every restart and would fragment unique_ids further.
        pid = obj.get("padspan_id")
        if pid and dev_reg.get(pid):
            return str(pid)
        rpid = dev_reg.resolve(key)
        if rpid and dev_reg.get(rpid):
            return str(rpid)
    if obj.get("canonical_id"):
        return str(obj["canonical_id"])
    return key


def tracker_unique_id(uid_key: str) -> str:
    """The unique_id of PadSpan's tracker for a thing, from its _stable_uid_key:
    PadSpanDeviceTracker.unique_id's, written out there too for the manual's
    reference tables (tests/test_phone_report.py holds the two equal). The
    opt-in report's phone count (phone_report.py) matches a person's trackers
    by it."""
    safe = uid_key.replace(":", "_").replace(" ", "_").replace("/", "_")
    return f"padspan_ha__{safe}__tracker"
