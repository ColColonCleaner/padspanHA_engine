# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""One Follow or Unfollow changes one key of the list the server holds.

The panel read settings.followed_addrs once per page and sent its whole copy
back with every Follow, Unfollow and Delete: a device followed from another
screen (the owner keeps a desktop, a wall screen and phones open) was missing
on an open screen and dropped from the server by that screen's next click.
Now a click sends follow_add or follow_remove with its one key, and
padspan_ha/settings_set merges it into the list as it is when it saves.

The cases of a Follow, an Unfollow, a full list, a key already followed and a whole list sent are in
tests/engine/test_ws_settings_set_rules.py.
"""

from __future__ import annotations

import asyncio
from typing import Any

from custom_components.padspan_ha import ws_settings as WS
from custom_components.padspan_ha.const import DATA_OBJECTS, DOMAIN
from tests import golden_settings as gs

_A, _B, _C = "C0:FF:EE:00:00:01", "C0:FF:EE:00:00:02", "IBEACON:E2C56DB5:5:6"


def send(message: dict[str, Any], start: dict[str, Any], during=None, admin: bool = True) -> dict[str, Any]:
    """Send one message in the stand-in house; `during(st)` runs while the
    command waits on its follow step (another screen's save landing then)."""
    box: dict[str, list[str]] = {"effects": []}
    with gs._watched(box):
        hass, conn, st, (written, sent) = gs._house(start, admin, box["effects"])
        if during is not None:
            objs = hass.data[DOMAIN][DATA_OBJECTS]
            labelled = objs.async_set

            async def _label(key, label):
                during(st)
                await labelled(key, label)
            objs.async_set = _label
        ok, msg = gs._through_schema(message)
        assert ok, f"the schema refuses {message!r}"
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(WS.ws_settings_set(hass, conn, msg))
        finally:
            loop.close()
    return {"error": sent["error"], "written": written, "effects": box["effects"], "data": st.data}


def test_a_follow_saved_by_another_screen_while_this_one_waits_is_kept() -> None:
    def other_screen(st):
        st.data = {**st.data, "followed_addrs": [*st.data["followed_addrs"], _C]}
    got = send({"follow_add": [_A]}, {"followed_addrs": [_B]}, during=other_screen)
    assert got["data"]["followed_addrs"] == [_B, _C, _A]


def test_anyone_may_follow_with_enhanced_security_on() -> None:
    got = send({"follow_add": [_A]}, {"enhanced_security": True}, admin=False)
    assert got["error"] is None and got["data"]["followed_addrs"] == [_A]
