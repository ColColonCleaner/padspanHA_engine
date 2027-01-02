# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Small readers of a store file, which give an empty value where the file has another type."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any, Mapping


def as_dict(data: Mapping[str, Any], key: str) -> dict[str, Any]:
    found = data.get(key)
    return found if isinstance(found, dict) else {}


def as_list(data: Mapping[str, Any], key: str) -> list[Any]:
    found = data.get(key)
    return found if isinstance(found, list) else []


def as_number(value: Any) -> float | None:
    """A finite number, or None."""
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def as_points(data: Mapping[str, Any], key: str) -> list[tuple[float, float]]:
    """A list of places with an x and a y. One place that nothing can read makes the whole list empty."""
    found = []
    for point in as_list(data, key):
        x, y = (as_number(value) for value in point) if isinstance(point, list) and len(point) == 2 else (None, None)
        if x is None or y is None:
            return []
        found.append((x, y))
    return found


def time_ms(text: Any) -> int | None:
    """A time such as `2026-12-31T08:00:00+00:00`, in Unix milliseconds."""
    try:
        time = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return round(time.timestamp() * 1000) if time.tzinfo else None
