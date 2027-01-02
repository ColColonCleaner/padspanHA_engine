# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How each vacuum's outings, standstills and signal strengths are upgraded (upgrade_outings.py, upgrade_standstills.py and
upgrade_vacuum_wifi.py), with made-up records."""

from __future__ import annotations

import gzip
import json
from datetime import datetime, timezone
from typing import Any

import pytest

from padspan_engine.upgrade_vacuum_maps import line_up_hash
from test_upgrade_calibration import OTHER, PROXY, heard, point
from test_upgrade_devices import ONE, TWO, Home, registry
from test_upgrade_vacuums import images, link

# The clean's start, in seconds and in milliseconds.
START = 1_778_051_289
START_MS = START * 1000
NOW = 1_800_000_000_000
# The map's origin is at (1, 2) in the house, its x axis is the house's, and the vacuum's y axis goes up.
TO_M, HASH = [0.001, 0.0, 1.0, 0.0, -0.001, 2.0], "cdcb2e34"
OTHER_TO_M, OTHER_HASH = [0.001, 0.0, 5.0, 0.0, -0.001, 5.0], "c9f98bd9"


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def at(seconds: float) -> str:
    """A time in seconds after the clean's start."""
    return datetime.fromtimestamp(START + seconds, timezone.utc).isoformat()


def vacuum(**more: Any) -> dict[str, Any]:
    usual = {"robot": {"entity": "vacuum.robo"}, "link": link(to_m=TO_M), "walker": {"tag": ONE.lower()}}
    return usual | more


def clean(key: str = "bo1", **more: Any) -> dict[str, Any]:
    return {
        "kind": "outing",
        "id": key,
        "ts": START + 3605,
        "started": at(0),
        "ended": at(3600),
        "ended_by": "docked",
        "by": "padspan",
        "how": "rooms",
        "scope": "rooms",
        "mode": "vacuum",
        "frame": "ok",
        "quiet": None,
        "came_off": False,
        "judged": 2,
        "tag": {},
    } | more


def standstill(key: str = "bp1", kind: str = "pause", ts: float = 200, outing: str | None = "bo1", **more: Any):
    """A standstill at (3, 5) in the house, so at (2, 3) on the map."""
    truth = {"x_m": 3, "y_m": 5, "link": HASH} | more.pop("truth", {})
    return {"kind": kind, "id": key, "ts": START + ts, "outing": outing, "truth": truth, "robot": {}} | more


def records(home: Home, *stored: dict[str, Any], month: str = "2026-05") -> None:
    path = home.folder / ".storage" / "padspan_ha.robot_beacon_records" / f"{month}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(record) + "\n" for record in stored) + '{"half": ', encoding="utf-8")


# -- the cleans -----------------------------------------------------------------------------------------------------------


def test_a_clean_keeps_its_times_its_words_and_its_track(home) -> None:
    words = {"how": "zones", "mode": "both", "quiet": "bypassed", "cleaning_s": 3000.4, "pauses_s": 180, "preset": "p1"}
    track = [[0, 3, 5, 90], [2.5, 3.5, 5, None], [2.5, 9, 9, None], [4, None, 5, None], "no place", [5, 1]]
    records(home, standstill(), clean(**words, track=track))
    presets = {"entity": "vacuum.robo", "presets": [{"id": "p0", "name": "A"}, {"id": "p1", "name": "B"}]}
    assert home.upgrade(vacuum=vacuum(robot=presets, walker={})) == []
    columns = (
        "vacuum_id, vacuum_map_id, vacuum_preset_id, outing_type, started_outside, operation_mode, start_ms, end_ms,"
        " end_reason, cleaning_duration_ms, pause_duration_ms, placement_check, no_pause_reason, tag_fell_off,"
        " tag_rules_version, calibration_points_influence, excluded_by_user, tag_address_id, created_ms"
    )
    assert home.rows(f"SELECT {columns} FROM vacuum_outing") == [
        (1, 1, 2, "zone", 0, "vacuum_and_mop", START_MS, START_MS + 3_600_000)
        + ("docked", 3_000_400, 180_000, "fits", "clean_skipped", 0, 2, None, 0, None, START_MS)
    ]
    assert home.rows("SELECT reported_ms, map_x_m, map_y_m FROM vacuum_outing_track_point") == [
        (START_MS, 2, 3),
        (START_MS + 2500, 2.5, 3),
    ]


@pytest.mark.parametrize(
    ("more", "row"),
    [
        ({"how": "card"}, ("full", 0, "vacuum")),
        ({"how": "full"}, ("full", 0, "vacuum")),
        ({"how": "mapping", "scope": "house"}, ("mapping", 0, None)),
        ({"how": None, "by": "outside", "scope": "house", "mode": "mop"}, ("full", 1, "mop")),
        ({"how": None, "by": "outside", "scope": "rooms", "mode": None}, (None, 1, None)),
    ],
)
def test_the_type_of_a_clean(home, more, row) -> None:
    records(home, clean(**more))
    home.upgrade(vacuum=vacuum())
    assert home.rows("SELECT outing_type, started_outside, operation_mode FROM vacuum_outing") == [row]


