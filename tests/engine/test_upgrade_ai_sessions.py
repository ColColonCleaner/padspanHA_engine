# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the sessions of an AI are upgraded (upgrade_ai_sessions.py and upgrade_ai_suggestions.py), with made-up store files."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

import pytest

from padspan_engine.upgrade_run import Placement
from test_upgrade_devices import NOW, Home
from test_upgrade_floorplans import LENGTH, notes_but_images, placed, plan

START, START_MS = 1_790_000_000, 1_790_000_000_000
END, END_MS = START + 60, START_MS + 60_000
STAIRS = {"kind": "stairs", "width_m": 1, "depth_m": 3, "height_m": 2.5, "params": {}}
PIECE = {"floor_id": "ground", "x_m": 1, "y_m": 1, "rotation": 0, "recipe": STAIRS}


def signature(record: Any) -> str:
    return hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()[:16]


def seen(key: str = "a", place: Any = None, **more: Any) -> dict[str, Any]:
    """A floorplan in a session. Its image has no hash, so the time of its record names it."""
    sign = signature(placed() if place is None else place) if place != "" else ""
    return {"map_id": key, "image_sig": "20260102T0304050000", "place_sig": sign} | more


def session(**more: Any) -> dict[str, Any]:
    facts = {"started_at": START, "finished_at": END, "status": "done", "error": None, "plans": [seen()]}
    return facts | more


def house(*keys: str, **plan_ai: Any) -> dict[str, Any]:
    """The stores of a home with these measured floorplans."""
    plans = [plan(key, updated="2026-01-02T03:04:05+00:00") for key in keys or ("a",)]
    return {
        "maps": {"maps": plans},
        "model": {"map_transforms": {key: placed() for key in keys or ("a",)}},
        "plan_ai": plan_ai,
    }


def find(kind: str = "stairs", state: str = "queued", **more: Any) -> dict[str, Any]:
    geometry = {"x_m": 1, "y_m": 1, "rotation": 90, "width_m": 1, "depth_m": 3, "shape": "l", "says": "DOWN"}
    facts = {"kind": kind, "map_id": "a", "state": state, "box_px": [100, 200, 300, 400], "frame": [1000, 800]}
    return facts | {"reads": ["whole", "crop"], "geom": geometry, "match": {}, "verdict": None} | more


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def sessions(home: Home) -> list[tuple]:
    return home.rows(
        "SELECT session_type, start_ms, end_ms, end_reason, waits_for_new_scale FROM floorplan_ai_session ORDER BY id"
    )


def answers(home: Home) -> list[tuple]:
    return home.rows("SELECT suggestion_type, answer, wrong_reason FROM floorplan_suggestion ORDER BY id")


# -- a place on the image -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("shear", [0, 20, 200])
def test_a_place_on_the_floor_gives_its_place_on_the_image(shear) -> None:
    placement = Placement("ground", 3, -2, 8, 4, 35, shear, False)
    assert placement.fractions(*placement.place(0.2, 0.7)) == pytest.approx((0.2, 0.7))


@pytest.mark.parametrize(
    ("rotation", "shear", "on_floor", "on_image"), [(0, 0, 90, 90), (30, 0, 90, 60), (90, 0, 0, 270), (0, 180, 0, 180)]
)
def test_a_rotation_on_the_floor_gives_the_one_on_the_image(rotation, shear, on_floor, on_image) -> None:
    assert Placement("ground", 3, -2, 8, 4, rotation, shear, False).rotation_on_image(on_floor) == on_image


# -- the sessions and their ends ------------------------------------------------------------------------------------------


def test_the_sessions_come_in_the_order_of_their_starts(home) -> None:
    first = session(started_at=START - 100, finished_at=None)
    home.upgrade(**house(rooms={"rm": first}, lineups={"lu": session()}, scales={"sc": session(started_at=None)}))
    assert [(row[0], row[1]) for row in sessions(home)] == [
        ("scale", NOW),
        ("rooms", START_MS - 100_000),
        ("line_up", START_MS),
    ]
    assert [row[2] for row in sessions(home)] == [NOW, START_MS - 100_000, END_MS]


