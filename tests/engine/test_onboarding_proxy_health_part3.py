# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""New installs and deaf proxies (0.38.165).

  1. A brand-new install starts with the iPhone setup steps on; every
     install from before keeps what it had (off by default), whatever its
     settings file looks like.
  2. A new install's time to its first room and first calibration point,
     as buckets, once, in the opt-in report; never for an older install.
  3. A proxy that suddenly hears far fewer advertisements than it usually
     does: no alarm on normal noise or an emptied room, a drop seen, and
     cleared on recovery; nothing in a healthy house's snapshot.
"""
from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

from padspan_engine import onboarding as onb
from padspan_engine.const import DATA_SETTINGS, DOMAIN



def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


# ═══ 2. time to the first room ═══════════════════════════════════════════════

def test_buckets():
    assert [onb.bucket(s) for s in (0, 899, 900, 3599, 3600, 21599, 21600, 86399, 86400, 604799, 604800)] == [
        "lt15m", "lt15m", "lt1h", "lt1h", "lt6h", "lt6h", "lt1d", "lt1d", "lt7d", "lt7d", "gt7d"]
    assert set(onb.BUCKET_WORDS) == {"lt15m", "lt1h", "lt6h", "lt1d", "lt7d", "gt7d"}


def _measured_hass(ob, objects, points=None, followed=None):
    st = SimpleNamespace(data={"onboarding": ob, "followed_addrs": followed or []})

    async def _set(**kw):
        st.data.update(kw)
    st.async_set = _set
    tasks = []
    h = SimpleNamespace(data={DOMAIN: {DATA_SETTINGS: st,
                                       "calibration": SimpleNamespace(data={"points": points or []})}},
                        async_create_task=lambda c: tasks.append(c))
    return h, st, {"objects": {"list": objects}}, tasks


def test_the_first_room_is_a_known_device_in_a_room():
    t0 = time.time() - 1800
    h, st, snap, tasks = _measured_hass({"setup_ts": t0}, [
        {"address": "AA", "room": "Kitchen"},                  # a stranger: not counted
        {"address": "BB", "identified": True, "room": ""},     # known, no room yet
    ])
    onb.note_snapshot(h, snap)
    assert "first_room" not in st.data["onboarding"] and not tasks
    snap["objects"]["list"].append({"address": "CC", "user_label": "Keys", "room": "Hall"})
    onb.note_snapshot(h, snap)
    assert st.data["onboarding"]["first_room"] == "lt1h" and len(tasks) == 1
    _run(tasks[0])
    # Recorded once: later rooms change nothing.
    onb.note_snapshot(h, snap)
    assert len(tasks) == 1 and st.data["onboarding"]["first_room"] == "lt1h"


def test_a_followed_device_counts_and_the_first_calibration_point_too():
    h, st, snap, tasks = _measured_hass({"setup_ts": time.time() - 100}, [{"address": "aa:bb", "room": "Den"}],
                                        points=[{"room": "Den"}], followed=["AA:BB"])
    onb.note_snapshot(h, snap)
    assert len(tasks) == 1
    _run(tasks[0])
    assert st.data["onboarding"]["first_room"] == "lt15m" and st.data["onboarding"]["first_calib"] == "lt15m"


def test_an_install_from_before_is_never_measured():
    h, st, snap, tasks = _measured_hass({}, [{"identified": True, "room": "Den"}], points=[{"room": "Den"}])
    onb.note_snapshot(h, snap)
    assert st.data["onboarding"] == {} and not tasks
