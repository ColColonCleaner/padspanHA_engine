# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The furniture library's part of the 3D file, through house3d_clear on the engine's database.

The case came from the legacy file tests/test_house3d_library.py, which called the websocket handler with a
connection, a stand-in for Home Assistant's store and a stand-in for the legacy `_auto_backup`. The case here keeps its
legacy name and each assertion. The owner token is a made-up text.

What stays in the legacy file: the library's own commands, its server, a restore and a factory reset of the bridge.
tests/engine/test_ws_house3d.py holds that the answer of house3d_edit never carries an owner token.
"""
from __future__ import annotations

from tests.engine.house3d_commands import BACKUP_ID, _clear, _engine, _seed, _stored, database  # noqa: F401

_TERMS_VERSION = 1      # the legacy house3d_library.TERMS_VERSION, which the engine's module does not hold
_SHARED = {"prefix": "abcdef", "submissions": {"sub_abcdef0000000001": {
    "owner_token": "example-owner-token", "library_id": "lib_000000000001",
    "shared_at": "2026-10-04T12:00:00+00:00", "kind": "sofa"}}}
_PIECE = {"id": "fur_00000001", "recipe": {"kind": "sofa", "params": {}, "colors": [], "width_m": 2.0, "depth_m": 0.9,
                                           "height_m": 0.8}, "floor_id": "main", "x_m": 1.0, "y_m": 1.0}


async def _live_shared(engine, *, pieces: bool = True) -> None:
    h3 = {"schema": 1, "pieces": {"fur_00000001": dict(_PIECE)} if pieces else {}, "lights": {}, "openings": {},
          "devices": {}, "figures": {}, "library": {"terms_version": _TERMS_VERSION, **_SHARED, "pending_shares": [
              {"submission_id": "sub_abcdef0000000001", "recipe": {"kind": "sofa"}, "queued_at": "2026-10-04"}]}}
    await _seed(engine, h3)


async def test_remove_everything_keeps_what_this_house_shared(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    await _live_shared(engine)
    assert await _clear(engine) == {"cleared": True, "backup_id": BACKUP_ID}
    saved = await _stored(engine)
    assert saved["pieces"] == {} and saved["library"] == {**_SHARED, "pending_shares": []}, (
        "the furniture goes; the shared pieces' tokens stay; nothing waits to be sent")
