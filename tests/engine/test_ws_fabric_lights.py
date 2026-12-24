# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Light placements are fabric, in metres, and their licence gates: the commands fabric_light_position_set and
fabric_light_remove in the engine (ws_fabric.py).

The cases came from the legacy files tests/test_fabric_lights.py, tests/test_free_basics.py,
tests/test_addon_split_20261126.py and tests/test_r1_licence.py. A case here runs on the engine's database, with the
stores that the engine's start makes (ws_fabric_commands.py). A legacy case that put a record straight into a fake
fabric store's data makes it here with the model store's own writer, `async_set_light_position_m`. A legacy key is
the bridge's licence answer for it, and the free basics' moment is the engine's licence clock.

Held with the bridge, in the legacy files: the schemas, the access rules, the settings payload, the panel's words and
the gates of the other features of the free basics.
"""
from __future__ import annotations

import pytest

from padspan_engine import licence
from padspan_engine.const import FREE_BASICS_FROM_TS

from tests.engine.ws_fabric_commands import LIGHT_HEIGHT, LIGHT_REMOVE, LIGHT_SET, call, house, model, opened, tier  # noqa: F401


@pytest.fixture
def free_basics(monkeypatch):
    """The licence clock at the moment of the free basics, as the legacy fixture of the same name set it."""
    monkeypatch.setattr(licence, "_clock", lambda: float(FREE_BASICS_FROM_TS))


async def _place(engine, who: str, **msg) -> dict:
    """fabric_light_position_set at the tier of the key `who`, on the floor "main" unless the message names one."""
    tier(engine, who)
    return await call(engine, LIGHT_SET, **{"floor_id": "main", **msg})


# ═══ tests/test_fabric_lights.py ═════════════════════════════════════════════

async def test_a_light_is_placed_in_metres_with_no_map_involved(house) -> None:
    await call(house, LIGHT_SET, entity_id="light.kitchen", x_m=4.5, y_m=-2.25, floor_id="main", color="#ff0000",
               shape="bar", width_cm=90, margin_cm=33)
    entry = model(house).light_positions_m()["light.kitchen"]
    assert (entry["x_m"], entry["y_m"]) == (4.5, -2.25)
    assert entry["floor_id"] == "main"
    assert entry["color"] == "#ff0000" and entry["shape"] == "bar"
    assert entry["margin_cm"] == 33.0
    assert "map_id" not in entry and "x" not in entry


async def test_a_fresh_drop_keeps_the_default_size_and_inset(house) -> None:
    """The map sends width/height 0 for the default marker and no margin for
    the scale-aware inset; stored, they came back as a 1 cm fixture (drawn at
    half size) and a 0 cm inset (right on the wall line)."""
    await call(house, LIGHT_SET, entity_id="light.kitchen", x_m=1.0, y_m=2.0, floor_id="main", color="#fbbf24",
               rotation=0, width_cm=0, height_cm=0)
    entry = model(house).light_positions_m()["light.kitchen"]
    assert "width_cm" not in entry and "height_cm" not in entry and "margin_cm" not in entry
    await call(house, LIGHT_SET, entity_id="light.kitchen", x_m=1.0, y_m=2.0, margin_cm=0)
    assert model(house).light_positions_m()["light.kitchen"]["margin_cm"] == 0.0


async def test_only_light_entities_are_accepted(house) -> None:
    got = await call(house, LIGHT_SET, entity_id="switch.kettle", x_m=1.0, y_m=1.0)
    assert got["error"] == "invalid"
    assert model(house).light_positions_m() == {}


async def test_removing_a_light_returns_it_to_auto_clustering(house) -> None:
    await model(house).async_set_light_position_m("light.kitchen", 1.0, 2.0, "main")
    await call(house, LIGHT_REMOVE, entity_id="light.kitchen")
    assert model(house).light_positions_m() == {}


async def test_a_floor_with_no_photo_can_still_hold_lights(house) -> None:
    """The whole point: no map, no transform, still placeable."""
    await call(house, LIGHT_SET, entity_id="light.shed", x_m=30.0, y_m=51.0, floor_id="__outside__")
    assert model(house).light_positions_m()["light.shed"]["y_m"] == 51.0


async def test_light_placement_is_pro_editing_on_the_metre_path(house) -> None:
    """The gate used to sit on the per-photo light list in maps_update, which
    the UI stopped writing when lights moved to metres, so the licence
    guarded a path nothing used while the live one was open."""
    got = await _place(house, "free", entity_id="light.kitchen", x_m=1.0, y_m=2.0)
    assert got["error"] == "pro_required"
    assert model(house).light_positions_m() == {}
    got = await call(house, LIGHT_REMOVE, entity_id="light.kitchen")
    assert got["error"] == "pro_required"


async def test_fans_and_motion_sensors_are_placeable_like_a_light(house) -> None:
    """Fans, motion sensors and temperature sensors join the map just like a
    light, through the same command into the same store. Anything else is
    still refused."""
    for eid in ("fan.ceiling", "binary_sensor.hall_motion", "sensor.hall_temperature"):
        await call(house, LIGHT_SET, entity_id=eid, x_m=1.5, y_m=2.5, floor_id="main")
        assert model(house).light_positions_m()[eid]["x_m"] == 1.5, eid
    got = await call(house, LIGHT_SET, entity_id="switch.kettle", x_m=1.0, y_m=1.0)
    assert "error" in got
    assert "switch.kettle" not in model(house).light_positions_m()


# ═══ tests/test_free_basics.py ═══════════════════════════════════════════════

async def test_off_a_free_install_still_cannot_place_or_unplace(house) -> None:
    got = await _place(house, "free", entity_id="light.kitchen", x_m=1.0, y_m=2.0)
    assert got["error"] == "pro_required"
    assert model(house).light_positions_m() == {}
    for name, msg in ((LIGHT_REMOVE, {"entity_id": "light.kitchen"}),
                      (LIGHT_HEIGHT, {"entity_id": "light.kitchen", "z_m": 2.0})):
        assert (await call(house, name, **msg))["error"] == "pro_required"


async def test_on_a_free_install_places_and_keeps_the_stored_looks(house, free_basics) -> None:
    # A record from a lapsed key: shaped, sized and turned.
    await _place(house, "pro", entity_id="light.strip", x_m=1.0, y_m=1.0, color="#ff0000",
                 shape="bar", width_cm=240, height_cm=5, rotation=30, label="Valance")
    before = dict(model(house).light_positions_m()["light.strip"])
    got = await _place(house, "free", entity_id="light.strip", x_m=3.0, y_m=2.5,
                       shape="circle", rotation=90, width_cm=10, color="#00ff00", label="Other")
    assert "error" not in got
    after = model(house).light_positions_m()["light.strip"]
    assert (after["x_m"], after["y_m"]) == (3.0, 2.5)
    for k in ("color", "shape", "width_cm", "height_cm", "rotation", "label"):
        assert after.get(k) == before.get(k), k
    # A device never placed gets a place and the default looks, whatever was sent.
    await _place(house, "free", entity_id="binary_sensor.hall_motion", x_m=0.5, y_m=0.5, shape="bar", width_cm=90)
    await _place(house, "pro", entity_id="binary_sensor.plain", x_m=0.5, y_m=0.5)
    placed = model(house).light_positions_m()
    assert placed["binary_sensor.hall_motion"] == placed["binary_sensor.plain"]


async def test_on_a_free_install_can_unplace_and_set_a_height(house, free_basics) -> None:
    await _place(house, "free", entity_id="light.kitchen", x_m=1.0, y_m=2.0)
    assert "error" not in await call(house, LIGHT_HEIGHT, entity_id="light.kitchen", z_m=2.4)
    assert "error" not in await call(house, LIGHT_REMOVE, entity_id="light.kitchen")
    assert model(house).light_positions_m() == {}


async def test_on_a_paid_install_still_sets_the_looks(house, free_basics) -> None:
    await _place(house, "pro", entity_id="light.kitchen", x_m=1.0, y_m=2.0, shape="bar", width_cm=90)
    entry = model(house).light_positions_m()["light.kitchen"]
    assert entry["shape"] == "bar" and entry["width_cm"] == 90.0


# ═══ tests/test_addon_split_20261126.py ══════════════════════════════════════

async def test_advanced_smart_lighting_sets_a_lights_size_and_angle(house, free_basics) -> None:
    got = await _place(house, "lighting", entity_id="light.island", x_m=1.0, y_m=2.0,
                       width_cm=120, height_cm=30, rotation=45, color="#ff0000", label="Island")
    assert "error" not in got
    e = model(house).light_positions_m()["light.island"]
    assert (e["width_cm"], e["height_cm"], e["rotation"]) == (120.0, 30.0, 45.0)
    # Its colour and label stay the lighting tier's: none set from the add-on.
    assert not e.get("label") and e.get("color") != "#ff0000"


async def test_another_add_on_places_but_keeps_the_stored_size(house, free_basics) -> None:
    assert "error" not in await _place(house, "lighting", entity_id="light.island", x_m=1.0, y_m=2.0, width_cm=120,
                                       rotation=45)
    assert "error" not in await _place(house, "audio", entity_id="light.island", x_m=3.0, y_m=4.0, width_cm=10,
                                       rotation=0)
    e = model(house).light_positions_m()["light.island"]
    assert (e["x_m"], e["y_m"], e["width_cm"], e["rotation"]) == (3.0, 4.0, 120.0, 45.0)


# ═══ tests/test_r1_licence.py, the case of the gate "fabric" ═════════════════

async def test_the_key_refusals_name_pro_on_a_day_of_the_beta(house) -> None:
    """The legacy case set Python's clock to a day of the beta. The licence reads its own clock (licence._clock),
    which the legacy suite and the engine's conftest fix before the free basics, so the gate is the same here."""
    got = await _place(house, "free", entity_id="light.kitchen", x_m=1.0, y_m=2.0)
    assert (got["error"], got["message"]) == ("pro_required", "Light placement needs PadSpan Pro. Enter a key in "
                                              "Settings → Features → PadSpan licence, or get one at "
                                              "https://padspan.traks.ca/#pro")
