# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's payload codec: a JSON value as bytes.

Home Assistant ships orjson on every install, so the engine uses it where it
is present. Where it is absent, such as in a test run with no Home Assistant,
the standard library's json does the same work. Both give bytes that either
one reads, so the two sides of a pipe need not use the same one.

The two libraries differ in three places, according to orjson's README (version 3.13.0,
https://github.com/ijl/orjson). The codec makes both give the same result there,
so a value that passes with one library passes with the other:

    a key that is not text   orjson refuses it unless the caller passes OPT_NON_STR_KEYS. The standard library
                             writes an int, a float, a bool or None as its text. The codec passes the option,
                             as Home Assistant's own JSON helper does.
    NaN and the infinities   orjson writes each as null. The standard library writes `NaN`, which is not JSON, or
                             raises. The codec writes null with both.
    NaN in the bytes         orjson refuses it. The standard library reads it. The codec refuses it with both.
"""

from __future__ import annotations

import dataclasses
import json
import math
from types import ModuleType
from typing import Any

orjson: ModuleType | None
try:
    import orjson
except ImportError:  # no Home Assistant beside the engine
    orjson = None


class CodecError(ValueError):
    """Bytes that are not a JSON value, or a value that JSON cannot hold."""


def _finite(value: Any) -> Any:
    """The value with null in place of each NaN and each infinity, as orjson writes them."""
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
    """What the standard library's json needs for a value that it does not know."""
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
        if orjson is not None:
            return bytes(orjson.dumps(value, option=orjson.OPT_NON_STR_KEYS))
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
        if orjson is not None:
            return orjson.loads(data)
        return json.loads(data.decode("utf-8"), parse_constant=_refuse_constant)
    except ValueError as err:
        raise CodecError(str(err)) from err