@pytest.mark.parametrize(
    ("facts", "state", "reason"),
    [
        ({}, None, "finished"),
        ({}, "right", "finished"),
        ({}, "queued", None),
        ({}, "later", None),
        ({"status": "failed"}, None, "failed"),
        ({"status": "running"}, None, "failed"),
        ({"status": "out_of_time"}, "right", "finished"),
        ({"status": "cancelled"}, None, "user"),
        ({"status": "cancelled"}, "queued", None),
        ({"status": "failed"}, "queued", None),
    ],
)
def test_a_session_is_open_while_a_suggestion_waits(home, facts, state, reason) -> None:
    found = {"s1": find(state=state)} if state else {}
    home.upgrade(**house(sessions={"ps": session(suggestions=found, **facts)}))
    end = None if reason is None else END_MS
    assert sessions(home) == [("stairs_and_lights", START_MS, end, reason, 0)]


def test_a_session_that_the_old_version_gave_up_has_ended(home) -> None:
    item = {"kind": "place", "map_id": "a", "state": "open", "proposal": placed(1, 1)}
    home.upgrade(**house(lineups={"lu": session(items={"place_a": item}, abandoned={"at": END + 5})}))
    assert sessions(home) == [("line_up", START_MS, END_MS + 5000, "user", 0)]


def test_a_session_about_a_deleted_floorplan_is_in_the_list(home) -> None:
    both = session(plans=[seen("gone"), seen()], suggestions={"s1": find(map_id="gone")})
    notes = home.upgrade(**house(sessions={"ps": both, "old": session(plans=[seen("gone")])}))
    assert notes_but_images(notes) == [
        ("floorplan_of_ai_not_found", "ps", None, "gone"),
        ("suggestion_not_readable", "ps/s1", None, None),
        ("floorplan_of_ai_not_found", "old", None, "gone"),
    ]
    assert len(sessions(home)) == 1


# -- the reads ------------------------------------------------------------------------------------------------------------


def reads(home: Home) -> list[tuple]:
    rows = home.rows(
        "SELECT read_number, floorplan_id, ai_answer, estimated_cost_usd, failure_code FROM floorplan_ai_read"
        " ORDER BY floorplan_ai_session_id, read_number"
    )
    return [(*row[:2], json.loads(row[2]) if row[2] else None, *row[3:]) for row in rows]


def test_the_reads_of_the_rooms_keep_their_answers_and_their_cost(home) -> None:
    answer = {"rooms": [{"name": "Küche", "px": [[0, 0], [1, 0], [1, 1]]}]}
    plans = [seen(reads=[answer, None, answer]), seen("b", reads=[])]
    home.upgrade(**house("a", "b", rooms={"rm": session(plans=plans, est_usd=0.5, status="failed", error="timeout")}))
    assert reads(home) == [
        (1, 1, answer, 0.25, None),
        (2, 1, None, None, "timeout"),
        (3, 1, answer, 0.25, None),
        (4, 2, None, None, "timeout"),
    ]
    assert home.rows("SELECT DISTINCT start_ms, end_ms, seen_sha256, ai_task_entity_id FROM floorplan_ai_read") == [
        (START_MS, END_MS, None, None)
    ]


def test_a_line_up_has_a_read_for_the_floorplan_and_for_each_length(home) -> None:
    close = {"axis": "x", "text": "4m", "metres": 4, "read": True}
    plans = [
        seen(read_a={"title": "Ground"}, dims=[close, close | {"read": False}]),
        seen("b", read_a={"title": "Old"}, reused=True),
    ]
    home.upgrade(**house("a", "b", lineups={"lu": session(plans=plans, est_usd=0.4)}))
    assert reads(home) == [
        (1, 1, {"title": "Ground"}, 0.2, None),
        (2, 1, close, 0.2, None),
        (3, 2, {"title": "Old"}, None, None),
    ]


