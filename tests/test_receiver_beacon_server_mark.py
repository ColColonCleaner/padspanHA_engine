# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""With Receivers as beacons on, the Beacon Tune map draws where the server places each receiver's own
beacon, as it draws a pinned beacon's server mark (calibration.js, T0389).

calibration.js _receiverBeaconKey must give the key that receiver_beacons.receiver_beacon_key gives,
or the map finds no object for the receiver.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.product_source import module_file

_ROOT = Path(__file__).resolve().parents[1]
_CAL = _ROOT / "custom_components" / "padspan_ha" / "www" / "padspan-ha" / "views" / "calibration.js"
_RB_PATH = module_file("receiver_beacons.py")
_spec = importlib.util.spec_from_file_location("receiver_beacons_mark", _RB_PATH)
RB = importlib.util.module_from_spec(_spec)
sys.modules["receiver_beacons_mark"] = RB
_spec.loader.exec_module(RB)
_NODE = shutil.which("node")

_SOURCES = ["90:AA:5A:5A:5A:0F", "90:A9:5A:5A:5A:0C", "90-a9-5a-5a-5a-0b", "10:A0:5A:5A:5A:01", "hci0", ""]

_HARNESS = r"""
const src = require("fs").readFileSync(process.argv[1], "utf8").replace(/\r\n/g, "\n");
const a = src.indexOf("function _receiverBeaconKey(source) {");
const b = src.indexOf("\n}\n", a);
const f = new Function(src.slice(a, b + 2) + "\nreturn _receiverBeaconKey;")();
console.log(JSON.stringify(JSON.parse(process.argv[2]).map(f)));
"""


def test_the_panel_key_is_the_server_key() -> None:
    if _NODE is None:
        pytest.skip("node is not installed")
    res = subprocess.run([_NODE, "-e", _HARNESS, str(_CAL), json.dumps(_SOURCES)],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert res.returncode == 0, res.stderr[-2000:]
    got = json.loads(res.stdout.strip().splitlines()[-1])
    want = [(RB.receiver_beacon_key(s) or "").lower() or None for s in _SOURCES]
    assert got == want
    assert got[0] != got[1]


_POS_HARNESS = r"""
const src = require("fs").readFileSync(process.argv[1], "utf8").replace(/\r\n/g, "\n");
const a = src.indexOf("function _bkPosText(ctx, bk, mapId) {");
const b = src.indexOf("\n}\n", a);
const mapFracToMetres = (tf, x, y) => [x * tf.w, y * tf.h];
const f = new Function("mapFracToMetres", src.slice(a, b + 2) + "\nreturn _bkPosText;")(mapFracToMetres);
const ctx = { state: { model: { beacon_positions_m: { "ble:AA": { x_m: 4.471, y_m: 8.07 } }, map_transforms: { m1: { w: 10, h: 20 } } } } };
console.log(JSON.stringify([
  f(ctx, { key: "ble:AA", x: 0.2, y: 0.024 }, "m1"),
  f(ctx, { key: "ble:BB", x: 0.2, y: 0.024 }, "m1"),
  f(ctx, { key: "ble:BB", x: 0.2, y: 0.024 }, "m2"),
]));
"""


def test_a_position_shows_in_metres() -> None:
    """The operator: 'Just show "Pos:" as meters always.' A pinned beacon gives its pin in metres, a placed
    one its spot through the plan's transform, and only a plan with no scale a percent (T0389)."""
    if _NODE is None:
        pytest.skip("node is not installed")
    res = subprocess.run([_NODE, "-e", _POS_HARNESS, str(_CAL)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert res.returncode == 0, res.stderr[-2000:]
    assert json.loads(res.stdout.strip().splitlines()[-1]) == ["4.47, 8.07 m", "2.00, 0.48 m", "20.0%, 2.4%"]
    src = _CAL.read_text(encoding="utf-8")
    assert 'tipParts.push(t("Pos: {pos}", { pos: _bkPosText(ctx, bk, m.id) }));' in src
    assert "const _posTxt = _bkPosText(ctx, bk, map.id);" in src and "const _bkPos = _bkPosText(ctx, bk, mapObj?.id);" in src


def test_the_map_draws_the_mark_only_with_the_option_on() -> None:
    """calibration.js render() draws Beacon Tune on the dom shim (tests/js/beacon_tune_lists.mjs): the mark shows
    with the option on and the server's place away from the receiver, and not otherwise."""
    if _NODE is None:
        pytest.skip("node is not installed")
    res = subprocess.run([_NODE, str(_ROOT / "tests" / "js" / "beacon_tune_lists.mjs"), str(_ROOT).replace("\\", "/")],
                         capture_output=True, text=True, encoding="utf-8", timeout=120)
    lines = [ln for ln in res.stdout.strip().splitlines() if ln.startswith("{")]
    assert lines, res.stderr[-3000:]
    cases = json.loads(lines[-1])["cases"]
    marks = {k: v for k, v in cases.items() if "mark" in k}
    assert len(marks) == 5 and all(v == "ok" for v in marks.values()), marks