@pytest.mark.parametrize(
    ("word", "reason"),
    [
        ("idle", "idle"),
        ("unload", "engine_stop"),
        ("restart", "engine_restart"),
        ("off", "record_cut"),
        ("run", "record_cut"),
    ],
)
def test_the_end_of_a_clean(home, word, reason) -> None:
    records(home, clean(ended_by=word))
    home.upgrade(vacuum=vacuum())
    assert home.rows("SELECT end_reason FROM vacuum_outing") == [(reason,)]


def test_the_last_record_of_a_clean_counts(home) -> None:
    records(home, clean(frame=None, judged=1), month="2026-04")
    records(home, clean(frame="moved", ended=at(-5), cleaning_s=-1))
    home.upgrade(vacuum=vacuum())
    assert home.rows("SELECT placement_check, tag_rules_version, cleaning_duration_ms, end_ms FROM vacuum_outing") == [
        ("does_not_fit", 2, None, START_MS)
    ]


@pytest.mark.parametrize(
    ("more", "version"),
    [
        ({"versions": {"padspan": "0.38.352"}}, 1),
        ({"versions": {"padspan": "0.38.351"}}, None),
        ({"versions": {"padspan": "0.39"}}, None),
        ({"versions": None}, None),
    ],
)
def test_an_old_clean_names_no_version_of_the_tag_rules(home, more, version) -> None:
    records(home, clean(judged=None, **more))
    home.upgrade(vacuum=vacuum())
    assert home.rows("SELECT tag_rules_version FROM vacuum_outing") == [(version,)]


@pytest.mark.parametrize(
    ("came_off", "answers", "fell_off"),
    [
        (True, [], 1),
        (False, [{"on": False, "ts": 5}], 1),
        (False, [{"on": False, "ts": 5}, {"on": True, "ts": 6}], 0),
        (False, [{"on": False, "ts": 5}, {"on": True, "ts": 4}], 1),
        (True, [{"on": True, "ts": 5}], 1),
        (False, [{"ts": 5}], 0),
    ],
)
def test_the_newest_answer_about_the_tag_counts(home, came_off, answers, fell_off) -> None:
    records(home, clean(came_off=came_off), *({"kind": "answer", "outing": "bo1"} | answer for answer in answers))
    home.upgrade(vacuum=vacuum())
    assert home.rows("SELECT tag_fell_off FROM vacuum_outing") == [(fell_off,)]


def test_a_clean_during_which_home_assistant_stopped(home) -> None:
    """The vacuum's store has the open clean, and its standstills say when it was last there."""
    records(home, standstill("bp1", ts=200), standstill("bp2", ts=400), standstill("bp3", ts=300))
    opened = {"id": "bo1", "started": at(0), "by": "padspan", "how": "rooms", "frame": "ok", "came_off": True}
    opened |= {"known": ["bp1"], "out": ["bp2"], "cleaning_s": 90}
    home.upgrade(vacuum=vacuum(robot={"entity": "vacuum.robo", "beacon": {"outing_open": opened}}))
    assert home.rows(
        "SELECT start_ms, end_ms, end_reason, started_outside, outing_type, cleaning_duration_ms, tag_fell_off"
        " FROM vacuum_outing"
    ) == [(START_MS, START_MS + 400_000, "engine_restart", 0, "segment", 90_000, 1)]
    assert home.rows("SELECT tag_judgment FROM vacuum_standstill ORDER BY id") == [("proven",), ("refuted",), (None,)]


def test_an_open_clean_with_a_record_keeps_the_record(home) -> None:
    records(home, clean())
    home.upgrade(vacuum=vacuum(robot={"entity": "vacuum.robo", "beacon": {"outing_open": {"id": "bo1"}}}))
    assert home.rows("SELECT end_reason FROM vacuum_outing") == [("docked",)]


def test_a_clean_whose_record_is_gone_has_the_times_of_its_standstills(home) -> None:
    stand = {"robot": {"by": "padspan", "settled": START + 100, "resume_sent": START + 190}}
    records(home, standstill(**stand), {"kind": "answer", "outing": "bo2", "on": False, "ts": START})
    home.upgrade(vacuum=vacuum())
    assert home.rows("SELECT start_ms, end_ms, end_reason, started_outside, outing_type FROM vacuum_outing") == [
        (START_MS + 100_000, START_MS + 200_000, "record_cut", 0, None)
    ]


def test_each_vacuum_has_its_own_records(home) -> None:
    records(home, clean("a"), clean("b", robot_id="2"), clean("c", robot_id="3"), standstill(outing="c", robot_id="3"))
    notes = home.upgrade(
        vacuum=vacuum(fleet=[{"id": "2", "entity_id": "vacuum.second"}]),
        devices=registry(Tag=[ONE]),
        **{"vacuum.2": {"robot": {"entity": "vacuum.second"}}},
    )
    assert notes == [("records_of_a_deleted_vacuum", None, None, "2")]
    assert home.rows("SELECT vacuum_id FROM vacuum_outing ORDER BY id") == [(1,), (2,)]


# -- the map of a clean ---------------------------------------------------------------------------------------------------


PLACES = "SELECT vacuum_map_id, map_x_m, map_y_m FROM vacuum_standstill ORDER BY id"


