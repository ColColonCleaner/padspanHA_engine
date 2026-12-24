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

import asyncio
from types import SimpleNamespace
from unittest.mock import patch

from custom_components.padspan_ha import ignored_strip as S
from custom_components.padspan_ha.const import DATA_CALIBRATION, DATA_MAPS, DATA_MODEL, DOMAIN


class _Model:
    def __init__(self, pins):
        self.pins = dict(pins)

    def beacon_positions_m(self):
        return dict(self.pins)

    async def async_remove_beacon_position_m(self, key):
        self.pins.pop(key, None)


class _Maps:
    def __init__(self, maps):
        self.data = {"maps": maps}
        self.saves = 0
        self.store = SimpleNamespace(async_save=self._save)

    async def async_remove_beacons(self, matches):
        from custom_components.padspan_ha.maps_store import MapsStore  # noqa: PLC0415
        return await MapsStore.async_remove_beacons(self, matches)

    async def _save(self, data):
        self.saves += 1


class _Cal:
    def __init__(self, points):
        self.data = {"points": points}

    async def async_delete_points(self, ids):
        before = len(self.data["points"])
        self.data["points"] = [p for p in self.data["points"] if p["id"] not in ids]
        return before - len(self.data["points"])


def _hass(model, maps, cal):
    return SimpleNamespace(data={DOMAIN: {DATA_MODEL: model, DATA_MAPS: maps, DATA_CALIBRATION: cal}})


def _house():
    model = _Model({"ble:D0:AF:5A:5A:5A:15": {"x_m": 1}, "ble:50:A4:5A:5A:5A:05": {"x_m": 2}})
    maps = _Maps([
        {"id": "m1", "beacons": [{"key": "ble:D0:AF:5A:5A:5A:15"}, {"key": "ble:D2:B2:5A:5A:5A:18"}, {"key": "ble:50:A4:5A:5A:5A:05"}]},
        {"id": "m2", "beacons": [{"key": "ble:D2:B5:5A:5A:5A:1B"}]},
    ])
    cal = _Cal([
        {"id": "p1", "device_id": "ble:D0:AF:5A:5A:5A:15"},
        {"id": "p2", "label": "d0:af:5a:5a:5a:15"},
        {"id": "p3", "device_id": "ble:50:A4:5A:5A:5A:05"},
        {"id": "p4", "device_id": "D2:B2:5A:5A:5A:18"},
    ])
    return model, maps, cal


async def _backup(*a, **k):
    return "backup-1"


async def _no_backup(*a, **k):
    return None


def test_a_key_matches_in_either_form() -> None:
    assert S.norm_key("ble:d0:af:5a:5a:5a:15") == S.norm_key("D0:AF:5A:5A:5A:15") == "D0:AF:5A:5A:5A:15"
    assert S.norm_keys(["", None, "ble:AA"]) == {"AA"}


def test_each_place_of_each_ignored_key_goes_and_the_rest_stays() -> None:
    model, maps, cal = _house()
    with patch("custom_components.padspan_ha.ws_backup._auto_backup", _backup):
        out = asyncio.run(S.async_strip_ignored(_hass(model, maps, cal), ["D0:AF:5A:5A:5A:15", "ble:D2:B2:5A:5A:5A:18"]))
    assert out == {"pins": 1, "plan_beacons": 2, "points": 3}
    assert list(model.pins) == ["ble:50:A4:5A:5A:5A:05"]
    assert [b["key"] for b in maps.data["maps"][0]["beacons"]] == ["ble:50:A4:5A:5A:5A:05"]
    assert [p["id"] for p in cal.data["points"]] == ["p3"]
    assert maps.saves == 1


def test_with_no_backup_the_points_stay_and_the_pins_still_go() -> None:
    model, maps, cal = _house()
    with patch("custom_components.padspan_ha.ws_backup._auto_backup", _no_backup):
        out = asyncio.run(S.async_strip_ignored(_hass(model, maps, cal), ["D0:AF:5A:5A:5A:15"]))
    assert out == {"pins": 1, "plan_beacons": 1, "points": 0}
    assert len(cal.data["points"]) == 4


def test_a_second_run_removes_nothing_and_saves_nothing() -> None:
    model, maps, cal = _house()
    with patch("custom_components.padspan_ha.ws_backup._auto_backup", _backup):
        asyncio.run(S.async_strip_ignored(_hass(model, maps, cal), ["D0:AF:5A:5A:5A:15"]))
        saves = maps.saves
        out = asyncio.run(S.async_strip_ignored(_hass(model, maps, cal), ["D0:AF:5A:5A:5A:15"]))
    assert out == {"pins": 0, "plan_beacons": 0, "points": 0} and maps.saves == saves


def test_settings_set_and_the_start_run_it() -> None:
    from pathlib import Path  # noqa: PLC0415
    cc = Path(S.__file__).parent
    ws = (cc / "ws_settings.py").read_text(encoding="utf-8")
    assert 'await async_strip_ignored(hass, payload["excluded_objects"])' in ws
    init = (cc / "__init__.py").read_text(encoding="utf-8")
    assert "await async_strip_ignored(hass, _ex)" in init
