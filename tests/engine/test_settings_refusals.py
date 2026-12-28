
from __future__ import annotations

import pytest

from padspan_engine import ws_settings as WS


@pytest.mark.parametrize("zoom", ["nan", "inf"])
def test_a_saved_look_with_a_zoom_that_is_not_finite_is_left_out(zoom: str) -> None:
    """A malformed look never refuses the save of the others."""
    looks = [{"name": "Bad", "values": {"overview_iso_zoom": zoom}}, {"name": "Good", "values": {"overview_iso_zoom": 9}}]
    kept = WS._sanitize_showcase_presets(looks)
    assert [p["name"] for p in kept] == ["Good"] and kept[0]["values"]["overview_iso_zoom"] == 2.5


# ── a number that cannot be stored, anywhere inside a value ───────────────────

def test_an_unstorable_number_is_found_at_any_depth():
    from padspan_engine.ws_settings import _unstorable_number as bad

    nan, inf = float("nan"), float("inf")
    for value in (nan, inf, -inf, 2 ** 64, -(2 ** 63) - 1, [1, [nan]], {"a": {"b": inf}}, {"a": [{"b": 10 ** 30}]},
                  [{"match": {"name": nan}}], {"snoozes": inf}):
        assert bad(value), value
    deep: list = []
    for _ in range(3000):       # far deeper than Python's own limit: answered, never raised
        deep = [deep]
    assert bad(deep)
    for value in (0, 1.5, -3, True, False, None, "nan", "inf", 2 ** 63, -(2 ** 63), 2 ** 64 - 1, [1, "nan", {"a": 2.5}],
                  {"a": {"b": [1, 2, 3]}}, "", [], {}):
        assert not bad(value), value