def test_a_standstill_has_its_place_on_the_map_of_its_line_up(home) -> None:
    before = {"at": at(0), "before": link(to_m=OTHER_TO_M, map_id="m0", robot_map_id="6")}
    old = standstill("bp2", outing="bo2", truth={"link": OTHER_HASH})
    gone = standstill("bp3", outing="bo3", truth={"link": "00000000"})
    records(home, standstill(), old, gone, *(clean(key, track=[[0, 6, 6, 0]]) for key in ("bo1", "bo2", "bo3")))
    home.upgrade(vacuum=vacuum(link=link(to_m=TO_M, auto_linked=before)))
    assert home.rows(PLACES) == [(1, 2, 3), (2, -2, 0), (None, None, None)]
    assert home.rows("SELECT vacuum_outing_id, map_x_m, map_y_m FROM vacuum_outing_track_point") == [
        (1, 5, 4),
        (2, 1, 1),
    ]


def test_a_clean_with_two_line_ups_has_no_places(home) -> None:
    before = {"at": at(0), "before": link(to_m=OTHER_TO_M, map_id="m0", robot_map_id="6")}
    records(home, standstill(), standstill("bp2", truth={"link": OTHER_HASH}), clean(track=[[0, 6, 6, 0]]))
    home.upgrade(vacuum=vacuum(link=link(to_m=TO_M, auto_linked=before)))
    assert home.rows(PLACES) == [(None, None, None)] * 2
    assert home.rows("SELECT vacuum_map_id, (SELECT count(*) FROM vacuum_outing_track_point) FROM vacuum_outing") == [
        (None, 0)
    ]


@pytest.mark.parametrize(
    ("source", "heading", "on_map"), [("camera", 30, 330), ("valetudo", 30, 60), ("valetudo", 100, 350)]
)
def test_a_heading_is_from_the_x_axis_to_the_y_axis(home, source, heading, on_map) -> None:
    """The vacuum's own y axis goes up here, so each heading turns the other way on the map."""
    records(home, standstill(truth={"a0": heading}), clean())
    home.upgrade(vacuum=vacuum(link=link(to_m=TO_M, format=source)))
    assert home.rows("SELECT map_heading_degrees FROM vacuum_standstill") == [(on_map,)]


def test_a_heading_of_valetudo_starts_in_the_north(home) -> None:
    """East is 90 there, and the y axis goes down."""
    straight = link(to_m=[0.01, 0.0, 0.0, 0.0, 0.01, 0.0], format="valetudo")
    records(home, *(standstill(f"bp{a}", truth={"a0": a, "link": None}) for a in (90, 180)), clean())
    home.upgrade(vacuum=vacuum(link=straight))
    assert home.rows("SELECT map_heading_degrees FROM vacuum_standstill") == [(None,), (None,)]
    records(
        home,
        *(standstill(f"bp{a}", truth={"a0": a, "link": line_up_hash(straight["to_m"])}) for a in (90, 180)),
        clean(),
    )
    (home.data / "padspan.db").unlink()
    home.upgrade(vacuum=vacuum(link=straight))
    assert home.rows("SELECT map_heading_degrees FROM vacuum_standstill") == [(0,), (90,)]


# -- the standstills ------------------------------------------------------------------------------------------------------


SPAN = "SELECT start_ms, end_ms FROM vacuum_standstill"


@pytest.mark.parametrize(
    ("record", "start_s", "end_s"),
    [
        (standstill(robot={"settled": START + 100, "resume_sent": START + 190}), 100, 190),
        (standstill(robot={"settled": START + 100}), 100, 200),
        (standstill(robot={"settled": START + 300}), 300, None),
        (standstill(robot={"cut": "late_pause"}), None, 200),
        (standstill(robot={"cut": "restart"}), None, None),
        (standstill(kind="still", since=at(50), still_s=12.5), 50, 62.5),
        (standstill(kind="still", since=at(50)), 50, None),
        (standstill(kind="dock", robot={"settled": START + 100}), 100, 200),
    ],
)
def test_the_times_of_a_standstill(home, record, start_s, end_s) -> None:
    records(home, record, clean())
    home.upgrade(vacuum=vacuum())
    expected = tuple(None if seconds is None else START_MS + round(seconds * 1000) for seconds in (start_s, end_s))
    assert home.rows(SPAN) == [expected]


def test_a_pause_keeps_what_the_program_recorded(home) -> None:
    truth = {"positions": 9, "spread_m": 0.1, "drift_m": 0.2, "dock_m": 3, "frame": "ok"}
    robot = {"cut": "battery", "status0": "paused", "status1": "washing"}
    stored = standstill(stream="reference", robot=robot, truth=truth, tag_off=True)
    records(home, stored, clean(tag={"bp1": "proven"}))
    home.upgrade(vacuum=vacuum())
    assert home.rows(
        "SELECT standstill_type, place_report_count, place_spread_m, place_drift_m, dock_distance_m, placement_check,"
        " place_choice_reason, early_end_reason, vacuum_status_at_start, vacuum_status_at_end, tag_fell_off_alarm,"
        " tag_judgment, calibration_point_decision, created_ms FROM vacuum_standstill"
    ) == [
        ("pause", 9, 0.1, 0.2, 3, None, "near_stairs", "low_battery", "paused", None, None, "proven", None)
        + (START_MS + 200_000,)
    ]


