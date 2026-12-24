"""Unit tests for custom_components.padspan_ha.maps_store."""

from __future__ import annotations

import base64
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.padspan_ha.maps_store import (
    MAX_MAP_BYTES,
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


@pytest.mark.asyncio
@pytest.mark.parametrize("payload, extra, code", [
    ("", {}, "invalid_image"),                                   # the Upload tab: still refused
    ("A", {}, "invalid_image"),
    (base64.b64encode(b"<html>nope</html>").decode(), {}, "invalid_image"),
    ("A" * ((MAX_MAP_BYTES * 4) // 3 + 8), {}, "upload_too_large"),
    ("", {"allow_no_image": True}, None),                        # the backup restore
], ids=["empty", "bad-base64", "not-png", "too-large", "restore-no-image"])
async def test_the_upload_command_names_what_was_wrong(tmp_path: Path, payload, extra, code) -> None:
    from custom_components.padspan_ha.const import DATA_MAPS, DOMAIN
    from custom_components.padspan_ha.ws_maps import ws_maps_upload

    store = _make_store(tmp_path)
    hass = MagicMock()
    hass.data = {DOMAIN: {DATA_MAPS: store}}
    conn = MagicMock()
    await ws_maps_upload(hass, conn, {"id": 1, "type": "padspan_ha/maps_upload", "name": "Ground",
                                      "filename": "g.png", "mime": "image/png", "width": 800,
                                      "height": 600, "png_base64": payload, **extra})
    if code is None:
        conn.send_error.assert_not_called()
        assert conn.send_result.call_args[0][1]["map"]["image"]["missing"] is True
    else:
        assert conn.send_error.call_args[0][1] == code
        assert store.list_maps() == []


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
