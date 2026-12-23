# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The remembered WLED look and the requests that put it back (wled_look.py).

Pure functions: what is captured, what a turn-on sends and in what order,
what is never sent, how a reply is compared, how a team's brightness is
shared. The device rules they rely on are WLED's own (json.cpp 0.14-16);
tests/wled_fake.py replays the requests through them.
"""

from __future__ import annotations

import asyncio
import copy
import json

import pytest

from custom_components.padspan_ha import wled_look as L
from custom_components.padspan_ha import ws_wled as W
from tests.wled_fake import FakeWled, simple_device

# Quin-Kitchen-Valance (.2.118), captured 2026-09-27 (GET only): a 5-channel
# PWM output (RGB+CCT, manual white) + 30 RGB LEDs, two segments.
_Q118_SEG = [
    {"id": 0, "start": 0, "stop": 1, "len": 1, "grp": 1, "spc": 0, "of": 0, "on": True, "frz": False, "bri": 255,
     "cct": 127, "set": 0, "col": [[255, 160, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]], "fx": 0, "sx": 128, "ix": 128,
     "pal": 0, "c1": 128, "c2": 128, "c3": 16, "sel": True, "rev": False, "mi": False, "o1": False, "o2": False,
     "o3": False, "si": 0, "m12": 0},
    {"id": 1, "start": 1, "stop": 31, "len": 30, "grp": 1, "spc": 0, "of": 0, "on": True, "frz": False, "bri": 255,
     "cct": 127, "set": 0, "col": [[255, 160, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]], "fx": 0, "sx": 128, "ix": 128,
     "pal": 0, "c1": 128, "c2": 128, "c3": 16, "sel": True, "rev": False, "mi": False, "o1": False, "o2": False,
     "o3": False, "si": 0, "m12": 0},
]
_Q118_STATE = {"on": True, "bri": 128, "transition": 7, "ps": -1, "pl": -1, "ledmap": 0,
               "nl": {"on": False, "dur": 60, "mode": 1, "tbri": 0, "rem": -1},
               "udpn": {"send": False, "recv": True, "sgrp": 1, "rgrp": 1}, "lor": 0, "mainseg": 0, "seg": _Q118_SEG}
_Q118_INFO = {"ver": "0.15.0-b7", "arch": "esp32", "mac": "28562f551738", "fxcount": 187,
              "leds": {"count": 31, "seglc": [7, 1], "lc": 7, "rgbw": True, "cct": 4, "maxseg": 32}}

# QuinLED Far West Valance: hw.led from PadSpan's 09-23 21:29 backup and from
# the live device on 09-27 (someone changed output 2 and output 1's white mode).
_FW_BUSES_0923 = [
    {"start": 0, "len": 1, "pin": [2, 4, 12, 32, 33], "order": 1, "rev": False, "skip": 0, "type": 45, "ref": False,
     "rgbwm": 0, "freq": 19531, "maxpwr": 0, "ledma": 0},
    {"start": 1, "len": 78, "pin": [5], "order": 1, "rev": False, "skip": 0, "type": 22, "ref": False, "rgbwm": 0,
     "freq": 0, "maxpwr": 250, "ledma": 255}]
_FW_BUSES_0927 = [
    {**_FW_BUSES_0923[0], "rgbwm": 2, "freq": 9765},
    {**_FW_BUSES_0923[1], "type": 30, "maxpwr": 0}]


def _fw_cfg(buses):
    return {"hw": {"led": {"total": 79, "maxpwr": 0, "ledma": 0, "cct": False, "cr": False, "ic": False, "cb": 0,
                           "fps": 42, "rgbwm": 255, "ld": True, "ins": buses}},
            "light": {"scale-bri": 100, "gc": {"bri": 1, "col": 1, "val": 2.8}}}


def _look(state=None, info=None, cfg=None):
    return L.capture({"state": copy.deepcopy(state or _Q118_STATE), "info": info or _Q118_INFO},
                     cfg or _fw_cfg(_FW_BUSES_0923), by="test", at=1000.0)


def _many_segments(n: int) -> dict:
    segs = [{**_Q118_SEG[1], "id": i, "start": i * 10, "stop": i * 10 + 10, "n": f"part {i}"} for i in range(n)]
    return {**_Q118_STATE, "seg": segs}


def test_esp8266_gets_at_most_8_segments_per_request_esp32_24():
    st = _many_segments(16)                              # the ESP8266 maximum
    look = _look(st)
    e8266 = L.Ctx({"arch": "esp8266", "leds": {"count": 300, "rgbw": True}})
    bodies = L.on_bodies(look["state"], {**st, "on": False}, e8266, bri=50, tt=7, dark=True)
    assert [len(b.get("seg") or []) for b in bodies] == [8, 8, 0]
    assert all(L.body_bytes(b) <= W.MAX_BODY_ESP8266 for b in bodies)
    ids = [s["id"] for b in bodies for s in b.get("seg") or []]
    assert ids == sorted(ids) == list(range(16)), "segment ids go up in order"
    lit = L.on_bodies(look["state"], st, e8266, bri=50, tt=7, dark=False)
    assert [("on" in b, b["tt"]) for b in lit] == [(False, 7), (True, 7)], "every chunk carries tt, the last on/bri"
    e32 = L.Ctx({"arch": "esp32", "leds": {"count": 300, "rgbw": True}})
    st30 = _many_segments(30)
    b32 = L.on_bodies(_look(st30)["state"], {**st30, "on": False}, e32, bri=50, tt=7, dark=True)
    assert [len(b.get("seg") or []) for b in b32] == [24, 6, 0]
    assert all(L.body_bytes(b) <= W.MAX_BODY_ESP32 for b in b32)


# ── through the device's own rules (tests/wled_fake.py) ──────────────────────


def _run(fake: FakeWled, bodies: list[dict]) -> dict:
    reply = None
    for b in bodies:
        reply = asyncio.run(fake.handle("POST", "json/state", b))
    return reply


@pytest.mark.parametrize("arch,segs", [("esp32", 2), ("esp8266", 1), ("esp32", 5)])
def test_the_requests_reproduce_the_look_on_a_scrambled_device(arch, segs):
    dev = simple_device(arch=arch, segs=segs)
    si = {"state": dev.serialize_state(), "info": dev.serialize_info()}
    look = L.capture(si, dev.cfg, by="t", at=0)
    look["state"]["seg"][0].update(col=[[10, 20, 30, 200], [0, 0, 0, 0], [0, 0, 0, 0]], cct=40, bri=150)
    # Something else changed everything, added a segment and switched sync on.
    _run(dev, [{"seg": [{"id": s["id"], "col": [[1, 2, 3]], "fx": 9, "bri": 20, "on": False} for s in look["state"]["seg"]]
                + [{"id": segs, "start": 0, "stop": 1}], "udpn": {"sgrp": 1, "rgrp": 1, "send": True}},
               {"on": False}])
    ctx = L.Ctx(dev.serialize_info())
    live = dev.serialize_state()
    bodies = L.on_bodies(look["state"], live, ctx, bri=77, tt=7, dark=True)
    for b in bodies[:-1]:
        _run(dev, [b])
        assert dev.serialize_state()["on"] is False, "the strip stays dark while the look is set"
    got = _run(dev, bodies[-1:])
    assert L.compare(look["state"], got, ctx, on=True, bri=77, exact=True) == []
    assert got["seg"][0]["col"][0] == [10, 20, 30, 200], "W survives: 4 values were sent"


def test_a_3_value_colour_would_have_zeroed_w():
    """Why 4 values: WLED builds rgbw={0,0,0,0} and copies what is sent."""
    dev = simple_device()
    _run(dev, [{"seg": [{"id": 0, "col": [[10, 20, 30, 200]]}]}])
    assert dev.serialize_state()["seg"][0]["col"][0] == [10, 20, 30, 200]
    _run(dev, [{"seg": [{"id": 0, "col": [[10, 20, 30]]}]}])
    assert dev.serialize_state()["seg"][0]["col"][0] == [10, 20, 30, 0]


def test_sync_off_is_a_live_rgrp_0_recv_does_nothing_from_015():
    dev = simple_device(ver="0.15.3")
    _run(dev, [{"udpn": {"recv": False}}])
    assert dev.serialize_state()["udpn"]["rgrp"] == 1, "0.15+ ignores recv"
    _run(dev, [{"udpn": dict(L.UDPN_OFF)}])
    assert L.udpn_ok(dev.serialize_state())
    old = simple_device(ver="0.14.4")
    _run(old, [{"udpn": {"recv": False}}])
    assert old.serialize_state()["udpn"]["recv"] is False
