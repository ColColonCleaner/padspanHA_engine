"""The owner's add-on review, 2026-11-26.

- "Shades should go with doors and Windows": a room card's shades are everyone's, their own switch; and an
  opener (a door's or a gate's) is never one of them (tests/js/room_controls.mjs "parts").
- "Thermostats in climate and air quality": a room card's thermostats are the Climate & air quality add-on's.
- A house that had Audio on keeps its shades and thermostats: their switches start on there, once.
- "Yes, with the shapes": a light's size and angle come with Advanced smart lighting, not only the lighting tier.

The two cases of a light's size and angle run the command fabric_light_position_set, and they are in
tests/engine/test_ws_fabric_lights.py.
"""

from __future__ import annotations

import pytest

from custom_components.padspan_ha import licence
from tests.test_addon_gates import _addon_key
from tests.test_conversion import _load


@pytest.mark.parametrize("loaded, shades, thermostats", [
    ({"atlas_audio_enabled": True}, True, True),                          # had Audio: keeps them
    ({"atlas_audio_enabled": True, "atlas_shades_enabled": False}, False, True),   # chose since: kept as chosen
    ({"atlas_audio_enabled": False}, False, False),
    ({}, False, False),
])
@pytest.mark.asyncio
async def test_a_house_that_had_audio_keeps_its_shades_and_thermostats(loaded, shades, thermostats) -> None:
    _, data, _ = await _load(loaded)
    assert data["atlas_shades_enabled"] is shades and data["atlas_thermostats_enabled"] is thermostats


def test_a_restored_backup_that_had_audio_keeps_them_too() -> None:
    """ws_backup's restore hot-patches the settings without a load: the same stamp runs there."""
    from custom_components.padspan_ha.settings_store import room_parts_stamp
    data = {"atlas_audio_enabled": True}
    assert room_parts_stamp(data, data) is True
    assert data["atlas_shades_enabled"] is True and data["atlas_thermostats_enabled"] is True
    assert room_parts_stamp(data, data) is False                    # once: both are there now
    src = open("custom_components/padspan_ha/ws_backup.py", encoding="utf-8").read()
    assert "room_parts_stamp(data, data)" in src


@pytest.mark.asyncio
async def test_a_new_install_has_neither() -> None:
    _, data, _ = await _load(None)
    assert data["atlas_shades_enabled"] is False and data["atlas_thermostats_enabled"] is False


def test_forensics_is_part_of_presence_insights() -> None:
    """Never sold on its own; a key holding either has both, so a Forensics bought before the merge has Locate."""
    assert licence.ADDON_PART_OF == {"forensics": "insights"}
    assert not licence.addon_on_sale("forensics") and licence.addon_on_sale("insights")
    for held in ("forensics", "insights"):
        got = licence.addons_allowed(_addon_key(held), True)
        assert "forensics" in got and "insights" in got, held
    assert licence.addons_allowed(_addon_key("audio"), True) == ["audio"]
