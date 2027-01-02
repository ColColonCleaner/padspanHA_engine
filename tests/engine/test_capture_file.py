# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The file of one capture: what each rule of its script refuses, and that it needs nothing from the house (storage/capture.sql)."""

from __future__ import annotations

import re
import sqlite3

import pytest

from schema_db import CAPTURE, new_database

STATEMENT = "INSERT INTO capture_statement (device_id, start_ms, room_id"
CAPTURE_ROW = "INSERT INTO capture (capture_number, start_ms, device_selection, engine_version, solver_input_version, solver_input) VALUES "
# (the rule's name, the statement that it refuses)
CASES = [
    ("capture_capture_number_limit", CAPTURE_ROW + "(2, 5, 'known', '0', 1, '{}')"),
    ("capture_name_limit", "UPDATE capture SET name = ''"),
    ("capture_engine_version_limit", "UPDATE capture SET engine_version = ''"),
    ("capture_device_selection_words", "UPDATE capture SET device_selection = 'some'"),
    ("capture_end_reason_words", "UPDATE capture SET end_ms = 9, end_reason = 'guess'"),
    ("capture_end_has_reason", "UPDATE capture SET end_ms = 9"),
    ("capture_ends_after_its_start", "UPDATE capture SET end_ms = 4, end_reason = 'user'"),
    ("capture_device_device_name_limit", "UPDATE capture_device SET device_name = ''"),
    (
        "capture_device_address_address_or_espresense_id_limit",
        "UPDATE capture_device_address SET address_or_espresense_id = ''",
    ),
    ("capture_device_address_ends_after_its_start", "UPDATE capture_device_address SET end_ms = 4"),
    *[
        ("capture_signal_strength_rssi_dbm_limit", f"UPDATE capture_signal_strength SET rssi_dbm = {value}")
        for value in (-127, 0, 21)
    ],
    (
        "capture_signal_strength_espresense_distance_m_limit",
        "UPDATE capture_signal_strength SET espresense_distance_m = -1",
    ),
    ("capture_device_location_place_complete", "UPDATE capture_device_location SET z_m = NULL"),
    (
        "capture_device_location_room_confidence_fraction_limit",
        "UPDATE capture_device_location SET room_confidence_fraction = 1.1",
    ),
    (
        "capture_device_location_confidence_radius_m_limit",
        "UPDATE capture_device_location SET confidence_radius_m = -1",
    ),
    ("capture_statement_place_complete", STATEMENT + ", x_m, y_m) VALUES (7, 5, 3, 1, 1)"),
    ("capture_statement_provisional_needs_z", STATEMENT + ", z_is_provisional) VALUES (7, 5, 3, 1)"),
    ("capture_statement_ends_after_its_start", STATEMENT + ", end_ms) VALUES (7, 5, 3, 4)"),
]


@pytest.fixture
def capture():
    """A capture of device 7 in room 3, which scanner 9 heard. The numbers are those of a house that is not in the file."""
    db = sqlite3.connect(":memory:", isolation_level=None)
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(CAPTURE.read_text(encoding="utf-8"))
    db.executescript(CAPTURE_ROW + """(1, 5, 'picked', '0', 1, '{}');
        INSERT INTO capture_device (device_id, device_name) VALUES (7, 'Keys');
        INSERT INTO capture_device_address (id, device_id, address_or_espresense_id, start_ms) VALUES (1, 7, '5A:5A:5A:00:00:01', 5);
        INSERT INTO capture_signal_strength (capture_device_address_id, reported_ms, scanner_id, rssi_dbm) VALUES (1, 6, 9, -60);
        INSERT INTO capture_device_location (device_id, solved_ms, floor_id, room_id, x_m, y_m, z_m) VALUES (7, 6, 2, 3, 1, 1, 1);
        INSERT INTO capture_input_change (changed_ms, changed_solver_input) VALUES (6, '{}');
        INSERT INTO capture_statement (device_id, start_ms, room_id) VALUES (7, 5, 3);""")
    yield db
    db.close()


def _tables(db: sqlite3.Connection) -> list[str]:
    return [
        name
        for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")
    ]


@pytest.mark.parametrize(("rule", "statement"), CASES)
def test_a_statement_that_breaks_a_rule_is_refused_with_the_rules_name(capture, rule, statement) -> None:
    with pytest.raises(sqlite3.IntegrityError) as refused:
        capture.execute(statement)
    assert str(refused.value) == f"CHECK constraint failed: {rule}"


def test_each_named_rule_has_a_case() -> None:
    rules = set(re.findall(r"CONSTRAINT (\w+)", CAPTURE.read_text(encoding="utf-8")))
    assert rules == {rule for rule, _statement in CASES}


def test_a_file_has_one_capture(capture) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE constraint failed"):
        capture.execute(CAPTURE_ROW + "(1, 6, 'known', '0', 1, '{}')")


def test_a_row_about_a_device_needs_the_device_in_the_file(capture) -> None:
    for statement in (
        "INSERT INTO capture_device_address (device_id, address_or_espresense_id, start_ms) VALUES (8, 'made-up', 5)",
        "INSERT INTO capture_device_location (device_id, solved_ms) VALUES (8, 5)",
        STATEMENT + ") VALUES (8, 5, 3)",
    ):
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY constraint failed"):
            capture.execute(statement)


def test_the_file_and_the_database_share_no_table_and_no_foreign_key(capture) -> None:
    # A capture must not change when the house changes, and no delete in the house waits for a capture.
    own = set(_tables(capture))
    assert {key[2] for table in own for key in capture.execute(f"PRAGMA foreign_key_list({table})")} <= own
    house = new_database()
    try:
        assert own.isdisjoint(_tables(house))
        assert [
            (table, column[1])
            for table in _tables(house)
            for column in house.execute(f"PRAGMA table_info({table})")
            if "capture" in column[1]
        ] == []
    finally:
        house.close()


def test_a_replay_reads_the_signals_of_a_device_in_the_order_of_time(capture) -> None:
    # A phone changes its address in the capture, and the replay reads the signals of both.
    capture.executescript(
        """
        INSERT INTO capture_device_address (id, device_id, address_or_espresense_id, start_ms) VALUES (2, 7, '5A:5A:5A:00:00:02', 7);
        INSERT INTO capture_signal_strength (capture_device_address_id, reported_ms, scanner_id, rssi_dbm) VALUES (2, 8, 9, -58), (1, 7, 4, -71);"""
    )
    reports = capture.execute(
        "SELECT r.reported_ms, r.scanner_id, r.rssi_dbm FROM capture_device_address a JOIN capture_signal_strength r ON r.capture_device_address_id = a.id"
        " WHERE a.device_id = 7 ORDER BY r.reported_ms"
    ).fetchall()
    assert reports == [(6, 9, -60.0), (7, 4, -71.0), (8, 9, -58.0)]
