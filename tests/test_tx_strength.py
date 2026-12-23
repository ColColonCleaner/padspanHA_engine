# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Each device's own strength at 1m (tx_strength.py), in ESPresense's order (T0389).

The owner, 2026-12-16: "Make sure we support per-type and per-device strength calibration at 1m with this update."
ESPresense firmware v5.0.1 main/BleFingerprint.cpp get1mRssi: the device's own value, then an iBeacon's own, then its
type's, then the TX Power Level, then the house's.
"""

from __future__ import annotations

import math

from custom_components.padspan_ha import tx_strength as tx

HOUSE = -59.0


def _placed(loud_db: float, own: float | None, seed: int = 4) -> tuple[float, float]:
    """Where the live solver puts a tag at (9.0, 2.5) that reads loud_db louder than the usual tag, with its own
    strength at 1m set to own (None: not set)."""
    import random  # noqa: PLC0415

    from tests.test_honest_accuracy import S2A, S2F, ROOMS, make_coord, rssi_at  # noqa: PLC0415
    coord = make_coord()
    coord._tx_1m = {"devices": {"tag": own}} if own is not None else {}
    rng = random.Random(seed)
    for t in range(30):
        r = {s: v + loud_db for s, v in rssi_at(9.0, 2.5, rng, sd=1.0).items()}
        coord._smooth_room("tag", "AA:00:00:00:00:09", {"AA:00:00:00:00:09": r}, S2A, 3, 2, S2F, ROOMS, 1000.0 + 10.0 * t)
    p = coord._spatial_position["tag"]
    return p["x_m"], p["y_m"]


def test_a_loud_and_a_quiet_tag_with_their_own_strengths_are_placed_alike():
    """The owner, 2026-12-16: "a loud beacon in the same location as a quiet beacon should get the exact same location
    if the model has learned enough". The made-up house's usual tag reads -59dBm at 1m (rssi_at)."""
    loud, quiet = _placed(8.0, None), _placed(-8.0, None)
    loud_own, quiet_own = _placed(8.0, -51.0), _placed(-8.0, -67.0)
    assert math.dist(loud, quiet) > 2.0
    assert math.dist(loud_own, quiet_own) < 0.1 * math.dist(loud, quiet), (loud_own, quiet_own)
    assert math.dist(loud_own, (9.0, 2.5)) < math.dist(loud, (9.0, 2.5))


def _hass_with_cal():
    from types import SimpleNamespace  # noqa: PLC0415
    from unittest.mock import AsyncMock, MagicMock  # noqa: PLC0415

    from custom_components.padspan_ha.const import DATA_CALIBRATION, DOMAIN  # noqa: PLC0415
    cal = SimpleNamespace(data={"points": []}, store=SimpleNamespace(async_save=AsyncMock()))
    hass = MagicMock()
    hass.data = {DOMAIN: {DATA_CALIBRATION: cal}}
    return hass, cal


async def test_the_commands_set_and_clear_a_devices_value_and_a_types_amount():
    from unittest.mock import MagicMock  # noqa: PLC0415

    from custom_components.padspan_ha import ws_tx_strength as ws  # noqa: PLC0415
    hass, cal = _hass_with_cal()
    conn = MagicMock()
    await ws.ws_tx_strength_device_set(hass, conn, {"id": 1, "key": "ble:AA", "rssi_1m": -63.04})
    await ws.ws_tx_strength_type_set(hass, conn, {"id": 2, "device_type": "nut", "amount_db": -2})
    assert cal.data["tx_1m"] == {"devices": {"ble:AA": -63.0}, "types": {"nut": -2.0}}
    out = conn.send_result.call_args.args[1]
    assert out["types"]["nut"] == -2.0 and out["types"]["tile"] == 2.0 and out["types_set"] == ["nut"]
    await ws.ws_tx_strength_device_set(hass, conn, {"id": 3, "key": "ble:AA", "rssi_1m": None})
    await ws.ws_tx_strength_type_set(hass, conn, {"id": 4, "device_type": "nut", "amount_db": None})
    assert cal.data["tx_1m"] == {"devices": {}, "types": {}}
    assert cal.store.async_save.await_count == 4


def test_a_pinned_devices_value_is_worked_out_from_the_receivers_on_its_floor():
    from types import SimpleNamespace  # noqa: PLC0415

    from custom_components.padspan_ha import ws_tx_strength as ws  # noqa: PLC0415
    rx = {"a": (0.0, 0.0, "main"), "b": (6.0, 0.0, "main"), "c": (0.0, 6.0, "main"), "up": (1.0, 1.0, "upper")}
    coord = SimpleNamespace(_scanner_positions=rx, _scanner_abs_z={s: 1.0 for s in rx}, _floor_bases={"main": 0.0},
                            _pl_fits={})
    pin = {"x_m": 2.0, "y_m": 2.0, "floor_id": "main"}
    reads = {s: -65.0 - 25.0 * math.log10(math.hypot(2.0 - p[0], 2.0 - p[1])) for s, p in rx.items() if p[2] == "main"}
    reads["up"] = -40.0                                         # another floor's receiver says nothing here
    assert ws.pin_value(coord, pin, reads, HOUSE, 2.5) == -65.0


def test_the_panels_parts_set_clear_and_take_a_pins_value_only_on_set():
    """views/tx_strength_ui.js run in node (tests/js/tx_strength_ui.mjs): a device's row and the type table."""
    import json  # noqa: PLC0415
    import shutil  # noqa: PLC0415
    import subprocess  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415

    import pytest  # noqa: PLC0415
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    root = Path(__file__).resolve().parents[1]
    r = subprocess.run([node, str(root / "tests" / "js" / "tx_strength_ui.mjs"), str(root)], capture_output=True,
                       text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert len(out["cases"]) == 12 and all(out["cases"].values()), out["failures"]
