# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Errors handled quietly are counted (quiet_errors.py).

A handler that catches everything and carries on says so in one line, so the
ones that really fire can be found. This file holds:

- the helper: it counts by site, keeps the last error in memory, is bounded
  and never raises;
- the source: every site name is a fixed word, used once, and listed in SITES;
- the hot path: the poll, the smoothing and the advertisement callback count
  with a dict increment and nothing else;
- the ratchet: no new catch-all that discards its error without counting it;
- where the counts go: an administrator's Diagnostics (with the error text)
  and the opt-in usage report (site names and numbers only).
"""

from __future__ import annotations
from types import SimpleNamespace

import pytest

from padspan_engine import quiet_errors as Q


# ── the helper ───────────────────────────────────────────────────────────────

@pytest.fixture
def clock(monkeypatch):
    """The helper's clock, moved by hand: clock.t += seconds."""
    class _Clock:
        t = 1_800_000_000.0
    monkeypatch.setattr(Q, "time", SimpleNamespace(time=lambda: _Clock.t))
    return _Clock


def test_note_counts_by_site_and_keeps_the_last_error(clock):
    for text in ("first", "second"):
        clock.t += 5
        try:
            raise ValueError(text)
        except Exception:
            Q.note("snapshot:areas")
    try:
        raise KeyError("k")
    except Exception as err:
        Q.note("snapshot:ble", err)
    rows = Q.listing()
    assert [(r["site"], r["count"], r["type"], r["text"], r["at"]) for r in rows] == [
        ("snapshot:areas", 2, "ValueError", "second", clock.t), ("snapshot:ble", 1, "KeyError", "'k'", clock.t)]


def test_a_handler_firing_in_a_loop_counts_each_and_keeps_one_error_a_second(clock):
    for i in range(1000):
        Q.note("snapshot:areas", ValueError(f"row {i}"))
    assert (Q.COUNTS["snapshot:areas"], Q.listing()[0]["text"]) == (1000, "row 0")
    clock.t += Q.KEEP_EVERY_S
    Q.note("snapshot:areas", ValueError("later"))
    assert Q.listing()[0]["text"] == "later"
    clock.t -= 3600                              # the clock set back: the next error is kept, not waited out
    Q.note("snapshot:areas", ValueError("after the clock moved"))
    assert Q.listing()[0]["text"] == "after the clock moved"


def test_the_error_text_is_cut_and_a_broken_error_never_raises():
    class Loud(Exception):
        def __str__(self):
            raise RuntimeError("no text for you")

    Q.note("snapshot:areas", ValueError("x" * 5000))
    assert len(Q.listing()[0]["text"]) == Q.TEXT_MAX
    Q.note("snapshot:ble", Loud())          # counted, though its text cannot be read
    Q.note(None)                            # type: ignore[arg-type]  # and nonsense is swallowed
    assert Q.COUNTS["snapshot:ble"] == 1


def test_the_number_of_sites_is_bounded():
    for i in range(Q.MAX_SITES + 50):
        Q.note(f"made_up:site_{i}", ValueError("x"))
    assert len(Q.COUNTS) <= Q.MAX_SITES + 1 and len(Q._LAST) <= Q.MAX_SITES + 1
    assert Q.COUNTS[Q.OVERFLOW] == 50


def test_a_count_only_site_lists_with_no_error_text():
    Q.COUNTS["presence:poll_interval"] += 1
    Q.COUNTS["presence:poll_interval"] += 1
    assert Q.listing() == [{"site": "presence:poll_interval", "count": 2, "type": "", "text": "", "at": None}]


def test_the_report_carries_site_names_and_counts_since_the_last_one():
    a, b = sorted(Q.SITES)[:2]
    Q.note(a, ValueError("kitchen light.kitchen_valance 48:87:2D:9D:BC:88"))
    Q.note(a, ValueError("again"))
    Q.COUNTS[b] += 1
    Q.note("made_up:not_listed", ValueError("x"))
    assert Q.report_counts() == {a: 2, b: 1}, "names from SITES and numbers, never the text"
    assert Q.report_counts() == {a: 2, b: 1}, "a preview takes nothing"
    assert Q.report_counts(consume=True) == {a: 2, b: 1}
    assert Q.report_counts() == {}
    Q.note(a, ValueError("x"))
    assert Q.report_counts() == {a: 1}
    Q.check_report(Q.report_counts())


def test_a_report_that_failed_gives_its_counts_back():
    a = sorted(Q.SITES)[0]
    Q.note(a, ValueError("x"))
    Q.mark_reported()
    Q.note(a, ValueError("x"))
    Q.unmark_reported()
    assert Q.report_counts() == {a: 2}


def test_the_report_is_the_busiest_sites_and_says_how_many_it_left_out():
    names = sorted(Q.SITES)[:Q.REPORT_SITES + 3]
    assert len(names) == Q.REPORT_SITES + 3, "this test needs more sites than the report carries"
    for i, s in enumerate(names):
        Q.COUNTS[s] += i + 1
    out = Q.report_counts()
    assert out.pop(Q.REPORT_MORE) == 3
    assert sorted(out) == sorted(names[3:]) and len(out) == Q.REPORT_SITES
    Q.check_report(Q.report_counts())


@pytest.mark.parametrize("bad", [
    {"kitchen": 1}, {"snapshot:made_up": 1}, ["snapshot:areas"], "x",
    {"__SITE__": "1"}, {"__SITE__": True}, {"__SITE__": -1}, {"__SITE__": 1.5},
])
def test_the_report_check_refuses_anything_but_sites_and_counts(bad):
    site = sorted(Q.SITES)[0]
    if isinstance(bad, dict):
        bad = {(site if k == "__SITE__" else k): v for k, v in bad.items()}
    with pytest.raises(ValueError, match="health.quiet_errors"):
        Q.check_report(bad)
