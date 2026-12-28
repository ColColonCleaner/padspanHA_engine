# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""One set of coordinates for a receiver (T0389).

A plan's receiver pins in padspan_ha.maps followed a receiver's metres only when the plan's placement changed, so a
move in Mapping → Layout left them behind, and Mapping → Edit could move a pin that positioning never reads.
ws_fabric._redraw_plan_pins redraws each placed plan's pins after each write of a receiver's metres, and
Mapping → Edit locks the pin of each receiver that has metres.
"""

from __future__ import annotations
from unittest.mock import AsyncMock, MagicMock

import pytest

from padspan_engine import ws_fabric
from padspan_engine.const import DATA_MAPS, DOMAIN


def _setup(counts, *, moves=True):
    """A house of three plans. `counts` gives the pins that the redraw writes on each placed plan. With `moves`, each
    written pin gets a new place. Without it, each one stays where it was, as at a start with nothing to repair."""
    ms = MagicMock()
    ms.data = {"maps": [{"id": "m1"}, {"id": "m2"}, {"id": "m3"}, "not a map"]}
    ms.store.async_save = AsyncMock()
    mdl = MagicMock()
    mdl.map_transform = lambda mid: {"scale_x_m": 1} if mid in counts else None

    def _rederive(mid, m):
        if counts[mid] and moves:
            m["receivers"] = [{"id": f"r{n}", "x": 0.5, "y": 0.5} for n in range(counts[mid])]
        return counts[mid]

    mdl.async_rederive_map_fracs = AsyncMock(side_effect=_rederive)
    hass = MagicMock()
    hass.data = {DOMAIN: {DATA_MAPS: ms}}
    return hass, ms, mdl


@pytest.mark.asyncio
async def test_each_placed_plan_is_redrawn_and_saved_once():
    hass, ms, mdl = _setup({"m1": 3, "m2": 0})
    await ws_fabric._redraw_plan_pins(hass, mdl)
    assert [c.args[0] for c in mdl.async_rederive_map_fracs.await_args_list] == ["m1", "m2"]   # m3: no placement
    ms.store.async_save.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_redraw_that_leaves_each_pin_where_it_was_writes_nothing():
    """New: the model store counts each pin that it writes, also one that stays where it was, and the legacy handler
    saved for that count. The engine saves only for a changed plan, so a restart leaves the database as it was."""
    hass, ms, mdl = _setup({"m1": 3, "m2": 1}, moves=False)
    await ws_fabric._redraw_plan_pins(hass, mdl)
    assert [c.args[0] for c in mdl.async_rederive_map_fracs.await_args_list] == ["m1", "m2"]
    ms.store.async_save.assert_not_awaited()


@pytest.mark.asyncio
async def test_nothing_redrawn_writes_nothing():
    hass, ms, mdl = _setup({"m1": 0})
    await ws_fabric._redraw_plan_pins(hass, mdl)
    ms.store.async_save.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_failure_never_reaches_the_caller():
    hass, ms, mdl = _setup({"m1": 1})
    mdl.async_rederive_map_fracs = AsyncMock(side_effect=RuntimeError("store busy"))
    await ws_fabric._redraw_plan_pins(hass, mdl)
    ms.store.async_save.assert_not_awaited()
    no_maps = MagicMock()
    no_maps.data = {DOMAIN: {}}
    await ws_fabric._redraw_plan_pins(no_maps, mdl)
