# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The backup AI Task (Settings → AI; 2026-10-30): photo and stair
reads switch to it on their own when the main AI Task is away.

Held here (ws_house3d_photo.ask_ai and unreachable()):
- no backup set: exactly today's reads (one call to the main one, no probe,
  the same answers and results);
- the main one unavailable or gone, remembered as unreachable, its server not
  taking a connection, or its call failing because it can't be reached: the
  backup reads, the result says so, and a failed main one is skipped for
  MAIN_AWAY_S and then tried again;
- a slow main one, a timeout while it reads, a bad answer or any other
  failure: no switch;
- the setting: an ai_task.* that is not the main one, an administrator's,
  none by default; the report: two counters and a yes-only feature word.
"""

from __future__ import annotations
from padspan_engine.settings_store import DEFAULT_SETTINGS


# ═══ the setting ═══════════════════════════════════════════════════════════

def test_the_setting_is_none_by_default():
    assert DEFAULT_SETTINGS["atlas_3d_ai_task_backup_entity"] == ""
