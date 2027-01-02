# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How what a person saved from a session of an AI becomes an act (upgrade_ai_acts.py and upgrade_acts.py), with made-up
store files. The proof is the engine's own undo: it must give the house that the upgrade creates from the stores before the
save."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from test_upgrade_ai_sessions import END, PIECE, START
from test_upgrade_ai_sessions import house as home_with
from test_upgrade_ai_sessions import session
from test_upgrade_corrections import AT, AT_MS, corrected, house, old_house
from test_upgrade_corrections import stores as corrected_stores
from test_upgrade_corrections import undone
from test_upgrade_devices import Home
from test_upgrade_floorplans import LENGTH, notes_but_images, placed

AREA = {"type": "poly", "points_m": [[0, 0], [4, 0], [4, 4], [0, 4]]}
LARGER = {"type": "poly", "points_m": [[0, 0], [5, 0], [5, 4], [0, 4]]}
DOOR = {"kind": "door", "floor_id": "ground", "a_m": [7, 0], "b_m": [8, 0], "head_m": 2, "type": "pocket"}


def batch(*items: dict[str, Any], **more: Any) -> dict[str, Any]:
    facts = {"session": "one", "committed_at": END, "items": list(items), "undone_at": None, "undo_of": None}
    return facts | more


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def check_undo(home: Home, tmp_path: Path, before: dict[str, Any]) -> None:
    """The undo changes the house, and it gives the one from before."""
    path = home.data / "padspan.db"
    now = house(path)
    assert undone(home) == []
    assert now != house(path) == old_house(tmp_path, before)


def has_no_act(home: Home) -> bool:
    return home.rows("SELECT count(*) FROM configuration_act") == [(0,)]


# -- the pieces and the lights --------------------------------------------------------------------------------------------


def test_an_undo_takes_the_kept_stairs_back(home, tmp_path) -> None:
    """The person kept new stairs, and moved the ones that were there."""
    recipe = PIECE["recipe"] | {"colors": ["#102030"]}
    moved = PIECE | {"x_m": 3, "recipe": recipe | {"params": {"shape": "l"}}}
    new = PIECE | {"x_m": 6, "recipe": recipe}
    before = home_with() | {"house3d": {"pieces": {"fur_1": PIECE}}}
    saves = batch(
        {"target": "pieces/fur_1", "before": PIECE, "after": moved},
        {"target": "pieces/fur_2", "before": None, "after": new},
    )
    after = home_with(sessions={"one": session()}, batches={"b": saves})
    home.upgrade(**after, house3d={"pieces": {"fur_1": moved, "fur_2": new}})
    assert home.rows("SELECT act_type, acted_ms FROM configuration_act") == [("floorplan_ai_accept", END * 1000)]
    assert home.rows("SELECT first_act_id FROM floorplan_ai_session") == [(1,)]
    created = "SELECT table_name FROM configuration_change WHERE change_type = 'create' ORDER BY id"
    assert [name for (name,) in home.rows(created)] == [
        "house_object",
        "house_object_color",
        "house_object_color",
        "house_object_stairs",
    ]
    check_undo(home, tmp_path, before)


@pytest.mark.parametrize("old", [None, {"kind": "pot"}])
def test_an_undo_gives_a_light_its_old_type(home, tmp_path, old) -> None:
    """A light is in the house without the record about its type."""
    marker = {"light_positions_m": {"light.hall": {"x_m": 1, "y_m": 1, "floor_id": "ground"}}}
    saves = batch({"target": "lights/light.hall", "before": old, "after": {"kind": "pendant"}})
    before = home_with() | {"fabric": marker, "house3d": {"lights": {"light.hall": old} if old else {}}}
    after = home_with(sessions={"one": session()}, batches={"b": saves})
    home.upgrade(**after, fabric=marker, house3d={"lights": {"light.hall": {"kind": "pendant"}}})
    check_undo(home, tmp_path, before)


def test_what_changed_after_the_save_stays(home) -> None:
    moved = PIECE | {"x_m": 3}
    saves = batch(
        {"target": "pieces/fur_1", "before": PIECE, "after": moved},
        {"target": "pieces/fur_2", "before": None, "after": moved},
        {"target": "pieces/gone", "before": None, "after": moved},
    )
    after = home_with(sessions={"one": session()}, batches={"b": saves})
    notes = home.upgrade(**after, house3d={"pieces": {"fur_1": moved | {"y_m": 9}, "fur_2": moved | {"y_m": 9}}})
    # Nothing is left to undo, so the list names the session.
    assert notes_but_images(notes) == [("ai_session_cannot_be_undone", "one", None, None)]
    assert has_no_act(home)
    assert home.rows("SELECT first_act_id FROM floorplan_ai_session") == [(None,)]


