# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the scanners are upgraded (upgrade_scanners.py), with made-up store files."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from padspan_engine import upgrade
from padspan_engine.storage.connection import connect
from padspan_engine.upgrade_run import Facts
from test_upgrade import store

NOW = 1_800_000_000_000
ONE, TWO = "02:00:00:5A:5A:01", "02:00:00:5A:5A:02"


class Home:
    """A made-up home with two rooms on one floor."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.data = folder / "padspan_ha"
        self.devices: list[dict[str, Any]] = []

    def upgrade(
        self, *, scanners: dict[str, Any] | None = None, placed: dict[str, Any] | None = None, **settings: Any
    ) -> list[tuple]:
        """Runs the upgrade. Gives the notes: the type, the key, the name, the old and the new value."""
        store(self.folder, "model", {"scanners": scanners or {}})
        store(self.folder, "fabric", {"scanner_positions_m": placed or {}})
        store(self.folder, "settings", settings)
        areas = tuple({"area_id": name.lower(), "name": name, "floor_id": "ground"} for name in ("Hall", "Kitchen"))
        facts = Facts(({"floor_id": "ground", "name": "Ground", "level": 0},), areas, {}, tuple(self.devices))
        notes = upgrade.run_upgrade(self.folder, self.data, NOW, facts=facts)
        types = ("scanner", "room")
        return [
            (note.note_type, note.key, note.name, note.old_value, note.new_value)
            for note in notes.found
            if note.record_type in types
        ]

    def rows(self, query: str) -> list[tuple]:
        with closing(connect(self.data / "padspan.db", read_only=True)) as db:
            return db.execute(query).fetchall()


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def test_each_place_that_names_a_scanner_gives_one_row(home) -> None:
    notes = home.upgrade(
        scanners={"a": {}, "b": {}},
        placed={"b": {"x_m": 1, "y_m": 2}, "c": {}},
        scanner_offsets={"d": 1},
        scanner_min_rssi={"e": -80},
        excluded_scanners=["f", ""],
        lost_radios={"g": {}},
        disabled_radios={"h": {}},
    )
    assert notes == []
    assert home.rows("SELECT feed_source_id FROM scanner ORDER BY id") == [(key,) for key in "abcdefgh"]


def test_the_first_part_of_the_old_key_is_the_feed(home) -> None:
    keys = (ONE, "espresense_hall", "tasmota_kitchen_plug", "tasmota_", "tasmotaplug")
    home.upgrade(scanners={key: {} for key in keys})
    assert home.rows("SELECT feed_type, feed_source_id FROM scanner ORDER BY id") == [
        ("home_assistant", ONE),
        ("espresense", "hall"),
        ("home_assistant", "tasmota_"),
        ("tasmota", "kitchen_plug"),
        ("home_assistant", "tasmotaplug"),
    ]


def test_a_scanner_keeps_its_offset_and_its_limit(home) -> None:
    notes = home.upgrade(
        scanner_offsets={"a": -3.5, "b": 44, "c": -44},
        scanner_min_rssi={"a": -85, "b": -10, "c": -111, "d": -110, "e": -30},
    )
    assert home.rows("SELECT rssi_offset_db, weakest_accepted_rssi_dbm FROM scanner ORDER BY id") == [
        (-3.5, -85),
        (20, None),
        (-20, None),
        (0, -110),
        (0, -30),
    ]
    assert notes == [
        ("offset_out_of_range", "b", None, "44", "20.0"),
        ("weakest_signal_out_of_range", "b", None, "-10", None),
        ("offset_out_of_range", "c", None, "-44", "-20.0"),
        ("weakest_signal_out_of_range", "c", None, "-111", None),
    ]


# -- the marks ------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("settings", "disabled", "dismissed", "retired"),
    [
        ({"excluded_scanners": ["a"], "excluded_since": {"a": {"since": 1_700_000_000}}}, 1_700_000_000_000, 0, None),
        (
            {"excluded_scanners": ["a"], "excluded_since": {"a": {"since": 1_700_000_000, "keep_off": True}}},
            1_700_000_000_000,
            1,
            None,
        ),
        ({"excluded_scanners": ["a"]}, NOW, 0, None),
        ({"excluded_since": {"a": {"since": 1_700_000_000}}, "scanner_offsets": {"a": 1}}, None, 0, None),
        ({"disabled_radios": {"a": {"marked_at": "2026-01-02T03:04:05+00:00"}}}, 1_767_323_045_000, 0, None),
        (
            {
                "excluded_scanners": ["a"],
                "excluded_since": {"a": {"since": 1_790_000_000}},
                "disabled_radios": {"a": {"marked_at": "2026-01-02T03:04:05+00:00"}},
            },
            1_767_323_045_000,
            0,
            None,
        ),
        ({"lost_radios": {"a": {"marked_at": "2026-01-02T03:04:05+00:00"}}}, None, 0, 1_767_323_045_000),
        ({"lost_radios": {"a": {}}}, None, 0, NOW),
        (
            {"lost_radios": {"a": {}}, "excluded_scanners": ["a"], "excluded_since": {"a": {"keep_off": True}}},
            None,
            0,
            NOW,
        ),
    ],
)
def test_a_mark_says_whether_a_scanner_is_disabled_or_retired(home, settings, disabled, dismissed, retired) -> None:
    home.upgrade(**settings)
    assert home.rows("SELECT disabled_since_ms, disabled_notice_dismissed, retired_ms FROM scanner") == [
        (disabled, dismissed, retired)
    ]


# -- the rooms ------------------------------------------------------------------------------------------------------------


def test_only_a_scanner_with_no_device_in_home_assistant_has_a_room(home) -> None:
    home.devices = [{"source": ONE, "device_id": "made-up", "area_id": "kitchen"}]
    scanners = {ONE: {"room": "Kitchen", "source_type": "ha_sync"}, TWO: {"room": "Hall"}, "a": {"room": ""}}
    assert home.upgrade(scanners=scanners) == []
    assert home.rows(
        "SELECT feed_source_id, home_assistant_device_id, name FROM scanner s LEFT JOIN room r ON r.id = s.room_id ORDER BY s.id"
    ) == [(ONE, "made-up", None), (TWO, None, "Hall"), ("a", None, None)]


def test_a_scanner_in_a_room_of_the_past_keeps_that_room(home) -> None:
    home.upgrade(scanners={"a": {"room": "Old office"}})
    assert home.rows("SELECT name, r.retired_ms FROM scanner s JOIN room r ON r.id = s.room_id") == [
        ("Old office", NOW)
    ]


@pytest.mark.parametrize(
    ("area", "source_type", "other"),
    [("kitchen", "manual", "Kitchen"), (None, "manual", None), ("hall", "manual", ""), ("kitchen", "ha_sync", "")],
)
def test_the_area_counts_and_the_report_names_a_room_that_a_person_chose(home, area, source_type, other) -> None:
    home.devices = [{"source": ONE, "device_id": "made-up", "area_id": area}]
    notes = home.upgrade(scanners={ONE: {"room": "Hall", "source_type": source_type}})
    assert notes == ([] if other == "" else [("scanner_room_from_home_assistant", ONE, None, "Hall", other)])


def test_a_room_keeps_its_id_in_espresense_companion(home) -> None:
    notes = home.upgrade(
        espresense_room_map={"": "Hall", "kitchen_1": "Kitchen", "kitchen_2": "Kitchen", "gone": "Gone"}
    )
    assert home.rows("SELECT name, espresense_room_id FROM room ORDER BY name") == [
        ("Hall", None),
        ("Kitchen", "kitchen_1"),
    ]
    assert notes == [
        ("espresense_room_of_no_room", None, "Hall", None, None),
        ("second_espresense_room", "kitchen_2", "Kitchen", None, "kitchen_1"),
        ("espresense_room_of_no_room", "gone", "Gone", None, None),
    ]
