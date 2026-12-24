"""The object list: what a mask hides, how an exclusion may be written, which
devices the receiver-set merges may join, the order of adverts of one age,
and what the object history keeps of a labelled device.

Each test builds a small house with tests/golden_snapshot.py's stand-ins (its
receivers, its Home Assistant side, PadSpan's own BluetoothLive on a simulated
clock) and runs snapshot_builder._build_live_snapshot over it.
"""

from __future__ import annotations
from padspan_engine import snapshot_builder as SB


# ── Adverts of the same age ──────────────────────────────────────────────────

_SAME_INSTANT = [f"C8:00:00:00:{n:02X}:01" for n in (9, 3, 12, 1, 7, 11, 2, 8, 5, 10, 4, 6)]


def test_the_count_cap_asks_its_keeper_before_an_entry_goes() -> None:
    cache = {f"ble:{n}": {"_last_seen_ts": n} for n in range(150)}
    gone = SB.cap_object_history(cache, 100, set(), keep=lambda entry: entry["_last_seen_ts"] == 0)
    assert "ble:0" in cache and gone == 59 and len(cache) == 91
