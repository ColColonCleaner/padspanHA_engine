# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's payload codec writes only JSON, and reads only JSON (codec.py)."""

from __future__ import annotations

import dataclasses
import math

import pytest

from padspan_engine import codec


@dataclasses.dataclass
class Reading:
    source: str
    rssi: float


def test_a_key_that_is_no_text_goes_out_as_its_text() -> None:
    data = codec.dumps({1: "one", 2.5: "a float", None: "nothing", "text": {7: [8]}})
    assert codec.loads(data) == {"1": "one", "2.5": "a float", "null": "nothing", "text": {"7": [8]}}
    # A bool key in an object of its own: Python treats `True` and `1` as one key of a dict.
    assert codec.loads(codec.dumps({True: "yes", False: "no"})) == {"true": "yes", "false": "no"}


def test_nan_and_each_infinity_go_out_as_null_at_each_depth() -> None:
    value = {"a": math.nan, "b": [math.inf, -math.inf, 1.5], "c": {"d": (math.nan, 0.0)}, "e": Reading("rx", math.nan)}
    assert codec.loads(codec.dumps(value)) == {
        "a": None,
        "b": [None, None, 1.5],
        "c": {"d": [None, 0.0]},
        "e": {"source": "rx", "rssi": None},
    }
    assert codec.dumps(math.nan) == b"null"
    # A value with no such number keeps each float as it is.
    assert codec.loads(codec.dumps({"x": 1.0, "y": -0.5, "z": 3})) == {"x": 1.0, "y": -0.5, "z": 3}


def test_bytes_that_hold_nan_or_an_infinity_are_no_json() -> None:
    for data in (b'{"a": NaN}', b"[Infinity]", b"-Infinity", b"{not json", b"\xff\xfe"):
        with pytest.raises(codec.CodecError):
            codec.loads(data)


def test_a_dataclass_goes_out_as_an_object_and_utf8_text_stays() -> None:
    assert codec.loads(codec.dumps(Reading("rx_hall", -60.5))) == {"source": "rx_hall", "rssi": -60.5}
    assert codec.loads(codec.dumps({"room": "Küche", "list": [Reading("rx", -1.0)]})) == {
        "room": "Küche",
        "list": [{"source": "rx", "rssi": -1.0}],
    }
    assert "Küche".encode() in codec.dumps({"room": "Küche"})


def test_a_value_that_json_cannot_hold_is_refused() -> None:
    holds_itself: list = []
    holds_itself.append(holds_itself)
    for value in ({"when": object()}, {"set": {1, 2}}, holds_itself):
        with pytest.raises(codec.CodecError):
            codec.dumps(value)


def test_lists_that_are_too_deep_are_refused() -> None:
    with pytest.raises(codec.CodecError):
        codec.loads(b"[" * 200_000 + b"]" * 200_000)


def test_the_codec_uses_no_library_with_a_known_fault() -> None:
    """orjson 3.13.0 can write past the end of a buffer, and a Bluetooth device near the house can send the text for it."""
    assert not hasattr(codec, "orjson")
