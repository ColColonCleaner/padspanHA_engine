# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Every signal of a clean kept with where the robot was (robot_signal.py, 2026-12-16): each receiver's packets every two
seconds from the clean's start to its end, pauses and errors too; its file written as it goes; nothing else of the clean
changed by it."""

from __future__ import annotations
import os

from padspan_engine import robot_signal as RSIG


def test_the_files_the_newest_kept_whole_or_not_at_all(tmp_path, monkeypatch):
    monkeypatch.setattr(RSIG, "KEEP", 2)
    for k in range(4):
        RSIG.save_sync(tmp_path, {"outing": f"bo_{k}", "rows": [[k, []]]})
        os.utime(tmp_path / "signal" / f"bo_{k}.json.gz", (1000 + k, 1000 + k))
    assert [c["outing"] for c in RSIG.list_sync(tmp_path)] == ["bo_3", "bo_2"]
    assert RSIG.read_sync(tmp_path, "bo_3")["rows"] == [[3, []]] and RSIG.read_sync(tmp_path, "bo_0") is None
    assert not list((tmp_path / "signal").glob("*.new"))
    for bad in ("../x", "", "a/b", None):
        assert RSIG.read_sync(tmp_path, bad) is None
    (tmp_path / "signal" / "bo_3.json.gz").write_bytes(b"cut off")
    assert RSIG.read_sync(tmp_path, "bo_3") is None and RSIG.list_sync(tmp_path / "none") == []
