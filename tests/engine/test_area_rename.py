# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A Home Assistant area renamed renames its PadSpan room (area_rename.py).

One test per store's rename, then the whole rename: one backup first, one
save per store, one log line, nothing at all for an area PadSpan never used,
and nothing when the new name is already a room. Then the listener: HA's
event carries no old name, so the names are kept by area_id."""

from __future__ import annotations

from padspan_engine import area_rename as AR


def _fabric():
    return {"floors": {"ground": {"rooms": {"Den": {"type": "poly", "revision": 3}, "Hall": {}}}},
            "beacon_positions_m": {"b1": {"room": "Den", "x_m": 1}, "b2": {"room": "Hall"}}}


def test_fabric() -> None:
    d = _fabric()
    assert AR.rename_in_fabric(d, "Den", "Study") == 2
    assert d["floors"]["ground"]["rooms"]["Study"] == {"type": "poly", "revision": 3} and "Den" not in d["floors"]["ground"]["rooms"]
    assert d["beacon_positions_m"]["b1"]["room"] == "Study" and d["beacon_positions_m"]["b2"]["room"] == "Hall"


def test_model() -> None:
    d = {"room_meta": {"Den": {"color": "#fff"}}, "room_adjacency": {"Den": ["Hall"], "Hall": ["Den", "Kitchen"]},
         "scanners": {"s1": {"room": "Den"}, "s2": {"room": "Hall"}}, "room_geometry_m": {"Den": {}}}
    assert AR.rename_in_model(d, "Den", "Study") == 4
    assert d["room_meta"] == {"Study": {"color": "#fff"}}
    assert d["room_adjacency"] == {"Study": ["Hall"], "Hall": ["Study", "Kitchen"]}
    assert d["scanners"]["s1"]["room"] == "Study" and d["scanners"]["s2"]["room"] == "Hall"
    assert "Den" in d["room_geometry_m"], "the legacy copy the fabric's drift check reads is left alone"


def test_maps() -> None:
    d = {"maps": [{"room_bounds": {"Den": [0, 0, 1, 1]}, "receivers": [{"room": "Den"}, {"room": "Hall"}]}, {}]}
    assert AR.rename_in_maps(d, "Den", "Study") == 2
    assert d["maps"][0]["room_bounds"] == {"Study": [0, 0, 1, 1]} and d["maps"][0]["receivers"][0]["room"] == "Study"


def test_calibration() -> None:
    d = {"points": [{"room": "Den", "label": "[walk] Den"}, {"room": "Den", "label": "by the door"}, {"room": "Hall"}]}
    assert AR.rename_in_calibration(d, "Den", "Study") == 2
    assert d["points"][0] == {"room": "Study", "label": "[walk] Study"}
    assert d["points"][1] == {"room": "Study", "label": "by the door"} and d["points"][2]["room"] == "Hall"


def test_room_tag_map() -> None:
    d = {"Den": ["tag.a"], "Hall": []}
    assert AR.rename_in_room_tag_map(d, "Den", "Study") == 1 and d == {"Hall": [], "Study": ["tag.a"]}


def test_alerts() -> None:
    d = {"AA:BB": {"watch_rooms": ["Den", "Hall"]}, "CC:DD": {"watch_rooms": ["Hall"]}, "x": "junk"}
    assert AR.rename_in_alerts(d, "Den", "Study") == 1 and d["AA:BB"]["watch_rooms"] == ["Study", "Hall"]


def test_adaptive() -> None:
    d = {"room_fingerprints": {"Den": {"s1": -60}}, "transition_counts": {"Den": {"Hall": 3}, "Hall": {"Den": 2}},
         "lately": {"day": "2026-12-15", "bounces": {"Hall": {"Den": 5}}, "moves": {"Den": {"Hall": 1}}}}
    assert AR.rename_in_adaptive(d, "Den", "Study") == 5
    assert d["room_fingerprints"] == {"Study": {"s1": -60}}
    assert d["transition_counts"] == {"Study": {"Hall": 3}, "Hall": {"Study": 2}} and d["lately"]["bounces"] == {"Hall": {"Study": 5}} \
        and d["lately"]["moves"] == {"Study": {"Hall": 1}}


def test_a_name_already_there_is_never_overwritten() -> None:
    d = {"room_meta": {"Den": {"a": 1}, "Study": {"b": 2}}}
    assert AR.rename_in_model(d, "Den", "Study") == 0 and d["room_meta"] == {"Den": {"a": 1}, "Study": {"b": 2}}