@pytest.mark.parametrize(
    ("facts", "code"),
    [
        ({"status": "out_of_time"}, "out_of_time"),
        ({"error": "Not a word"}, "no_answer"),
        ({"error": "no_media"}, "no_media"),
    ],
)
def test_a_floorplan_with_no_answer_has_a_read_that_failed(home, facts, code) -> None:
    home.upgrade(**house(sessions={"ps": session(**facts)}))
    assert reads(home) == [(1, 1, None, None, code)]


def test_stairs_and_lights_keep_what_the_old_version_found(home) -> None:
    plans = [seen(answered=True), seen("b", answered=True)]
    home.upgrade(**house("a", "b", sessions={"ps": session(plans=plans, suggestions={"s1": find()})}))
    first, second = reads(home)
    assert first[2] == [{name: find()[name] for name in ("kind", "box_px", "frame", "geom")}]
    assert second[2:] == ([], None, None)


# -- the questions --------------------------------------------------------------------------------------------------------


def length_question(**more: Any) -> dict[str, Any]:
    facts = {"id": "q1", "kind": "confirm_dimension", "map_id": "a", "state": "open", "answer": None}
    return facts | {"asked_at": START + 9, "ticks_px": [[10, 5], [30, 5]], "ai": {"text": "4m", "metres": 4}} | more


@pytest.mark.parametrize(
    ("facts", "answer", "typed"),
    [
        ({}, None, None),
        ({"state": "answered", "answer": "yes"}, "right", None),
        ({"state": "answered", "answer": {"metres": 5.5}}, "other_length", 5.5),
        ({"state": "skipped", "answer": "skip"}, "skipped", None),
    ],
)
def test_a_question_about_a_printed_length(home, facts, answer, typed) -> None:
    asked = session(plans=[seen(size_px=[40, 20])], questions=[length_question(**facts)], status="needs_help")
    home.upgrade(**house(lineups={"lu": asked}))
    assert home.rows(
        "SELECT question_number, floorplan_id, question_type, printed_text, read_length_m, answer, typed_length_m, created_ms"
        " FROM floorplan_ai_question"
    ) == [(1, 1, "printed_length", "4m", 4, answer, typed, START_MS + 9000)]
    points = home.rows("SELECT point_number, x_fraction, y_fraction FROM floorplan_ai_question_point")
    assert points == [(1, 0.25, 0.25), (2, 0.75, 0.25)]
    assert sessions(home)[0][3] == (None if answer is None else "finished")


@pytest.mark.parametrize(
    ("state", "answer", "stored"),
    [
        ("open", None, (None, 0)),
        ("answered", 4, ("corners", 0)),
        ("failed", 4, ("corners", 1)),
        ("skipped", 0, ("skipped", 0)),
    ],
)
def test_a_question_about_the_same_corners(home, state, answer, stored) -> None:
    taps = [[0.1, 0.2], [0.3, 0.4], [0.5, 0.6], [0.7, 0.8]]
    question = {"id": "q1", "kind": "tap_corners", "map_id": "b", "other_map_id": "a", "state": state}
    question["answer"] = {"taps": taps} if answer else None
    home.upgrade(**house("a", "b", lineups={"lu": session(plans=[seen(), seen("b")], questions=[question])}))
    query = "SELECT floorplan_id, other_floorplan_id, answer, corners_did_not_fit FROM floorplan_ai_question"
    assert home.rows(query) == [(2, 1, *stored)]
    points = home.rows("SELECT x_fraction, y_fraction FROM floorplan_ai_question_point ORDER BY point_number")
    assert points == ([tuple(tap) for tap in taps] if answer else [])


def test_a_question_that_nothing_can_read_is_in_the_list(home) -> None:
    bad = [
        length_question(ai={"text": "4m"}),
        length_question(kind="other"),
        length_question(map_id="gone"),
        {"id": "q4", "kind": "tap_corners", "map_id": "a", "other_map_id": "gone"},
    ]
    good = [length_question(ai={"text": "", "metres": 4.5}, state="skipped") for _ in range(4)]
    notes = home.upgrade(**house(lineups={"lu": session(questions=[*bad, *good])}))
    found = [("question_not_readable", "lu", None, name) for name in ("q1", "q1", "q1", "q4", "q1")]
    assert notes_but_images(notes) == found
    assert home.rows("SELECT printed_text FROM floorplan_ai_question") == [("4.5 m",)] * 3


