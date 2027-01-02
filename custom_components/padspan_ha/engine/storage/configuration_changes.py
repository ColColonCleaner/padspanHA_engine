# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The record of each change to the configuration (part 1 of `schema.sql`, and docs/04_DATABASE.md, 4.5.2).

`create_triggers` creates TEMP triggers when the writer opens the database. `act` opens one act, and `write` opens a
write that is no act, such as a batch of reports. Each is one transaction. For each row that an act creates,
updates or deletes, the triggers create one row of `configuration_change`, with one row of
`configuration_change_value` for each column. After each update, a trigger also sets `updated_ms` and `updated_by`.
`undo.py` reads these rows.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from .connection import transaction

# The first list in `schema.sql`: a change without an open act is an error.
NEEDS_ACT = frozenset("""
    floor room room_corner floorplan floorplan_known_length floorplan_file floorplan_file_omitted_part
    floorplan_file_wall_end floorplan_vacuum_map floor_component floor_component_point floor_component_door
    floor_component_entity notification_recipient notification_rule notification_rule_room
    notification_rule_recipient person person_figure entity entity_media_player entity_media_player_source
    entity_house_job scene scene_light scene_fan light_room_rule light_room_rule_entity light_day_curve
    light_day_curve_sun_event light_group light_group_member light_group_wake_up light_group_wake_up_weekday
    light_group_bedtime light_group_bedtime_weekday light_wled relay relay_part subzone subzone_corner
    presence_automation identifier_filter_rule house_object house_object_color house_object_stairs
    house_object_strip house_object_strip_point viewer_director_subject viewer_director_subject_room viewer_view
    viewer_style viewer_style_layer vacuum_map_placement vacuum_preset vacuum_preset_room accuracy_finding_answer
""".split())
# The second list: the engine also changes these rows by itself, and no act records that.
RECORDED_WITH_ACT = frozenset("""
    device scanner identifier_address identifier_address_guess identifier_address_refusal
    identifier_advertised_identity_device identifier_entity floorplan_ai_session floorplan_ai_question
    floorplan_ai_question_point floorplan_suggestion floorplan_suggestion_point floorplan_suggestion_placement
    calibration_sender calibration_walk calibration_point calibration_point_signal_strength vacuum
    vacuum_beacon_program vacuum_map vacuum_segment guest_stay_off_limits_room configuration_general vacuum_outing
    vacuum_standstill calibration_room_offset_batch upgrade_bridge_key upgrade_automation_key
""".split())
RECORDED = NEEDS_ACT | RECORDED_WITH_ACT
# Who last updated a row, and when. The act says both, so the configuration changes do not repeat them.
LAST_UPDATE = ("updated_ms", "updated_by")


@dataclass(frozen=True, slots=True)
class Author:
    """Who or what creates and updates rows, as the table `author` describes it."""

    author_type: str
    home_assistant_user_id: str | None = None
    name: str | None = None


ENGINE = Author("engine")


@dataclass(slots=True)
class Write:
    """An open write. Each new row takes its time and its author from here."""

    db: sqlite3.Connection
    author_id: int
    now_ms: int
    # The act's key. None: the write is no act, or the act changed nothing and so has no row.
    act_id: int | None = None


@dataclass(frozen=True, slots=True)
class Columns:
    """The stored columns of one table."""

    names: tuple[str, ...]
    key: tuple[str, ...]
    nullable: frozenset[str]

    @property
    def recorded(self) -> tuple[str, ...]:
        """The columns whose changes the triggers record."""
        return tuple(name for name in self.names if name not in LAST_UPDATE)


def columns_of(db: sqlite3.Connection, table: str) -> Columns:
    """The columns of a table that SQLite stores, in their order. A computed column is not among them."""
    stored = [row for row in db.execute(f"PRAGMA table_xinfo({table})") if row[6] == 0]
    key = sorted((row for row in stored if row[5]), key=lambda row: row[5])
    return Columns(
        tuple(row[1] for row in stored),
        tuple(row[1] for row in key),
        frozenset(row[1] for row in stored if not row[3] and not row[5]),
    )


def tables_of(db: sqlite3.Connection) -> list[str]:
    """The names of all tables, without SQLite's own."""
    return [
        name
        for (name,) in db.execute(
            "SELECT name FROM main.sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite!_%' ESCAPE '!' ORDER BY name"
        )
    ]


def create_triggers(db: sqlite3.Connection) -> None:
    """Creates the TEMP triggers of one connection. The table `open_write` holds the open write, and no row otherwise."""
    db.execute(
        "CREATE TEMP TABLE open_write (author_id INTEGER NOT NULL, now_ms INTEGER NOT NULL, configuration_act_id INTEGER)"
    )
    for table in tables_of(db):
        columns = columns_of(db, table)
        if set(LAST_UPDATE) <= set(columns.names):
            _create_last_update_trigger(db, table, columns)
        if table in RECORDED:
            _create_change_triggers(db, table, columns)
        if table in NEEDS_ACT:
            _create_act_triggers(db, table)


