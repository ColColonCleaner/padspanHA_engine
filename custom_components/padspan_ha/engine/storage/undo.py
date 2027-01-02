# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The undo of acts (part 1 of `schema.sql`, `How an undo works`, and docs/04_DATABASE.md, 4.5.2).

An undo reads the changes of its acts from the last to the first and gives each row its values from before. It
computes nothing, and it is an act itself. A row that it does not change, and why, comes back as a `NotUndone`.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from .configuration_changes import LAST_UPDATE, RECORDED, Author, Columns, Write, act, columns_of, tables_of

UNDO = "undo"
# Why a row is not as it was before the undone acts.
CHANGED_LATER = "changed_later"  # a later act, or the engine, updated the same columns
PLACE_TAKEN = "place_taken"  # another row has the key or the name now
RETIRED = "retired"  # the act created it, and a measured history references it
REFERENCED = "referenced"  # the act created it, and a later act built on it
PARENT_DELETED = "parent_deleted"  # it references a row that no undo creates again

OTHER_ROW_IS_THERE = {"SQLITE_CONSTRAINT_UNIQUE", "SQLITE_CONSTRAINT_PRIMARYKEY", "SQLITE_CONSTRAINT_ROWID"}


@dataclass(frozen=True, slots=True)
class NotUndone:
    """One row that is not as it was before the undone acts. `row_key` is the list of its key's columns, as JSON."""

    table: str
    row_key: str
    reason: str


class UndoRefused(Exception):
    """The database cannot take the undo. Nothing changed. `rows` names each row that stands in the way, when known."""

    def __init__(self, message: str, rows: Iterable[NotUndone] = ()) -> None:
        super().__init__(message)
        self.rows = list(rows)


@dataclass(frozen=True, slots=True)
class _Change:
    """One row of `configuration_change` with its values."""

    id: int
    table: str
    row_key: str
    change_type: str
    before: dict[str, Any]
    after: dict[str, Any]


@dataclass(frozen=True, slots=True)
class _ForeignKey:
    child: str
    parent: str
    here: tuple[str, ...]
    there: tuple[str, ...]
    on_delete: str

    def match(self, child: str, parent: str) -> str:
        """The SQL condition that joins the child to its parent, by the two names in the query."""
        return " AND ".join(
            f"{parent}.{there} = {child}.{here}" for here, there in zip(self.here, self.there, strict=True)
        )


def acts_after(db: sqlite3.Connection, act_id: int) -> list[int]:
    """Each act after this one, for an undo to a point in time."""
    return [number for (number,) in db.execute("SELECT id FROM configuration_act WHERE id > ? ORDER BY id", (act_id,))]


def acts_of_group(db: sqlite3.Connection, first_act_id: int) -> list[int]:
    """The acts of one group, such as those of one session of an AI."""
    return [
        number
        for (number,) in db.execute(
            "SELECT id FROM configuration_act WHERE id = ?1 OR first_act_id = ?1 ORDER BY id", (first_act_id,)
        )
    ]


def undo(db: sqlite3.Connection, acts: Iterable[int], author: Author, now_ms: int) -> list[NotUndone]:
    """Undoes these acts in one new act, and gives each row that is not as it was before. An error changes nothing."""
    undone = sorted(set(acts))
    if not undone:
        return []
    with act(db, UNDO, author, now_ms, undoes_act_id=undone[0]) as opened:
        # The foreign keys count at the commit, because a child can come back before its parent.
        db.execute("PRAGMA defer_foreign_keys = ON")
        return _Undo(opened, undone).run()


