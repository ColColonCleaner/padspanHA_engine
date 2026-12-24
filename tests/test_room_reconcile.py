# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The provenance-gated reconcile: the one sanctioned map→fabric write.

Its three commands, fabric_correct_room, fabric_rooms_reconcile and fabric_truth_candidates, are the engine's now
(the engine package's ws_fabric.py). Each of the eight cases that this file held ran one of those handlers, and each
one is in tests/engine/test_ws_fabric_reconcile.py. The cases of the rules of fabric_truth alone are in
tests/engine/test_room_reconcile.py and tests/engine/test_room_reconcile_part2.py. This file holds no test.
"""
