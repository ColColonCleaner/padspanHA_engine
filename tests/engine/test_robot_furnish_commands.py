# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A piece that the robot vacuum's map brought into Furnish, saved by house3d_edit on the engine's database.

The case came from the legacy file tests/test_robot_furnish.py, which gave the settings a licence key, turned the
Robot Vacuum Import on, gave the vacuum store a furnished map and called the websocket handler with a connection. The
command reads none of the vacuum's state: its rule is the gate of PadSpan Pro and of Advanced map creation's own work
(an "import" piece, ws_house3d._maps_edit). So the case here gives the engine the bridge's answer for the legacy key in
the input `features` (tests/engine/house3d_commands.py, ANSWERS), and keeps its legacy name and each assertion.

What stays in the legacy file: each case of the robot vacuum's own rules, and the robot's furniture that the read
house3d_get hands over.
"""
from __future__ import annotations

import pytest

from tests.engine.house3d_commands import _edit, _engine, _tier, database  # noqa: F401
from tests.engine.test_house3d_pieces import _sofa


def _vacuum_house(database, tmp_path, who: str):
    engine = _engine(database, tmp_path, vacuum_import_enabled=True)
    _tier(engine, who)
    return engine


# Furnish is Pro's, so a robot piece saves as any piece does: with Pro, or as Advanced map creation's own work (an
# "import" piece, _maps_edit). The Robot vacuum add-on alone has no save of its own (it has no Furnish yet).
@pytest.mark.parametrize("who, saves", [("pro", True), ("vacuum", False), ("maps", True), ("free", False)])
async def test_a_robot_piece_saves_as_any_piece_does(database, tmp_path, who, saves) -> None:
    engine = _vacuum_house(database, tmp_path, who)
    got = await _edit(engine, pieces={"fur_00000001": _sofa(id="fur_00000001", origin="import", source="robot")})
    assert ("error" not in got) is saves, got
    if saves:
        assert got["data"]["pieces"]["fur_00000001"]["source"] == "robot", "the extra key is kept (no new origin)"
    engine = _vacuum_house(database, tmp_path, who)
    built = await _edit(engine, pieces={"fur_00000002": _sofa(id="fur_00000002", origin="build")})
    assert ("error" not in built) is (who == "pro"), built