# -- the stairs and the lights --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("state", "answer"),
    [
        ("queued", None),
        ("undone", None),
        ("later", "later"),
        ("duplicate", "right"),
        ("right", "right"),
        ("committed_new", "new"),
        ("committed_correction", "change"),
    ],
)
def test_stairs_with_each_answer(home, state, answer) -> None:
    stores = house(sessions={"ps": session(suggestions={"s1": find(state=state, piece_id="fur_1")})})
    home.upgrade(**stores, house3d={"pieces": {"fur_1": PIECE}})
    (stairs,) = home.rows("SELECT id FROM house_object WHERE form_type = 'stairs'")
    assert home.rows(
        "SELECT source_type, suggestion_number, found_in_read_count, x_fraction, y_fraction, rotation_degrees, width_m,"
        " depth_m, stairs_shape, stairs_direction, basis_sha256, answer, house_object_id, created_ms FROM floorplan_suggestion"
    ) == [("ai", 1, 2, 0.2, 0.375, 90, 1, 3, "l", "down", "0" * 64, answer, *stairs, END_MS)]


def test_stairs_with_no_box_have_their_place_from_the_house(home) -> None:
    geometry = find()["geom"] | {"shape": "odd", "says": "", "x_m": 2, "y_m": 1}
    target = find(box_px=None, geom=geometry, match={"target": "fur_1"})
    home.upgrade(**house(sessions={"ps": session(suggestions={"s1": target})}), house3d={"pieces": {"fur_1": PIECE}})
    query = "SELECT x_fraction, y_fraction, stairs_shape, stairs_direction, house_object_id FROM floorplan_suggestion"
    assert home.rows(query) == [(0.25, 0.25, "straight", None, 1)]


def test_a_railing_names_its_stairs(home) -> None:
    wrong = {"v": "failure", "why": "cant_tell"}
    geometry = {"stair": "s1", "side": "left", "x_m": 1, "y_m": 1}
    found = {
        "s1": find(state="failure", verdict=wrong),
        "s2": find("railing", "settled", of_stair="s1", geom=geometry),
        "s3": find("railing", "right", of_stair="gone", geom=geometry | {"side": None}),
    }
    home.upgrade(**house(sessions={"ps": session(suggestions=found)}))
    assert home.rows(
        "SELECT suggestion_type, answer, wrong_reason, railing_sides, stairs_suggestion_id FROM floorplan_suggestion"
    ) == [
        ("stairs", "wrong", "cannot_tell", None, None),
        ("railing", None, None, "left", 1),
        ("railing", "right", None, None, None),
    ]
    # Nobody has to answer the railing beside stairs that are not there.
    assert sessions(home)[0][3] == "finished"


def test_a_light_names_the_type_and_the_light(home) -> None:
    found = {
        "s1": find("light", geom={"symbol": "pendant"}, match={"target": "light.hall"}),
        "s2": find("light", "duplicate", geom={"symbol": "Odd one"}, match={"target": "light.gone"}),
        "s3": find("light", "unmatched", geom={"symbol": "pot"}),
    }
    marker = {"x_m": 1, "y_m": 1, "floor_id": "ground"}
    notes = home.upgrade(
        **house(sessions={"ps": session(suggestions=found)}), fabric={"light_positions_m": {"light.hall": marker}}
    )
    assert notes_but_images(notes) == [("no_light_at_this_symbol", "ps/s3", "Plan a", None)]
    query = "SELECT suggestion_type, form_type, answer, house_object_id FROM floorplan_suggestion"
    assert home.rows(query) == [("light", "pendant", None, 1), ("light", "unknown", "right", None)]


@pytest.mark.parametrize("change", [{"image_sig": "other"}, {"place_sig": "other"}])
def test_a_suggestion_waits_only_while_its_floorplan_is_the_same(home, change) -> None:
    found = {"s1": find(), "s2": find(state="later"), "s3": find(state="right"), "s4": find(state="stale")}
    notes = home.upgrade(**house(sessions={"ps": session(plans=[seen(**change)], suggestions=found)}))
    assert notes_but_images(notes) == [
        ("suggestion_out_of_date", f"ps/{key}", "Plan a", None) for key in ("s1", "s2", "s4")
    ]
    assert answers(home) == [("stairs", "right", None)]
    assert home.rows("SELECT suggestion_number FROM floorplan_suggestion") == [(1,)]


