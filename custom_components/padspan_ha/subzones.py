# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""
Sub-zones — named areas inside a room (the bed, the couch, the desk)
=====================================================================
The bridge's part of this module: the entities of a sub-zone. The store, the
geometry, the tracker and the monitor are in the engine package's
`subzones.py`.

A sub-zone is a polygon or a circle in fabric metres on one floor. Each one
gets binary_sensor.padspan_<name>_occupied and sensor.padspan_<name>_who.

Who is in one is read from the position every labelled tag already has
(x_m / y_m / floor_id on the presence coordinator's objects) AFTER the
coordinator's update: nothing here changes how a position or a room is
worked out, and nothing here is read by positioning or calibration.

So it does not flap on a noisy position, a tag enters only once it is
enter_m inside the edge, leaves only once it is leave_m outside it (or has
no position, is away or on another floor), and either change has to hold
for dwell_s before it counts.

A sub-zone can also have a presence sensor of its own (an mmWave zone such
as an Aqara FP2's "Sofa", or an LD2450 zone): "Bluetooth says who, the
sensor says when". While that sensor is on, a labelled tag whose room is the
sub-zone's room counts as in it even if its position isn't (yet) there; with
the sensor off, the position decides as before. It only ever adds: nothing
positioning or calibration reads changes. Per sub-zone, and unset unless
someone picks a sensor.

Off by default: settings.subzones_enabled. Nothing is written (no file in
.storage, so backups are as they were) and no entity exists until a user
adds a sub-zone.

Data layout in .storage/padspan_ha.subzones:
  {"zones": {"sz_<8 hex>": {
      "id", "name", "floor_id", "room",         # room: where it was drawn (its presence sensor's room)
      "type": "poly"|"circle", "points_m" | "cx_m"/"cy_m"/"r_m",
      "enter_m", "leave_m", "dwell_s",
      "piece_id": "fur_…"|None,                 # made from that Live Aboard piece
      "sensor": "binary_sensor.…"|None}}}       # its presence sensor (see above)

WebSocket (ws_subzones.py, admin): padspan_ha/subzones_list, subzone_add,
subzone_update, subzone_remove, subzone_from_piece.
"""
from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .const import DATA_SUBZONES, DOMAIN
# The engine's part of this module (the engine package's subzones.py) holds the store, the monitor and the switch.
# The entities of this file read them.
from .engine.padspan_engine.subzones import async_get_store, enabled, get_monitor

# ── Entities (binary_sensor.py, sensor.py) ────────────────────────────────────

async def async_setup_entities(hass: HomeAssistant, entry: Any, async_add_entities: Any, make: Any) -> None:
    """Add make(coordinator, zone_id) for each sub-zone, then for each one
    added later, on the presence coordinator's updates. Off, or no
    sub-zones: no entity, and no file read."""
    from homeassistant.core import callback  # noqa: PLC0415
    coordinator = hass.data.get(DOMAIN, {}).get("presence_coordinator")
    if not coordinator:
        return
    added: set[str] = set()
    loading: list[Any] = []

    @callback
    def _check() -> None:
        if not enabled(hass):
            return
        store = hass.data.get(DOMAIN, {}).get(DATA_SUBZONES)
        if store is None:
            # Switched on since start-up: read the file once, then look again.
            if not loading:
                loading.append(hass.async_create_task(async_get_store(hass)))
            return
        new = [zid for zid in store.zones() if zid not in added]
        if new:
            added.update(new)
            async_add_entities([make(coordinator, zid) for zid in new])

    if enabled(hass):
        await async_get_store(hass)
    _check()
    entry.async_on_unload(coordinator.async_add_listener(_check))


class SubzoneEntityMixin:
    """What both sub-zone entities share: identity, the device, availability."""

    _attr_has_entity_name = True
    _suffix = ""

    def _setup(self, zid: str) -> None:
        self._zid = zid

    @property
    def unique_id(self) -> str:
        return f"padspan_ha__subzone__{self._zid}__{self._suffix}"

    @property
    def _zone(self) -> dict | None:
        store = self.coordinator.hass.data.get(DOMAIN, {}).get(DATA_SUBZONES)
        return store.zones().get(self._zid) if store is not None else None

    @property
    def _people(self) -> list[str]:
        return get_monitor(self.coordinator.hass).current(self.coordinator.hass, self.coordinator).get(self._zid, [])

    @property
    def available(self) -> bool:
        return bool(enabled(self.coordinator.hass) and self._zone is not None
                    and self.coordinator.last_update_success and self.coordinator.data is not None)

    @property
    def device_info(self) -> dict[str, Any]:
        z = self._zone or {}
        return {"identifiers": {(DOMAIN, f"subzone_{self._zid}")},
                "name": f"PadSpan {z.get('name') or 'Sub-zone'}",
                "manufacturer": "PadSpan HA", "model": "Sub-zone"}

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        z = self._zone or {}
        people = self._people
        return {"people": people, "count": len(people), "room": z.get("room") or None,
                "floor_id": z.get("floor_id"), "subzone_id": self._zid}
