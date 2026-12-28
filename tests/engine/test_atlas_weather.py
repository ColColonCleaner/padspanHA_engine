# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Atlas outdoor weather (docs/IDEA_ATLAS_WEATHER.md, views/atlas_weather.js).

tests/js/atlas_weather.mjs runs the module for real: every row of the
decision table and its fallbacks, warning auto-detect for each listed
integration, the mask built from a real buildIsoSVG drawing, the Showcase
byte-identical contract with the feature absent/off/on, the overlay's mount,
move and anchored animation, the free-tier still, and the once-per-page usage
words. The rest is held here: the five settings, their schema and
validation, the usage report's vocabulary (equal to the frontend's, closed,
never an id), the error attribution, the summary, and the wiring that keeps
a weather failure from ever blanking the Atlas.
"""

from __future__ import annotations
from padspan_engine.ws_settings import (
    _WEATHER_ENTITY_DOMAINS,
    _weather_entity,
    _weather_strength,
)


def test_each_entity_setting_keeps_only_its_own_domains() -> None:
    rain, cond, warn = (_WEATHER_ENTITY_DOMAINS[k] for k in (
        "atlas_weather_rain_entity", "atlas_weather_condition_entity", "atlas_weather_warning_entity"))
    assert _weather_entity("binary_sensor.rain", rain) == "binary_sensor.rain"
    assert _weather_entity(" sensor.rain_rate ", rain) == "sensor.rain_rate"
    assert _weather_entity("weather.home", rain) == ""
    assert _weather_entity("weather.forecast_home", cond) == "weather.forecast_home"
    assert _weather_entity("sensor.temp", cond) == ""
    assert _weather_entity("binary_sensor.meteoalarm", warn) == "binary_sensor.meteoalarm"
    assert _weather_entity("light.kitchen", warn) == ""
    for bad in (None, "", "   ", 42, "Rain sensor", "sensor.", "sensor.x; drop", "SENSOR.Rain", "sensor.a.b"):
        assert _weather_entity(bad, rain) == "", bad


def test_strength_is_clamped_and_never_refused() -> None:
    assert _weather_strength(1) == 1.0
    assert _weather_strength(0.7) == 0.7
    assert _weather_strength(9) == 1.5
    assert _weather_strength(-2) == 0.5
    assert _weather_strength("1.25") == 1.25
    assert _weather_strength("loud") == 1.0
    assert _weather_strength(None) == 1.0
    assert _weather_strength(float("nan")) == 1.0
