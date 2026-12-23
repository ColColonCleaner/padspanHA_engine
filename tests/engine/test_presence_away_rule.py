"""One away rule, one implementation — and it must actually be applied.

A Tesla that had left an hour earlier stayed listed in the Garage next to
devices seen 20 seconds ago, and its device_tracker read "unknown" rather than
"not_home".  Both came from the same cause: "is this object still here?" was
hand-rolled in nine places (sensor.py, device_tracker.py and seven spots across
the frontend), each re-deriving `(away_timeout_m ?? 5) * 60`.  The server-side
room-occupancy rebuild never implemented it at all.

This is the same failure shape as the map-image cache buster (issue #62): one
rule, many copies, some of them wrong.  The structural guard at the bottom is
what stops a tenth copy appearing.
"""

from __future__ import annotations

from padspan_engine.presence_rules import (
    DEFAULT_AWAY_TIMEOUT_M,
    away_timeout_s,
    is_away,
    mark_departed,
)


class _Store:
    def __init__(self, data):
        self.data = data


class _Hass:
    def __init__(self, settings=None):
        from padspan_engine.const import DATA_SETTINGS, DOMAIN
        self.data = {DOMAIN: {DATA_SETTINGS: _Store(settings)} if settings is not None else {}}


# ── The rule itself ──────────────────────────────────────────────────────────

def test_default_timeout_is_five_minutes():
    assert away_timeout_s(_Hass()) == 300.0
    assert DEFAULT_AWAY_TIMEOUT_M == 5.0


def test_configured_timeout_is_honoured_and_clamped():
    assert away_timeout_s(_Hass({"away_timeout_m": 30})) == 1800.0
    assert away_timeout_s(_Hass({"away_timeout_m": 0})) == 60.0        # min 1 min
    assert away_timeout_s(_Hass({"away_timeout_m": 99999})) == 86400.0  # max 1 day
    assert away_timeout_s(_Hass({"away_timeout_m": "bad"})) == 300.0


def test_the_tesla_case():
    """The live object, exactly as the snapshot carried it."""
    tesla = {"kind": "ibeacon", "room": "Garage", "age_s": 3754.17}
    assert is_away(tesla, 300.0)


def test_a_device_seen_seconds_ago_is_present():
    assert not is_away({"kind": "ble", "room": "Garage", "age_s": 20.0}, 300.0)


def test_the_boundary_is_strictly_greater():
    assert not is_away({"kind": "ble", "age_s": 300.0}, 300.0)
    assert is_away({"kind": "ble", "age_s": 300.1}, 300.0)


def test_ha_entities_are_never_away():
    """An HA entity has no radio and no age — blanking those empties the UI."""
    assert not is_away({"kind": "entity", "room": "Kitchen", "age_s": 999999}, 300.0)


def test_a_missing_or_unusable_age_is_not_treated_as_away():
    """Absence of evidence is not evidence of absence."""
    for age in (None, "old", float("nan"), float("inf"), True):
        assert not is_away({"kind": "ble", "age_s": age}, 300.0), age
    assert not is_away({"kind": "ble"}, 300.0)
    assert not is_away(None, 300.0)
