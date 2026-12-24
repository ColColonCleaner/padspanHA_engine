# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The adaptive learning store's commands of the engine's side: the engine's part of the legacy module
`ws_adaptive.py`.

Each handler is the body of the legacy websocket handler of the same command (commands.py). The legacy file keeps
what the bridge needs: each command's schema and access rule.
"""

from __future__ import annotations

from typing import Any

from .command_registry import command
from .const import DATA_ADAPTIVE, DATA_LOCATION_TRUTH, DOMAIN
from .context import Engine
from .quiet_errors import note as _quiet_error


@command("padspan_ha/adaptive_status_get")
async def adaptive_status_get(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Return adaptive learning summary stats, and the rooms where the location checks hold it back."""
    ad = engine.data.get(DOMAIN, {}).get(DATA_ADAPTIVE)
    if ad:
        truth = engine.data.get(DOMAIN, {}).get(DATA_LOCATION_TRUTH)
        return {"adaptive": {**ad.summary(), "held_rooms": sorted(truth.wrong) if truth else []}}
    return {"adaptive": {}}


@command("padspan_ha/adaptive_fingerprints_get")
async def adaptive_fingerprints_get(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Return raw adaptive learning fingerprints for heatmap visualization.

    Returns per-room, per-scanner mean RSSI from confirmed observations.
    Format: { room_name: { scanner_source: { mean, var, n } } }
    """
    _empty = {"fingerprints": {}, "scanner_best": {}, "total_observations": 0}
    ad = engine.data.get(DOMAIN, {}).get(DATA_ADAPTIVE)
    if not (ad and ad.data):
        return _empty
    try:
        fps = ad.data.get("room_fingerprints", {})
        # Flatten to { room: { scanner: mean_rssi } } — only include
        # scanners with ≥5 observations for statistical confidence.
        simple: dict[str, dict[str, float]] = {}
        for room, scanners in fps.items():
            if not isinstance(scanners, dict):
                continue  # guard against corrupted persistent data
            simple[room] = {}
            for src, stats in scanners.items():
                if isinstance(stats, dict) and stats.get("n", 0) >= 5:
                    simple[room][src] = round(stats.get("mean", -100), 1)
        # Per-scanner best = strongest mean across all rooms (for heatmap scaling)
        scanner_best: dict[str, float] = {}
        for room, scanners in simple.items():
            for src, mean in scanners.items():
                if src not in scanner_best or mean > scanner_best[src]:
                    scanner_best[src] = mean
        return {
            "fingerprints": simple,
            "scanner_best": scanner_best,
            "total_observations": (ad.data.get("stats") or {}).get("total_observations", 0),
        }
    except Exception:
        _quiet_error("ws_adaptive:fingerprints_get")
        return _empty


@command("padspan_ha/adaptive_reset")
async def adaptive_reset(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Clear all adaptive learning data."""
    ad = engine.data.get(DOMAIN, {}).get(DATA_ADAPTIVE)
    if ad:
        await ad.async_reset()
    return {"ok": True}
