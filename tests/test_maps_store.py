"""Unit tests for custom_components.padspan_ha.maps_store.

The case of the upload command's refusals is in tests/engine/test_ws_maps_upload.py, because the command
maps_upload is the engine's.
"""

from __future__ import annotations

import base64
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

from custom_components.padspan_ha.maps_store import (
    MapsStore,
    _sha256,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_store(tmp_path: Path) -> MapsStore:
    """Create a MapsStore with a mock hass backed by *tmp_path*."""
    hass = MagicMock()
    hass.config.path = lambda *parts: str(tmp_path.joinpath(*parts))

    store = MapsStore.__new__(MapsStore)
    store.hass = hass
    store.store = AsyncMock()
    store.store.async_load = AsyncMock(return_value=None)
    store.store.async_save = AsyncMock()
    store.maps_dir = tmp_path / "pictures" / "maps"
    store.maps_dir.mkdir(parents=True, exist_ok=True)
    store.data = {"maps": []}
    return store


def _small_png_b64() -> str:
    """Return a small, valid-ish PNG payload encoded as base64."""
    # 1x1 transparent PNG (67 bytes)
    raw = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
        b"\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
        b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01"
        b"\r\n\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    return base64.b64encode(raw).decode()


# ---------------------------------------------------------------------------
# A field is changed only by a payload that STATES it
# ---------------------------------------------------------------------------
#
# `async_update_map` rebuilt six stack fields from the constants in its own
# signature every time it was handed a `stack` dict, so a caller sending one
# field snapped the other five back to a pristine placement. It is the
# identical "absent means delete" defect the σ rule fixed on `map_transforms`,
# on the sibling record.
#
# FOUR OF THE SIX WERE PLACEMENT and are gone with the second copy: x_offset,
# y_offset, scale and rotation said where the map sat, in world units, beside
# a metre record that said the same thing differently. What is left is the
# residue a placement cannot express — which storey, how tall, what it was
# aligned against, and the tie-in constraints — and the rule still governs it.

_PLACED = {"z_level": 2, "ceiling_height_m": 2.7, "ref_map_id": "m0",
           "tie_ins": [{"ref_map_id": "m0", "origin_x_m": 1.0, "origin_y_m": 2.0,
                        "scale_x_m": 20.0, "scale_y_m": 15.0,
                        "rotation_rad": 0.0, "shear_rad": 0.0}]}

_REBUILT_FROM_DEFAULTS = {"z_level": 0, "ceiling_height_m": 2.4}


def _placed_map(tmp_path: Path) -> MapsStore:
    store = _make_store(tmp_path)
    store.data = {"maps": [{
        "id": "m1", "name": "Ground", "floor_id": "main",
        "image": {"width": 1600, "height": 1200},
        "receivers": [], "notes": "", "calibration": {"mode": "none"},
        "room_bounds": {}, "stack": dict(_PLACED),
    }]}
    return store
