# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""An option: things nobody carries keep their room for hours.

One away timeout (default 5 min) covers every device, so keys in a drawer
read not_home five minutes after they were put there. With "Things keep their
room" set to a number of hours (Settings → Presence → Home/Away Timeout), a
device a Home Assistant person carries still goes away after the away
timeout, and any other labelled device is a thing: its area sensor and
tracker keep its last room for those hours and only then read not_home.

The option is off (0) unless a home turns it on: every labelled device no
person is linked to would count as a thing, a phone nobody linked and a car's
tag included. Off, every device goes away after the away timeout, as before.
`last_room` is there either way, and the entities never go unavailable.
"""

from __future__ import annotations
from unittest.mock import MagicMock
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.presence_rules import (
    DEFAULT_THING_AWAY_TIMEOUT_H,
    away_timeout_s,
    device_away_timeout_s,
    is_away,
    is_carried,
    thing_away_timeout_s,
)
from padspan_engine.settings_store import DEFAULT_SETTINGS


def _hass(settings: dict | None = None, persons: list | None = None, states: dict | None = None) -> MagicMock:
    hass = MagicMock()
    store = MagicMock()
    store.data = dict(settings or {})
    hass.data = {DOMAIN: {DATA_SETTINGS: store}}
    hass.states.async_all.side_effect = lambda domain=None: list(persons or []) if domain == "person" else []
    hass.states.get.side_effect = lambda eid: (states or {}).get(eid)
    return hass


# ── the setting ──────────────────────────────────────────────────────────────

def test_default_is_off():
    """Off is 0: the things' time is the away timeout, whatever that is set to."""
    assert DEFAULT_SETTINGS["thing_away_timeout_h"] == 0.0 == DEFAULT_THING_AWAY_TIMEOUT_H
    assert thing_away_timeout_s(_hass()) == 300.0                       # a home that never saved it
    assert thing_away_timeout_s(_hass(DEFAULT_SETTINGS)) == 300.0       # a new home
    assert thing_away_timeout_s(_hass({**DEFAULT_SETTINGS, "away_timeout_m": 20})) == 1200.0