@pytest.mark.parametrize("name", ["hash", "older", "updated"])
def test_the_image_has_each_signature_of_the_old_version(home, name) -> None:
    signature_of = {"hash": "ab" * 16, "older": "20260203", "updated": "20260203"}[name]
    stores = house(sessions={"ps": session(plans=[seen(image_sig=signature_of)], suggestions={"s1": find()})})
    stores["maps"]["maps"][0]["updated"] = "2026-02-03"
    if name != "updated":
        stores["maps"]["maps"][0]["image"]["sha256"] = "ab" * 32
    home.upgrade(**stores)
    assert len(answers(home)) == 1


def test_a_find_that_nothing_can_read_is_in_the_list(home) -> None:
    found = {
        "s1": find(box_px=None, geom={}),
        "s2": find(geom={"x_m": 1, "y_m": 1, "width_m": 0, "depth_m": 1}),
        "s3": find(kind="sofa"),
        "s4": find(state="odd"),
        "s5": find(frame=[0, 800], geom={}),
    }
    notes = home.upgrade(**house(sessions={"ps": session(suggestions=found)}))
    assert notes_but_images(notes) == [("suggestion_not_readable", f"ps/{key}", "Plan a", None) for key in found]


# -- the suggestions that a person called wrong ---------------------------------------------------------------------------


def reject(kind: str = "stairs", **more: Any) -> dict[str, Any]:
    return seen() | {"kind": kind, "x_m": 2, "y_m": 1, "why": "already_here", "at": START} | more


def test_a_wrong_suggestion_stays_with_no_session(home) -> None:
    """One whose session still has it does not come twice."""
    verdict = {"v": "failure", "why": "wrong_kind", "reject": "k1"}
    ended = session(suggestions={"s1": find(state="failure", verdict=verdict)})
    rejects = {
        "k1": reject(),
        "k2": reject(),
        "k3": reject("railing", why="odd"),
        "k4": reject("light", why="wrong_place"),
    }
    assert notes_but_images(home.upgrade(**house(sessions={"ps": ended}, rejects=rejects))) == []
    assert home.rows(
        "SELECT floorplan_ai_session_id, suggestion_type, answer, wrong_reason, x_fraction, y_fraction, form_type, width_m,"
        " stairs_shape FROM floorplan_suggestion"
    ) == [
        (1, "stairs", "wrong", "wrong_type", 0.2, 0.375, None, 1, "l"),
        (None, "stairs", "wrong", "already_there", 0.25, 0.25, None, 1, "straight"),
        (None, "railing", "wrong", None, 0.25, 0.25, None, None, None),
        (None, "light", "wrong", "wrong_place", 0.25, 0.25, "unknown", None, None),
    ]


def test_a_wrong_suggestion_on_a_changed_floorplan_is_in_the_list(home) -> None:
    rejects = {
        "k1": reject(place_sig="other"),
        "k2": reject(map_id="gone"),
        "k3": reject("sofa"),
        "k4": reject(x_m=None),
    }
    notes = notes_but_images(home.upgrade(**house(rejects=rejects)))
    assert [note[0] for note in notes] == ["suggestion_out_of_date", *["suggestion_not_readable"] * 3]
    assert answers(home) == []


