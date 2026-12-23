# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's wall clock as a date and a time, in one place.

A module that needs the date and the time of now calls `utcnow` here, as the
legacy code called Home Assistant's `dt_util.utcnow`. A test or a replay sets
the time by a patch of this one function.

The legacy code also read the home's local time through `dt_util.as_local` and
`dt_util.utc_from_timestamp`. Both are here under the same names, and both
follow `homeassistant/util/dt.py` of Home Assistant 2026.12.2. So a moved rule
keeps its lines with `from . import clock as dt_util`. The home's time zone
comes from the bridge's input message `home` (inputs.py). Until that message
arrives, the zone is UTC, as it is in Home Assistant before its configuration
loads.
"""
from __future__ import annotations

import datetime as dt
import zoneinfo
from typing import Any

UTC = dt.timezone.utc
DEFAULT_TIME_ZONE: dt.tzinfo = UTC


def utcnow() -> dt.datetime:
    """Now, in UTC, with its time zone."""
    return dt.datetime.now(dt.timezone.utc)


def utc_from_timestamp(timestamp: float) -> dt.datetime:
    """The UTC time of a number of seconds since 1970."""
    return dt.datetime.fromtimestamp(timestamp, tz=UTC)


def as_local(dattim: dt.datetime) -> dt.datetime:
    """A time in the home's time zone. A time with no zone counts as local already."""
    if dattim.tzinfo == DEFAULT_TIME_ZONE:
        return dattim
    if dattim.tzinfo is None:
        dattim = dattim.replace(tzinfo=DEFAULT_TIME_ZONE)
    return dattim.astimezone(DEFAULT_TIME_ZONE)


def set_time_zone(name: Any) -> bool:
    """The home's time zone by its name, such as `Europe/Berlin`. False for a name that is no zone: the zone then
    stays as it was."""
    global DEFAULT_TIME_ZONE
    try:
        DEFAULT_TIME_ZONE = zoneinfo.ZoneInfo(str(name))
    except (zoneinfo.ZoneInfoNotFoundError, ValueError, OSError, TypeError):
        return False
    return True
