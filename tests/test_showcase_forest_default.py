"""West Coast Forest as the first look in forested places (2026-11-03):
the first time Showcase goes on, never over a look someone has.

The cases of the settings command are in tests/engine/test_ws_settings_set_rules.py. The test of the bridge's form of
_forested_home stays here, and the engine's form of the same test is in that file."""
from types import SimpleNamespace

import pytest

from custom_components.padspan_ha.ws_settings import _forested_home


@pytest.mark.parametrize("country, lat, lon, want", [
    ("DE", 52.5, 13.4, True),            # Berlin
    ("de ", 52.5, 13.4, True),
    ("SE", 59.3, 18.1, True),
    ("CA", 49.7, -123.2, True),          # Squamish
    ("CA", 48.4, -123.4, True),          # Victoria
    ("US", 47.6, -122.3, True),          # Seattle
    ("US", 45.5, -122.7, True),          # Portland
    ("US", 40.8, -124.2, True),          # Eureka
    ("US", 47.7, -117.4, False),         # Spokane: dry, east of the Cascades
    ("US", 37.8, -122.4, False),         # San Francisco
    ("CA", 43.7, -79.4, False),          # Toronto
    ("AU", -33.9, 151.2, False),
    (None, 49.3, -123.1, True),          # no country set: the map position still says
    (None, None, None, False),
])
def test_what_counts_as_forested(country, lat, lon, want) -> None:
    assert _forested_home(SimpleNamespace(country=country, latitude=lat, longitude=lon)) is want
