# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Rooms that get mixed up (ws_diagnostics.ws_system_critics): flicker, never people walking about their house.

The check read the moves between rooms. Once those counted only real ones (2026-12-14), an ordinary week between a kitchen
and a living room read as a critical fault. It reads the bounces now: shown in the other room for a moment, then straight
back (adaptive_store.record_bounce)."""

from __future__ import annotations
from padspan_engine.adaptive_store import AdaptiveStore


def test_a_bounce_is_kept_apart_from_a_move():
    ad = object.__new__(AdaptiveStore)
    ad.data = {}
    ad.record_bounce("Kitchen", "Hall")
    ad.record_bounce("Kitchen", "Kitchen")
    ad.record_transition("Hall", "Kitchen")
    assert "transition_counts" in ad.data and ad.data["transition_counts"] == {"Hall": {"Kitchen": 1}}
    assert ad.data["lately"]["bounces"] == {"Kitchen": {"Hall": 1}} and ad.data["lately"]["moves"] == {"Hall": {"Kitchen": 1}}


def test_what_was_put_right_fades():
    from datetime import date
    ad = object.__new__(AdaptiveStore)
    ad.data = {"lately": {"day": "2026-12-01", "bounces": {"Kitchen": {"Hall": 60, "Bath": 1}}, "moves": {"Hall": {"Kitchen": 4}}}}
    week = ad.lately(date(2026, 12, 8))
    assert 25 < week["bounces"]["Kitchen"]["Hall"] < 32 and "Bath" not in week["bounces"]["Kitchen"] and week["day"] == "2026-12-08"
    assert ad.lately(date(2026, 12, 8)) == week, "once a day"
    assert ad.lately(date(2027, 2, 1))["bounces"] == {}
    assert ad.lately(date(2027, 1, 1))["day"] == "2027-02-01", "a clock set back changes nothing"
