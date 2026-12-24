# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A Home Assistant area renamed renames its PadSpan room (area_rename.py).

The listener: HA's event carries no old name, so the names are kept by area_id.

The rename in each store is in the engine package, and its cases are in tests/engine/test_area_rename.py (one test per
store's rename) and tests/engine/test_area_rename_engine.py (the whole rename: one backup first, one save per store,
one log line, nothing at all for an area PadSpan never used, and nothing when the new name is already a room). This
file keeps the two cases of the bridge's listener, which sends each rename to the engine."""

from __future__ import annotations

import functools
from types import SimpleNamespace
from unittest.mock import MagicMock

from custom_components.padspan_ha import area_rename as AR
from custom_components.padspan_ha.const import DOMAIN


def _hass_with_areas(monkeypatch, areas: dict[str, str]):
    reg = SimpleNamespace(
        async_list_areas=lambda: [SimpleNamespace(id=i, name=n) for i, n in areas.items()],
        async_get_area=lambda i: SimpleNamespace(id=i, name=areas[i]) if i in areas else None)
    from homeassistant.helpers import area_registry as ar
    monkeypatch.setattr(ar, "async_get", lambda hass: reg, raising=False)
    tasks: list = []
    hass = SimpleNamespace(data={DOMAIN: {}}, bus=MagicMock(),
                           async_create_task=MagicMock(side_effect=lambda c: (tasks.append(c), c.close())))
    return hass, tasks


def test_setup_keeps_names_and_listens_with_a_partial(monkeypatch) -> None:
    hass, _ = _hass_with_areas(monkeypatch, {"den": "Den"})
    AR.async_setup_area_rename(hass)
    AR.async_setup_area_rename(hass)
    assert hass.bus.async_listen.call_count == 1
    event, fn = hass.bus.async_listen.call_args.args
    assert event == "area_registry_updated" and isinstance(fn, functools.partial) and fn.func is AR._on_area_updated
    assert hass.data[DOMAIN][AR._DATA_NAMES] == {"den": "Den"}
    AR.async_stop_area_rename(hass)
    assert AR._DATA_NAMES not in hass.data[DOMAIN]


def test_a_rename_event_starts_one_rename_with_the_old_name(monkeypatch) -> None:
    areas = {"den": "Den"}
    hass, tasks = _hass_with_areas(monkeypatch, areas)
    AR.async_setup_area_rename(hass)
    started: list = []
    # The rename is the engine's: the listener sends the old name and the new name with the bridge's own command.
    monkeypatch.setattr(AR, "send", lambda h, name, data: (started.append((name, data)), _noop())[1])
    areas["den"] = "Study"
    AR._on_area_updated(hass, SimpleNamespace(data={"action": "update", "area_id": "den"}))
    assert started == [("padspan_ha/area_renamed", {"old": "Den", "new": "Study"})]
    assert hass.data[DOMAIN][AR._DATA_NAMES]["den"] == "Study" and len(tasks) == 1
    # Another change to the area (its icon, its floor): the name is the same, nothing starts.
    AR._on_area_updated(hass, SimpleNamespace(data={"action": "update", "area_id": "den"}))
    areas["new"] = "Porch"
    AR._on_area_updated(hass, SimpleNamespace(data={"action": "create", "area_id": "new"}))
    AR._on_area_updated(hass, SimpleNamespace(data={"action": "remove", "area_id": "den"}))
    assert len(started) == 1 and hass.data[DOMAIN][AR._DATA_NAMES] == {"new": "Porch"}


async def _noop():
    return None
