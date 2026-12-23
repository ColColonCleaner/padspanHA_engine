# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Receivers that came, went, or were switched off in PadSpan (the owner, 2026-12-14).

Calibration points taken when other receivers were in use are marked in Calibration's list: said, never changed. A
receiver switched off in PadSpan (excluded_scanners) that still works is reminded of after three days; since when, and
Keep it off, is excluded_since, written only beside excluded_scanners. tests/js/receiver_changes.mjs runs the views.
"""

from __future__ import annotations

from padspan_engine.settings_store import DEFAULT_SETTINGS, excluded_since_kept, excluded_since_stamp
_A, _B = "AA:00:00:00:00:01", "AA:00:00:00:00:02"


def test_the_day_is_kept_until_it_is_switched_on_again() -> None:
    off = excluded_since_kept({}, [_A], 100.9)
    assert off == {_A: {"since": 100}}
    both = excluded_since_kept(off, [_A, _B], 200)
    assert both == {_A: {"since": 100}, _B: {"since": 200}}
    assert excluded_since_kept(both, [_B], 300) == {_B: {"since": 200}}
    # Off, on and off again starts afresh: the day, and the reminder a Keep it off had silenced.
    kept = {_A: {"since": 100, "keep_off": True}}
    assert excluded_since_kept(kept, [_A], 200) == kept
    assert excluded_since_kept(excluded_since_kept(kept, [], 300), [_A], 400) == {_A: {"since": 400}}


def test_junk_never_stops_the_settings_loading() -> None:
    for since, excluded in ((None, None), ("x", "x"), ({_A: 5}, [_A]), ({_A: {"since": "x"}}, [_A, {}, [1], None])):
        got = excluded_since_kept(since, excluded, 7)
        assert got in ({}, {_A: {"since": 7}})
