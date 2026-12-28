# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A new plan from a picture: the command maps_upload in the engine (ws_maps.py).

The first case came from the legacy file tests/test_maps_store.py. The legacy case gave a maps store with a mocked
store and a mocked Home Assistant to the websocket handler. Its port runs the command on the engine's real maps store,
which writes the picture into the engine's data folder.

The other cases are new, and each docstring says so. The case of the kind "sketch" holds the assertions on maps_upload
of the legacy case tests/test_scale_nudge.py::test_a_sketch_gets_each_direction_its_own_scale_a_proper_plan_never,
whose other assertions are in tests/engine/test_ws_maps_scale_measure.py. Its picture is the same blank plan.
"""
from __future__ import annotations

import base64

import pytest

from padspan_engine import commands
from padspan_engine.maps_store import MAX_MAP_BYTES, blank_plan_png

from tests.engine.ws_maps_commands import PNG_1PX, UPLOAD, house, maps, opened  # noqa: F401

_UP = {"name": "Ground", "filename": "g.png", "mime": "image/png", "width": 800, "height": 600}


@pytest.mark.parametrize("payload, extra, code", [
    ("", {}, "invalid_image"),                                   # the Upload tab: still refused
    ("A", {}, "invalid_image"),
    (base64.b64encode(b"<html>nope</html>").decode(), {}, "invalid_image"),
    (None, {}, "upload_too_large"),
    ("", {"allow_no_image": True}, None),                        # the backup restore
], ids=["empty", "bad-base64", "not-png", "too-large", "restore-no-image"])
async def test_the_upload_command_names_what_was_wrong(house, payload, extra, code) -> None:
    """Port of tests/test_maps_store.py::test_the_upload_command_names_what_was_wrong. The too-large payload is made
    at the run, one character past the store's limit, as the legacy case made it."""
    if payload is None:
        payload = "A" * ((MAX_MAP_BYTES * 4) // 3 + 8)
    reply = await commands.run(house, UPLOAD, {**_UP, "png_base64": payload, **extra})
    if code is None:
        assert reply.ok, (reply.code, reply.error)
        assert reply.result["map"]["image"]["missing"] is True
    else:
        assert not reply.ok and reply.code == code
        assert maps(house).list_maps() == []


async def test_a_second_outside_plan_is_refused_and_nothing_is_made(house) -> None:
    """New. One Outside plan at most: the second gets the legacy refusal word for word, and the store keeps one."""
    up = {**_UP, "png_base64": PNG_1PX, "width": 1, "height": 1, "floor_id": "__outside__"}
    first = await commands.run(house, UPLOAD, up)
    assert first.ok and first.result["map"]["floor_id"] == "__outside__"
    second = await commands.run(house, UPLOAD, up)
    assert (second.ok, second.code, second.error) == (
        False, "duplicate_outside", "Only one Outside map is allowed. Delete the existing one first.")
    assert len(maps(house).list_maps()) == 1
    # An indoor plan beside it is still made, on the main floor when no floor is given.
    third = await commands.run(house, UPLOAD, {k: v for k, v in up.items() if k != "floor_id"})
    assert third.ok and third.result["map"]["floor_id"] == "main"


async def test_the_upload_writes_the_picture_and_the_record(house) -> None:
    """New. The answer is the stored record, and the picture is on disk in the store's folder."""
    reply = await commands.run(house, UPLOAD, {**_UP, "png_base64": PNG_1PX, "width": 1, "height": 1})
    assert reply.ok
    info = reply.result["map"]
    assert maps(house).get_map(info["id"]) == info
    assert info["name"] == "Ground" and info["image"]["width"] == 1
    assert (maps(house).maps_dir / info["image"]["filename"]).read_bytes() == base64.b64decode(PNG_1PX)


async def test_a_sketch_upload_keeps_its_kind_and_a_plain_upload_has_none(house) -> None:
    """New: the maps_upload half of tests/test_scale_nudge.py::test_a_sketch_gets_each_direction_its_own_scale_a_proper_
    plan_never, which stays with the bridge."""
    up = {"name": "S", "filename": "s.png", "mime": "image/png", "width": 12, "height": 9,
          "png_base64": base64.b64encode(blank_plan_png(2.0, 2.0)[0]).decode()}
    sketch = await commands.run(house, UPLOAD, {**up, "floor_id": "main", "kind": "sketch"})
    assert sketch.result["map"]["kind"] == "sketch"
    plain = await commands.run(house, UPLOAD, {**up, "floor_id": "main"})
    assert "kind" not in plain.result["map"]
