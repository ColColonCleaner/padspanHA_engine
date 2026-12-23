# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's wall clock as a date and a time, in one place.

A module that needs the date and the time of now calls `utcnow` here, as the
legacy code called Home Assistant's `dt_util.utcnow`. A test or a replay sets
the time by a patch of this one function.
"""
from __future__ import annotations

import datetime as dt


def utcnow() -> dt.datetime:
    """Now, in UTC, with its time zone."""
    return dt.datetime.now(dt.timezone.utc)
