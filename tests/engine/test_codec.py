# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's payload codec gives one result with each of its two libraries (codec.py).

Home Assistant runs the engine with orjson. A test run with no orjson uses the standard library's json. The two
differ for a key that is no text, for NaN and the infinities, and for NaN in the bytes. Each case here runs with
each library, so a value that passes in a test run cannot fail in Home Assistant for the library alone. The cases of
orjson skip where the package is not installed.
"""
from __future__ import annotations

import dataclasses
import math

import pytest

from padspan_engine import codec

LIBRARIES = ("json", "orjson")


@pytest.fixture(params=LIBRARIES)
def library(request, monkeypatch) -> str:
    """The codec with one of its two libraries."""
    if request.param == "orjson":
        monkeypatch.setattr(codec, "orjson", pytest.importorskip("orjson", reason="orjson is not installed in this Python"))
    else:
        monkeypatch.setattr(codec, "orjson", None)
    return request.param


@dataclasses.dataclass
class Reading:
    source: str
    rssi: float


def test_a_key_that_is_no_text_goes_out_as_its_text(library) -> None:
    data = codec.dumps({1: "one", 2.5: "a float", None: "nothing", "text": {7: [8]}})
    assert codec.loads(data) == {"1": "one", "2.5": "a float", "null": "nothing", "text": {"7": [8]}}
    # A bool key in an object of its own: Python takes `True` and `1` as one key of a dict.
    assert codec.loads(codec.dumps({True: "yes", False: "no"})) == {"true": "yes", "false": "no"}


def test_nan_and_each_infinity_go_out_as_null_at_each_depth(library) -> None:
    value = {"a": math.nan, "b": [math.inf, -math.inf, 1.5], "c": {"d": (math.nan, 0.0)}, "e": Reading("rx", math.nan)}
    assert codec.loads(codec.dumps(value)) == {"a": None, "b": [None, None, 1.5], "c": {"d": [None, 0.0]},
                                               "e": {"source": "rx", "rssi": None}}
    assert codec.dumps(math.nan) == b"null"
    # A value with no such number keeps each float as it is.
    assert codec.loads(codec.dumps({"x": 1.0, "y": -0.5, "z": 3})) == {"x": 1.0, "y": -0.5, "z": 3}


def test_bytes_that_hold_nan_or_an_infinity_are_no_json(library) -> None:
    for data in (b'{"a": NaN}', b"[Infinity]", b"-Infinity", b"{not json", b"\xff\xfe"):
        with pytest.raises(codec.CodecError):
            codec.loads(data)


def test_a_dataclass_goes_out_as_an_object_and_utf8_text_stays(library) -> None:
    assert codec.loads(codec.dumps(Reading("rx_hall", -60.5))) == {"source": "rx_hall", "rssi": -60.5}
    assert codec.loads(codec.dumps({"room": "Küche", "list": [Reading("rx", -1.0)]})) == {
        "room": "Küche", "list": [{"source": "rx", "rssi": -1.0}]}
    assert "Küche".encode("utf-8") in codec.dumps({"room": "Küche"})


def test_a_value_that_json_cannot_hold_is_refused(library) -> None:
    holds_itself: list = []
    holds_itself.append(holds_itself)
    for value in ({"when": object()}, {"set": {1, 2}}, holds_itself):
        with pytest.raises(codec.CodecError):
            codec.dumps(value)


def test_each_library_reads_what_the_other_wrote() -> None:
    """The two sides of a pipe need not use the same library."""
    orjson = pytest.importorskip("orjson", reason="orjson is not installed in this Python")
    value = {"devices": [{"key": "ble:02:00:00:5A:5A:41", "rssi": -60.5, "rooms": ["Hall"], 1: None, "nan": math.nan}]}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(codec, "orjson", None)
        with_json = codec.dumps(value)
        patch.setattr(codec, "orjson", orjson)
        with_orjson = codec.dumps(value)
        read_by_orjson = codec.loads(with_json)
        patch.setattr(codec, "orjson", None)
        read_by_json = codec.loads(with_orjson)
    assert read_by_orjson == read_by_json == {"devices": [{"key": "ble:02:00:00:5A:5A:41", "rssi": -60.5, "rooms": ["Hall"],
                                                          "1": None, "nan": None}]}


def test_the_test_run_says_which_library_it_has() -> None:
    """A run with no orjson tests one library of two. This case records which one a run had, in its name's place
    in the report: it passes with either, and the skipped cases above show the gap."""
    assert codec.orjson is None or hasattr(codec.orjson, "OPT_NON_STR_KEYS")