def test_a_still_has_no_reason_for_its_place(home) -> None:
    records(home, standstill(kind="still", stream="probe", truth={"spread_m": -1, "positions": -1}), clean())
    home.upgrade(vacuum=vacuum())
    assert home.rows("SELECT place_choice_reason, place_spread_m, place_report_count FROM vacuum_standstill") == [
        (None, None, 0)
    ]


def test_a_night_on_the_dock_has_no_outing(home) -> None:
    truth = {"frame": "moved"}
    nights = [
        standstill(f"bd{alarm}", "dock", outing=None, tag_off=alarm, truth=truth) for alarm in (True, False, None)
    ]
    records(home, *nights)
    home.upgrade(vacuum=vacuum())
    assert home.rows(
        "SELECT vacuum_outing_id, vacuum_map_id, map_x_m, placement_check, tag_fell_off_alarm FROM vacuum_standstill"
    ) == [(None, 1, 2, "does_not_fit", 1), (None, 1, 2, "does_not_fit", 0), (None, 1, 2, "does_not_fit", None)]
    assert home.rows("SELECT count(*) FROM vacuum_outing") == [(0,)]


def test_a_pause_of_no_outing_is_in_the_report(home) -> None:
    records(home, standstill(outing=None), standstill("bp2"), standstill("bp2", ts=300), clean())
    notes = home.upgrade(vacuum=vacuum(), devices=registry(Tag=[ONE]))
    assert notes == [("standstills_of_no_outing", None, None, "1")]
    assert home.rows("SELECT created_ms FROM vacuum_standstill") == [(START_MS + 200_000,)]


@pytest.mark.parametrize(
    ("judged", "words"), [(1, [("proven",), (None,), (None,)]), (2, [("proven",), ("refuted",), (None,)])]
)
def test_only_the_present_rules_refute_a_tag(home, judged, words) -> None:
    tags = {"bp1": "proven", "bp2": "left_out", "bp3": "not proven"}
    records(home, *(standstill(key) for key in tags), clean(judged=judged, tag=tags))
    home.upgrade(vacuum=vacuum())
    assert home.rows("SELECT tag_judgment FROM vacuum_standstill ORDER BY id") == words


# -- the tag and its signal strengths -------------------------------------------------------------------------------------


SIGNAL = (
    "SELECT address, reported_ms - 1778051289000, home_assistant_bluetooth_address, rssi_dbm, advertisement_count"
    " FROM positioning_signal_strength s JOIN identifier_address a ON a.id = identifier_address_id"
    " JOIN scanner ON scanner.id = scanner_id ORDER BY reported_ms, scanner_id"
)


def test_a_standstill_keeps_the_signal_strengths_of_each_second(home) -> None:
    rx = {PROXY: [[0, 3, -61.5, -63, -60], [2, 1, -62.0, -62, -62], [3, 0, -60, 0, 0], [4, 1, 0, 0, 0], "no row"]}
    records(home, standstill(readings={"t0": START + 100, "rx": rx | {OTHER: None}}), clean())
    home.upgrade(vacuum=vacuum(), devices=registry(Tag=[ONE]))
    assert home.rows("SELECT rssi_dbm, advertisement_count, reported_ms FROM positioning_signal_strength") == [
        (-61.5, 3, START_MS + 100_000),
        (-62, 1, START_MS + 102_000),
    ]
    assert home.rows(
        "SELECT (SELECT address FROM identifier_address WHERE id = tag_address_id) FROM vacuum_standstill"
        " UNION ALL SELECT (SELECT address FROM identifier_address WHERE id = tag_address_id) FROM vacuum_outing"
    ) == [(ONE,), (ONE,)]


def test_a_standstill_with_no_time_for_its_signal_has_none(home) -> None:
    records(home, standstill(readings={"t0": None, "rx": {PROXY: [[0, 3, -61]]}}), clean())
    home.upgrade(vacuum=vacuum())
    assert home.rows("SELECT count(*) FROM positioning_signal_strength") == [(0,)]


def test_a_night_on_the_dock_heard_the_present_tag(home) -> None:
    records(home, standstill("bd1", "dock", outing=None, readings={"t0": START, "rx": {PROXY: [[0, 3, -61]]}}))
    home.upgrade(vacuum=vacuum())
    assert home.rows("SELECT address FROM vacuum_standstill JOIN identifier_address a ON a.id = tag_address_id") == [
        (ONE,)
    ]
    assert home.rows("SELECT rssi_dbm FROM positioning_signal_strength") == [(-61,)]


def test_the_tag_is_the_vacuums_device(home) -> None:
    assert home.upgrade(vacuum=vacuum(), devices=registry(Tag=[ONE], Keys=[TWO])) == []
    assert home.rows("SELECT name, vacuum_id FROM device ORDER BY id") == [("Tag", 1), ("Keys", None)]


