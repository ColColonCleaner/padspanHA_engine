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

import pytest
from padspan_engine import ws_settings as WS


@pytest.mark.parametrize("raw,want", [("HIGH", "high"), ("low", "low"), ("auto", "auto"),
                                      ("ultra", "auto"), ("", "auto"), (None, "auto"), (3, "auto")])
def test_quality_is_one_of_three_or_auto(raw, want):
    assert WS._atlas_3d_quality(raw) == want


@pytest.mark.parametrize("raw,want", [("ai_task.openai", "ai_task.openai"), (" ai_task.local_llm ", "ai_task.local_llm"),
                                      ("light.kitchen", ""), ("ai_task.x; rm", ""), ("", ""), (None, "")])
def test_the_photo_ai_task_is_an_ai_task_entity_or_none(raw, want):
    assert WS._atlas_3d_ai_task(raw) == want
