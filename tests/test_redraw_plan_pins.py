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

import inspect
import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.padspan_ha import ws_fabric
from custom_components.padspan_ha.const import DATA_MAPS, DOMAIN

_MAPS_JS = (Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha" / "www" / "padspan-ha"
            / "views" / "maps.js")


def _setup(counts):
    ms = MagicMock()
    ms.data = {"maps": [{"id": "m1"}, {"id": "m2"}, {"id": "m3"}, "not a map"]}
    ms.store.async_save = AsyncMock()
    mdl = MagicMock()
    mdl.map_transform = lambda mid: {"scale_x_m": 1} if mid in counts else None
    mdl.async_rederive_map_fracs = AsyncMock(side_effect=lambda mid, m: counts[mid])
    hass = MagicMock()
    hass.data = {DOMAIN: {DATA_MAPS: ms}}
    return hass, ms, mdl


def test_both_writers_of_receiver_metres_redraw_the_plans():
    for fn in (ws_fabric.ws_fabric_scanner_position_set, ws_fabric.ws_receivers_to_rooms):
        assert "await _redraw_plan_pins(hass, mdl)" in inspect.getsource(fn), fn.__name__


def test_the_plans_are_redrawn_at_each_start():
    import custom_components.padspan_ha as pkg
    src = inspect.getsource(pkg)
    at = src.index("from .ws_fabric import _redraw_plan_pins")
    assert "await _redraw_plan_pins(hass, hass.data.get(DOMAIN, {}).get(DATA_MODEL))" in src[at: at + 300]


def test_layout_reloads_the_plans_after_moving_a_receiver_and_edit_takes_unmoved_pins():
    src = _MAPS_JS.read_text(encoding="utf-8")
    assert "if (movedScanners.length) { try { await ctx.actions.mapsRefreshQuiet(); }" in src
    assert "_pinKey(ctx.state.maps._draftReceivers) === ctx.state.maps._draftRxBase" in src


def test_layout_hides_no_pin_before_the_first_live_snapshot():
    """After a restart, Layout drew '8 pins with only an address are not drawn' until the live snapshot came."""
    src = _MAPS_JS.read_text(encoding="utf-8")
    assert "const hiddenRx = new Set(!_liveRadios ? [] :" in src
    assert "if (o === undefined) return false;" in src


def test_edit_locks_a_pin_that_has_metres():
    # The rule, run in node (tests/js/maps_exports.mjs, Projects T0389): a receiver whose source or id has metres.
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    res = subprocess.run([node, str(Path(__file__).resolve().parent / "js" / "maps_exports.mjs"),
                          str(_MAPS_JS.parent.parent).replace("\\", "/")], capture_output=True, text=True,
                         encoding="utf-8", timeout=120)
    lines = [ln for ln in res.stdout.strip().splitlines() if ln.startswith("{")]
    assert lines, res.stderr[-2000:]
    out = json.loads(lines[-1])
    rx = {k: v for k, v in out["cases"].items() if k.startswith("rx:")}
    assert len(rx) == 4 and all(v == "ok" for v in rx.values()), rx
    # The wiring: Edit's drag is enabled only for a pin without metres.
    src = _MAPS_JS.read_text(encoding="utf-8")
    assert '()=>ctx.state.maps._mode==="receivers" && !_locked' in src
    assert 'const _locked = _rxPlacedInMetres(ctx, r);' in src
