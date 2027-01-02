# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's payload codec: a JSON value as bytes, and back.

It uses Python's own json. Home Assistant ships orjson, which is faster, but its newest version, 3.13.0, has known faults
with no correction. CVE-2026-111186 is one: a list with texts before numbers can write past the end of a buffer. A message
of the engine has such lists, and a text in it can come from any Bluetooth device near the house, such as a name.
For a message of 48KB, json needs about 1.4ms more to write it.
"""

from __future__ import annotations

import dataclasses
import json
import math
from typing import Any


class CodecError(ValueError):
    """Bytes that are not a JSON value, or a value that JSON cannot hold."""


def _finite(value: Any) -> Any:
    """The value with null in place of each NaN and each infinity, which JSON cannot hold."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {key: _finite(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite(item) for item in value]
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return _finite(dataclasses.asdict(value))
    return value


def _plain(value: Any) -> Any:
    """What json needs for a value that it does not know."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.asdict(value)
    raise TypeError(f"a {type(value).__name__} is not a JSON value")


def _text(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False, default=_plain)


def _refuse_constant(name: str) -> Any:
    raise ValueError(f"{name} is not a JSON value")


def dumps(value: Any) -> bytes:
    """The bytes of a JSON value. A dataclass goes out as an object."""
    try:
        try:
            return _text(value).encode("utf-8")
        except ValueError:
            # A NaN or an infinity: the second pass writes null in its place. A value with none pays for one pass.
            return _text(_finite(value)).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as err:  # RecursionError: a value that holds itself
        raise CodecError(str(err) or type(err).__name__) from err


def loads(data: bytes) -> Any:
    """The JSON value of the bytes."""
    try:
        return json.loads(data.decode("utf-8"), parse_constant=_refuse_constant)
    except (ValueError, RecursionError) as err:  # RecursionError: lists in lists, too deep to read
        raise CodecError(str(err)) from err
