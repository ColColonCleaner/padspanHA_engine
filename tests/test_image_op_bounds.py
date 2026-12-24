# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Image-anchored data follows its image. Unconditionally.

A map carries two kinds of fractional data. `room_bounds` — the hand trace
OF the picture — has no truth but "these fractions of this image": when the
image moves, the trace must move with it, in the same call, no flag.
Receivers and beacons are fabric-anchored: their truth is metres, their
fractions a rendering, and `skip_frac_renorm` exists so a metre-model
caller can re-derive them instead.

For months `skip_frac_renorm` covered the trace too. Every measured map
trimmed in that window kept pre-trim traces that no code path could ever
correct — `async_rederive_map_fracs` refuses room_bounds (correctly; the
f3466fc incident is what re-deriving it looked like), so the skip left the
trace orphaned in an image space that no longer existed. That is how
rjbutler's basement and upstairs previews (issue #62, third act) came to
draw every room at ~55% of the photo's width: stale full-image fractions
on a cropped image.

These tests pin the repaired contract, per data kind and per operation.
"""

from __future__ import annotations

import base64
import math
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.padspan_ha import fabric_truth
from custom_components.padspan_ha.maps_store import MapsStore


def _store(tmp_path, *, width=1000, height=800) -> tuple[MapsStore, dict]:
    ms = MapsStore.__new__(MapsStore)
    ms.hass = MagicMock()
    ms.store = AsyncMock()
    ms.maps_dir = tmp_path
    (tmp_path / "m1.png").write_bytes(b"old")
    m = {
        "id": "m1", "floor_id": "main", "name": "Main Floor",
        "image": {"filename": "m1.png", "width": width, "height": height},
        "receivers": [{"id": "rx1", "source": "rx1", "x": 0.8, "y": 0.6}],
        "beacons": [{"key": "b1", "x": 0.7, "y": 0.5}],
        "room_bounds": {
            "kitchen": {"type": "poly", "points": [[0.1, 0.1], [0.5, 0.1], [0.5, 0.5], [0.1, 0.5]]},
            "nook": {"type": "circle", "cx": 0.8, "cy": 0.8, "r": 0.1},
        },
    }
    ms.data = {"maps": [m]}
    return ms, m


# The bytes are never decoded; only a PNG's signature is checked before they are written.
_PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"new-image-bytes").decode()
_CROP = {"fx0": 0.0, "fy0": 0.0, "fx1": 0.55, "fy1": 1.0}  # a right-side trim


# ── Cross-map migration: the same discipline between two images ──────────────

@pytest.mark.asyncio
async def test_migrating_a_circle_scales_its_radius_from_source_values(tmp_path) -> None:
    """The radius probe reads the SOURCE record. It used to read the centre
    AFTER it had been overwritten with the target-space value, so it
    transformed (target_cx + r, target_cy) as if that were a source point —
    a wrong radius whenever the two placements differ at all, which is the
    whole reason a migration runs. Source 10 m wide, target 20 m wide: a
    0.12 circle must land at 0.06, not 0.141."""
    from custom_components.padspan_ha.model_store import ModelStore
    from custom_components.padspan_ha.ws_maps import ws_maps_delete_migrate
    from custom_components.padspan_ha.const import DOMAIN, DATA_MAPS, DATA_MODEL

    ms = MapsStore.__new__(MapsStore)
    ms.hass = MagicMock(); ms.store = AsyncMock(); ms.maps_dir = tmp_path
    src = {"id": "s1", "floor_id": "main", "name": "Src",
           "image": {"filename": "s1.png", "width": 500, "height": 400},
           "receivers": [], "beacons": [],
           "room_bounds": {"den": {"type": "circle", "cx": 0.5, "cy": 0.5, "r": 0.12}},
           "stack": {"z_level": 0}}
    tgt = {"id": "t1", "floor_id": "main", "name": "Tgt",
           "image": {"filename": "t1.png", "width": 1000, "height": 800},
           "receivers": [], "beacons": [], "room_bounds": {},
           "stack": {"z_level": 0}}
    ms.data = {"maps": [src, tgt]}
    ms.async_delete_map = AsyncMock(return_value=True)

    mdl = ModelStore.__new__(ModelStore)
    mdl.hass = MagicMock(); mdl.store = AsyncMock(); mdl.fabric = None
    mdl.data = {"map_transforms": {
        "s1": {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0,
               "scale_y_m": 8.0, "rotation_rad": 0.0, "shear_rad": 0.0},
        "t1": {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
               "scale_y_m": 16.0, "rotation_rad": 0.0, "shear_rad": 0.0},
    }}

    hass = MagicMock()
    hass.data = {DOMAIN: {DATA_MAPS: ms, DATA_MODEL: mdl}}
    conn = MagicMock()
    await ws_maps_delete_migrate(hass, conn, {"id": 1, "map_id": "s1", "target_map_id": "t1"})

    assert conn.send_result.called, getattr(conn.send_error, "call_args", None)
    moved = tgt["room_bounds"]["den"]
    assert moved["cx"] == pytest.approx(0.25, abs=1e-6)
    assert moved["cy"] == pytest.approx(0.25, abs=1e-6)
    assert moved["r"] == pytest.approx(0.06, abs=1e-6), "radius must scale from SOURCE values"
