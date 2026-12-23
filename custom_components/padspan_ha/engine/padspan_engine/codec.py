# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's payload codec: a JSON value as bytes.

Home Assistant ships orjson on every install, so the engine uses it where it
is present. Where it is absent, such as in a test run with no Home Assistant,
the standard library's json does the same work. Both give bytes that either
one reads, so the two sides of a pipe need not use the same one.
"""
from __future__ import annotations

import dataclasses
import json
from typing import Any

try:
    import orjson
except ImportError:  # no Home Assistant beside the engine
    orjson = None


class CodecError(ValueError):
    """Bytes that are no JSON value, or a value that JSON cannot hold."""


def _plain(value: Any) -> Any:
    """What the standard library's json needs for a value that it does not know."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.asdict(value)
    raise TypeError(f"a {type(value).__name__} is no JSON value")


def dumps(value: Any) -> bytes:
    """The bytes of a JSON value. A dataclass goes out as an object."""
    try:
        if orjson is not None:
            return orjson.dumps(value)
        return json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False, default=_plain).encode("utf-8")
    except (TypeError, ValueError) as err:
        raise CodecError(str(err)) from err


def loads(data: bytes) -> Any:
    """The JSON value of the bytes."""
    try:
        if orjson is not None:
            return orjson.loads(data)
        return json.loads(data.decode("utf-8"))
    except ValueError as err:
        raise CodecError(str(err)) from err
