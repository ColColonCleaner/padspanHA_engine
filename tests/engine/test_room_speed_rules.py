"""The rules that make a room change show quickly without a still device
flickering, one at a time (tests/test_room_speed.py measures them together on
a walk). Every clock is explicit: polls are 5 s apart because the test says
so, never because of how fast it runs."""

from __future__ import annotations

from padspan_engine import bluetooth_live as BL


def test_the_median_looks_back_one_poll() -> None:
    assert BL.median_window_s({}) == 5.0
    assert BL.median_window_s({"presence_poll_interval_s": 10}) == 10.0
    assert BL.median_window_s({"presence_poll_interval_s": 60}) == 15.0
    assert BL.median_window_s({"presence_poll_interval_s": "x"}) == 5.0
