# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard, the house itself: stairs, doorways and doors shown open, in the 3D file (house3d_edit and the store's
edit, house3d_store.apply_edit), on the engine.

The cases came from the legacy file tests/test_house3d_house_model.py. The case of the command runs it through
`commands.run` on the engine's database; each other case calls the store's edit as the legacy case did. Each keeps its
legacy name, its docstring and each assertion. The doorway cases that a tool moved are in
tests/engine/test_house3d_house_model.py.

What stays in the legacy file: the case of what PadSpan 0.38.104 does with this file, which imports that version's own
store module, and that module imports Home Assistant.
"""
from __future__ import annotations

import copy

import pytest

from padspan_engine import house3d_store as H
from padspan_engine.const import FABRIC_STORE_KEY, HOUSE3D_STORE_KEY, MODEL_STORE_KEY
from tests.engine.house3d_commands import _edit, _engine, _others, _saves, _seed, _stored, database  # noqa: F401
from tests.engine.test_house3d_edit_commands import _DOOR, _WIN
from tests.engine.test_house3d_pieces import _SOFA

_WAY = {"kind": "doorway", "floor_id": "main", "a_m": [1.0, 0.0], "b_m": [2.2, 0.0], "head_m": 2.1}
_STAIRS = {**copy.deepcopy(_SOFA), "id": "fur_5a6b7c8d",
           "recipe": {"kind": "stairs", "params": {"shape": "straight", "turn": "left", "to_floor": "upper"},
                      "colors": ["#8b6a4f", "#e8e2d6", "#3d3a36"], "width_m": 0.95, "depth_m": 3.6, "height_m": 2.3},
           "rotation": 0.0}


def _stairs(**params) -> dict:
    p = copy.deepcopy(_STAIRS)
    p["recipe"]["params"].update(params)
    return {"pieces": {p["id"]: p}}


def _stairs_size(**size) -> dict:
    p = copy.deepcopy(_STAIRS)
    p["recipe"].update(size)
    return {"pieces": {p["id"]: p}}


# ═══ a door shown open, ajar or shut ══════════════════════════════════════════

@pytest.mark.parametrize("shown", list(H.DOOR_SHOWN))
def test_an_added_doors_shown_state_round_trips(shown) -> None:
    out = H.apply_edit(H.empty(), {"openings": {"door_0a1b2c3d": {**_DOOR, "shown": shown}}})
    assert out["openings"]["door_0a1b2c3d"] == {**_DOOR, "shown": shown}
    # Saved again without it: back to the default (the entry is the editor's whole).
    again = H.apply_edit(out, {"openings": {"door_0a1b2c3d": dict(_DOOR)}})
    assert again["openings"]["door_0a1b2c3d"] == _DOOR


@pytest.mark.parametrize("entry", [{**_DOOR, "shown": "half"}, {**_DOOR, "shown": True}, {**_WIN, "shown": "open"}])
def test_shown_is_open_ajar_or_shut_and_only_on_a_door(entry) -> None:
    key = "win_5e6f7a8b" if entry["kind"] == "window" else "door_0a1b2c3d"
    with pytest.raises(H.EditError):
        H.apply_edit(H.empty(), {"openings": {key: entry}})
    with pytest.raises(H.EditError):
        H.apply_edit(H.empty(), {"openings": {"bar_a71a3324": {"shown": "wide"}}})


async def test_through_the_websocket_command_only_the_3d_file_is_written(database, tmp_path, monkeypatch) -> None:
    seeds = {FABRIC_STORE_KEY: {"rf_barriers_m": [{"id": "bar_a71a3324", "name": "Door", "material": "wood",
                                                   "floor_id": "main", "points_m": [[3.0, 0.0], [3.9, 0.0]]}]},
             MODEL_STORE_KEY: {"floors": [{"id": "main", "name": "Main"}, {"id": "upper", "name": "Upper"}]}}
    engine = _engine(database, tmp_path)
    for k, v in seeds.items():
        await _seed(engine, v, k)
    raw = _others(engine)
    writes = _saves(monkeypatch)
    out = await _edit(engine, openings={"door_0a1b2c3d": {**_DOOR, "shown": "shut"}, "doorway_0a1b2c3d": dict(_WAY),
                                        "bar_a71a3324": {"shown": "open"}}, pieces=_stairs()["pieces"])
    assert "error" not in out, out
    data = await _stored(engine)
    assert data["openings"]["door_0a1b2c3d"]["shown"] == "shut"
    assert data["openings"]["doorway_0a1b2c3d"] == _WAY
    assert data["openings"]["bar_a71a3324"] == {"shown": "open"}
    assert data["pieces"]["fur_5a6b7c8d"]["recipe"]["kind"] == "stairs"
    assert _others(engine) == raw
    assert {w for w in writes} <= {HOUSE3D_STORE_KEY}, writes


# ═══ stairs ═══════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("shape", list(H.STAIR_SHAPES))
@pytest.mark.parametrize("turn", list(H.STAIR_TURNS))
def test_stairs_are_kept_as_a_piece(shape, turn) -> None:
    out = H.apply_edit(H.empty(), _stairs(shape=shape, turn=turn))
    p = out["pieces"]["fur_5a6b7c8d"]
    assert p["recipe"]["kind"] == "stairs" and p["recipe"]["params"] == {"shape": shape, "turn": turn, "to_floor": "upper"}
    assert p["recipe"]["height_m"] == 2.3 and p["floor_id"] == "main"


@pytest.mark.parametrize("style", list(H.STAIR_STYLES))
@pytest.mark.parametrize("rail", list(H.STAIR_RAILS))
def test_stairs_keep_their_style_and_rail(style, rail) -> None:
    """Closed, open, treads only or floating; a rail on both sides, the inside, the outside or none;
    "auto" (every stair before 2026-11-02) is stamped with the rail it drew (an l3: the inside, a balustrade)."""
    out = H.apply_edit(H.empty(), _stairs(shape="l3", style=style, rail=rail))
    want = {"shape": "l3", "turn": "left", "to_floor": "upper", "style": style, "rail": rail}
    if rail == "auto":
        want["rail"], want["rail_style"] = ("both", "balustrade") if style == "floating" else ("inner", "balustrade")
    assert out["pieces"]["fur_5a6b7c8d"]["recipe"]["params"] == want


@pytest.mark.parametrize("style", ["glass", "spiral_cast", "x"])
def test_a_newer_style_is_kept_never_refused(style) -> None:
    """A style this version does not know (a newer version's: a short lowercase word) is kept, so a save
    holding one is never refused, as 0.38.183 to 0.38.195 refuse a whole save holding a floating stair."""
    out = H.apply_edit(H.empty(), _stairs(shape="straight", style=style))
    assert out["pieces"]["fur_5a6b7c8d"]["recipe"]["params"]["style"] == style


@pytest.mark.parametrize("style", ["Glass", "glass!", "g" * 25, "", 7, None, "2tone"])
def test_a_style_that_is_no_word_is_refused(style) -> None:
    with pytest.raises(H.EditError):
        H.apply_edit(H.empty(), _stairs(shape="straight", style=style))


def test_stairs_with_no_floor_named_reach_the_next_floor_up() -> None:
    p = copy.deepcopy(_STAIRS)
    del p["recipe"]["params"]["to_floor"]
    out = H.apply_edit(H.empty(), {"pieces": {p["id"]: p}})
    assert "to_floor" not in out["pieces"]["fur_5a6b7c8d"]["recipe"]["params"]


@pytest.mark.parametrize("why,changes", [
    ("a shape not on the list", _stairs(shape="spiral")),
    ("a turn not left or right", _stairs(turn="up")),
    ("a style that is no short lowercase word (a newer version's word is kept)", _stairs(style="Glass!")),
    ("a rail not on the list", _stairs(rail="left")),
    ("a blank floor", _stairs(to_floor=" ")),
    ("a floor that is a number", _stairs(to_floor=3)),
    ("narrower than half a metre", _stairs_size(width_m=0.4)),
    ("shorter than half a metre", _stairs_size(depth_m=0.3)),
    ("a rise under 0.3 m", _stairs_size(height_m=0.2)),
    ("a rise over 8 m", _stairs_size(height_m=8.5)),
])
def test_stairs_are_checked_the_way_pieces_are(why, changes) -> None:
    with pytest.raises(H.EditError):
        H.apply_edit(H.empty(), changes)


def test_stairs_keep_a_piece_s_other_rules_and_unknown_params() -> None:
    p = copy.deepcopy(_STAIRS)
    p["recipe"]["params"]["newer"] = "kept"
    p["future_key"] = 1
    out = H.apply_edit(H.empty(), {"pieces": {p["id"]: p}})
    got = out["pieces"]["fur_5a6b7c8d"]
    assert got["recipe"]["params"]["newer"] == "kept" and got["future_key"] == 1
    bad = copy.deepcopy(_STAIRS)
    bad["x_m"] = float("nan")
    with pytest.raises(H.EditError):
        H.apply_edit(H.empty(), {"pieces": {bad["id"]: bad}})


def test_a_sofa_is_not_checked_as_stairs() -> None:
    p = copy.deepcopy(_SOFA)
    p["recipe"]["params"]["shape"] = "spiral"
    p["recipe"]["width_m"] = 0.3
    assert H.apply_edit(H.empty(), {"pieces": {p["id"]: p}})["pieces"][p["id"]]["recipe"]["params"]["shape"] == "spiral"


# ═══ door types ═══════════════════════════════════════════════════════════════
# 2026-10-05: "a door will also need swing left, right, roll up or down,
# etc." Each type and option round trips on an added door and on a barrier's
# entry; anything outside the lists is refused; a link is an entity id.

@pytest.mark.parametrize("door_type", list(H.DOOR_TYPES))
def test_every_door_type_round_trips(door_type) -> None:
    added = {**_DOOR, "type": door_type}
    out = H.apply_edit(H.empty(), {"openings": {"door_0a1b2c3d": added, "bar_a71a3324": {"type": door_type}}})
    assert out["openings"]["door_0a1b2c3d"] == added and out["openings"]["bar_a71a3324"] == {"type": door_type}


@pytest.mark.parametrize("opts", [
    {"type": "sliding", "slide": "both", "glass": True},
    {"type": "barn", "slide": "left", "face": "out"},
    {"type": "pocket", "slide": "right"},
    {"type": "bifold", "slide": "both", "panels": 4},
    {"type": "double", "glass": False},
    {"type": "gate", "panels": 2, "swing": "out"},
    {"type": "gate", "slide": "left"},
    {"type": "overhead", "link": "cover.garage_door"},
    {"type": "rollup", "shown": "ajar"},
    {"type": "tiltup", "link": "binary_sensor.garage_contact"},
    # A door's own colour (Projects T0389 A223): a closet's bifold doors white and shut.
    {"type": "bifold", "panels": 2, "color": "#ffffff", "shown": "shut"},
    {"color": "#8b6a4f"},
])
def test_every_door_option_round_trips(opts) -> None:
    added = {**_DOOR, **opts}
    barrier = {k: v for k, v in opts.items() if k != "swing"}
    out = H.apply_edit(H.empty(), {"openings": {"door_0a1b2c3d": added, "bar_a71a3324": barrier}})
    assert out["openings"]["door_0a1b2c3d"] == added and out["openings"]["bar_a71a3324"] == barrier
    # Taken out again by an entry without them (the editor's whole).
    again = H.apply_edit(out, {"openings": {"door_0a1b2c3d": dict(_DOOR)}})
    assert again["openings"]["door_0a1b2c3d"] == _DOOR


@pytest.mark.parametrize("why,opts", [
    ("an unknown type", {"type": "revolving"}),
    ("a slide not left, right or both", {"slide": "up"}),
    ("a face not in or out", {"face": "middle"}),
    ("one panel", {"panels": 1}),
    ("five panels", {"panels": 5}),
    ("panels as text", {"panels": "3"}),
    ("panels true", {"panels": True}),
    ("half a panel", {"panels": 2.5}),
    ("glass as text", {"glass": "yes"}),
    ("a link that is no entity id", {"link": "Garage Door"}),
    ("a link too long", {"link": "cover." + "x" * 260}),
    ("a colour by name", {"color": "white"}),
    ("a colour of three digits", {"color": "#fff"}),
    ("a colour as a number", {"color": 16777215}),
])
def test_door_types_and_options_are_checked(why, opts) -> None:
    with pytest.raises(H.EditError):
        H.apply_edit(H.empty(), {"openings": {"door_0a1b2c3d": {**_DOOR, **opts}}})
    with pytest.raises(H.EditError):
        H.apply_edit(H.empty(), {"openings": {"bar_a71a3324": dict(opts)}})


def test_a_door_s_colour_is_kept_in_lower_case() -> None:
    out = H.apply_edit(H.empty(), {"openings": {"door_0a1b2c3d": {**_DOOR, "color": "#A0B1C2"}}})
    assert out["openings"]["door_0a1b2c3d"]["color"] == "#a0b1c2"


def test_a_window_or_a_doorway_takes_no_door_type() -> None:
    with pytest.raises(H.EditError):
        H.apply_edit(H.empty(), {"openings": {"win_5e6f7a8b": {**_WIN, "type": "sliding"}}})
    with pytest.raises(H.EditError):
        H.apply_edit(H.empty(), {"openings": {"doorway_0a1b2c3d": {**_WAY, "type": "hinged"}}})
