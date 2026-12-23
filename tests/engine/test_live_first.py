# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A new install opens on its own house, not the demo one.

  1. A brand-new install is marked to switch (onboarding["live_first"]
     "pending") and starts in Sample until Home Assistant reports a
     Bluetooth scanner; every install from before keeps its mode.
  2. The first live snapshot that lists a scanner turns it to Live, once.
  3. Someone who picks a mode themselves first is never overridden.
"""
from __future__ import annotations
from padspan_engine.settings_store import DEFAULT_SETTINGS


# ═══ 1. who is marked ════════════════════════════════════════════════════════

def test_the_default_is_still_sample():
    # Changing the default would change every factory reset and lost settings
    # file too; only a brand-new install is marked.
    assert DEFAULT_SETTINGS["data_mode"] == "sample"


def test_a_restore_never_brings_pending_back():
    from padspan_engine.settings_store import live_first_kept
    pending = {"onboarding": {"setup_ts": 1.0, "live_first": "pending"}}
    # A backup taken while pending, restored on an install from before: no switch.
    assert live_first_kept({}, pending) == {"onboarding": {"setup_ts": 1.0}}
    # ... or on one that has decided: its answer stays.
    for mine in ("switched", "chosen"):
        out = live_first_kept({"onboarding": {"live_first": mine}}, pending)
        assert out["onboarding"]["live_first"] == mine and out["onboarding"]["setup_ts"] == 1.0
    # A new install (pending) restoring an older backup: the backup's mode stands.
    assert live_first_kept(pending, {"onboarding": {}, "data_mode": "sample"}) == {"onboarding": {}}
    assert live_first_kept(pending, {"data_mode": "sample"}) == {}
    # A decided backup keeps its own word where this install has none.
    assert live_first_kept({}, {"onboarding": {"live_first": "chosen"}}) == {"onboarding": {"live_first": "chosen"}}
    # A backup from before 0.38.165 (no onboarding at all) keeps this install's answer.
    assert live_first_kept({"onboarding": {"live_first": "switched"}}, {"data_mode": "sample"}) == {"onboarding": {"live_first": "switched"}}


def test_a_move_from_bright_still_opens_on_your_own_house():
    """Bright is never marked and never asked, so its default "sample" is no
    one's choice: the new PadSpan HA install it's imported into keeps waiting
    for its first scanner."""
    from padspan_engine.settings_store import live_first_kept
    pending = {"onboarding": {"setup_ts": 5.0, "live_first": "pending"}}
    bright = {"data_mode": "sample", "onboarding": {"setup_ts": 1.0}}
    assert live_first_kept(pending, bright, from_bright=True)["onboarding"]["live_first"] == "pending"
    assert live_first_kept(pending, {"data_mode": "sample"}, from_bright=True) == {"onboarding": {"live_first": "pending"}}
    # Bright that was Live, or had answered, is honoured.
    assert "live_first" not in live_first_kept(pending, {"data_mode": "live", "onboarding": {}}, from_bright=True)["onboarding"]
    assert live_first_kept(pending, {"onboarding": {"live_first": "chosen"}}, from_bright=True)["onboarding"]["live_first"] == "chosen"
    # A restore is not an import: "pending" doesn't survive it.
    assert "live_first" not in live_first_kept(pending, bright)["onboarding"]
