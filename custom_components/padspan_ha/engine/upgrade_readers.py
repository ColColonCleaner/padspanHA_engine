# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Small readers of a store file, which give an empty value where the file has another type."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime
from typing import Any

# A number of seconds below it also fits a column as milliseconds.
LARGEST_NUMBER = 1e15
COLOR = re.compile(r"#[0-9A-Fa-f]{6}")
# A word such as `wood_floor`, which a person or a later version can add.
FREE_WORD = re.compile(r"[a-z][a-z0-9_]*")


def dict_of(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def as_dict(data: Mapping[str, Any], key: str) -> dict[str, Any]:
    return dict_of(data.get(key))


def as_list(data: Mapping[str, Any], key: str) -> list[Any]:
    found = data.get(key)
    return found if isinstance(found, list) else []


def as_number(value: Any) -> float | None:
    """A number, or None. Nothing that the pre-engine version stored is as large as `LARGEST_NUMBER`."""
    is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
    return value if is_number and abs(value) < LARGEST_NUMBER else None


def as_size(value: Any) -> float | None:
    """A width, a depth or a height, which is above 0."""
    found = as_number(value)
    return found if found is not None and found > 0 else None


def as_z(value: Any) -> float | None:
    """A height above the floor, in its range."""
    found = as_number(value)
    return None if found is None else in_range(found)


def in_range(z_m: float) -> float:
    """The database holds no height below -50m or above 100m."""
    return min(max(z_m, -50.0), 100.0)


def as_word(value: Any) -> str:
    """A text, or an empty one."""
    return value if isinstance(value, str) else ""


def as_color(value: Any) -> str | None:
    """A color such as `#a0b1c2`, in lower case."""
    return value.lower() if COLOR.fullmatch(as_word(value)) else None


def as_points(data: Mapping[str, Any], key: str) -> list[tuple[float, float]]:
    """A list of places with an x and a y. One place that nothing can read makes the whole list empty."""
    found = []
    for point in as_list(data, key):
        x, y = (as_number(value) for value in point) if isinstance(point, list) and len(point) == 2 else (None, None)
        if x is None or y is None:
            return []
        found.append((x, y))
    return found


def minute_of_day(text: Any) -> int | None:
    """A time such as `08:00`, in minutes after midnight."""
    found = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", text) if isinstance(text, str) else None
    return int(found[1]) * 60 + int(found[2]) if found else None


def minutes_between(text: Any) -> tuple[int, int] | None:
    """A span such as `22:00-06:00`, as the minutes after midnight of its start and its end."""
    start, _, end = text.partition("-") if isinstance(text, str) else ("", "", "")
    found = (minute_of_day(start), minute_of_day(end))
    return None if found[0] is None or found[1] is None else (found[0], found[1])


def seconds_ms(seconds: Any) -> int | None:
    """A time in seconds, in Unix milliseconds. 0 is no time."""
    found = as_number(seconds)
    return None if found is None or found <= 0 else round(found * 1000)


def time_ms(text: Any) -> int | None:
    """A time such as `2026-12-31T08:00:00+00:00`, in Unix milliseconds."""
    try:
        time = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return round(time.timestamp() * 1000) if time.tzinfo else None