# -- the placements and the floors ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("state", "verdict", "answer"),
    [
        ("open", None, None),
        ("same", None, "right"),
        ("info", None, "right"),
        ("not_now", None, None),
        ("not_now", {"v": "not_now", "why": "wrong_scale"}, "later"),
        ("committed", None, "change"),
        ("undone", None, None),
    ],
)
def test_a_proposed_placement(home, state, verdict, answer) -> None:
    proposal = placed(1, 2, 9, 5, rotation_rad=math.pi / 2, shear_rad=math.pi / 6)
    item = {"kind": "anchor_scale", "map_id": "a", "state": state, "verdict": verdict, "proposal": proposal}
    home.upgrade(**house(lineups={"lu": session(items={"anchor_a": item})}))
    assert answers(home) == [("placement", answer, None)]
    (row,) = home.rows(
        "SELECT placed_origin_x_m, placed_origin_y_m, placed_width_m, placed_depth_m, placed_rotation_degrees,"
        " placed_shear_degrees FROM floorplan_suggestion_placement"
    )
    assert row == pytest.approx((1, 2, 9, 5, 90, 30))


def test_a_proposed_floor(home) -> None:
    home.floors = ("Ground", "Upper")
    why = {"title": "Second Floor", "rooms": ["Bath", "Attic"]}
    item = {"kind": "refile", "map_id": "a", "state": "open", "proposal": {"to_floor_id": "upper", "why": why}}
    wrong = item | {"state": "wrong", "verdict": {"v": "wrong", "why": "wrong_floor"}}
    by_hand = item | {"proposal": {"to_floor_id": "upper", "why": {"title": None, "rooms": []}}}
    items = {"refile_a": item, "b": wrong, "c": by_hand, "d": item | {"state": "refused"}}
    bad = {"e": item | {"proposal": {"to_floor_id": "gone"}}, "f": {"kind": "place", "map_id": "a", "state": "open"}}
    notes = home.upgrade(**house(lineups={"lu": session(items=items | bad)}))
    assert notes_but_images(notes) == [
        ("floorplan_has_things_on_it", "lu/d", "Plan a", None),
        ("suggestion_not_readable", "lu/e", "Plan a", None),
        ("suggestion_not_readable", "lu/f", "Plan a", None),
    ]
    query = "SELECT suggestion_type, answer, wrong_reason, floor_id, source_reason FROM floorplan_suggestion"
    assert home.rows(query) == [
        ("floor", None, None, 2, "Second Floor, Bath, Attic"),
        ("floor", "wrong", "wrong_floor", 2, "Second Floor, Bath, Attic"),
        ("floor", None, None, 2, None),
    ]


# -- a printed length -----------------------------------------------------------------------------------------------------


def axis(ends: Any, meters: Any) -> dict[str, Any]:
    return {"text": "8m", "metres": meters, "ends_frac": ends, "state": "single"}


def test_a_printed_length(home) -> None:
    axes = {"x": axis([[0, 0.5], [1, 0.5]], 8), "y": axis([[0.5, 0], [0.5, 1]], 4)}
    empty = {"x": axis(None, None), "y": axis([[0, 0], [1, 1]], None)}
    scales = {
        "s1": session(plans=[seen(place="")], proposal={"axes": axes}),
        "s2": session(plans=[seen(place="")], proposal={"axes": empty}, started_at=START + 1),
    }
    stores = house(scales=scales)
    stores["model"]["map_transforms"] = {}
    home.upgrade(**stores)
    query = "SELECT suggestion_type, answer, length_m, x_fraction, y_fraction FROM floorplan_suggestion"
    assert home.rows(query) == [("known_length", None, 8, 0.5, 0.5), ("known_length", None, 4, 0.5, 0.5)]
    points = home.rows(
        "SELECT floorplan_suggestion_id, line_position, x_fraction, y_fraction FROM floorplan_suggestion_point"
    )
    assert points == [(1, 0, 0, 0.5), (1, 1, 1, 0.5), (2, 0, 0.5, 0), (2, 1, 0.5, 1)]
    assert [row[3] for row in sessions(home)] == [None, "finished"]


def test_a_printed_length_that_a_person_saved(home) -> None:
    axes = {"x": axis([LENGTH["p1"], LENGTH["p2"]], 8), "y": axis([[0.5, 0], [0.5, 1]], 4)}
    stores = house(scales={"s1": session(plans=[seen(place="")], proposal={"axes": axes})})
    stores["model"]["map_transforms"]["a"]["reference_measurements"] = [LENGTH]
    notes = home.upgrade(**stores)
    assert notes_but_images(notes) == [("suggestion_out_of_date", "s1/y", "Plan a", None)]
    assert answers(home) == [("known_length", "new", None)]


