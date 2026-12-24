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


def test_the_maps_edit_rule() -> None:
    from padspan_engine.ws_house3d import _maps_edit
    data = {"pieces": {"fur_b": {"origin": "build"}, "fur_i": {"origin": "import"}}, "figures": {"person.a": {"origin": "build"}}}
    assert _maps_edit(data, {"id": 1, "type": "x", "pieces": {"fur_n": {"origin": "import"}, "fur_i": None}})
    assert _maps_edit(data, {"pieces": {"fur_p": {"origin": "photo"}}, "openings": {"d": {}}, "figures": {"person.b": {"origin": "photo"}}})
    assert not _maps_edit(data, {"pieces": {"fur_b": None}}), "a piece built by hand is Pro's to remove"
    assert not _maps_edit(data, {"pieces": {"fur_b": {"origin": "import"}}}), "nor to overwrite"
    assert not _maps_edit(data, {"figures": {"person.a": {"origin": "photo"}}})
    assert not _maps_edit(data, {"lights": {}}) and not _maps_edit(data, {"heights_set": []})
