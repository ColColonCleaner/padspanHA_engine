# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Says how two stores differ, with no value and no key that is data (CONVERSION_PLAN.md, section 8).

The round-trip test compares a store file's `data` object with the export of
the same store. On a real installation the data holds names and addresses, so
a difference names only its place and its kind:

    data.maps[].rooms.{}.name: another value
    data.points[]: another length (41 and 40)
    data.options.keep_days: a missing key

`[]` stands for each item of a list, and `{}` for each key of an object whose
keys are data, such as a room name or an address. A person can send such a line
to somebody else as it is.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Mapping

MIN_DATA_KEYS = 5
DATA_KEY = re.compile(r"[0-9:\sA-Z]")
SAME_SHAPE = 0.5
ROOT = "data"


def keys_are_data(obj: dict) -> bool:
    """True when the keys of an object are data and no names from the code.

    Five keys or more are data when each value is an object of about the same shape, or when at least half of the
    keys hold a digit, a colon, a space or a capital letter.
    """
    if len(obj) < MIN_DATA_KEYS:
        return False
    values = list(obj.values())
    if all(isinstance(v, dict) for v in values):
        first = set(values[0])
        alike = [v for v in values if (len(first & set(v)) / len(first | set(v)) if first | set(v) else 1.0) >= SAME_SHAPE]
        if len(alike) == len(values):
            return True
    return sum(1 for key in obj if DATA_KEY.search(str(key))) * 2 >= len(obj)


def _kind(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)):
        return "number"
    return {str: "text", list: "list", dict: "object"}.get(type(value), type(value).__name__)


def _walk(expected: Any, actual: Any, path: str, found: list[str]) -> None:
    kinds = _kind(expected), _kind(actual)
    if kinds[0] != kinds[1]:
        found.append(f"{path}: another type ({kinds[0]} and {kinds[1]})")
    elif isinstance(expected, dict):
        masked = keys_are_data(expected) or keys_are_data(actual)
        for key, value in expected.items():
            place = f"{path}.{{}}" if masked else f"{path}.{key}"
            if key in actual:
                _walk(value, actual[key], place, found)
            else:
                found.append(f"{place}: a missing key")
        for key in actual:
            if key not in expected:
                found.append(f"{path}.{{}}: an extra key" if masked else f"{path}.{key}: an extra key")
    elif isinstance(expected, list):
        if len(expected) != len(actual):
            found.append(f"{path}: another length ({len(expected)} and {len(actual)})")
        for one, other in zip(expected, actual):
            _walk(one, other, f"{path}[]", found)
    elif expected != actual:
        found.append(f"{path}: another value")


def differences(expected: Any, actual: Any, allowed: Mapping[str, str] | None = None) -> list[str]:
    """Each difference between two values as `<path>: <kind>`, sorted, and each line once with its count.

    `allowed` names each path whose difference is no fault, with the reason. Such a path gives no line.
    """
    found: list[str] = []
    _walk(expected, actual, ROOT, found)
    counted = Counter(line for line in found if line.split(": ", 1)[0] not in (allowed or {}))
    return [line if n == 1 else f"{line} ({n} times)" for line, n in sorted(counted.items())]
