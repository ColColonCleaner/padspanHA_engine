# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The opt-in report says what the location work does in real houses (telemetry.LOCATION_EVENTS, 2026-12-15).

The owner: "Remember to think about what needs to be added to review all these changes in opt in". Each word is counted
somewhere by its own literal, is named on the report's page, and lets nothing of a house through.
"""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from custom_components.padspan_ha import cleanup, vacuum_import as vi
from custom_components.padspan_ha import telemetry as T

CC = Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha"
VIEWS = CC / "www" / "padspan-ha" / "views"


def test_every_word_is_counted_somewhere_and_named_on_the_report_page():
    py = "".join(p.read_text(encoding="utf-8") for p in CC.glob("*.py") if p.name != "telemetry.py")
    js = "".join(p.read_text(encoding="utf-8") for p in VIEWS.glob("*.js") if p.name != "installbase.js")
    page = (VIEWS / "installbase.js").read_text(encoding="utf-8")
    clean = {f"robot_dwell:{w}" for w in T.ROBOT_DWELL_WORDS if w.startswith("clean_")}
    for e in sorted(T.LOCATION_EVENTS | T.STAY_PUT_EVENTS | clean):
        assert f'"{e}"' in py + js, e
        assert re.search(rf'"{re.escape(e)}": "[^"]+"', page), e
    assert len(clean) == 9


def test_nothing_of_a_house_gets_through():
    for e in T.LOCATION_EVENTS:
        assert T.event_allowed(e) and re.fullmatch(r"[a-z_]+:[a-z_]+", e)
    for bad in ("adaptive:Kitchen", "radio_check:aa:bb:cc:dd:ee:ff", "location_line:", "switched_off:kitchen_receiver", "aged_points:111"):
        assert not T.event_allowed(bad), bad


@pytest.mark.parametrize("radios,one,want", [
    ([["fits", "pauses"]], 0, ["named_two"]), ([["fits"]], 0, ["named_strong"]), ([], 3, ["one_test"]),
    ([["fits", "changed"], ["changed"]], 1, ["named_two", "named_strong", "one_test"]), ([], 0, [])])
def test_the_receivers_check_says_how_sure_it_was(monkeypatch, radios, one, want):
    got = []
    monkeypatch.setattr(vi, "count_event_daily", lambda _h, e: got.append(e))
    cleanup._count(None, {"radios": [{"agree": a} for a in radios], "one_test": one})
    assert got == [f"radio_check:{w}" for w in want]


def test_what_placed_the_house_s_own_devices():
    data = {"a": {"x_m": 1.0, "y_m": 1.0, "placed_by": "points"}, "b": {"x_m": 1.0, "y_m": 1.0, "placed_by": "receivers", "floor_split": True},
            "c": {"room": "Den"}, "street": {"x_m": 1.0, "y_m": 1.0, "placed_by": "points"}}
    now = T._positioning_now(SimpleNamespace(data=data, is_identified_object=lambda k: k != "street"))
    assert now == {"positioned": 2, "outside": 0, "points": 1, "receivers": 1, "floor_split": 1}


def test_devices_the_signal_map_placed_are_in_the_report(monkeypatch):
    """Counted and then left out of what goes out, until 2026-12-16."""
    from tests.test_telemetry import _hass
    data = {"a": {"x_m": 1.0, "y_m": 1.0, "placed_by": "map"}, "b": {"x_m": 1.0, "y_m": 1.0, "placed_by": "map"}}
    now = T._positioning_now(SimpleNamespace(data=data, is_identified_object=lambda _k: True))
    assert now["map"] == 2 and now["points"] == now["receivers"] == 0
    monkeypatch.setattr(T, "_positioning_now", lambda _c: now)
    assert T.build_payload(_hass())["health"]["placed_by"] == {"map": 2}
    monkeypatch.setattr(T, "_positioning_now", lambda _c: {**now, "map": 0, "points": 1})
    assert T.build_payload(_hass())["health"]["placed_by"] == {"points": 1}, "off: as it always was"
