# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A new install opens on its own house, not the demo one.

  1. A brand-new install is marked to switch (onboarding["live_first"]
     "pending") and starts in Sample until Home Assistant reports a
     Bluetooth scanner; every install from before keeps its mode.
  2. The first live snapshot that lists a scanner turns it to Live, once.
  3. Someone who picks a mode themselves first is never overridden.
"""
from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

from padspan_engine import onboarding as onb
from padspan_engine.const import DATA_SETTINGS, DOMAIN

_RADIO = {"source": "AA:BB:CC:DD:EE:01", "name": "Kitchen proxy", "area_name": "Kitchen"}


def _run(coro):
    return asyncio.run(coro)


def _house(ob, mode="sample"):
    st = SimpleNamespace(data={"onboarding": ob, "data_mode": mode, "followed_addrs": []})

    async def _set(**kw):
        st.data.update(kw)
    st.async_set = _set
    tasks = []
    h = SimpleNamespace(data={DOMAIN: {DATA_SETTINGS: st, "calibration": SimpleNamespace(data={"points": []})}},
                        async_create_task=lambda c: tasks.append(c))
    return h, st, tasks


def _snap(*radios):
    return {"ble": {"radios": list(radios)}, "objects": {"list": []}}


# ═══ 2. the switch ═══════════════════════════════════════════════════════════

def test_hears_a_scanner():
    assert onb.hears_a_scanner(_snap(_RADIO))
    assert not onb.hears_a_scanner(_snap())
    assert not onb.hears_a_scanner({"objects": {}})
    assert not onb.hears_a_scanner({"ble": {"radios": [{"source": ""}, None, "x"]}})
    assert not onb.hears_a_scanner(None)


def test_no_scanner_yet_stays_in_sample_and_waits():
    h, st, tasks = _house({"setup_ts": time.time(), "live_first": "pending"})
    onb.note_snapshot(h, _snap())
    assert st.data["data_mode"] == "sample" and st.data["onboarding"]["live_first"] == "pending"
    assert not tasks


def test_the_first_scanner_turns_it_live_once():
    h, st, tasks = _house({"setup_ts": time.time(), "live_first": "pending"})
    onb.note_snapshot(h, _snap(_RADIO))
    assert st.data["data_mode"] == "live" and st.data["onboarding"]["live_first"] == "switched"
    assert len(tasks) == 1
    _run(tasks[0])
    assert st.data["data_mode"] == "live" and st.data["onboarding"]["setup_ts"]
    # Later builds change nothing, even after someone goes back to Sample.
    st.data["data_mode"] = "sample"
    onb.note_snapshot(h, _snap(_RADIO))
    assert st.data["data_mode"] == "sample" and len(tasks) == 1


def test_the_first_room_is_still_measured_in_the_same_build():
    h, st, tasks = _house({"setup_ts": time.time() - 60, "live_first": "pending"})
    snap = _snap(_RADIO)
    snap["objects"]["list"].append({"address": "CC", "user_label": "Keys", "room": "Hall"})
    onb.note_snapshot(h, snap)
    for t in tasks:
        _run(t)
    assert st.data["onboarding"]["live_first"] == "switched"
    assert st.data["onboarding"]["first_room"] == "lt15m"


def test_an_install_from_before_is_never_switched():
    for ob in ({}, {"setup_ts": time.time()}, {"setup_ts": time.time(), "live_first": "switched"}):
        h, st, tasks = _house(dict(ob))
        onb.note_snapshot(h, _snap(_RADIO))
        for t in tasks:
            _run(t)
        assert st.data["data_mode"] == "sample", ob


def test_a_mode_picked_before_the_save_runs_is_kept():
    """On a Home Assistant whose tasks don't start at once, the user can pick
    Sample between the switch and its save: the save writes what is current."""
    h, st, tasks = _house({"setup_ts": time.time(), "live_first": "pending"})
    onb.note_snapshot(h, _snap(_RADIO))
    st.data["data_mode"] = "sample"            # someone's choice, before the task runs
    for t in tasks:
        _run(t)
    assert st.data["data_mode"] == "sample"
