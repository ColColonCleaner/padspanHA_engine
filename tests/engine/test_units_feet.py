"""Settings → "Show lengths in feet and inches" (units_feet; owner, 2026-11-12: "Mapping and the helper first").

Off by default, saved like every switch, reported only when on (the existing
on-only feature words). With it on a number typed with no unit is feet, read
on the server (plan_geom.length_read) by the helper's preview and save and by
the upload's hand measurement, end to end on the real stores; one typed with a
unit is read as typed either way; the scale saved is right in metres both
ways. The panel side (the one formatter and every screen it reaches) is
tests/js/units_feet.mjs, run here.
"""
from __future__ import annotations

import pytest

from padspan_engine import plan_geom as G
_FT = 0.3048


def test_a_bare_number_is_feet_only_with_the_switch():
    assert G.length_read("12") == (12.0, "metres") and G.length_read("12", feet=True) == (round(12 * _FT, 6), "feet")
    assert G.length_read("13.75", feet=True) == (round(13.75 * _FT, 6), "feet")
    assert G.length_read("12,5", feet=True)[0] == round(12.5 * _FT, 6)              # a decimal comma too
    assert G.length_read("450") == (0.45, "millimetres")                              # off: as before
    # A unit typed is read as typed, either way.
    for text, metres in (("4.2 m", 4.2), ("420 cm", 4.2), ("13' 9\"", 4.191), ("9 in", 0.2286)):
        assert G.length_read(text)[0] == G.length_read(text, feet=True)[0] == pytest.approx(metres, abs=1e-6)
        assert G.length_read(text, feet=True)[1] is None
    assert G.parse_length("10 + 2", feet=True) == pytest.approx(12 * _FT)
    assert G.parse_length("lots", feet=True) is None
