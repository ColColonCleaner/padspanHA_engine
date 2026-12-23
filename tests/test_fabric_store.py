"""Unit tests for FabricStore — the independent room-geometry ground truth.

Covers the two (and only two) geometry writers, the committed-floor guards,
the one-time legacy import, and ModelStore's read-through. The invariant
under test throughout: after a floor is built, no map/transform state can
reach room geometry — only commit_floor (bootstrap/overwrite) and
correct_room may write.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.padspan_ha.fabric_store import FabricStore, _norm_geometry
from custom_components.padspan_ha.model_store import ModelStore


def _make_fabric(data: dict | None = None) -> FabricStore:
    fab = FabricStore.__new__(FabricStore)
    fab.hass = MagicMock()
    fab.store = AsyncMock()
    fab.store.async_save = AsyncMock()
    fab.data = data if data is not None else {"floors": {}, "history": []}
    return fab


def _make_model(transforms: dict | None = None) -> ModelStore:
    mdl = ModelStore.__new__(ModelStore)
    mdl.hass = MagicMock()
    mdl.store = AsyncMock()
    mdl.store.async_save = AsyncMock()
    mdl.data = {"map_transforms": transforms or {}}
    mdl.fabric = None
    return mdl


def _maps_store(maps: list[dict]):
    ms = MagicMock()
    ms.data = {"maps": maps}
    return ms


_SQUARE = {"type": "poly", "points_m": [[0, 0], [4, 0], [4, 3], [0, 3]]}


def test_the_finalize_floor_flag_has_no_writer_and_no_command() -> None:
    """T0389: the button, its command and the store's flag methods are gone."""
    from custom_components.padspan_ha import fabric_store, websocket, ws_fabric
    assert not hasattr(fabric_store.FabricStore, "async_set_floor_committed")
    assert not hasattr(fabric_store.FabricStore, "floor_committed")
    assert not hasattr(ws_fabric, "ws_fabric_floor_finalize")
    assert "fabric_floor_finalize" not in Path(websocket.__file__).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Pass 2: spatial ground truth (scanners / beacons / barriers)
# ---------------------------------------------------------------------------


def _spatial_fabric() -> FabricStore:
    return _make_fabric({
        "floors": {}, "scanner_positions_m": {}, "beacon_positions_m": {},
        "rf_barriers_m": [], "light_positions_m": {}, "history": [],
    })


def test_no_implicit_spatial_write_path_survives() -> None:
    """The invariant this pass buys: nothing writes spatial fabric except a
    placement. async_sync_spatial_from_map was the one exception and is gone;
    this fails loudly if anything reintroduces it."""
    from pathlib import Path

    from custom_components.padspan_ha.model_store import ModelStore

    assert not hasattr(ModelStore, "async_sync_spatial_from_map")
    src = Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha"
    for name in ("websocket.py", "ws_fabric.py", "ws_maps.py", "model_store.py", "__init__.py"):
        text = (src / name).read_text(encoding="utf-8")
        assert "async_sync_spatial_from_map(" not in text, name


def test_nothing_converts_photo_coordinates_into_data() -> None:
    """The invariant, checked structurally so it cannot quietly come back.

    Every write path that turned a photo coordinate into a stored one has
    been deleted. The single surviving conversion is the one-shot upgrade
    migration, and it is allowed to exist precisely because it runs once.
    """
    from pathlib import Path

    from custom_components.padspan_ha.model_store import ModelStore

    for gone in ("async_sync_spatial_from_map", "async_batch_save_spatial",
                 "async_migrate_from_maps"):
        assert not hasattr(ModelStore, gone), gone

    src = Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha"
    # ws_maps.py joined the list when `maps_delete_migrate` stopped going
    # through world space. Moving a room from a deleted photo onto a surviving
    # one is a conversion BETWEEN two pictures, and the only honest bridge is
    # the metres both of them are placed in — the two static helpers it used
    # instead were a fourth copy of the renderer's affine.
    # ws_house3d_stairs.py (0.38.188): stairs the AI Task found on a plan come
    # back as a first guess in metres through the plan's own placement, never
    # stored by it: the Furnish tab adds them unsaved, and Save keeps metres.
    # plan_ai.py (2026-11, experimental): the same conversion for the plan
    # AI's finds and a plan's corners; its store holds metres, and no view
    # reads a placement.
    # ws_house3d_import.py (2026-11-16): a scanned plan's furniture (scan_pieces) is worked out at each READ from where
    # the plan stands, as a guide to draw, and stored nowhere by it: Furnish's "Place the scan's guess" adds pieces
    # unsaved, as the stairs' guess does, and Save keeps metres.
    allowed = {"migrations.py", "model_store.py", "fabric_truth.py",
               "calibration_store.py", "ws_maps.py", "ws_house3d_stairs.py", "plan_ai.py", "ws_house3d_import.py"}
    for path in src.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        if path.name not in allowed:
            assert "map_frac_to_metres" not in text, f"{path.name} converts photo coords"

    # The forest answers in metres; the fraction fallback is gone.
    rf = (src / "random_forest.py").read_text(encoding="utf-8")
    assert 'p["x_frac"]' not in rf and "use_metres: bool" not in rf


@pytest.mark.asyncio
async def test_deleting_an_area_forgets_its_room_colour_and_floor() -> None:
    """async_update merges room_meta, so the delete handler's 'room_meta
    without this room' removed nothing: an area recreated with the same name
    got its old colour and floor back."""
    from unittest.mock import AsyncMock, MagicMock
    from custom_components.padspan_ha import ws_follow
    from custom_components.padspan_ha.const import DATA_MODEL, DOMAIN
    mdl = _make_model({})
    mdl.data["room_meta"] = {"Den": {"floor_id": "up", "color": "#123456"}, "Hall": {"floor_id": "main", "color": "#654321"}}
    area = MagicMock(); area.name = "Den"
    ar = MagicMock(); ar.async_get_area.return_value = area
    hass = MagicMock(); hass.data = {DOMAIN: {DATA_MODEL: mdl}}
    orig = getattr(ws_follow.area_registry, "async_get", None)
    ws_follow.area_registry.async_get = lambda h: ar
    try:
        await ws_follow.ws_area_delete(hass, MagicMock(), {"id": 1, "area_id": "den"})
    finally:
        if orig is not None:
            ws_follow.area_registry.async_get = orig
    assert list(mdl.room_meta()) == ["Hall"]
