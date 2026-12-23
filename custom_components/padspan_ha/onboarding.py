# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""How long a NEW install takes to its first room.

Only installs set up on 0.38.165 or later are measured: their settings store
was made fresh and stamped settings["onboarding"]["setup_ts"]
(settings_store.SettingsStore.async_load). Every install from before has an
empty dict and nothing here ever runs for it beyond one lookup.

Two moments, each recorded once, as a bucket of the time since setup:

  first_room   a device someone identified, named or follows is placed in a
               room for the first time (the snapshot's own room);
  first_calib  the calibration store holds its first point.

The opt-in report carries each bucket once per install, as a usage count of
1 under a closed name (telemetry.ONBOARDING_EVENTS), until a report carrying
it is accepted (its step is then listed in settings["onboarding"]["sent"]).
Nothing is reported with the report off.

A new install also opens on its OWN house, not the demo one
(settings["onboarding"]["live_first"]): "pending" from setup, it becomes
"switched" — and data_mode "live" — on the first live snapshot that lists a
Bluetooth scanner. Before, every new install opened on the demo house, and
getting out of it took the Sample/Live switch in the top bar: "stuck on the
demo house" was in 2 of the 8 user-reported setup issues by October 2026.
Anyone who picks a mode themselves first (settings_set with data_mode,
ws_settings.py) makes it "chosen", and that is never overridden.
"""
from __future__ import annotations

import time
from typing import Any

from homeassistant.core import HomeAssistant

from .const import DATA_SETTINGS, DOMAIN
from .quiet_errors import note as _quiet_error
# The engine's part of this module (the engine package's onboarding.py). Each name stays importable from here,
# for this file's own code and for the bridge's other files.
from .engine.padspan_engine.onboarding import (  # noqa: F401
    BUCKETS,
    BUCKET_WORDS,
    PURPOSE_ASK_WORDS,
    PURPOSE_KEYS,
    STEPS,
    _placed,
    bucket,
    hears_a_scanner,
    note_snapshot,
    purpose_keys,
    report_events,
)
















async def async_mark_reported(hass: HomeAssistant, sent: list[str]) -> None:
    """A report carrying `sent` was accepted: those steps never go again."""
    st = hass.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    ob = (st.data if st else {}).get("onboarding")
    done = {k for k in STEPS if isinstance(ob, dict) and f"{k}:{ob.get(k)}" in (sent or [])}
    if done:
        await st.async_set(onboarding={**ob, "sent": sorted(set(ob.get("sent") or []) | done)})
