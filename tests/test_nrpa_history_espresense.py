"""Throwaway addresses heard only by ESPresense leave the history too (#91).

0.38.307 promised that an object on a non-resolvable private address (NRPA)
drops off the list after 15 minutes of silence and is not kept in the object
history. A tester with three ESPresense receivers found 12,021 of them, all
named `sd:0xfef1`, still in the history after 19 hours: the history grew from
4.9 MB to 12.2 MB, and Home Assistant stalled again.

The cause: ESPresense's MQTT message carries no address type, so the test for
an NRPA fell back to the 0x02 bit of the first byte. An NRPA is "random, top
two bits 00"; the other 46 bits are random, so the 0x02 bit is clear on half of
them (first byte 0x1C, say) and those were taken for public addresses: listed
and saved in the history for as long as ESPresense held them, 4 hours. And
ESPresense held every one of the others too: each build made all of them
objects again (24,000 next to a street) only to drop all but the last 15
minutes' (about 1,300), a second's work each build.

ESPresense does say it, in the id it gives a device (BleFingerprint.cpp, the
same since v3.0.0): a public address takes its own MAC as its id at priority 55
(ID_TYPE_PUBLIC_MAC), and an id of lower priority never replaces it. So an id
of the generic kinds only ever set below 55 (`sd:`, `md:`, `ad:`, `msft:`) was
given to an address that was not public. (`name:` is not one: a GATT query
sets it at 160.)

The cases that ran the snapshot build with ESPresense's cache, and the cases of
the eviction and of the cache, are in tests/engine/test_nrpa_history_espresense_part2.py,
with the engine's classes and the helpers of those cases. The two cases of the
opt-in report and of the perf sampler stay here, with the bridge's files.
"""

from __future__ import annotations

from custom_components.padspan_ha import perf_sampler as ps
from custom_components.padspan_ha import telemetry as T
from custom_components.padspan_ha.const import DOMAIN


# ── The opt-in report knows the names ────────────────────────────────────────

def test_the_report_takes_the_new_counters() -> None:
    for event in ("nrpa_history_purged", "nrpa_history_dropped", "nrpa_espresense_pruned"):
        assert T.event_allowed(event), event
    assert T.PERF_METRICS["nrpa_history_n"] == ("nrpa_hist", ("max",))


def test_the_gauge_reaches_the_perf_sizes() -> None:
    from types import SimpleNamespace as NS
    hass = NS(data={DOMAIN: {"snapshot_cache": (0.0, {"raw_counts": {"nrpa_in_history": 12021}})}})
    assert ps.padspan_sizes(hass, {}, estimate=False)["nrpa_hist"] == 12021
