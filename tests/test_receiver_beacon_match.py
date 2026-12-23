# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The match never counts a receiver's own beacon's receiver as missing (Projects T0389 A228).

No receiver hears its own beacon, so every automatic point of a receiver's beacon lacks the very receiver that a
device at that spot hears loudest, and the match added the missing-receiver penalty for it against every query that
hears that receiver. Measured offline on the house's points, 83 held-out spots: CEP50 2.55m without the rule and 2.35m
with it, CE90 4.55m and 4.38m, 8.4% and 10.8% under 1.0m. The rule equals leaving that receiver out of the query for
that row only, in the live match (fp_distances) and in the held-out test's own copy of the metric (heldout)."""

from __future__ import annotations

import numpy as np

from custom_components.padspan_ha.calibration_store import fingerprint_matrix, fp_distances
from custom_components.padspan_ha.heldout import _Fingerprints
from custom_components.padspan_ha.receiver_beacons import own_receivers, receiver_beacon_key

A, B, C = "AA:BB:CC:DD:EE:01", "AA:BB:CC:DD:EE:02", "AA:BB:CC:DD:EE:03"
RX_A = receiver_beacon_key(A)
FPS = [{B: -60.0, C: -70.0},                  # receiver A's own beacon, heard by B and C
       {A: -44.0, B: -61.0, C: -71.0}]        # a tag near A
QUERY = {A: -45.0, B: -60.0, C: -70.0}        # a device at A's spot


def test_the_own_receiver_is_no_gap_on_that_row_only():
    plain = fingerprint_matrix(FPS)
    own = fingerprint_matrix(FPS, [RX_A, None])
    assert own.own == ((0, A),) and plain.own == ()
    d_plain, _ = fp_distances(plain, QUERY)
    d_own, _ = fp_distances(own, QUERY)
    without_a, _ = fp_distances(plain, {B: -60.0, C: -70.0})
    assert np.isclose(d_own[0], without_a[0]), "as if the query did not hold A, for that row"
    assert np.isclose(d_own[1], d_plain[1]), "every other row as before"
    assert d_own[0] < d_plain[0]
    # A query that does not hear A: nothing changes.
    q = {B: -60.0, C: -70.0}
    assert np.allclose(fp_distances(own, q)[0], fp_distances(plain, q)[0])


def test_the_held_out_test_ranks_as_the_live_match_does():
    assert int(np.argmin(fp_distances(fingerprint_matrix(FPS), QUERY)[0])) == 1
    assert int(np.argmin(fp_distances(fingerprint_matrix(FPS, [RX_A, None]), QUERY)[0])) == 0
    assert _Fingerprints(FPS).nearest(QUERY, set(), 1) == [1]
    assert _Fingerprints(FPS, [RX_A, None]).nearest(QUERY, set(), 1) == [0]