@dataclass(slots=True)
class _Undo:
    """One undo while it runs."""

    write: Write
    acts: list[int]
    not_undone: list[NotUndone] = field(default_factory=list)
    _columns: dict[str, Columns] = field(default_factory=dict)
    _foreign_keys: list[_ForeignKey] = field(default_factory=list)
    # Each change whose undo updated a row, by the row's table and its key from before the change.
    _updated: dict[tuple[str, str], _Change] = field(default_factory=dict)

    @property
    def db(self) -> sqlite3.Connection:
        return self.write.db

    def run(self) -> list[NotUndone]:
        self._columns = {table: columns_of(self.db, table) for table in tables_of(self.db)}
        self._foreign_keys = [foreign_key for table in self._columns for foreign_key in self._foreign_keys_of(table)]
        changes = self._changes()
        self._undo_all(changes)
        tables = sorted({change.table for change in changes})
        # The list makes each pass repair every table, where `any` alone stops at the first one.
        while any([self._repair(table) for table in tables]):  # noqa: C419
            pass
        return self.not_undone

    def _foreign_keys_of(self, table: str) -> list[_ForeignKey]:
        found: dict[int, tuple[str, list[str], list[str], str]] = {}
        for number, _position, parent, here, there, _on_update, on_delete, _match in self.db.execute(
            f"PRAGMA foreign_key_list({table})"
        ):
            entry = found.setdefault(number, (parent, [], [], on_delete))
            entry[1].append(here)
            entry[2].append(there or self._columns[parent].key[0])
        return [
            _ForeignKey(table, parent, tuple(here), tuple(there), on_delete)
            for parent, here, there, on_delete in found.values()
        ]

    def _changes(self) -> list[_Change]:
        """Each change that the undone acts made, the last one first."""
        rows = self.db.execute(
            "SELECT id, table_name, row_key, change_type FROM configuration_change"
            " WHERE configuration_act_id IN (SELECT value FROM json_each(?)) ORDER BY id DESC",
            (json.dumps(self.acts),),
        ).fetchall()
        changes = []
        for number, table, row_key, change_type in rows:
            values = self.db.execute(
                "SELECT column_name, before_value, after_value FROM configuration_change_value WHERE configuration_change_id = ?",
                (number,),
            ).fetchall()
            changes.append(
                _Change(
                    number,
                    table,
                    row_key,
                    change_type,
                    {name: before for name, before, _ in values},
                    {name: after for name, _, after in values},
                )
            )
        return changes

    def _undo_all(self, changes: list[_Change]) -> None:
        """Undoes each change. A rule in the schema can refuse a row until a change further back is undone. So a refused
        change runs again after the others, as long as one more of them succeeds."""
        waiting = changes
        while True:
            refused: list[tuple[_Change, sqlite3.IntegrityError]] = []
            for change in waiting:
                try:
                    reason = self._undo_change(change)
                except sqlite3.IntegrityError as error:
                    refused.append((change, error))
                    continue
                if reason:
                    self.not_undone.append(NotUndone(change.table, change.row_key, reason))
            if len(refused) in (0, len(waiting)):
                break
            waiting = [change for change, _ in refused]
        for change, refusal in refused:
            if change.change_type == "create" or refusal.sqlite_errorname not in OTHER_ROW_IS_THERE:
                raise UndoRefused(
                    f"the undo of a change to the table {change.table} fails: {refusal}",
                    [NotUndone(change.table, change.row_key, REFERENCED)],
                ) from refusal
            self.not_undone.append(NotUndone(change.table, change.row_key, PLACE_TAKEN))

    def _undo_change(self, change: _Change) -> str | None:
        """Undoes one change. Gives the reason when the row stays different."""
        if change.change_type == "create":
            return self._delete_created(change)
        if change.change_type == "update":
            return self._undo_update(change)
        self._create_deleted(change)
        return None

    # -- the three types of changes ---------------------------------------------------------------------------------

    def _create_deleted(self, change: _Change) -> None:
        columns = self._columns[change.table]
        # A column with no value at the delete is set to NULL here, because its default could be another value.
        row = {name: None for name in columns.recorded if name in columns.nullable} | change.before
        if set(LAST_UPDATE) <= set(columns.names):
            row |= {"updated_ms": self.write.now_ms, "updated_by": self.write.author_id}
        self.db.execute(
            f"INSERT INTO {change.table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values())
        )

    def _undo_update(self, change: _Change) -> str | None:
        old_key = self._key(change)
        # The change can have given the row a new key. Each new value replaces the old one here.
        if self._set_where(change.table, change.before, old_key | change.after):
            self._updated[change.table, change.row_key] = change
            return None
        # A foreign key with ON UPDATE CASCADE can already have given the row its old key.
        return None if self._is_there(change.table, old_key | change.before) else CHANGED_LATER

    def _delete_created(self, change: _Change) -> str | None:
        key = self._key(change)
        columns = self._columns[change.table]
        later = self._columns_updated_later(change)
        row = self.db.execute(
            f"SELECT {', '.join(columns.recorded)} FROM {change.table} WHERE {_is(key)}", list(key.values())
        ).fetchone()
        if row is None:
            return CHANGED_LATER if later & set(key) else None
        present = dict(zip(columns.recorded, row, strict=True))
        if any(present[name] != change.after.get(name) for name in later if name in present):
            return CHANGED_LATER
        reason = self._why_it_stays(change.table, key)
        if reason == RETIRED:
            self._set_where(change.table, {"retired_ms": self.write.now_ms}, key)
        elif reason is None:
            self.db.execute(f"DELETE FROM {change.table} WHERE {_is(key)}", list(key.values()))
            # A later change to the row can have stayed until here, and now it is gone with the row.
            self.not_undone = [
                row for row in self.not_undone if (row.table, row.row_key) != (change.table, change.row_key)
            ]
        return reason

    def _columns_updated_later(self, change: _Change) -> set[str]:
        """The row's columns that an act after this change updated. The undone acts and this undo do not count."""
        ours = json.dumps([*self.acts, self.write.act_id])
        return {
            name
            for (name,) in self.db.execute(
                "SELECT DISTINCT v.column_name FROM configuration_change c JOIN configuration_change_value v ON v.configuration_change_id = c.id"
                " WHERE c.table_name = ? AND c.row_key = ? AND c.id > ? AND c.change_type = 'update'"
                " AND c.configuration_act_id NOT IN (SELECT value FROM json_each(?))",
                (change.table, change.row_key, change.id, ours),
            )
        }

    def _why_it_stays(self, table: str, key: dict[str, Any]) -> str | None:
        """What stops the delete of a row that an act created. A row that another act created or updated keeps it in the
        house. A measured history only keeps its row in the table."""
        measured = False
        for foreign_key in self._foreign_keys:
            if foreign_key.parent != table:
                continue
            child = foreign_key.child
            source = f"FROM {child} AS child JOIN {table} AS parent ON {foreign_key.match('child', 'parent')} WHERE {_is(key, 'parent.')}"
            if child in RECORDED:
                child_key = f"json_array({', '.join(f'child.{name}' for name in self._columns[child].key)})"
                if self._exists(
                    f"{source} AND EXISTS (SELECT 1 FROM configuration_change WHERE table_name = '{child}' AND row_key = {child_key})",
                    key,
                ):
                    return REFERENCED
            if foreign_key.on_delete not in ("CASCADE", "SET NULL") and self._exists(source, key):
                measured = True
        if not measured:
            return None
        return RETIRED if "retired_ms" in self._columns[table].names else REFERENCED

    # -- the references to rows that no undo creates again -----------------------------------------------------------

    def _repair(self, table: str) -> bool:
        """Where a row has lost its parent, applies the delete rule of that foreign key. True when a row changed."""
        changed = False
        for foreign_key in self._foreign_keys:
            if foreign_key.child != table:
                continue
            lost = " AND ".join(f"{name} IS NOT NULL" for name in foreign_key.here)
            lost += f" AND NOT EXISTS (SELECT 1 FROM {foreign_key.parent} AS parent WHERE {foreign_key.match(table, 'parent')})"
            keys = [
                row_key
                for (row_key,) in self.db.execute(
                    f"SELECT json_array({', '.join(self._columns[table].key)}) FROM {table} WHERE {lost}"
                )
            ]
            if not keys:
                continue
            rows = [NotUndone(table, row_key, PARENT_DELETED) for row_key in keys]
            if foreign_key.on_delete == "SET NULL":
                self.db.execute(
                    f"UPDATE {table} SET {', '.join(f'{name} = NULL' for name in foreign_key.here)} WHERE {lost}"
                )
            elif foreign_key.on_delete == "CASCADE":
                for row_key in keys:
                    self._take_back(table, row_key)
            else:
                raise UndoRefused(
                    f"{len(rows)} rows in the table {table} need a row in the table {foreign_key.parent} that does not exist",
                    rows,
                )
            self.not_undone += rows
            changed = True
        return changed

    def _take_back(self, table: str, row_key: str) -> None:
        """A row whose parent is gone: one that the undo updated gets its later values again, and one that the undo
        created is deleted."""
        key = dict(zip(self._columns[table].key, json.loads(row_key), strict=True))
        change = self._updated.pop((table, row_key), None)
        if change is None:
            self.db.execute(f"DELETE FROM {table} WHERE {_is(key)}", list(key.values()))
        else:
            self._set_where(table, change.after, key)

    # -- small statements -------------------------------------------------------------------------------------------

    def _key(self, change: _Change) -> dict[str, Any]:
        """The changed row's key, as it was before an update or a delete."""
        return dict(zip(self._columns[change.table].key, json.loads(change.row_key), strict=True))

    def _set_where(self, table: str, values: dict[str, Any], where: dict[str, Any]) -> bool:
        """Updates the row that has these values. False when no row has them."""
        done = self.db.execute(
            f"UPDATE {table} SET {', '.join(f'{name} = ?' for name in values)} WHERE {_is(where)}",
            [*values.values(), *where.values()],
        )
        return done.rowcount > 0

    def _is_there(self, table: str, values: dict[str, Any]) -> bool:
        return self._exists(f"FROM {table} WHERE {_is(values)}", values)

    def _exists(self, source: str, values: dict[str, Any]) -> bool:
        return self.db.execute(f"SELECT 1 {source} LIMIT 1", list(values.values())).fetchone() is not None


def _is(values: dict[str, Any], prefix: str = "") -> str:
    """The SQL condition that each column has its value, in the same order. NULL equals NULL here."""
    return " AND ".join(f"{prefix}{name} IS ?" for name in values)
