# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Each paid feature asks for its own add-on (the owner, 2026-11-25).

Pro includes every add-on; an add-on unlocks only its own part; a Bright key
keeps what it had. For each install (free, free with one add-on, Bright, Pro):

  audio       the ⋯ line / Settings → Atlas → Audio, the sheet's Audio, the map's speaker
  alarm       Arm and Disarm, the emergency lights test (and its WS handlers), the door card,
              Door Openers and the relay wizard's openers and lock, linking them in the builder
  wifi        the Wi-Fi coverage tab
  climate     the ♨ Heatmap (both hosts, the Settings row)
  timetravel  Full house activity, which draws only what the install may show
  vacation    Vacation Mode and the whole-house presets (bar and scene row)
  looks       the four panel themes; Showcase, its themes, the forest and the Look presets, never placement
  forensics   recording, forensics_enabled
  insights    Busy Times and Locate, locate_self_key — "Presence insights", never the free Insights tab
  maps        Advanced map creation, NOT ON SALE YET (it comes with the free 3D house): AI plan reading (the Plans
              tool, Line up plans, Rooms from plans, the rooms helper), reading a photo, a RoomPlan scan into the
              3D house, Furniture from scans: Pro or maps now; the basic LiDAR scan -> floor plan stays everyone's
              until maps is on sale; nothing offers it until then

Run in node: tests/js/addon_gates.mjs (editions, lights_map, settings, devices,
busy_times, locate) and tests/js/lights_panel_lifecycle.mjs (the sidebar's
alarm, emergency lights and Audio); the replay in tests/test_house_activity.py;
the emergency WS handlers in tests/test_emergency_test.py.
"""

from __future__ import annotations
from types import SimpleNamespace

import pytest
from padspan_engine import licence
from padspan_engine.const import DATA_SETTINGS, DOMAIN


# The engine holds no licence key: the bridge sends what a key allows in the input `features`. Each answer is what
# the bridge's licence rules give for the legacy case's key. A key that holds Forensics or Presence insights holds
# both (the bridge's ADDON_PART_OF), and a Pro key allows each add-on.
_ADDON_FORENSICS = {"tier": "free", "addons": ["forensics", "insights"]}
_ADDON_INSIGHTS = {"tier": "free", "addons": ["forensics", "insights"]}
_PRO = {"tier": "pro", "addons": list(licence.ADDONS)}
_BRIGHT = {"tier": "bright", "addons": []}


def _hass(settings: dict, answer: dict | None) -> SimpleNamespace:
    engine = SimpleNamespace(data={DOMAIN: {DATA_SETTINGS: SimpleNamespace(data=dict(settings))}})
    if answer is not None:
        licence.take_input(engine, answer)
    return engine


@pytest.mark.parametrize("answer, records", [
    (None, False), (_ADDON_FORENSICS, True), (_ADDON_INSIGHTS, True), (_PRO, True), (_BRIGHT, False),
])
def test_forensics_records_with_the_forensics_add_on(answer: dict | None, records: bool) -> None:
    from padspan_engine.forensics_store import _recording_enabled
    assert _recording_enabled(_hass({"forensics_enabled": True, "data_mode": "live"}, answer)) is records