# -- the rooms, the doors and the windows ---------------------------------------------------------------------------------

SQUARE = [[0, 0], [4, 0], [4, 4], [0, 4]]


def room(outline: Any = None, **more: Any) -> dict[str, Any]:
    return {
        "outline_m": SQUARE if outline is None else outline,
        "reads_m": [SQUARE, None, SQUARE],
        "plans": ["a"],
    } | more


def test_the_rooms_and_the_spaces(home) -> None:
    proposal = {
        "rooms": {"Hall": room(), "Kitchen": room(plans=["b"]), "Bad": room([[0, 0]])},
        "spaces": {
            "space:1": {"name": "Pantry", "outline_m": SQUARE, "reads": [1, 2], "merged_into": None, "new": None},
            "space:2": {"name": "Nook", "outline_m": SQUARE, "reads": [1], "merged_into": "room:Hall", "new": None},
            "space:3": {"name": "?", "outline_m": SQUARE, "reads": [], "merged_into": None, "new": "Kitchen"},
            "space:4": {"name": "", "outline_m": [], "reads": []},
        },
    }
    saved = {"room:Kitchen": "rb", "space:3": "rb"}
    # The session has its own placements, and the second floorplan is now somewhere else.
    plans = [seen(t=placed()), seen("b", t=placed(0, 0, 16, 8), place_sig="before")]
    notes = home.upgrade(**house("a", "b", rooms={"rm": session(plans=plans, proposal=proposal, saved=saved)}))
    assert notes_but_images(notes) == [
        ("suggestion_not_readable", "rm/room:Bad", "Plan a", None),
        ("suggestion_not_readable", "rm/space:4", None, None),
    ]
    query = (
        "SELECT floorplan_id, source_name, found_in_read_count, room_id, answer, x_fraction, y_fraction"
        " FROM floorplan_suggestion"
    )
    assert home.rows(query) == [
        (1, "Hall", 2, 1, None, 0.25, 0.5),
        (2, "Kitchen", 2, 2, "change", 0.125, 0.25),
        (1, "Pantry", 2, None, None, 0.25, 0.5),
        (1, "?", 1, 2, "new", 0.25, 0.5),
    ]
    points = "SELECT x_fraction, y_fraction FROM floorplan_suggestion_point WHERE floorplan_suggestion_id = 1"
    assert home.rows(points + " ORDER BY line_position") == [(0, 0), (0.5, 0), (0.5, 1), (0, 1)]


def test_a_space_is_on_the_floorplan_that_shows_it(home) -> None:
    proposal = {"spaces": {"space:1": {"name": "Pantry", "outline_m": [[20, 0], [24, 0], [24, 2]], "reads": [1]}}}
    stores = house("a", "b", rooms={"rm": session(plans=[seen(), seen("b", placed(20))], proposal=proposal)})
    stores["model"]["map_transforms"]["b"] = placed(20)
    home.upgrade(**stores)
    assert home.rows("SELECT floorplan_id FROM floorplan_suggestion") == [(2,)]