@pytest.mark.parametrize(
    ("settings", "stores", "name"),
    [
        ({}, {"devices": registry(Keys=[TWO])}, None),
        ({"distance_stationary_devices": [ONE]}, {}, "Tag"),
        ({"atlas_3d_carries": {"person.a": [ONE]}}, {}, "Tag"),
        ({}, {"guests": {"tags": {"ps_000000000001": {}}}}, "Tag"),
    ],
)
def test_a_tag_that_cannot_be_on_a_vacuum_is_in_the_report(home, settings, stores, name) -> None:
    notes = home.upgrade(settings, **{"vacuum": vacuum(), "devices": registry(Tag=[ONE])} | stores)
    assert notes == [("tag_of_the_vacuum_not_usable", ONE.lower(), name, None)]
    assert home.marked("vacuum_id") == []


def test_one_tag_is_on_one_vacuum(home) -> None:
    fleet = {"fleet": [{"id": "2", "entity_id": "vacuum.second"}]}
    second = {"robot": {"entity": "vacuum.second"}, "walker": {"tag": ONE}}
    notes = home.upgrade(vacuum=vacuum(**fleet), devices=registry(Tag=[ONE]), **{"vacuum.2": second})
    assert notes == [("tag_of_the_vacuum_not_usable", ONE, "Tag", None)]
    assert home.rows("SELECT vacuum_id FROM device") == [(1,)]


def test_a_tag_that_only_the_vacuum_names_gets_the_times_of_the_outings(home) -> None:
    records(home, clean(), clean("bo2", started=at(-900), ended=at(-800)))
    home.upgrade(vacuum=vacuum())
    assert home.rows("SELECT address, first_heard_ms, last_heard_ms FROM identifier_address") == [
        (ONE, START_MS - 900_000, START_MS + 3_600_000)
    ]


@pytest.mark.parametrize("other", ["point", "run"])
def test_the_present_tag_counts_only_when_nothing_names_another_one(home, other) -> None:
    records(home, clean(), clean("bo2"))
    points = [point(id="p1", label="[robot] bo2 Hall (tag 0.1 m above the floor)", device_id=TWO.lower())]
    runs = [{"id": "rr", "started": at(0), "tag": TWO}] if other == "run" else []
    home.upgrade(vacuum=vacuum(runs=runs), calibration={"points": points if other == "point" else []})
    query = "SELECT address FROM vacuum_outing o LEFT JOIN identifier_address a ON a.id = tag_address_id ORDER BY o.id"
    assert home.rows(query) == ([(None,), (TWO,)] if other == "point" else [(None,), (None,), (TWO,)])


def whole_signal(home: Home, outing: str, **more: Any) -> None:
    path = home.folder / ".storage" / "padspan_ha.robot_beacon_records" / "signal" / f"{outing}.json.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    stored = {"outing": outing, "t0": START, "bin_s": 2.0, "rx": [PROXY, OTHER]} | more
    path.write_bytes(gzip.compress(json.dumps(stored).encode()))


def test_the_signal_of_a_whole_clean_counts_outside_its_measured_standstills(home) -> None:
    rows = [
        [0, [[0, 4, -60.5], [1, 1, -70]]],
        [50, [[0, 2, -61]]],
        [51, [[0, 2, -62], [7, 1, -50], "no"]],
        "no",
        [60, None],
    ]
    readings = {"t0": START + 90, "rx": {PROXY: [[0, 30, -65]]}}
    records(home, standstill(robot={"settled": START + 90, "resume_sent": START + 101}, readings=readings), clean())
    whole_signal(home, "bo1", rows=rows)
    whole_signal(home, "gone", rows=rows)
    assert home.upgrade(vacuum=vacuum(), devices=registry(Tag=[ONE])) == [("signal_of_no_outing", None, None, "1")]
    assert home.rows(
        "SELECT (reported_ms - 1778051289000) / 1000, scanner_id, rssi_dbm, advertisement_count"
        " FROM positioning_signal_strength ORDER BY reported_ms, rssi_dbm DESC"
    ) == [(0, 1, -60.5, 4), (0, 2, -70, 1), (90, 1, -65, 30), (102, 1, -62, 2)]


def test_a_damaged_file_with_a_signal_is_in_the_report(home) -> None:
    records(home, clean())
    whole_signal(home, "bo1")
    path = home.folder / ".storage" / "padspan_ha.robot_beacon_records" / "signal" / "bo1.json.gz"
    path.write_bytes(path.read_bytes()[:20])
    notes = home.upgrade(vacuum=vacuum(), devices=registry(Tag=[ONE]))
    assert notes == [("signal_of_no_outing", None, None, "1")]


# -- the room location runs -----------------------------------------------------------------------------------------------


def location_run(**more: Any) -> dict[str, Any]:
    return {
        "id": "rr_1",
        "started": at(0),
        "ended": at(900),
        "state": "finished",
        "spots": 5,
        "skipped": 2,
        "tag": TWO,
        "stops": [],
    } | more


def stop(**more: Any) -> dict[str, Any]:
    usual = {"x_m": 3, "y_m": 5, "floor_id": "ground", "ts_start": at(10), "ts_end": at(30), "map_id": "m1"}
    return usual | {"heading": 30, "readings": []} | more