@pytest.mark.parametrize("facts", [{"undone_at": END}, {"undo_of": "b0"}, {"pending": {"at": END}}])
def test_a_save_that_nobody_can_undo_has_no_act(home, facts) -> None:
    moved = PIECE | {"x_m": 3}
    saves = batch({"target": "pieces/fur_1", "before": PIECE, "after": moved}, **facts)
    home.upgrade(**home_with(sessions={"one": session()}, batches={"b": saves}), house3d={"pieces": {"fur_1": moved}})
    assert has_no_act(home)


# -- the rooms and the doors ----------------------------------------------------------------------------------------------


def rooms(**outlines: Any) -> dict[str, Any]:
    return {"fabric": {"floors": {"ground": {"rooms": outlines}}}}


def test_an_undo_takes_the_rooms_back(home, tmp_path) -> None:
    """The hall got another outline. The kitchen is an area, so it stays with no outline. The pantry and its door go."""
    saves = batch(
        {"kind": "room", "room": "Hall", "floor_id": "ground", "before": AREA, "after": LARGER},
        {"kind": "room_new", "room": "Kitchen", "floor_id": "ground", "before": None, "after": AREA},
        {"kind": "room_new", "room": "Pantry", "floor_id": "ground", "before": None, "after": AREA},
        {"kind": "door", "target": "openings/door_00000001", "before": None, "after": DOOR},
    )
    after = home_with(rooms={"one": session()}, room_batches={"b": saves})
    # The old version wrote more about a room than what the save holds.
    stored = {"Hall": LARGER | {"revision": 2}, "Kitchen": AREA, "Pantry": AREA}
    home.upgrade(**after, **rooms(**stored), house3d={"openings": {"door_00000001": DOOR}})
    assert home.rows("SELECT name FROM room ORDER BY id") == [("Hall",), ("Kitchen",), ("Pantry",)]
    check_undo(home, tmp_path, home_with() | rooms(Hall=AREA))
    assert home.rows("SELECT count(*) FROM floor_component_door") == [(0,)]


def test_a_new_outline_for_a_room_with_settings_leaves_the_room(home, tmp_path) -> None:
    settings = {"room_meta": {"Attic": {"floor_id": "ground"}}}
    item = {"kind": "room_new", "room": "Attic", "floor_id": "ground", "before": None, "after": AREA}
    saves = batch(item | {"meta_before": settings})
    before, after = home_with(), home_with(rooms={"one": session()}, room_batches={"b": saves})
    for stores in (before, after):
        stores["model"] |= settings
    saves["items"][0]["meta_before"] = {"room_meta": settings["room_meta"]["Attic"]}
    home.upgrade(**after, **rooms(Attic=AREA))
    check_undo(home, tmp_path, before | rooms())


def test_an_outline_that_changed_after_the_save_stays(home) -> None:
    item = {"kind": "room", "room": "Hall", "floor_id": "ground", "before": AREA, "after": AREA}
    home.upgrade(**home_with(rooms={"one": session()}, room_batches={"b": batch(item)}), **rooms(Hall=LARGER))
    assert has_no_act(home)


def test_a_door_that_the_map_has_too_stays(home, tmp_path) -> None:
    """Without the record from the 3D house, the door has only the facts from the map."""
    wall = {"id": "w1", "floor_id": "ground", "material": "wood", "name": "Door", "points_m": [[7, 0], [8, 0]]}
    fabric = {"fabric": {"rf_barriers_m": [wall]}}
    saves = batch({"target": "openings/door_00000001", "before": None, "after": DOOR})
    after = home_with(rooms={"one": session()}, room_batches={"b": saves})
    home.upgrade(**after, **fabric, house3d={"openings": {"door_00000001": DOOR}})
    check_undo(home, tmp_path, home_with() | fabric)
    assert home.rows("SELECT count(*), (SELECT count(*) FROM floor_component_door) FROM floor_component") == [(1, 0)]


# -- the placements and the scale -----------------------------------------------------------------------------------------


def side(numbers: dict[str, Any], floor: str = "ground") -> dict[str, Any]:
    return {"t": numbers, "floor_id": floor, "t_floor": floor}