def _create_last_update_trigger(db: sqlite3.Connection, table: str, columns: Columns) -> None:
    """After each update, the row says who did it and when. An update outside a write is an error."""
    where = " AND ".join(f"{name} = NEW.{name}" for name in columns.key)
    db.execute(
        f"CREATE TEMP TRIGGER last_update_{table} AFTER UPDATE ON main.{table}"
        " WHEN NOT EXISTS (SELECT 1 FROM open_write WHERE author_id = NEW.updated_by AND now_ms = NEW.updated_ms) BEGIN"
        " SELECT RAISE(ABORT, 'an update needs an author') WHERE NOT EXISTS (SELECT 1 FROM open_write);"
        f" UPDATE {table} SET (updated_ms, updated_by) = (SELECT now_ms, author_id FROM open_write) WHERE {where}; END"
    )


def _create_change_triggers(db: sqlite3.Connection, table: str, columns: Columns) -> None:
    """Each row that the open act creates, updates or deletes in the table becomes one of its changes."""
    names = columns.recorded
    for event, change_type in (("INSERT", "create"), ("UPDATE", "update"), ("DELETE", "delete")):
        old, new = event != "INSERT", event != "DELETE"
        side = "OLD" if old else "NEW"
        changed = " OR ".join(f"OLD.{name} IS NOT NEW.{name}" for name in names) if old and new else "1"
        values = " UNION ALL ".join(
            f"SELECT '{name}', {f'OLD.{name}' if old else 'NULL'}, {f'NEW.{name}' if new else 'NULL'} WHERE "
            + (f"OLD.{name} IS NOT NEW.{name}" if old and new else f"{side}.{name} IS NOT NULL")
            for name in names
        )
        row_key = f"json_array({', '.join(f'{side}.{name}' for name in columns.key)})"
        db.execute(
            f"CREATE TEMP TRIGGER config_{table}_{change_type} AFTER {event} ON main.{table}"
            f" WHEN ({changed}) AND EXISTS (SELECT 1 FROM open_write WHERE configuration_act_id IS NOT NULL) BEGIN"
            " INSERT INTO configuration_change (configuration_act_id, table_name, row_key, change_type)"
            f" SELECT configuration_act_id, '{table}', {row_key}, '{change_type}' FROM open_write;"
            " INSERT INTO configuration_change_value (configuration_change_id, column_name, before_value, after_value)"
            f" SELECT (SELECT max(id) FROM configuration_change), * FROM ({values}); END"
        )


def _create_act_triggers(db: sqlite3.Connection, table: str) -> None:
    """A change to the table outside an act is an error."""
    for event in ("INSERT", "UPDATE", "DELETE"):
        db.execute(
            f"CREATE TEMP TRIGGER act_{table}_{event.lower()} BEFORE {event} ON main.{table}"
            " WHEN NOT EXISTS (SELECT 1 FROM open_write WHERE configuration_act_id IS NOT NULL) BEGIN"
            " SELECT RAISE(ABORT, 'a change to the configuration needs an act'); END"
        )


def author_id(db: sqlite3.Connection, author: Author) -> int:
    """The key of an author. The first write of an author creates its row, and a new name of a user updates it."""
    row = db.execute(
        "SELECT id, name FROM author WHERE author_type = ? AND home_assistant_user_id IS ?",
        (author.author_type, author.home_assistant_user_id),
    ).fetchone()
    if row is None:
        created = db.execute(
            "INSERT INTO author (author_type, home_assistant_user_id, name) VALUES (?, ?, ?)",
            (author.author_type, author.home_assistant_user_id, author.name),
        )
        assert created.lastrowid is not None
        return created.lastrowid
    if author.name is not None and author.name != row[1]:
        db.execute("UPDATE author SET name = ? WHERE id = ?", (author.name, row[0]))
    return int(row[0])


@contextmanager
def write(db: sqlite3.Connection, author: Author, now_ms: int) -> Iterator[Write]:
    """One transaction that is no act, such as a batch of reports. After an error, nothing of it stays."""
    with transaction(db):
        opened = Write(db, author_id(db, author), now_ms)
        db.execute("INSERT INTO open_write VALUES (?, ?, NULL)", (opened.author_id, now_ms))
        yield opened
        db.execute("DELETE FROM open_write")


@contextmanager
def act(
    db: sqlite3.Connection,
    act_type: str,
    author: Author,
    now_ms: int,
    *,
    first_act_id: int | None = None,
    undoes_act_id: int | None = None,
) -> Iterator[Write]:
    """One act in one transaction. An act that changed nothing leaves no row."""
    with transaction(db):
        opened = Write(db, author_id(db, author), now_ms)
        opened.act_id = db.execute(
            "INSERT INTO configuration_act (first_act_id, undoes_act_id, act_type, acted_by, acted_ms) VALUES (?, ?, ?, ?, ?)",
            (first_act_id, undoes_act_id, act_type, opened.author_id, now_ms),
        ).lastrowid
        db.execute("INSERT INTO open_write VALUES (?, ?, ?)", (opened.author_id, now_ms, opened.act_id))
        yield opened
        db.execute("DELETE FROM open_write")
        if (
            db.execute(
                "SELECT 1 FROM configuration_change WHERE configuration_act_id = ? LIMIT 1", (opened.act_id,)
            ).fetchone()
            is None
        ):
            db.execute("DELETE FROM configuration_act WHERE id = ?", (opened.act_id,))
            opened.act_id = None
