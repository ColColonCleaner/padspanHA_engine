"""Four things the presence poll got wrong, each held by a plain test.

1. A pinned beacon is shown in its pin's room. When the solver put it next
   door, the poll reported "pin's room -> solved room" again on every poll the
   vote was met: an alert, a history row and a tag event each time, for a
   beacon whose shown room never changed. A room change is reported when the
   room an object is SHOWN in changes.

2. A device that stops being heard kept voting on what was left of its
   readings. The receivers that heard it every poll let go after 20 s; an old
   reading held by a receiver that seldom heard it then won, and the device
   moved to that receiver's room. With nothing new from any receiver for
   three polls (15 s), it keeps its room.

3. An object the snapshot stops listing is kept in the result for two
   minutes. Its copy was given an age of 0, so a device away for hours
   "arrived" the moment it dropped off the list; and one dropped while still
   present was never reported as departed.

4. Room-change events and Follow's room alerts are held back while one was
   sent a moment ago. The next one went out with the poll's own "from" room,
   which is not always the room last reported: the same change was sent twice
   running, and an event could start in a room no event had ended in. What is
   sent now starts in the room the last one ended in.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from custom_components.padspan_ha.const import DATA_SETTINGS, DOMAIN

TAG = "C0:FF:EE:00:00:AA"


@pytest.fixture
def tags(monkeypatch):
    """The tag events, with Home Assistant's tag component standing in and a
    clock the test moves."""
    import sys
    import types
    from unittest.mock import AsyncMock

    from custom_components.padspan_ha import tag_integration as ti

    mod = types.ModuleType("homeassistant.components.tag")
    mod.async_scan_tag = AsyncMock()
    monkeypatch.setitem(sys.modules, "homeassistant.components.tag", mod)
    clock = [1000.0]
    monkeypatch.setattr(ti.time, "time", lambda: clock[0])
    hass = MagicMock()
    hass.data = {DOMAIN: {DATA_SETTINGS: SimpleNamespace(data={
        "tags_room_events_enabled": True, "followed_addrs": [TAG]})}}
    integration = ti.TagIntegration(hass)

    def sent() -> list[tuple]:
        return [(c.args[1]["from_room"], c.args[1]["to_room"])
                for c in hass.bus.async_fire.call_args_list if c.args[0] == "padspan_room_change"]

    async def change(after_s: float, old: str | None, new: str) -> None:
        clock[0] += after_s
        result = {TAG: {"address": TAG, "room": new}}
        await integration.async_emit_room_changes([(TAG, old, new)], result)
        await integration.async_emit_held(result)

    return SimpleNamespace(change=change, sent=sent)


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def test_a_room_change_event_is_not_sent_twice_running(tags) -> None:
    """Living Room -> Garage, back 16 s later (inside the 30 s between
    events, so held), and to the Garage again 16 s after that."""
    _run(tags.change(0, "Living Room", "Garage"))
    _run(tags.change(16, "Garage", "Living Room"))
    _run(tags.change(16, "Living Room", "Garage"))
    assert tags.sent() == [("Living Room", "Garage")]             # was the same event twice
    _run(tags.change(60, "Garage", "Living Room"))
    assert tags.sent() == [("Living Room", "Garage"), ("Garage", "Living Room")]


def test_every_room_change_event_starts_where_the_last_one_ended(tags) -> None:
    """The poll starts a device afresh (dropped from the list, back from
    away): its next room comes with no "from" room, and the one after that
    with a "from" room no event ever ended in."""
    _run(tags.change(0, "Lower Garage", "Entry"))
    _run(tags.change(600, None, "Bedroom Closet"))                # afresh: was not sent at all
    _run(tags.change(600, "Bedroom Closet", "Lower Garage"))
    _run(tags.change(600, None, "Lower Garage"))                  # afresh, in the room last reported: nothing
    events = tags.sent()
    assert events == [("Lower Garage", "Entry"), ("Entry", "Bedroom Closet"), ("Bedroom Closet", "Lower Garage")]
    assert all(b[0] == a[1] for a, b in zip(events, events[1:]))


def test_a_first_room_after_a_restart_is_still_not_an_event(tags) -> None:
    _run(tags.change(0, None, "Kitchen"))
    assert tags.sent() == []


def test_a_follow_alert_is_not_sent_twice_running() -> None:
    """The same shape through Follow's room alerts (60 s between alerts)."""
    from tests.test_follow_arrive_depart_alerts import _make_coordinator

    key = "ble:AA:BB:CC:DD:EE:FF"
    coord = _make_coordinator({"AA:BB:CC:DD:EE:FF": {"on_room_change": True,
                                                     "notify_service": "notify.mobile_app_phone"}})
    coord.hass.services.async_services.return_value = {"notify": {"mobile_app_phone": True}}

    def at(now: float, old: str, new: str) -> None:
        result = {key: {"user_label": "Phone", "address": "AA:BB:CC:DD:EE:FF", "room": new}}
        _run(coord._process_room_alerts(now, result, [(key, old, new)]))
        _run(coord._flush_held_room_alerts(now, result))

    at(1000.0, "Kitchen", "Hall")
    at(1020.0, "Hall", "Kitchen")              # inside the cooldown: held
    at(1070.0, "Kitchen", "Hall")              # back in the room last reported
    messages = [c.args[2]["message"] for c in coord.hass.services.async_call.call_args_list]
    assert messages == ["Phone moved from Kitchen to Hall"], messages      # was the same message twice
    at(1200.0, "Hall", "Bedroom")
    messages = [c.args[2]["message"] for c in coord.hass.services.async_call.call_args_list]
    assert messages == ["Phone moved from Kitchen to Hall", "Phone moved from Hall to Bedroom"]
