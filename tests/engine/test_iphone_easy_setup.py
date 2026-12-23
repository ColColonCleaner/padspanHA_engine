# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""An ordinary household gets its iPhone tracked without outside help (2026-12-13).

- An iPhone's row on the Overview never gets the Android steps or "already
  tracked via iBeacon", whatever the iPhone setting says; its Setup opens the
  key reader's steps, named and given to its person (the Home Assistant person
  whose trackers include the phone's own), and a key linked to that person or
  labelled for the phone shows the row done, with its room.
- Every way of saving a key asks its name and whose it is, and links it the
  one way (views/iphone_irk.js linkKey).
- Bluetooth → ESPHome Configs has the key reader's ready-made config.
- The room-scan walk-through says up front when the phone has no LiDAR
  (apple_models.py, the one table).

tests/js/iphone_easy.mjs runs the shipped overview.js, bluetooth.js and rough_plan.js.
"""

from __future__ import annotations

import pytest

from padspan_engine import apple_models as AM


# ── The LiDAR table ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("model,has", [
    ("iPhone13,3", True), ("iPhone13,4", True), ("iPhone16,1", True), ("iPhone18,1", True), ("iPhone18,2", True),
    ("iPad8,9", True), ("iPad8,12", True), ("iPad13,4", True), ("iPad14,6", True), ("iPad16,3", True),
    ("iPhone18,3", False), ("iPhone18,4", False), ("iPhone17,5", False), ("iPhone13,2", False), ("iPhone14,6", False),
    ("iPhone12,3", False), ("iPhone10,6", False), ("iPhone1,1", False), ("iPod9,1", False),
    ("iPad8,1", False), ("iPad8,8", False), ("iPad7,3", False), ("iPad13,18", False), ("iPad16,8", False),
    # Unknown: newer than the table, an identifier it has no row for, not an identifier at all.
    ("iPhone19,1", None), ("iPhone18,9", None), ("iPad17,1", None), ("iPad9,1", None),
    ("iPhone 17", None), ("", None), (None, None), ("MacBookPro18,3", None), ("Watch7,1", None),
])
def test_lidar_is_said_only_where_known(model, has):
    assert AM.lidar(model) is has


def test_the_table_names_what_it_knows():
    assert AM.marketing_name("iPhone18,3") == "iPhone 17"
    assert AM.marketing_name("iPhone16,1") == "iPhone 15 Pro"
    assert AM.marketing_name("iPhone10,6") == ""          # known to have none by its age, not named
    assert not set(AM.LIDAR) & set(AM.NO_LIDAR)
    # Every Pro iPhone from the 12 Pro on has it; no other iPhone does.
    assert all("Pro" in n for k, n in AM.LIDAR.items() if k.startswith("iPhone"))
    assert not any("Pro" in n for k, n in AM.NO_LIDAR.items() if k.startswith("iPhone") and not k.startswith("iPhone12,"))
    assert AM.is_apple_handheld("iPad16,3") and not AM.is_apple_handheld("MacBookPro18,3")