def test_the_doors_and_the_windows(home) -> None:
    door = {
        "kind": "door",
        "a_m": [1, 2],
        "b_m": [2, 2],
        "reads": 2,
        "relation": "new",
        "existing": None,
        "type": "pocket",
    }
    old = {"id": "win_00000001", "what": "opening"}
    wall = {"id": "w1", "what": "barrier"}
    openings = {
        "door:1": door,
        "door:2": door | {"kind": "doorway", "type": None, "relation": "already_there", "existing": wall},
        "door:3": door | {"a_m": None, "b_m": None},
        "door:4": door,
        "window:1": door | {"kind": "window", "relation": "correction", "existing": old, "reads": 1},
        "window:2": door | {"kind": "window", "relation": "correction", "existing": old, "type": None},
    }
    items = [
        {"item_id": "door:4", "target": "openings/door_00000002", "before": None, "after": {}},
        {"item_id": "window:2", "target": "openings/win_00000001", "before": {"kind": "window"}, "after": {}},
    ]
    stores = house(
        rooms={"rm": session(proposal={"openings": openings}, saved={"door:4": "rb", "window:2": "rb"})},
        room_batches={"rb": {"items": items, "undone_at": END}},
    )
    drawn = {
        "win_00000001": {"kind": "window", "floor_id": "ground", "a_m": [5, 0], "b_m": [6, 0]},
        "door_00000002": {"kind": "door", "floor_id": "ground", "a_m": [7, 0], "b_m": [8, 0]},
    }
    wall_line = {"id": "w1", "floor_id": "ground", "material": "open", "points_m": [[1, 2], [2, 2]]}
    notes = home.upgrade(**stores, house3d={"openings": drawn}, fabric={"rf_barriers_m": [wall_line]})
    assert notes_but_images(notes) == [("opening_at_no_wall", "rm/door:3", None, None)]
    wall_id, door_id, window_id = (
        home.rows(f"SELECT id FROM floor_component WHERE floor_component_type = '{name}'")[0][0]
        for name in ("open_edge", "door", "window")
    )
    query = (
        "SELECT suggestion_type, door_type, found_in_read_count, floor_component_id, answer, x_fraction, y_fraction"
        " FROM floorplan_suggestion"
    )
    place = (0.1875, 0.5)
    assert home.rows(query) == [
        ("door", "pocket", 2, None, None, *place),
        ("door", None, 2, wall_id, "right", *place),
        ("door", "pocket", 2, door_id, "new", *place),
        ("window", None, 1, window_id, None, *place),
        ("window", None, 2, window_id, "change", *place),
    ]


def test_a_suggestion_finds_a_door_that_the_map_has_too(home) -> None:
    """The door has one row, and the suggestion names it by its key in the 3D house."""
    key, ends = "door_00000001", {"a_m": [1, 2], "b_m": [2, 2]}
    found = ends | {"kind": "door", "relation": "correction", "existing": {"id": key, "what": "opening"}}
    wall = {"id": "w1", "floor_id": "ground", "material": "wood", "name": "Door", "points_m": [[1, 2], [2, 2]]}
    home.upgrade(
        **house(rooms={"rm": session(proposal={"openings": {"door:1": found}})}),
        house3d={"openings": {key: ends | {"kind": "door", "floor_id": "ground"}}},
        fabric={"rf_barriers_m": [wall]},
    )
    assert home.rows("SELECT floor_component_id FROM floorplan_suggestion") == [(1,)]


@pytest.mark.parametrize(
    ("relation", "saved", "answer", "has_piece"),
    [
        ("new", False, None, False),
        ("new", True, "new", True),
        ("stacked", False, None, False),
        ("correction", False, None, True),
        ("correction", True, "change", True),
        ("duplicate", False, "right", True),
    ],
)
def test_the_stairs_in_a_session_about_the_rooms(home, relation, saved, answer, has_piece) -> None:
    geometry = {"x_m": 2, "y_m": 1, "rotation": 0, "width_m": 1, "depth_m": 3, "shape": "u", "says": "UP"}
    stairs = {"geom": geometry, "relation": relation, "target": "fur_1", "reads": 2}
    item = {"item_id": "stairs:1", "target": "pieces/fur_1", "before": None}
    bad = stairs | {"geom": {"x_m": 1, "y_m": 1}}
    stores = house(
        rooms={
            "rm": session(
                proposal={"stairs": {"stairs:1": stairs, "stairs:2": bad}}, saved={"stairs:1": "rb"} if saved else {}
            )
        },
        room_batches={"rb": {"items": [item], "undone_at": END}},
    )
    notes = home.upgrade(**stores, house3d={"pieces": {"fur_1": PIECE}})
    assert notes_but_images(notes) == [("suggestion_not_readable", "rm/stairs:2", "Plan a", None)]
    query = "SELECT found_in_read_count, x_fraction, y_fraction, stairs_shape, answer, house_object_id FROM floorplan_suggestion"
    assert home.rows(query) == [(2, 0.25, 0.25, "u", answer, 1 if has_piece else None)]
