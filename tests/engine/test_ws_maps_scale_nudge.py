# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
""""Later" on "Set this plan's scale now", and the upload that starts the wait: the commands maps_scale_nudge_end
and maps_upload in the engine (ws_maps.py).

The case came from the legacy file tests/test_scale_nudge.py. The legacy house was the synthetic house of
tests/test_plan_build_scale.py, with the 1000 by 800 plan "n1" waiting on its scale. Its port puts that plan into the
engine's real maps store with the mark `scale_nudge`, because no rule of the two commands reads the rest of that
house.
"""
from __future__ import annotations

from padspan_engine import commands

from tests.engine.ws_maps_commands import NUDGE_END, PNG_1PX, UPLOAD, call, house, maps, opened, put_map  # noqa: F401

_N1 = {"id": "n1", "name": "New plan", "floor_id": "main", "image": {"filename": "n1.png", "width": 1000, "height": 800},
       "scale_nudge": True}


async def test_later_ends_it_for_good_and_the_upload_marks_only_an_indoor_plan(house) -> None:
    """Port of tests/test_scale_nudge.py::test_later_ends_it_for_good_and_the_upload_marks_only_an_indoor_plan."""
    put_map(house, _N1)
    ms = maps(house)
    assert await call(house, NUDGE_END, map_id="n1") == {"ok": True, "ended": True}
    assert "scale_nudge" not in ms.get_map("n1")
    assert await call(house, NUDGE_END, map_id="n1") == {"ok": True, "ended": False}
    # The field `name` of the command is the name of call's own argument, so the uploads go through commands.run.
    up = dict(name="Up", filename="up.png", mime="image/png", width=1, height=1, png_base64=PNG_1PX)
    m1 = (await commands.run(house, UPLOAD, {**up, "floor_id": "main", "scale_nudge": True})).result["map"]
    m2 = (await commands.run(house, UPLOAD, {**up, "floor_id": "__outside__", "scale_nudge": True})).result["map"]
    m3 = (await commands.run(house, UPLOAD, {**up, "floor_id": "main"})).result["map"]
    assert m1.get("scale_nudge") is True and "scale_nudge" not in m2 and "scale_nudge" not in m3


async def test_later_on_a_plan_that_is_not_there_ends_nothing(house) -> None:
    """New. A plan that is gone answers ended false, and the store is not written."""
    assert await call(house, NUDGE_END, map_id="gone") == {"ok": True, "ended": False}
