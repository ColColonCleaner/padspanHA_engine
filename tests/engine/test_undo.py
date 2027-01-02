# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The hard cases of an undo: later work on the same things, rows that a foreign key changed, and rules that refuse a row
(storage/undo.py). `test_schema_history.py` has the plain cases."""

from __future__ import annotations

import pytest

from padspan_engine.storage.configuration_changes import create_triggers
from padspan_engine.storage.undo import UndoRefused
from schema_db import new_database
from schema_history import act, undo, write

ADDRESS = "5A:5A:5A:00:00:01"


@pytest.fixture
def db():
    """A house with two floors, one room, and three devices that nobody identified."""
    connection = new_database()
    create_triggers(connection)
    with act(connection, "house_setup"):
        connection.execute(
            "INSERT INTO floor (id, name, level, placed_z_m, height_m) VALUES (1, 'Ground', 0, 0, 2.8), (2, 'Upstairs', 1, 2.8, 2.8)"
        )
        connection.execute("INSERT INTO room (id, floor_id, name) VALUES (1, 1, 'Kitchen')")
        connection.execute("INSERT INTO device (id) VALUES (1), (2), (3)")
    yield connection
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == [], "a foreign key references a deleted row"
    connection.close()


def test_the_undo_of_a_new_key_gives_the_row_and_its_parts_the_old_key(db) -> None:
    with act(db, "notification_rule_add"):
        db.execute("INSERT INTO notification_rule (device_id, notifies_on_arrival) VALUES (1, 1)")
        db.execute("INSERT INTO notification_rule_room (device_id, room_id) VALUES (1, 1)")
    with act(db, "device_merge") as merge:
        db.execute("UPDATE notification_rule SET device_id = 2")
    assert undo(db, [merge]) == []
    assert db.execute(
        "SELECT r.device_id, p.device_id FROM notification_rule r, notification_rule_room p"
    ).fetchall() == [(1, 1)]


def test_a_new_thing_on_which_a_later_act_built_stays(db) -> None:
    with act(db, "room_add") as added:
        db.execute("INSERT INTO room (id, floor_id, name) VALUES (2, 1, 'Pantry')")
    with act(db, "room_draw") as drawn:
        db.execute("UPDATE room SET outline_creation_method = 'drawn', outline_shape = 'polygon' WHERE id = 2")
        db.execute(
            "INSERT INTO room_corner (room_id, outline_position, x_m, y_m) VALUES (2, 0, 0, 0), (2, 1, 1, 0), (2, 2, 1, 1)"
        )
    assert undo(db, [added]) == [("room", "[2]", "changed_later")]
    assert db.execute("SELECT count(*) FROM room_corner WHERE room_id = 2").fetchone() == (3,)
    # Both acts together leave nothing.
    assert undo(db, [added, drawn]) == []
    assert db.execute("SELECT count(*) FROM room WHERE id = 2").fetchone() == (0,)


def test_a_new_thing_that_a_later_thing_references_stays_in_use(db) -> None:
    with act(db, "floor_add") as added:
        db.execute("INSERT INTO floor (id, name, level, placed_z_m, height_m) VALUES (3, 'Attic', 2, 5.6, 2.4)")
    with act(db, "room_add"):
        db.execute("INSERT INTO room (id, floor_id, name) VALUES (2, 3, 'Studio')")
    assert undo(db, [added]) == [("floor", "[3]", "referenced")]
    assert db.execute("SELECT retired_ms FROM floor WHERE id = 3").fetchone() == (None,)


def test_a_new_thing_that_the_engine_updated_itself_is_deleted(db) -> None:
    with act(db, "device_add") as added:
        db.execute("INSERT INTO device (id, name) VALUES (9, 'Keys')")
    with write(db, author=2, now=5):
        db.execute("UPDATE device SET manufacturer = 'Made-up manufacturer' WHERE id = 9")
    assert undo(db, [added]) == []
    assert db.execute("SELECT count(*) FROM device WHERE id = 9").fetchone() == (0,)


def test_a_new_thing_goes_with_a_later_value_from_the_engine(db) -> None:
    with act(db, "device_add") as added:
        db.execute("INSERT INTO device (id, name) VALUES (9, 'Keys')")
    with act(db, "device_rename") as renamed:
        db.execute("UPDATE device SET name = 'Bag' WHERE id = 9")
    with write(db, author=2, now=5):
        db.execute("UPDATE device SET name = 'Made-up name' WHERE id = 9")
    # The rename alone does not replace what the engine wrote after it. Both acts together delete the row.
    assert undo(db, [renamed]) == [("device", "[9]", "changed_later")]
    assert undo(db, [added, renamed]) == []
    assert db.execute("SELECT count(*) FROM device WHERE id = 9").fetchone() == (0,)


def test_a_column_that_was_empty_is_empty_after_the_undo_of_a_delete(db) -> None:
    with act(db, "light_group_add"):
        db.execute("INSERT INTO light_day_curve (id) VALUES (1)")
        db.execute("INSERT INTO light_group (id, name, light_day_curve_id) VALUES (1, 'Team', 1)")
        db.execute("INSERT INTO light_group_wake_up (light_group_id, light_stays_s) VALUES (1, NULL)")
    with act(db, "light_group_delete") as deleted:
        db.execute("DELETE FROM light_group")
    assert undo(db, [deleted]) == []
    # The default of this column is 3600, and NULL means that the light stays on.
    assert db.execute("SELECT light_stays_s FROM light_group_wake_up").fetchall() == [(None,)]


def test_a_guess_that_a_proof_deleted_comes_back_with_the_undo_of_the_proof(db) -> None:
    db.execute(
        "INSERT INTO identifier_address (id, address, first_heard_ms, last_heard_ms) VALUES (1, ?, 1, 1)", (ADDRESS,)
    )
    db.execute(
        "INSERT INTO identifier_address_guess (identifier_address_id, device_id, guess_rule) VALUES (1, 2, 'findmy')"
    )
    with act(db, "device_identify") as proven:
        db.execute("UPDATE identifier_address SET device_id = 1, device_proof = 'user', device_proven_ms = 1")
    assert db.execute("SELECT count(*) FROM identifier_address_guess").fetchone() == (0,)
    assert undo(db, [proven]) == []
    assert db.execute(
        "SELECT a.device_id, g.device_id FROM identifier_address a JOIN identifier_address_guess g ON g.identifier_address_id = a.id"
    ).fetchall() == [(None, 2)]


def test_an_undo_that_needs_a_deleted_floor_is_refused_and_changes_nothing(db) -> None:
    with act(db, "object_add"):
        db.execute(
            "INSERT INTO house_object (id, floor_id, placed_x_m, placed_y_m, placed_z_m, form_type, width_m, depth_m) VALUES (1, 2, 1, 1, 0, 'stairs', 1, 3)"
        )
    with act(db, "object_move") as moved:
        db.execute("UPDATE house_object SET floor_id = 1, placed_x_m = 4.5")
    with act(db, "floor_delete") as deleted:
        db.execute("DELETE FROM floor WHERE id = 2")
    before = db.execute("SELECT count(*), max(id) FROM configuration_act").fetchone()
    with pytest.raises(UndoRefused) as refused:
        undo(db, [moved])
    assert [(row.table, row.row_key) for row in refused.value.rows] == [("house_object", "[1]")]
    assert db.execute("SELECT floor_id, placed_x_m FROM house_object").fetchone() == (1, 4.5)
    assert db.execute("SELECT count(*), max(id) FROM configuration_act").fetchone() == before
    # Together with the delete, the move can be undone.
    assert undo(db, [moved, deleted]) == []
    assert db.execute("SELECT floor_id, placed_x_m FROM house_object").fetchone() == (2, 1)


def test_a_row_whose_old_parent_is_gone_keeps_its_later_values(db) -> None:
    db.execute(
        "INSERT INTO identifier_advertised_identity (id, identity_type, uuid, major, minor) VALUES (1, 'ibeacon', '00000000-0000-0000-0000-000000000001', 1, 1)"
    )
    db.execute(
        "INSERT INTO identifier_advertised_identity_device (identifier_advertised_identity_id, device_id) VALUES (1, 3)"
    )
    with act(db, "device_merge") as merge:
        db.execute("UPDATE identifier_advertised_identity_device SET device_id = 1")
    db.execute("DELETE FROM device WHERE id = 3")
    assert undo(db, [merge]) == [("identifier_advertised_identity_device", "[1,3]", "parent_deleted")]
    assert db.execute("SELECT device_id FROM identifier_advertised_identity_device").fetchall() == [(1,)]


def test_an_undo_that_changes_nothing_leaves_no_act(db) -> None:
    with act(db, "room_rename") as renamed:
        db.execute("UPDATE room SET name = 'Cooking'")
    with act(db, "room_rename"):
        db.execute("UPDATE room SET name = 'Galley'")
    acts = db.execute("SELECT id FROM configuration_act").fetchall()
    assert undo(db, [renamed]) == [("room", "[1]", "changed_later")]
    assert db.execute("SELECT id FROM configuration_act").fetchall() == acts
    assert undo(db, []) == []
