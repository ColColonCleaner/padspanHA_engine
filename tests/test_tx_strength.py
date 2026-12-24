# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Each device's own strength at 1m (tx_strength.py), in ESPresense's order (T0389).

The owner, 2026-12-16: "Make sure we support per-type and per-device strength calibration at 1m with this update."
ESPresense firmware v5.0.1 main/BleFingerprint.cpp get1mRssi: the device's own value, then an iBeacon's own, then its
type's, then the TX Power Level, then the house's.

The cases of the commands and of a pinned device's value are in tests/engine/test_ws_tx_strength.py. This file keeps
the case of the live solver and the case of the panel's parts.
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