def test_a_room_location_run_becomes_an_outing_with_its_targets(home) -> None:
    readings = [
        heard(samples=(-60, -61, -70)) | {"median": -61, "n": 90},
        heard(OTHER, (-70, -72)),
        {"rssi_samples": [-60]},
    ]
    stored = location_run(stops=[stop(readings=readings), stop(ts_end=None)])
    assert home.upgrade(vacuum=vacuum(runs=[stored], walker={}), **images(m1={}))[1:] == []
    assert home.rows(
        "SELECT vacuum_map_id, outing_type, started_outside, operation_mode, start_ms, end_ms, end_reason, failure_code,"
        " home_command_failed, target_count, unreached_target_count, placement_check, tag_fell_off, excluded_by_user"
        " FROM vacuum_outing"
    ) == [(1, "target", 0, None, START_MS, START_MS + 900_000, "finished", None, 0, 5, 2, None, 0, 0)]
    assert home.rows(
        "SELECT standstill_type, start_ms, end_ms, map_x_m, map_y_m, map_heading_degrees, calibration_point_decision"
        " FROM vacuum_standstill"
    ) == [
        ("target", START_MS + 10_000, START_MS + 30_000, 2, 3, 330, None),
        ("target", START_MS + 10_000, None, 2, 3, 330, None),
    ]
    assert home.rows(SIGNAL.replace("home_assistant_bluetooth_address", "scanner_id")) == [
        (TWO, 10_000, 1, -61, 90),
        (TWO, 10_000, 2, -71, 2),
    ]


@pytest.mark.parametrize(
    ("more", "row"),
    [
        ({"state": "stopped"}, ("user", None, 0, 5, 2, 0)),
        ({"state": "interrupted"}, ("engine_restart", None, 0, 5, 2, 0)),
        ({"state": "running", "ended": None}, ("engine_restart", None, 0, 5, 2, 0)),
        ({"state": "robot_home"}, ("docked", None, 0, 5, 2, 0)),
        ({"state": "beacon_off"}, ("tag_fell_off", None, 0, 5, 2, 1)),
        ({"state": "failed", "error": "Not-Reached"}, ("failed", "not_reached", 0, 5, 2, 0)),
        ({"state": "failed", "error": "500"}, ("failed", "other", 0, 5, 2, 0)),
        ({"state": "failed", "error": "", "home_failed": True}, ("failed", "other", 1, 5, 2, 0)),
        ({"error": "left"}, ("finished", None, 0, 5, 2, 0)),
        ({"spots": None}, ("finished", None, 0, None, None, 0)),
        ({"skipped": None}, ("finished", None, 0, None, None, 0)),
        ({"skipped": 6}, ("finished", None, 0, None, None, 0)),
    ],
)
def test_the_end_and_the_counts_of_a_run(home, more, row) -> None:
    home.upgrade(vacuum=vacuum(runs=[location_run(**more)]))
    assert home.rows(
        "SELECT end_reason, failure_code, home_command_failed, target_count, unreached_target_count, tag_fell_off"
        " FROM vacuum_outing"
    ) == [row]


def test_a_target_that_ends_before_its_start_has_no_end(home) -> None:
    home.upgrade(vacuum=vacuum(runs=[location_run(stops=[stop(ts_end=at(5))])]))
    assert home.rows(SPAN) == [(START_MS + 10_000, None)]


def test_a_run_with_no_start_has_the_times_of_its_stops(home) -> None:
    stored = [location_run(started=None, ended=None, stops=[stop()]), location_run(id="rr_2", started=None)]
    notes = home.upgrade(vacuum=vacuum(runs=stored))
    assert notes[0] == ("room_location_run_not_readable", "rr_2", None, None)
    assert home.rows("SELECT start_ms, end_ms FROM vacuum_outing") == [(START_MS + 10_000, START_MS + 30_000)]


@pytest.mark.parametrize(
    ("more", "stops", "has_place"),
    [
        ({}, [stop(), stop()], True),
        ({}, [stop(), stop(map_id="m9")], False),
        ({}, [stop(map_id="m0")], False),
        ({}, [stop(map_id=None)], False),
        ({"anchored": {"at": at(-50)}, "before_anchor": {"to_m": OTHER_TO_M}}, [stop()], True),
        ({"anchored": {"at": at(50)}, "before_anchor": {"to_m": OTHER_TO_M}}, [stop()], False),
    ],
)
def test_a_target_has_a_place_only_on_a_map_that_is_sure(home, more, stops, has_place) -> None:
    """When the vacuum drew its map again, nothing says how often it did so before."""
    home.upgrade(vacuum=vacuum(link=link(to_m=TO_M, **more), runs=[location_run(stops=stops)]), **images(m1={}))
    assert home.rows(PLACES) == [(1, 2, 3) if has_place else (None, None, None)] * len(stops)


# -- the calibration points -----------------------------------------------------------------------------------------------


POINTS = (
    "SELECT vacuum_outing_id, vacuum_standstill_id, floor_id, x_m, weight_fraction, stated_room_id FROM calibration_point"
    " ORDER BY id"
)


def robots_point(key: str, outing: str, x: float = 3, y: float = 5, **more: Any) -> dict[str, Any]:
    label = f"[robot] {outing} Hall (tag 0.1 m above the floor)"
    return point(id=key, label=label, room="Hall", x_m=x, y_m=y, device_id=ONE, **more)


