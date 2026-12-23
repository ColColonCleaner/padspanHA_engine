"""Live Aboard, the 3D house — build step 1: the switch and the empty store.

Plan: docs/IDEA_ATLAS_3D_HOUSE.md on the live-aboard branch ("Normally off",
"Data", "Undoing it"). 2026-09-30: "make sure this is an option that is
normally off for now", "Make sure anything here is reversable".

What these tests hold the feature to before any 3D code exists:
- off by default, every sub-switch off, and settings sanitised;
- its own file, HA store version 1 forever, read tolerantly;
- nothing loads or writes it until asked, and while off nothing writes it;
- registered for backup, restore, factory reset and the Bright import, so a
  backup takes it, a restore of a backup without it leaves it alone, and a
  reset empties it (without creating it on an install that never had it);
- the usage report carries nothing from it.
The frontend "off" tests (the flat Atlas byte-identical, no 3D module import)
arrive with P1, which adds the code they guard.
"""

from __future__ import annotations
from padspan_engine.settings_store import DEFAULT_SETTINGS


# ═══ the switch ═══════════════════════════════════════════════════════════════

def test_off_by_default_with_every_sub_switch_off():
    assert DEFAULT_SETTINGS["atlas_3d_enabled"] is False, "Live Aboard is normally off"
    assert DEFAULT_SETTINGS["atlas_3d_people"] is False
    assert DEFAULT_SETTINGS["atlas_3d_library"] is False
    assert DEFAULT_SETTINGS["atlas_3d_ai_task_entity"] == ""
    assert DEFAULT_SETTINGS["atlas_3d_quality"] == "auto"