def test_an_undo_covers_all_saves_of_the_session(home, tmp_path) -> None:
    """The person moved the floorplan, moved it again with a lean, and put the other one on another floor."""
    home.floors = ("Ground", "Upper")
    first, second = placed(1, 1), placed(2, 2, shear_rad=0.2)
    moves = [
        batch({"kind": "place", "map_id": "a", "before": side(placed()), "after": side(first)}, committed_at=START),
        batch(
            {"kind": "place", "map_id": "a", "before": side(first), "after": side(second)},
            {"kind": "refile", "map_id": "b", "before": side(placed()), "after": side(placed(), "upper")},
        ),
    ]
    other = batch(
        {"kind": "place", "map_id": "b", "before": side(placed(9, 9)), "after": side(placed())},
        session="two",
        committed_at=START - 1,
    )
    saves = {"b2": moves[1], "b1": moves[0], "b0": other}
    after = home_with("a", "b", lineups={"one": session(), "two": session()}, lineup_batches=saves)
    after["model"]["map_transforms"] = {"a": second | {"floor_id": "ground"}, "b": placed(floor_id="upper")}
    after["maps"]["maps"][1]["floor_id"] = "upper"
    home.upgrade(**after)
    assert home.rows("SELECT acted_ms FROM configuration_act") == [(END * 1000,)]
    assert home.rows("SELECT first_act_id FROM floorplan_ai_session ORDER BY id") == [(1,), (None,)]
    assert undone(home) == []
    query = "SELECT floor_id, placed_origin_x_m, placed_shear_degrees FROM floorplan ORDER BY id"
    assert home.rows(query) == [(1, 0, 0), (1, 0, 0)]


@pytest.mark.parametrize("moved", ["place", "floor"])
def test_a_floorplan_that_moved_after_the_save_stays(home, moved) -> None:
    home.floors = ("Ground", "Upper")
    item = {"kind": "place", "map_id": "a", "before": side(placed()), "after": side(placed(1, 1))}
    after = home_with(lineups={"one": session()}, lineup_batches={"b": batch(item)})
    after["model"]["map_transforms"]["a"] = placed(1, 1 if moved == "floor" else 2)
    after["maps"]["maps"][0]["floor_id"] = "upper" if moved == "floor" else "ground"
    home.upgrade(**after)
    assert has_no_act(home)


@pytest.mark.parametrize("is_same", [True, False])
def test_an_undo_takes_the_scale_back(home, tmp_path, is_same) -> None:
    """The floorplan then has a provisional placement and no known length, and its floor is the old one."""
    record = placed(1, 1, reference_measurements=[LENGTH])
    saves = batch(map_id="a", before={"t": None, "floor": {"floor_id": "ground"}}, after={"t": copy.deepcopy(record)})
    before, after = home_with(), home_with(scales={"one": session()}, scale_batches={"b": saves})
    before["model"]["map_transforms"] = {}
    after["model"]["map_transforms"]["a"] = record if is_same else record | {"origin_x_m": 2}
    home.upgrade(**after)
    if is_same:
        check_undo(home, tmp_path, before)
        assert home.rows("SELECT placement_is_provisional FROM floorplan") == [(1,)]
    else:
        assert has_no_act(home)


# -- the acts -------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("at_ms", [AT_MS - 1000, AT_MS + 1000])
def test_the_acts_have_the_order_of_their_times(home, at_ms) -> None:
    """A screen can undo every act after one act, so a later act needs a higher key."""
    before, after = corrected_stores(), corrected_stores(1.5)
    made = corrected(before, after)
    light = {"target": "lights/light.hall", "before": None, "after": {"kind": "pot"}}
    made["house3d"]["lights"] = {"light.hall": {"kind": "pot"}}
    made["fabric"]["light_positions_m"] = {"light.hall": {"x_m": 1, "y_m": 1, "floor_id": "ground"}}
    made["plan_ai"] = {"batches": {"b": batch(light, committed_at=at_ms / 1000)}}
    assert made["model"]["scan_corrections"]["a"]["at"] == AT
    home.upgrade(**made)
    types = ["floorplan_ai_accept", "floorplan_correction"]
    rows = home.rows("SELECT act_type, acted_ms FROM configuration_act ORDER BY id")
    assert rows == sorted(rows, key=lambda row: row[1])
    assert sorted(row[0] for row in rows) == types


def test_a_save_with_other_things_has_no_act(home) -> None:
    """The record from before gives no piece, so nothing says which later piece was which."""
    saves = batch({"target": "pieces/fur_1", "before": {"x_m": None}, "after": PIECE})
    after = home_with(sessions={"one": session()}, batches={"b": saves})
    notes = home.upgrade(**after, house3d={"pieces": {"fur_1": PIECE}})
    assert notes_but_images(notes) == [("ai_session_cannot_be_undone", "one", None, None)]
    assert has_no_act(home)


def test_a_room_that_only_its_outline_names_cannot_go(home) -> None:
    """The room had settings at the save, and it has none now. Without it, each later room would have another id."""
    after = home_with(rooms={"one": session()})
    item = {"kind": "room_new", "room": "Attic", "floor_id": "ground", "before": None, "after": AREA}
    after["plan_ai"]["room_batches"] = {"b": batch(item | {"meta_before": {"room_meta": {}}})}
    after["model"]["room_meta"] = {}
    notes = home.upgrade(**after, **rooms(Attic=AREA, Cellar=AREA))
    assert ("ai_session_cannot_be_undone", "one", None, None) in notes
    assert has_no_act(home)
