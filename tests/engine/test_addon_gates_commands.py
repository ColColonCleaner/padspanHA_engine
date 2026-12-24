# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Each paid feature asks for its own add-on: the gates of house3d_edit and house3d_clear (Advanced map creation, the
add-on maps, beside PadSpan Pro), on the engine's database.

The cases came from the legacy file tests/test_addon_gates.py, which gave the settings a licence key and called the
websocket handlers with a connection. The engine holds no key, so a case here gives the engine the bridge's answer for
that key in the input `features` (tests/engine/house3d_commands.py, ANSWERS). Each case keeps its legacy name, its
docstring and each assertion. The legacy case of the import preview's gate is in tests/engine/test_ws_house3d_import.py.

What stays in the legacy file: each gate of another feature, the panel's own gates, the settings payload, the gate of
reading a plan's stairs (ws_house3d_stairs.py), and the furniture from scans that the read house3d_get hands over.
"""
from __future__ import annotations

import pytest

from padspan_engine import commands
from padspan_engine import ws_house3d as W
from tests.engine.house3d_commands import CLEAR, _edit, _engine, _tier, database  # noqa: F401
from tests.engine.test_house3d_edit_commands import _DOOR
from tests.engine.test_house3d_pieces import _sofa


def _maps_house(database, tmp_path, who: str):
    engine = _engine(database, tmp_path)
    _tier(engine, who)
    return engine


@pytest.mark.parametrize("who", ["pro", "maps", "audio", "free"])
async def test_advanced_map_creation_saves_its_own_work_in_the_3d_house(database, tmp_path, who) -> None:
    """A maps buyer previews a scan into the 3D house, then saves it: its pieces (origin import or photo), openings
    and photo figures save; anything else in the 3D house stays Pro's (house3d_edit _maps_edit)."""
    engine = _maps_house(database, tmp_path, who)
    scan = await _edit(engine, pieces={"fur_00000001": _sofa(id="fur_00000001", origin="import")}, openings={"door_1a2b3c4d": dict(_DOOR)})
    ok = who in ("pro", "maps")
    assert ("error" not in scan) is ok, scan
    if ok:
        assert scan["data"]["pieces"]["fur_00000001"]["origin"] == "import"
    engine = _maps_house(database, tmp_path, who)
    built = await _edit(engine, pieces={"fur_00000002": _sofa(id="fur_00000002", origin="build")})
    assert ("error" not in built) is (who == "pro"), built
    engine = _maps_house(database, tmp_path, who)
    rooms = await _edit(engine, rooms={"Hall": {"floor": "#ffffff"}})
    assert (rooms.get("error") == W.OFF_CODE) is (who != "pro"), rooms


@pytest.mark.parametrize("who, furniture, whole", [("pro", True, True), ("maps", True, False), ("audio", False, False)])
async def test_removing_all_furniture_is_maps_too_the_whole_house_pro(database, tmp_path, who, furniture, whole) -> None:

    async def clear(only):
        engine = _maps_house(database, tmp_path, who)
        reply = await commands.run(engine, CLEAR, {"only": only} if only else {})
        return not (not reply.ok and reply.code == W.OFF_CODE)
    assert await clear("pieces") is furniture and await clear(None) is whole
