# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Issue #91 and the low-memory switch: what PadSpan holds and works on
next to a busy street.

The report (HA Green, four proxies): ~4,982 objects held, 4,969 of them
unidentified, 214 heard in the last 10 s — and every one went through the
full per-object pipeline every poll, Core CPU 3.6% -> 13.9%. Alongside: an
ID cache that thrashed past ~1,000 devices and gave each stranger a new ID
every build, which Lost & Found read as a new departure and kept forever.
"""

from __future__ import annotations
from typing import Any
from padspan_engine.snapshot_builder import cap_object_history


# ── the caches' limits ────────────────────────────────────────────────────────

class TestObjectHistoryCap:
    def _cache(self, n: int, **extra: Any) -> dict[str, dict[str, Any]]:
        return {f"k{i}": {"_last_seen_ts": float(i), **extra} for i in range(n)}

    def test_under_the_cap_nothing_goes(self):
        c = self._cache(100)
        assert cap_object_history(c, 100, set()) == 0 and len(c) == 100

    def test_over_it_the_longest_unheard_go_to_ninety_percent(self):
        c = self._cache(150)
        assert cap_object_history(c, 100, set()) == 60
        assert len(c) == 90 and "k0" not in c and "k149" in c

    def test_someones_objects_and_this_builds_never_go(self):
        c = self._cache(150)
        c["k0"]["user_label"] = "Keys"
        c["k1"]["identified"] = True
        cap_object_history(c, 100, {"k2"})
        assert {"k0", "k1", "k2"} <= set(c)

    def test_identified_objects_do_not_count_toward_it(self):
        c = self._cache(150, identified=True)
        assert cap_object_history(c, 100, set()) == 0 and len(c) == 150


def test_the_history_cap_never_drops_an_irk_phone():
    """low_memory.py promises an IRK phone is never dropped; the cap checked
    only identified/user_label, so an unlabelled one could go."""
    from padspan_engine.snapshot_builder import cap_object_history
    cache = {f"ble:{i:02X}": {"_last_seen_ts": i} for i in range(20)}
    cache["irk:abc"] = {"kind": "private_ble", "_last_seen_ts": -1}
    cap_object_history(cache, 5, set())
    assert "irk:abc" in cache
