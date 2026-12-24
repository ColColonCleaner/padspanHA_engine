# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Ignore device removes every place an ignored device holds (ignored_strip.py, T0389).

An ignored key loses its pin in metres, its beacon on each plan and its calibration points, in either
key form, `ble:D0:AF:5A:5A:5A:15` or `D0:AF:5A:5A:5A:15`. An ignored device also takes its Home
Assistant name for the Ignored devices list (ws_objects.ha_names_by_address).

The case of the Home Assistant name, `test_an_ignored_device_takes_its_home_assistant_name`, is in
tests/engine/test_ws_objects.py.
"""

from __future__ import annotations

from padspan_engine import ignored_strip as S


def test_a_key_matches_in_either_form() -> None:
    assert S.norm_key("ble:d0:af:5a:5a:5a:15") == S.norm_key("D0:AF:5A:5A:5A:15") == "D0:AF:5A:5A:5A:15"
    assert S.norm_keys(["", None, "ble:AA"]) == {"AA"}
