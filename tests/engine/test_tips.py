# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Feature tips (views/tips.js, tips.py; 2026-11-26).

1. The picker, the state, the page's one tip, the Overview's card and its slot, the Atlas's quiet line, Settings'
   Tips card and the ⋯ list's tip are run in tests/js/tips.mjs: licence, fit, used/seen/dismissed, the 7-day and
   24-hour waits, popularity only as a tie-break, the places, Basic, never on a wall.
2. Here: one catalogue everywhere (views/tips.js, tips.py, server/telemetry_summary.py); the settings and their
   cleaning; the update check keeping the ranking; the report's words; version.php's merge; the summary's section and
   ranking; where the tip is drawn (the Overview's slot, only the Atlas's adjustment places, never a wall).
"""

from __future__ import annotations
from padspan_engine import tips
NOW = 1_790_000_000.0


def test_the_state_is_cleaned_and_bounded() -> None:
    raw = {"seen": {"audio": NOW - 50, "nope": NOW, "heatmap": NOW + 3 * 86400, "edgecut": True, "themes": "x", "showcase": -1},
           "dismissed": ["edgecut", "edgecut", 4, "zzz", None], "used": "audio", "last_shown": NOW - 9, "extra": [1] * 900}
    got = tips.clean_state(raw, NOW)
    assert got == {"seen": {"audio": int(NOW - 50), "heatmap": int(NOW)}, "dismissed": ["edgecut"], "used": [], "last_shown": int(NOW)}, \
        "a time ahead (a fast clock) is kept at now, the tip still seen"
    assert tips.clean_state({"seen": {"audio": NOW + 400 * 86400}}, NOW)["seen"] == {"audio": int(NOW)}
    assert tips.clean_state("junk", NOW) == {"seen": {}, "dismissed": [], "used": [], "last_shown": 0}
    assert tips.clean_state({"seen": {"audio": NOW - 5}}, NOW)["last_shown"] == int(NOW - 5), "the last shown is at least the last seen"
    every = tips.clean_state({"seen": {i: NOW for i in tips.IDS}, "dismissed": list(tips.IDS) * 3, "used": list(tips.IDS)}, NOW)
    assert len(every["seen"]) == len(every["dismissed"]) == len(every["used"]) == len(tips.IDS), "never past the catalogue"
    assert tips.clean_rank(["audio", "audio", "nope", 3, "edgecut"]) == ["audio", "edgecut"]
    assert tips.clean_rank("audio") == [] and tips.clean_rank(None) == []


def test_the_state_only_grows() -> None:
    """Ported. tests/test_tips.py, test_the_state_only_grows, the cases of merge_state. The line of the settings
    command that calls it is held in tests/engine/test_ws_settings_set_rules_part2.py."""
    kept = {"seen": {"audio": NOW - 10 * 86400, "heatmap": NOW - 86400}, "dismissed": ["edgecut"], "used": ["themes"],
            "last_shown": NOW - 86400}
    stale = {"seen": {"audio": NOW - 9 * 86400}, "last_shown": NOW - 9 * 86400}
    got = tips.merge_state(kept, stale, NOW)
    assert got == {"seen": {"audio": int(NOW - 10 * 86400), "heatmap": int(NOW - 86400)}, "dismissed": ["edgecut"],
                   "used": ["themes"], "last_shown": int(NOW - 86400)}, "each seen at its earliest; nothing taken away"
    assert tips.merge_state(kept, {}, NOW) == tips.merge_state(kept, None, NOW) == tips.clean_state(kept, NOW), "{} wipes nothing"
    newer = tips.merge_state(kept, {"seen": {"showcase": NOW - 5}, "used": ["audio"], "dismissed": ["nope"]}, NOW)
    assert newer["seen"]["showcase"] == int(NOW - 5) and newer["used"] == ["audio", "themes"] and newer["last_shown"] == int(NOW - 5)
    assert newer["dismissed"] == ["edgecut"], "catalogue ids only"
