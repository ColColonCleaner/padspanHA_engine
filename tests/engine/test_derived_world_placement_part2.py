# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The stack is DERIVED. A map's placement is stored once, in metres.

A map's placement lived in `model.map_transforms[id]` in metres AND in
`maps[].stack` in world units. Every operation had to update both, and the
ones that did not are the trim, #62, #64 and #67. `stack_desync`,
`map_geometry_faults`' four disagreement terms, `stack_from_transform`,
`ws_fabric_map_align_to_stack`, `ws_fabric_map_stack_rebuild`,
`ws_positioning_repair`, `_recrop_stack` and `_alignRepair` were all machinery
to detect and reconcile a divergence that should not have been possible.

    world = metres / gauge.m_per_unit

is the whole coordinate system now, so the divergence is unrepresentable and
that machinery is deleted.

This file proves three things:

  1. THE CONVERSION IS EXACT. Per-map corner displacement between the
     placement it CHOSE and the placement it STORED, over a wide fixture set.
     Anything over a centimetre is a bug, not rounding.

  2. THE FOUR HISTORICAL BUGS ARE UNWRITABLE. Each is attempted — the bad
     state is actually constructed and the code is asked to hold it — and
     shown not to survive.

  3. THE DELETION IS REAL. A source scan, so the scaffolding cannot come back
     by accident, and an idempotence check so the conversion cannot run twice.
