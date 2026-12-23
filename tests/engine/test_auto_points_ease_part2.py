# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Easing out the calibration points PadSpan takes by itself from pinned beacons (the owner, 2026-12-12: "see if you can
ease your way out of this, and fix it in the future", "Don't screw up peoples houses!").

A new house never starts taking them. A house that has them keeps every one, keeps taking them as before, and its owner
is told once, with a button to stop. Off means off, whatever else is on. A switch nobody pressed is never reported as
somebody's choice.
"""

from __future__ import annotations

import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from padspan_engine import settings_store as ss
AUTO = {"id": "a1", "label": "[auto] Bag", "device_id": "bag"}
MINE = {"id": "m1", "label": "By the sofa", "device_id": "bag"}
ROBOVAC = {"id": "r1", "label": "[robot] rr_1 Kitchen (tag 0.1 m above the floor)", "device_id": "rt"}


async def _start(loaded, points, first_run=False):
    """The settings as Home Assistant has them after a start: loaded, then calibration's points seen."""
    store = ss.SettingsStore.__new__(ss.SettingsStore)
    store.engine, saved = None, []
    store.store = SimpleNamespace(async_load=AsyncMock(return_value=copy.deepcopy(loaded)),
                                  async_save=AsyncMock(side_effect=lambda d: saved.append(copy.deepcopy(d))))

    async def _first():
        return first_run
    store._first_run = _first
    await store.async_load()
    await store.async_auto_points_once(points)
    return store, saved


# ── who takes them ───────────────────────────────────────────────────────────

async def test_a_new_house_never_starts_taking_them():
    store, saved = await _start(None, [], first_run=True)
    assert store.data["beacon_auto_calibrate"] is False and store.data["beacon_auto_by"] == "start"
    assert saved[-1]["beacon_auto_calibrate"] is False
    assert ss.DEFAULT_SETTINGS["beacon_auto_calibrate"] is False          # and a factory reset is a new house


OLD = {"beacon_auto_calibrate": True, "quiet_mode": True}                 # settings from before: on, as everybody's was


async def test_a_house_that_never_took_one_stops_before_it_starts():
    for points in ([], [MINE, ROBOVAC]):
        store, _ = await _start(OLD, points)
        assert store.data["beacon_auto_calibrate"] is False and store.data["beacon_auto_by"] == "start"


async def test_a_house_with_only_automatic_points_stays_exactly_as_it_was():
    points = [dict(AUTO, id=f"a{i}") for i in range(350)]
    was = copy.deepcopy(points)
    for old in (OLD, {"quiet_mode": True}):                               # a file without the key: on by default then too
        store, _ = await _start(old, points)
        assert store.data["beacon_auto_calibrate"] is True and store.data["beacon_auto_by"] == "kept"
        assert store.data["beacon_auto_told"] is False and points == was


async def test_an_off_somebody_pressed_stays_off_and_is_theirs():
    store, _ = await _start({"beacon_auto_calibrate": False}, [AUTO])
    assert store.data["beacon_auto_calibrate"] is False and store.data["beacon_auto_by"] == "chosen"


async def test_it_is_looked_at_once():
    store, saved = await _start(OLD, [AUTO])
    n = len(saved)
    await store.async_auto_points_once([])                                # the points gone later: nobody's switch moves
    assert len(saved) == n and store.data["beacon_auto_calibrate"] is True
    again, _ = await _start(saved[-1], [])
    assert again.data["beacon_auto_calibrate"] is True and again.data["beacon_auto_by"] == "kept"
    # A new house where somebody turned it on keeps it on.
    chosen, _ = await _start({"beacon_auto_calibrate": True, "beacon_auto_by": "chosen"}, [])
    assert chosen.data["beacon_auto_calibrate"] is True and chosen.data["beacon_auto_by"] == "chosen"


async def test_settings_lost_with_the_points_still_there_keep_taking_them():
    store, _ = await _start(None, [AUTO], first_run=False)
    assert store.data["beacon_auto_calibrate"] is True and store.data["beacon_auto_by"] == "kept"


# ── a restore, a Bright import ───────────────────────────────────────────────

def test_a_restore_keeps_a_press_made_here_and_never_tells_twice():
    live = {"beacon_auto_calibrate": False, "beacon_auto_by": "chosen", "beacon_auto_told": True}
    old_backup = {"beacon_auto_calibrate": True}
    got = ss.auto_points_restored(live, dict(old_backup))
    assert got["beacon_auto_calibrate"] is False and got["beacon_auto_by"] == "chosen" and got["beacon_auto_told"] is True


def test_an_older_houses_backup_on_a_new_house_is_that_house_again():
    live = {"beacon_auto_calibrate": False, "beacon_auto_by": "start", "beacon_auto_told": False}
    got = ss.auto_points_restored(live, {"beacon_auto_calibrate": True})
    assert got["beacon_auto_by"] == ""                                    # looked at again, with the points restored
    assert ss.auto_points_stamp(got, [AUTO]) and got["beacon_auto_calibrate"] is True and got["beacon_auto_by"] == "kept"
    none = ss.auto_points_restored(live, {"beacon_auto_calibrate": True})
    assert ss.auto_points_stamp(none, [MINE]) and none["beacon_auto_calibrate"] is False
    # A backup that says who chose it is taken at its word.
    said = {"beacon_auto_calibrate": True, "beacon_auto_by": "chosen", "beacon_auto_told": False}
    assert ss.auto_points_restored(live, dict(said)) == said