def test_a_point_takes_its_place_from_its_standstill(home) -> None:
    near, far = standstill("bp2", truth={"x_m": 3.003}), standstill("bp3", truth={"x_m": 3.01})
    records(home, near, standstill(), far, clean())
    stored = [
        robots_point("p1", "bo1"),
        robots_point("p2", "bo1"),
        robots_point("p3", "bo1", 8),
        robots_point("p4", "gone"),
        robots_point("p5", "bo1") | {"label": "Near bo1 by the door"},
    ]
    home.upgrade(vacuum=vacuum(), calibration={"points": stored})
    assert home.rows(POINTS) == [
        (1, 1, None, None, 1, None),
        (1, 2, None, None, 1, None),
        (1, None, 1, 8, 1, None),
        (None, None, 1, 3, 1, None),
        (None, None, 1, 3, 1, None),
    ]
    assert home.rows("SELECT calibration_point_decision FROM vacuum_standstill ORDER BY id") == [
        ("created",),
        ("created",),
        (None,),
    ]


def test_a_standstill_takes_the_nearest_point(home) -> None:
    records(home, standstill(), clean())
    stored = [robots_point("p1", "bo1", 3.004), robots_point("p2", "bo1", 3, 5.001)]
    home.upgrade(vacuum=vacuum(), calibration={"points": stored})
    assert [row[1] for row in home.rows(POINTS)] == [None, 1]


def test_a_point_keeps_its_place_where_the_standstill_has_none(home) -> None:
    records(home, standstill(truth={"link": "00000000"}), clean())
    home.upgrade(vacuum=vacuum(), calibration={"points": [robots_point("p1", "bo1")]})
    assert home.rows(POINTS) == [(1, None, 1, 3, 1, None)]
    assert home.rows("SELECT calibration_point_decision FROM vacuum_standstill") == [("created",)]


@pytest.mark.parametrize(
    ("weights", "influence", "fractions"),
    [
        ([{"weight": 0.25}], "low", [1]),
        ([{"weight": 0.25}, {"weight": 0.5}], "medium", [0.5, 1]),
        ([{"weight": 0.2, "robot_weight": 1.0}], "high", [1]),
        ([{"weight": 0.3}], "medium", [0.6]),
        ([{"weight": 3}], "high", [1]),
        ([{"weight": None}], "high", [1]),
    ],
)
def test_the_weight_of_the_points_becomes_the_outings_influence(home, weights, influence, fractions) -> None:
    records(home, clean())
    stored = [robots_point(f"p{number}", "bo1", **weight) for number, weight in enumerate(weights)]
    home.upgrade(vacuum=vacuum(), calibration={"points": stored})
    assert home.rows("SELECT calibration_points_influence FROM vacuum_outing") == [(influence,)]
    assert [row[4] for row in home.rows(POINTS)] == fractions


def test_the_program_remembers_each_decision(home) -> None:
    added = {"bo1": {"recs": ["bp1", "bp2"], "pts": ["bp1"]}, "bo2": {"recs": ["bp4"], "pts": ["bp4"], "undone": True}}
    stands = [standstill(f"bp{number}", outing="bo2" if number == 4 else "bo1") for number in (1, 2, 3, 4)]
    records(home, *stands, clean(), clean("bo2"))
    home.upgrade(vacuum=vacuum(), robot_beacon={"added": added})
    query = "SELECT calibration_point_decision FROM vacuum_standstill ORDER BY id"
    assert home.rows(query) == [("deleted_by_user",), ("covered",), (None,), (None,)]
    assert home.rows("SELECT excluded_by_user FROM vacuum_outing ORDER BY id") == [(0,), (1,)]


def test_points_that_came_back_end_the_exclusion(home) -> None:
    records(home, clean())
    stored = [robots_point("p1", "bo1"), robots_point("p2", "rr_1")]
    home.upgrade(
        vacuum=vacuum(runs=[location_run(undone=True)]),
        robot_beacon={"added": {"bo1": {"undone": True}}},
        calibration={"points": stored},
    )
    assert home.rows("SELECT excluded_by_user FROM vacuum_outing") == [(0,), (0,)]


def test_a_target_names_its_point(home) -> None:
    stops = [
        stop(x_m=3.5, point_id="p1"),
        stop(point_id="gone"),
        stop(x_m=9, owner_removed=True),
        stop(x_m=7, point_id="gone too"),
        stop(x_m=8),
        stop(point_id=None),
    ]
    stored = [robots_point("p1", "rr_1"), robots_point("p2", "rr_1")]
    home.upgrade(vacuum=vacuum(runs=[location_run(stops=stops)]), calibration={"points": stored}, **images(m1={}))
    assert home.rows("SELECT calibration_point_decision FROM vacuum_standstill ORDER BY id") == [
        ("created",),
        ("created",),
        ("deleted_by_user",),
        ("deleted_by_user",),
        (None,),
        (None,),
    ]
    assert [row[1] for row in home.rows(POINTS)] == [1, 2]


def test_no_other_target_takes_a_named_point(home) -> None:
    stops = [stop(), stop(point_id="p1")]
    home.upgrade(
        vacuum=vacuum(runs=[location_run(stops=stops)]),
        calibration={"points": [robots_point("p1", "rr_1")]},
        **images(m1={}),
    )
    assert home.rows("SELECT calibration_point_decision FROM vacuum_standstill ORDER BY id") == [(None,), ("created",)]


