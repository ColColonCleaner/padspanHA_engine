"""The opt-in usage report (telemetry.py).

The promise on the settings card is "counts only — never addresses, keys,
names, coordinates or timestamps", and "what you see in Preview is what
goes". These tests hold the code to that from both sides: a house full of
names, MACs, UUIDs, keys and coordinates goes in; the report is scanned for
every one of them; and assert_shareable is proven to REFUSE a report if any
identifier-shaped value ever got in.
"""

from __future__ import annotations


# ── the ask ──────────────────────────────────────────────────────────────────
# The switch existed for three releases and nothing pointed at it. Every
# install that opted in belonged to someone already on GitHub describing their
# bugs in prose — the population the report needs least. So the panel asks,
# once, where people are looking; any answer ends it; the default stays off.

def test_the_ask_defaults_to_unanswered_and_the_report_to_off():
    from padspan_engine.settings_store import DEFAULT_SETTINGS
    assert DEFAULT_SETTINGS["telemetry_asked"] is False
    assert DEFAULT_SETTINGS["telemetry_enabled"] is False, "asking is not defaulting"
