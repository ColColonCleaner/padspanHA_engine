# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The tier model — licence.py.

Four programs, two dials: the EDITION is which build was downloaded, the TIER
is what the key says. `free < bright < pro`, Pro a strict superset, so every
gate is one comparison. The floor is a build constant, never fetched; the
server can only raise the tier. And the one rule that must never go wrong:
a key with no tier field resolves to `pro`.
"""

from __future__ import annotations

from padspan_engine import licence


def test_the_ladder_is_strict_and_a_gate_is_one_comparison() -> None:
    assert licence.tier_at_least("pro", "bright") and licence.tier_at_least("pro", "pro")
    assert licence.tier_at_least("bright", "bright") and not licence.tier_at_least("bright", "pro")
    assert not licence.tier_at_least("free", "bright")
    assert licence.tier_at_least("nonsense", "free")          # unknown reads as free
