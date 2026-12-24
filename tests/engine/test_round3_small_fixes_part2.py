# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Round 3 small fixes (2026-10-12): Traceback distance, Forensics count and
search race, scene rules, dump_devices, deleting a PadSpan device."""

from __future__ import annotations
import inspect


def test_forensics_search_iterates_a_copy():
    """The query ran in the executor over the live dict the 60 s tick adds
    to and deletes from: "changed size during iteration", Search failed."""
    from padspan_engine.forensics_store import ForensicsStore
    from padspan_engine import ws_forensics
    assert "list(fs.addrs.items())" in inspect.getsource(ws_forensics)
    fs = ForensicsStore.__new__(ForensicsStore)
    fs.addrs = {}
    assert fs.query(0, 10, 500, [("AA", {"sessions": [[1, 5, -60, ["s1"]]], "name": ""})]) is not None
