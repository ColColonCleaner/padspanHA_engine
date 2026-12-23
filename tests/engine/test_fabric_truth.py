"""Unit tests for fabric_truth — the competing forms of room-layout truth.

The stack fixture numbers are taken from the LIVE Main-floor data that
motivated this module: a measured master (Electrical.jpg, 10.0364m x
14.1982m), a same-size sibling whose own calibration was fabricated at 20m
(Electrical-3), and a scaled sibling (Valance1). The hand-tuned stack
composition must reassemble them into one coherent floor, and
legacy_stack_metre_transform must recover the sibling's TRUE ~10m size — that
recovery is the "fix the alignment instead of throwing it away" repair.
"""

from __future__ import annotations

import pytest

from padspan_engine import fabric_truth as ft


# ── Room composition ────────────────────────────────────────────────────────


def test_there_is_one_room_candidate_not_two() -> None:
    """`rooms_from_stack` is deleted.

    It composed the hand-tuned stack and multiplied by the gauge; the stack is
    the record divided by the gauge, so the multiplication puts it straight
    back. Two candidates that agree by construction are one candidate and a
    lie about it.
    """
    assert not hasattr(ft, "rooms_from_stack")


# ── Stats ───────────────────────────────────────────────────────────────────


def test_rooms_stats_counts_clusters() -> None:
    rooms = {
        "A": {"type": "poly", "points_m": [[0, 0], [4, 0], [4, 3]]},
        "B": {"type": "poly", "points_m": [[4.5, 0], [8, 0], [8, 3]]},     # within 1m of A
        "C": {"type": "poly", "points_m": [[50, 50], [54, 50], [54, 53]]},  # far away
    }
    s = ft.rooms_stats(rooms)
    assert s["rooms"] == 3 and s["clusters"] == 2
    assert s["bbox_w_m"] == pytest.approx(54.0, abs=0.1)