def test_a_run_that_a_person_took_back_decides_nothing(home) -> None:
    home.upgrade(vacuum=vacuum(runs=[location_run(undone=True, stops=[stop(point_id="gone")])]))
    assert home.rows(
        "SELECT calibration_point_decision, excluded_by_user FROM vacuum_standstill JOIN vacuum_outing"
    ) == [(None, 1)]


# -- the Wi-Fi, the alarm and the score spots -----------------------------------------------------------------------------


WIFI = (
    "SELECT measured_ms - 1778051289000, vacuum_standstill_id, vacuum_map_id, map_x_m, map_y_m, connection_state,"
    " rssi_dbm, access_point_bssid, frequency_band FROM vacuum_wifi_signal_strength"
)


def test_the_wifi_has_the_place_of_its_standstill_or_its_own(home) -> None:
    bssid = "02:00:00:5a:5a:0f"
    at_stop = {
        "ts": START + 20,
        "state": "connected",
        "signal": -61,
        "bssid": bssid,
        "frequency": "5ghz",
        "x_m": 9,
        "y_m": 9,
    }
    driving = {"kind": "moving", "ts": START + 50, "x_m": 3, "y_m": 5, "state": "unknown", "signal": 99, "bssid": "no"}
    wifi = {
        "readings": [at_stop, at_stop | {"ts": START + 21}],
        "moving": [
            driving,
            driving,
            driving | {"ts": None},
            driving | {"ts": START + 60, "x_m": None},
            driving | {"ts": 9},
        ],
    }
    notes = home.upgrade(
        vacuum=vacuum(runs=[location_run(stops=[stop(ts_start=at(0), ts_end=at(5)), stop()])], wifi=wifi),
        **images(m1={}),
    )
    assert ("wifi_without_place", None, None, "5") in notes
    assert home.rows(WIFI) == [
        (20_000, 2, None, None, None, "connected", -61, bssid.upper(), "5ghz"),
        (50_000, None, 1, 2, 3, None, None, None, None),
    ]


def test_the_wifi_before_a_new_map_has_no_place(home) -> None:
    anchored = link(to_m=TO_M, anchored={"at": at(50)}, before_anchor={"to_m": OTHER_TO_M, "robot_map_id": "6"})
    wifi = {"moving": [{"kind": "moving", "ts": START + seconds, "x_m": 3, "y_m": 5} for seconds in (40, 60)]}
    notes = home.upgrade(vacuum=vacuum(link=anchored, wifi=wifi), **images(m1={}))
    assert ("wifi_without_place", None, None, "1") in notes
    assert [row[:3] for row in home.rows(WIFI)] == [(60_000, None, 1)]


def test_the_alarm_names_the_last_outing_that_a_person_heard_of(home) -> None:
    records(home, clean("bo0"), clean())
    alarm = {"since": at(40), "room": "Hall", "told": "bo1"}
    home.upgrade(vacuum=vacuum(robot={"entity": "vacuum.robo", "beacon": {"tag_off": alarm}}))
    assert home.rows(
        "SELECT start_ms, name, told_outing_id FROM vacuum_tag_alarm LEFT JOIN room ON room.id = room_id"
    ) == [(START_MS + 40_000, "Hall", 2)]


def test_an_alarm_that_told_nobody(home) -> None:
    home.upgrade(vacuum=vacuum(robot={"entity": "vacuum.robo", "beacon": {"tag_off": {"since": None, "room": "Gone"}}}))
    assert home.rows("SELECT start_ms, room_id, told_outing_id FROM vacuum_tag_alarm") == [(NOW, None, None)]


def test_a_score_spot_needs_the_present_map(home) -> None:
    replaced = link(to_m=None, auto_linked={"at": at(0), "before": link(to_m=TO_M, robot_map_id="6")})
    survey = {"ground": [{"id": "ground:6:10"}]}
    notes = home.upgrade(vacuum=vacuum(link=replaced), robot_beacon={"survey": survey})
    assert ("score_spots_on_no_map", None, None, "1") in notes


def test_a_score_spot_is_a_cell_of_the_map(home) -> None:
    """The cell 6:10 has its middle at (3.25, 5.25) in the house, so at (2.05, 3.05) on the map."""
    uneven = link(to_m=[0.001, 0.0, 1.2, 0.0, -0.001, 2.2])
    cells = [{"id": "ground:6:10"}, {"id": "ground:6:10"}, {"id": "ground:-1:-1"}, {"id": "no cell"}]
    home.floors = ("Ground", "Upstairs")
    survey = {"ground": cells, "upstairs": [{"id": "upstairs:1:1"}]}
    assert home.upgrade(vacuum=vacuum(link=uneven), robot_beacon={"survey": survey}, devices=registry(Tag=[ONE])) == [
        ("score_spots_on_no_map", None, None, "2")
    ]
    assert home.rows(
        "SELECT vacuum_map_id, half_meter_cell_x_index, half_meter_cell_y_index FROM vacuum_score_spot"
    ) == [(1, -3, -5), (1, 4, 6)]
