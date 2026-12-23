# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""One definition of "this receiver does not count", not four.

A scanner can be masked three ways — `excluded_scanners`, `lost_radios`,
`disabled_radios` — and downstream they mean the same thing: its readings must
not place anything.

There were four implementations. Two were complete. The two that mattered most
were not:

    presence_coordinator, ingestion   lost + disabled      (no excluded)
    websocket, live snapshot          lost + disabled      (no excluded)

So a receiver the user had explicitly excluded — the mask that exists for a
scanner which has physically MOVED, and whose readings are therefore actively
misleading rather than merely absent — went on entering the per-object RSSI
maps and went on assigning rooms in the snapshot. Meanwhile the smoothed-state
purge a few lines further down the same poll was busy removing that very
source, so two halves of one function disagreed about whether the receiver
existed.

This is the third time a rule with more than one implementation has drifted
here (the away rule had nine copies; the light-shape whitelist had two). The
rule now lives beside the away rule in presence_rules, for the same reason.
"""

from __future__ import annotations

from padspan_engine.presence_rules import excluded_sources


def test_all_three_masks_count() -> None:
    """The bug, as the assertion that was missing.

    `excluded_scanners` is a list; the other two are dicts keyed by source.
    Shape differences are exactly how one of them got left out.
    """
    out = excluded_sources({
        "excluded_scanners": ["AA:01"],
        "lost_radios": {"AA:02": {"marked_at": "2026-01-01"}},
        "disabled_radios": {"AA:03": {"marked_at": "2026-01-01"}},
    })
    assert out == {"AA:01", "AA:02", "AA:03"}


def test_an_excluded_scanner_is_not_forgotten_when_the_others_are_empty() -> None:
    """The precise shape of the live fault: only `excluded_scanners` set."""
    assert excluded_sources({"excluded_scanners": ["AA:01"]}) == {"AA:01"}


def test_empty_and_missing_settings_are_the_same_answer() -> None:
    """A settings store that has not loaded must not mask everything, or
    nothing — it must mask nothing, and say so without raising."""
    for d in (None, {}, {"excluded_scanners": None, "lost_radios": None,
                         "disabled_radios": None}):
        assert excluded_sources(d) == frozenset()


def test_blank_entries_do_not_become_a_mask_for_the_empty_string() -> None:
    """An empty source id would match every radio whose source failed to read."""
    out = excluded_sources({"excluded_scanners": ["", None, "AA:01"]})
    assert out == {"AA:01"}


def test_ids_are_strings_whatever_the_store_holds() -> None:
    """Sources are compared as strings everywhere downstream."""
    out = excluded_sources({"excluded_scanners": [123], "lost_radios": {456: {}}})
    assert out == {"123", "456"}


def test_the_result_is_immutable() -> None:
    """The coordinator caches this between polls; a caller mutating it would
    change what every later poll considers excluded."""
    out = excluded_sources({"excluded_scanners": ["AA:01"]})
    assert isinstance(out, frozenset)