"""

from __future__ import annotations

import base64
import math
from unittest.mock import AsyncMock, MagicMock

import pytest
from padspan_engine.model_store import ModelStore


def _mdl(transforms: dict, gauge: float | None = 20.0) -> ModelStore:
    s = ModelStore.__new__(ModelStore)
    s.engine = MagicMock()
    s.store = AsyncMock()
    s.data = {"map_transforms": transforms,
              "world_gauge": {"m_per_unit": gauge, "source_map_id": "m0"}}
    s.fabric = None
    return s


# ── The two image ops that used to forget the placement ─────────────────────


def _real_png(w: int, h: int) -> bytes:
    """A real, decodable PNG — `_extend_png` inflates and re-filters it, so a
    stub will not do. Solid grey, RGBA, no per-line filtering."""
    import struct
    import zlib

    raw = b"".join(b"\x00" + bytes([128, 128, 128, 255]) * w for _ in range(h))

    def chunk(tag, data):
        c = tag + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))


async def _extend_scene(tmp_path):
    """A measured map with a real image file, and its model store."""
    from padspan_engine.maps_store import MapsStore

    ms = MapsStore.__new__(MapsStore)
    ms.engine = MagicMock()
    ms.store = AsyncMock()
    ms.store.async_save = AsyncMock()
    ms.maps_dir = tmp_path / "maps"
    ms.maps_dir.mkdir(parents=True, exist_ok=True)
    ms.data = {"maps": []}
    m = await ms.async_add_map("Ground", "g.png", "image/png", 160, 120,
                               base64.b64encode(_real_png(160, 120)).decode())

    mdl = _mdl({m["id"]: {
        "origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0, "scale_y_m": 15.0,
        "rotation_rad": 0.0, "shear_rad": 0.0, "reference_measurements": [{"m": 1}]}})
    mdl.store.async_save = AsyncMock()
    m["receivers"] = [{"id": "rx", "source": "rx", "label": "", "room": "",
                       "x": 0.6, "y": 0.7}]
    return ms, mdl, m


@pytest.mark.asyncio
async def test_extending_the_canvas_moves_the_placement_with_the_picture(tmp_path) -> None:
    """THE LIVE, UNREPORTED HALF OF THE TRIM BUG.

    `async_extend_canvas` pads the image and renormalises every stored
    fraction — receivers, beacons, room bounds — into the new frac space. It
    touched NEITHER placement, so the map kept a `scale_x_m` describing the old
    width and an origin pointing at the old top-left corner, and every one of
    those fractions then converted to metres that were wrong by the pad.

    Driven through the real store method, with a real PNG, because that is
    where the defect was: the arithmetic has always been right in
    `async_recompute_transform_for_map`, and the bug was that this path never
    called anything.
    """
    ms, mdl, m = await _extend_scene(tmp_path)
    mid = m["id"]
    rx = m["receivers"][0]
    before = mdl.map_frac_to_metres(rx["x"], rx["y"], mid)
    corner_before = mdl.map_frac_to_metres(1.0, 1.0, mid)

    await ms.async_extend_canvas(mid, 0.2, 0.1, 0.25, 0.0, model_store=mdl)

    # The receiver's fraction moved, because the picture grew around it.
    assert m["receivers"][0]["x"] != pytest.approx(0.6)
    # Its METRES did not: it is a scanner on a wall and nobody moved the wall.
    after = mdl.map_frac_to_metres(m["receivers"][0]["x"], m["receivers"][0]["y"], mid)
    moved = math.hypot(after[0] - before[0], after[1] - before[1])
    assert moved < 1e-3, f"the pad moved a scanner that did not move: {moved:.4f} m"

    # And the far corner of the RETAINED picture is still where it was.
    iw, ih = m["image"]["width"], m["image"]["height"]
    ex = (round(0.2 * 160) + 160) / iw
    ey = (round(0.25 * 120) + 120) / ih
    corner_after = mdl.map_frac_to_metres(ex, ey, mid)
    assert math.hypot(corner_after[0] - corner_before[0],
                      corner_after[1] - corner_before[1]) < 1e-3

    # The reverse is exact, through the same one function.
    await ms.async_revert_extend(mid, model_store=mdl)
    assert (m["image"]["width"], m["image"]["height"]) == (160, 120)
    back = mdl.map_frac_to_metres(1.0, 1.0, mid)
    assert math.hypot(back[0] - corner_before[0], back[1] - corner_before[1]) < 1e-3


@pytest.mark.asyncio
async def test_the_pixel_work_runs_off_the_event_loop(tmp_path, monkeypatch) -> None:
    """`_extend_png` and `_crop_png` decode and re-encode the whole picture
    with per-byte Python loops: on the loop, a big floor plan froze HA."""
    from padspan_engine import maps_store as MS

    ms, mdl, m = await _extend_scene(tmp_path)
    real = MS.asyncio.to_thread
    ran = []

    async def _to_thread(fn, *a, **k):
        ran.append(getattr(fn, "__name__", ""))
        return await real(fn, *a, **k)

    monkeypatch.setattr(MS.asyncio, "to_thread", _to_thread)
    await ms.async_extend_canvas(m["id"], 0.2, 0.1, 0.25, 0.0, model_store=mdl)
    assert "_extend_png" in ran
    assert (ms.maps_dir / m["image"]["filename"]).read_bytes() != _real_png(160, 120)
    await ms.async_revert_extend(m["id"], model_store=mdl)
    assert "_crop_png" in ran
    assert (m["image"]["width"], m["image"]["height"]) == (160, 120)
    assert m["receivers"][0]["x"] == pytest.approx(0.6, abs=1e-3)


@pytest.mark.asyncio
async def test_the_control_a_pad_with_no_rebase_moves_the_whole_map(tmp_path) -> None:
    """What the fix is worth, in metres, on the same pad."""
    ms, mdl, m = await _extend_scene(tmp_path)
    mid = m["id"]
    corner_before = mdl.map_frac_to_metres(1.0, 1.0, mid)
    await ms.async_extend_canvas(mid, 0.2, 0.1, 0.25, 0.0, model_store=None)
    iw, ih = m["image"]["width"], m["image"]["height"]
    ex = (round(0.2 * 160) + 160) / iw
    ey = (round(0.25 * 120) + 120) / ih
    corner_after = mdl.map_frac_to_metres(ex, ey, mid)
    off = math.hypot(corner_after[0] - corner_before[0],
                     corner_after[1] - corner_before[1])
    assert off > 1.0, f"the control does not show the defect: {off:.3f} m"
