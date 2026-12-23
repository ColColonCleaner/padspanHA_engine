# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The engine's part of the legacy module `onboarding.py`: a new install's first steps, measured once.

A new install's settings hold `onboarding`, with the time of its setup
(settings_store.py). At each snapshot, `note_snapshot` looks whether a step
happened for the first time: a receiver that hears, a device in a room, a
calibration point. It keeps the step's time as a bucket, never as a number of
seconds. The purposes that the first-run question offers are here too.

The legacy file keeps `async_mark_reported`, which the bridge's usage report
calls after it sent the steps.
"""
from __future__ import annotations

import time
from typing import Any

from .const import DATA_SETTINGS, DOMAIN
from .context import Engine
from .quiet_errors import note as _quiet_error


# Upper edges in seconds; past the last one is "gt7d".
BUCKETS: tuple[tuple[float, str], ...] = (
    (15 * 60, "lt15m"), (3600, "lt1h"), (6 * 3600, "lt6h"), (86400, "lt1d"), (7 * 86400, "lt7d"),
)


BUCKET_WORDS: tuple[str, ...] = tuple(w for _, w in BUCKETS) + ("gt7d",)


STEPS: tuple[str, ...] = ("first_room", "first_calib")


# The first-run question (the owner, 2026-11-26): "What do you want PadSpan for?", any of four answers, each opening its
# own first step (views/first_question.js, the same keys in the same order). Asked once, on a new install's first run
# only: settings_store makes settings["purpose_ask"] "due" for a store made fresh, an answer makes it "done" and Skip
# "skipped"; an install from before keeps "" and is never asked, though Settings → Appearance has the same choice for
# an administrator. Stored as settings["purpose"], the keys ticked in the order they were ticked; the opt-in report
# carries them as env.purpose, only when one is, and how the question went as env.purpose_ask, only from an install
# that was asked (so the asked installs are counted, not every install).
PURPOSE_KEYS: tuple[str, ...] = ("whole_house", "presence", "plan", "lights")


PURPOSE_ASK_WORDS: tuple[str, ...] = ("due", "done", "skipped")


def purpose_keys(value: Any) -> list[str]:
    """The PURPOSE_KEYS in `value`, each once, in its order; anything else dropped."""
    out: list[str] = []
    for k in value if isinstance(value, (list, tuple)) else []:
        if isinstance(k, str) and k in PURPOSE_KEYS and k not in out:
            out.append(k)
    return out


def bucket(seconds: float) -> str:
    for edge, word in BUCKETS:
        if seconds < edge:
            return word
    return "gt7d"


def _placed(snap: dict[str, Any], followed: Any) -> bool:
    objects = snap.get("objects") if isinstance(snap.get("objects"), dict) else {}
    obj_list = objects.get("list") if isinstance(objects.get("list"), list) else []
    fol = {str(a).upper() for a in (followed or []) if a}
    for o in obj_list:
        if not isinstance(o, dict) or not o.get("room"):
            continue
        if o.get("identified") or o.get("user_label") or str(o.get("address") or o.get("key") or "").upper() in fol:
            return True
    return False


def hears_a_scanner(snap: Any) -> bool:
    """The snapshot lists at least one Bluetooth scanner: a proxy, an
    ESPresense node or Home Assistant's own adapter."""
    ble = snap.get("ble") if isinstance(snap, dict) else None
    radios = ble.get("radios") if isinstance(ble, dict) else None
    return isinstance(radios, list) and any(isinstance(r, dict) and r.get("source") for r in radios)


def note_snapshot(engine: Engine, snap: Any) -> None:
    """After a live snapshot build. One dict lookup on an install that is
    not being measured or has both answers; never raises."""
    try:
        dom = engine.data.get(DOMAIN, {})
        st = dom.get(DATA_SETTINGS)
        ob = (st.data if st else {}).get("onboarding")
        if isinstance(ob, dict) and ob.get("live_first") == "pending" and hears_a_scanner(snap):
            ob = {**ob, "live_first": "switched"}
            # At once, like the steps below, so the next build does not do it again.
            st.data["onboarding"] = ob
            st.data["data_mode"] = "live"
            # Saves the data as it is when the task runs: on a Home Assistant
            # whose tasks don't start at once, a mode someone picked in between
            # must not be overwritten with the values captured here.
            engine.async_create_task(st.async_set())
        if not isinstance(ob, dict) or not ob.get("setup_ts") or all(ob.get(k) for k in STEPS):
            return
        t0 = float(ob["setup_ts"])
        got: dict[str, str] = {}
        if not ob.get("first_room") and isinstance(snap, dict) and _placed(snap, st.data.get("followed_addrs")):
            got["first_room"] = bucket(time.time() - t0)
        if not ob.get("first_calib"):
            cal = getattr(dom.get("calibration"), "data", None) or {}
            if isinstance(cal, dict) and cal.get("points"):
                got["first_calib"] = bucket(time.time() - t0)
        if got:
            new = {**ob, **got}
            st.data["onboarding"] = new   # at once, so the next build does not count it again
            engine.async_create_task(st.async_set(onboarding=new))
    except Exception:  # noqa: BLE001 - a measurement must never cost a snapshot
        _quiet_error("onboarding:note_snapshot")
        pass


def report_events(settings: dict[str, Any]) -> list[str]:
    """The usage names a report carries for this install, until one is accepted."""
    ob = settings.get("onboarding") if isinstance(settings, dict) else None
    if not isinstance(ob, dict):
        return []
    sent = ob.get("sent") or []
    return [f"{k}:{ob[k]}" for k in STEPS if ob.get(k) in BUCKET_WORDS and k not in sent]
