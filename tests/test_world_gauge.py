# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The world gauge is STORED, written once, and nothing else may set it.

`find_metre_anchor` divided a measured map's `scale_x_m` by its world
footprint, and `legacy_world_footprint` reads the stack. R3 derives the stack from
the metric record, so measuring the record's units off that stack would be
this project's own bug class relocated — a quantity defined in terms of the
thing defined in terms of it. The gauge had to stop being measured before R3
could be built, or R3 would be built on a loop.

What that costs is one stored field and one rule: WRITE ONCE. A gauge that
re-measured on every write would be the per-render measurement again with a
delay on it, and the failure would be worse for being sticky — the house's
metre scale moving whenever a map was added, re-measured or re-ordered,
silently rescaling every room and every scanner that had not moved.
"""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock

import pytest

from tests.engine.store_fakes import migration_backup, maps_store_with

from custom_components.padspan_ha import fabric_truth
from custom_components.padspan_ha.migrations import (
    DERIVED_PLACEMENT, MARKER, TIE_INS_TO_METRES, UNMEASURED_PLACEMENTS,
    WORLD_GAUGE, async_run_photo_divorce,
)
from custom_components.padspan_ha.model_store import ModelStore


def _map(mid: str, *, master: bool, scale: float = 1.0, ar: float = 0.75) -> dict:
    return {"id": mid, "floor_id": "main", "name": mid.title(),
            "image": {"width": 1600, "height": int(1600 * ar)},
            "stack": {"is_master": master, "scale": scale, "scale_x_adj": 1.0,
                      "ref_ar": ar, "rotation": 0,
                      "x_offset": 0.0 if master else 0.2,
                      "y_offset": 0.0 if master else -0.1}}


def _measured(sx: float, sy: float) -> dict:
    return {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": sx,
            "scale_y_m": sy, "rotation_rad": 0.0, "shear_rad": 0.0,
            "floor_id": "main", "reference_measurements": [{"m": 1}]}


def _mdl(transforms: dict) -> ModelStore:
    s = ModelStore.__new__(ModelStore)
    s.hass = MagicMock()
    s.store = AsyncMock()
    s.store.async_save = AsyncMock()
    s.fabric = None
    s.data = {"map_transforms": transforms}
    return s


def _fab(marker: list[str] | None = None):
    from custom_components.padspan_ha.fabric_store import FabricStore
    f = FabricStore.__new__(FabricStore)
    f.hass = MagicMock()
    f.store = AsyncMock()
    f.store.async_save = AsyncMock()
    f.data = {"floors": {}, "history": [], "scanner_positions_m": {},
              "beacon_positions_m": {}, "rf_barriers_m": []}
    if marker:
        f.data[MARKER] = list(marker)
    return f


def _ms(maps: list[dict]):
    return maps_store_with(maps)


@pytest.mark.asyncio
async def test_the_first_measurement_seeds_it_without_waiting_for_a_restart() -> None:
    """An install that measures its first map after upgrading."""
    from custom_components.padspan_ha.const import DATA_MAPS, DATA_MODEL, DOMAIN
    from custom_components.padspan_ha.ws_fabric import ws_fabric_map_transform_set

    maps = [_map("ground", master=True)]
    mdl = _mdl({})
    hass = MagicMock()
    hass.data = {DOMAIN: {DATA_MODEL: mdl, DATA_MAPS: _ms(maps)}}
    conn = MagicMock()

    assert fabric_truth.metre_gauge(mdl) is None
    await ws_fabric_map_transform_set(hass, conn, {
        "id": 1, "map_id": "ground", "transform": _measured(20.0, 15.0)})

    conn.send_error.assert_not_called()
    assert fabric_truth.metre_gauge(mdl) == {"m_per_unit": 20.0,
                                             "source_map_id": "ground"}


# ── the detectors can see the new state ─────────────────────────────────────

@pytest.mark.asyncio
async def test_the_usage_report_asks_whether_there_is_a_gauge() -> None:
    """`has_metre_anchor` keyed off the SOURCE MAP ID, not off the gauge.

    While the anchor was measured by walking the maps the two were the same
    question — an anchor WAS a map, so it always had an id. A stored gauge is
    a record and `source_map_id` is provenance on it: a record carrying a good
    `m_per_unit` and no source is a house that is fully scaled and drawing,
    and it was reported to the usage feed as having no metre scale at all.

    Not user-facing displacement — a permanently wrong developer signal about
    the one field R2 introduces, which is the kind of blindness that lets the
    next round measure nothing.
    """
    maps = [_map("ground", master=True)]
    mdl = _mdl({"ground": _measured(20.0, 15.0)})
    await mdl.async_ensure_world_gauge(maps)

    # Provenance dropped; the scale is untouched and the house still draws.
    mdl.data["world_gauge"] = {"m_per_unit": 20.0}
    g = fabric_truth.metre_gauge(mdl)
    assert g["m_per_unit"] == 20.0 and g["source_map_id"] is None
    assert fabric_truth.legacy_stack_metre_transform(maps[0], g) is not None

    src = (__import__("pathlib").Path(__file__).resolve().parents[1]
           / "custom_components" / "padspan_ha" / "telemetry.py"
           ).read_text(encoding="utf-8")
    assert "_has_anchor = _ft.metre_gauge(_mdl_store) is not None" in src, (
        "has_metre_anchor is derived from the source map id again")
    assert '_has_anchor = bool(_anchor_id)' not in src
