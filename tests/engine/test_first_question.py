# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The first-run question, "What do you want PadSpan for?" (the owner, 2026-11-26).

  1. Asked on a new install's first run only: a settings store made fresh has
     purpose_ask "due"; every install from before keeps "" and is never asked,
     and a restore never brings "due" back.
  2. Saved as settings purpose (onboarding.PURPOSE_KEYS, the first ticked
     first), an administrator's; an answer makes it "done", Skip "skipped",
     and only for an install that was asked.
  3. The opt-in report carries env.purpose, only when one is ticked, and
     env.purpose_ask, only from an install that was asked; the summary
     counts out of the installs asked.
  4. The panel: tests/js/first_question.mjs runs views/first_question.js (who
     is asked, Start, Skip, each answer's first step, the next steps,
     Settings); panel.js asks it at the top of the Overview whenever it is
     due, in any data mode, as the only card; the sample house lets its
     answers through; Settings → Appearance has the same choice at its end.
"""
from __future__ import annotations

from padspan_engine import onboarding as onb
from padspan_engine.settings_store import DEFAULT_SETTINGS


# ═══ 1. who is asked ══════════════════════════════════════════════════════════

def test_the_defaults_ask_nobody():
    assert DEFAULT_SETTINGS["purpose"] == [] and DEFAULT_SETTINGS["purpose_ask"] == ""
    assert onb.PURPOSE_KEYS == ("whole_house", "presence", "plan", "lights")


# ═══ 2. stored, an administrator's ════════════════════════════════════════════

def test_the_keys_are_cleaned():
    assert onb.purpose_keys(["lights", "plan", "lights", "garage", 3, None]) == ["lights", "plan"]
    for bad in (None, "plan", 3, {"plan": True}):
        assert onb.purpose_keys(bad) == []
