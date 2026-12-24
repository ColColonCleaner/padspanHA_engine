# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Rooms that get mixed up (ws_diagnostics.ws_system_critics): flicker, never people walking about their house.

The check read the moves between rooms. Once those counted only real ones (2026-12-14), an ordinary week between a kitchen
and a living room read as a critical fault. It reads the bounces now: shown in the other room for a moment, then straight
back (adaptive_store.record_bounce).

The cases of the command `system_critics`, which runs in the engine, are in tests/engine/test_ws_diagnostics.py, and the
cases of the learning store are in tests/engine/test_mixed_up_rooms.py."""

from __future__ import annotations
