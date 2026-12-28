# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""An engine store's place in the database (CONVERSION_PLAN.md, section 7).

A legacy store class holds its whole data in memory. It loads one document,
changes it, and saves it whole through four methods of Home Assistant's Store.
`Store` here has those four methods with the same names, so a store class
keeps its code when it moves into the engine:

    async_load()                 the store's data, or None for a store that was never written
    async_written()              whether the store was written, with no read of its data (the engine's own method)
    async_save(data)             writes the data now, in one transaction
    async_delay_save(func, s)    writes what `func` returns after `s` seconds. A second call starts the wait again
    async_remove()               takes the store out of the database

The store's mapper gives the data its final form (importer.py). A delayed save
needs a running asyncio loop. With no loop, the save waits for `flush`.

`replace` puts new content in place of the content of named stores, for an
import of another install's house and for a restore of a backup. The store
objects of the running engine still hold the content from before in memory. So
a save or a removal through a store object of a replaced store writes nothing
until the engine's next start, which makes each store from the database again.
"""
from __future__ import annotations

import asyncio
import logging
import sqlite3
from typing import Any, Callable

from . import importer

_LOGGER = logging.getLogger(__name__)

# The temporary table of the stores that `replace` wrote. A temporary table lives as long as its connection, so the
# connection of the engine's next start has none, and each test's connection has its own.
REPLACED_TABLE = "replaced_stores"


def is_replaced(database: sqlite3.Connection, key: str) -> bool:
    """Whether `replace` wrote the store on this connection."""
    if database.execute("SELECT 1 FROM sqlite_temp_master WHERE type = 'table' AND name = ?", (REPLACED_TABLE,)).fetchone() is None:
        return False
    return database.execute(f"SELECT 1 FROM temp.{REPLACED_TABLE} WHERE name = ?", (key,)).fetchone() is not None


class Store:
    """One engine-owned store, by its legacy name."""

    waiting: set["Store"] = set()

    def __init__(self, database: sqlite3.Connection, key: str) -> None:
        mappers = importer.mappers()
        if key not in mappers:
            raise KeyError(f"{key} is no engine-owned store with a final form")
        self.key = key
        self._database = database
        self._mapper = mappers[key]
        self._delayed: Callable[[], Any] | None = None
        self._timer: asyncio.TimerHandle | None = None

    async def async_load(self) -> Any:
        return self._mapper.read(self._database)

    async def async_written(self) -> bool:
        """Whether a save wrote the store and no removal took it out since, with no read of its data. It is the
        engine's form of the legacy question whether a store's file exists."""
        return self._mapper.written(self._database)

    def _kept_from_before(self, act: str) -> bool:
        """True for a store that `replace` wrote: this object holds the content from before, so its write is dropped."""
        if not is_replaced(self._database, self.key):
            return False
        _LOGGER.warning("PadSpan did not %s the store %s: new content replaced it, and the engine's next start reads that content", act, self.key)
        return True

    def _write(self, data: Any) -> None:
        if self._kept_from_before("save"):
            return
        with self._database:
            self._mapper.write(self._database, data)

    def _drop_delayed(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
        self._timer, self._delayed = None, None
        Store.waiting.discard(self)

    async def async_save(self, data: Any) -> None:
        self._drop_delayed()
        self._write(data)

    def async_delay_save(self, data_func: Callable[[], Any], delay: float = 0) -> None:
        self._drop_delayed()
        self._delayed = data_func
        Store.waiting.add(self)
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._timer = loop.call_later(max(0.0, float(delay)), self.flush)

    def flush(self) -> bool:
        """Writes a delayed save now. True when one waited."""
        data_func = self._delayed
        self._drop_delayed()
        if data_func is None:
            return False
        self._write(data_func())
        return True

    async def async_remove(self) -> None:
        self._drop_delayed()
        if self._kept_from_before("remove"):
            return
        with self._database:
            self._mapper.remove(self._database)


def flush_all() -> int:
    """Writes each delayed save that waits, as the engine does at its stop. Returns how many."""
    return sum(1 for store in list(Store.waiting) if store.flush())


def replace(database: sqlite3.Connection, parts: dict[str, Any]) -> list[str]:
    """Puts new content in place of the content of each named store, and gives the names in the order of the write.

    `parts` gives each store's `data` object by the store's legacy name. One transaction writes each store and its
    mark, so a part that a mapper refuses leaves each store as it was, and no store is marked. A name with no mapper
    raises KeyError before a write. A delayed save of a replaced store on this connection is dropped.
    """
    mappers = importer.mappers()
    unknown = sorted(name for name in parts if name not in mappers)
    if unknown:
        raise KeyError(f"{', '.join(unknown)}: no engine-owned store with a final form")
    names = sorted(parts)
    database.execute(f"CREATE TEMP TABLE IF NOT EXISTS {REPLACED_TABLE} (name TEXT PRIMARY KEY)")
    with database:
        for name in names:
            mappers[name].write(database, parts[name])
            database.execute(f"INSERT OR IGNORE INTO temp.{REPLACED_TABLE} (name) VALUES (?)", (name,))
    for store in list(Store.waiting):
        if store.key in parts and store._database is database:
            store._drop_delayed()
    return names


async def async_load_readable(store: Store, readable: Callable[[Any], bool]) -> Any:
    """The store's data, or None when it holds data that `readable` says this version cannot use.

    Such data came from a legacy file of the wrong kind, such as a list where an object is kept. The store then
    starts as with no data. The legacy file stays where it is, and so does its copy from before the import.
    """
    loaded = await store.async_load()
    return loaded if loaded is None or readable(loaded) else None
