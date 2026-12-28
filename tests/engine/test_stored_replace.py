# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""New content in place of the content of named stores: one transaction, and no write from a store object afterwards."""
from __future__ import annotations

import asyncio
import logging

import pytest

from padspan_engine.storage import db, importer, stored
from padspan_engine.storage.stored import Store

GUESTS = "padspan_ha.guests"
POINTS = "padspan_ha.calibration"
SETTINGS = "padspan_ha.settings"
OLD_POINTS = {"points": [{"id": "p1", "room": "Hall"}], "model": {"n": 1}}
NEW_POINTS = {"points": [{"id": "p7", "room": "Den"}, {"id": "p8", "room": "Den"}], "model": {"n": 2}}


@pytest.fixture
def path(tmp_path):
    return tmp_path / "data" / db.DATABASE_NAME


@pytest.fixture
def conn(path):
    connection = db.open_database(path)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


async def test_replace_writes_each_named_store_and_a_load_gives_the_new_content(conn) -> None:
    points, guests, settings = Store(conn, POINTS), Store(conn, GUESTS), Store(conn, SETTINGS)
    await points.async_save(OLD_POINTS)
    await guests.async_save({"tags": {"a": 1}})
    await settings.async_save({"units_feet": False})
    names = stored.replace(conn, {SETTINGS: {"units_feet": True, "ui_skin": "2025"}, POINTS: NEW_POINTS})
    assert names == [POINTS, SETTINGS]
    assert await Store(conn, POINTS).async_load() == NEW_POINTS
    assert await Store(conn, SETTINGS).async_load() == {"units_feet": True, "ui_skin": "2025"}
    assert await guests.async_load() == {"tags": {"a": 1}}
    assert conn.execute("SELECT COUNT(*) FROM calibration_points").fetchone() == (2,)
    assert stored.is_replaced(conn, POINTS) and stored.is_replaced(conn, SETTINGS) and not stored.is_replaced(conn, GUESTS)


async def test_a_store_object_of_a_replaced_store_saves_nothing_and_another_store_still_saves(conn, caplog) -> None:
    points, guests = Store(conn, POINTS), Store(conn, GUESTS)
    await points.async_save(OLD_POINTS)
    stored.replace(conn, {POINTS: NEW_POINTS})
    with caplog.at_level(logging.WARNING, logger=stored.__name__):
        await points.async_save(OLD_POINTS)
    assert await Store(conn, POINTS).async_load() == NEW_POINTS
    assert [record.getMessage() for record in caplog.records] == [
        f"PadSpan did not save the store {POINTS}: new content replaced it, and the engine's next start reads that content"]
    await guests.async_save({"tags": {"b": 2}})
    assert await Store(conn, GUESTS).async_load() == {"tags": {"b": 2}}


async def test_a_store_object_of_a_replaced_store_removes_nothing(conn, caplog) -> None:
    points = Store(conn, POINTS)
    stored.replace(conn, {POINTS: NEW_POINTS})
    with caplog.at_level(logging.WARNING, logger=stored.__name__):
        await points.async_remove()
    assert await Store(conn, POINTS).async_load() == NEW_POINTS
    assert "did not remove the store" in caplog.records[0].getMessage()


async def test_replace_drops_a_delayed_save_of_a_replaced_store_and_keeps_another_stores(conn) -> None:
    points, guests = Store(conn, POINTS), Store(conn, GUESTS)
    points.async_delay_save(lambda: OLD_POINTS, 0.05)
    guests.async_delay_save(lambda: {"tags": {"c": 3}}, 0.05)
    stored.replace(conn, {POINTS: NEW_POINTS})
    assert points not in Store.waiting and guests in Store.waiting
    await asyncio.sleep(0.15)
    assert await Store(conn, POINTS).async_load() == NEW_POINTS
    assert await Store(conn, GUESTS).async_load() == {"tags": {"c": 3}}


async def test_replace_keeps_a_delayed_save_of_the_same_store_on_another_connection(conn, tmp_path) -> None:
    other = db.open_database(tmp_path / "other" / db.DATABASE_NAME)
    try:
        theirs = Store(other, POINTS)
        theirs.async_delay_save(lambda: OLD_POINTS, 30)
        stored.replace(conn, {POINTS: NEW_POINTS})
        assert theirs in Store.waiting
        assert theirs.flush() and await Store(other, POINTS).async_load() == OLD_POINTS
    finally:
        other.close()


async def test_a_delayed_save_that_starts_after_the_replace_writes_nothing(conn) -> None:
    points = Store(conn, POINTS)
    stored.replace(conn, {POINTS: NEW_POINTS})
    points.async_delay_save(lambda: OLD_POINTS, 0)
    assert stored.flush_all() == 1
    assert await Store(conn, POINTS).async_load() == NEW_POINTS


async def test_a_name_that_is_no_engine_store_is_refused_before_a_write(conn) -> None:
    await Store(conn, POINTS).async_save(OLD_POINTS)
    with pytest.raises(KeyError, match="padspan_ha.licence: no engine-owned store"):
        stored.replace(conn, {POINTS: NEW_POINTS, "padspan_ha.licence": {"key": "x"}})
    assert await Store(conn, POINTS).async_load() == OLD_POINTS
    assert not stored.is_replaced(conn, POINTS)


async def test_a_part_that_its_mapper_refuses_leaves_each_store_as_it_was_and_marks_none(conn) -> None:
    points = Store(conn, POINTS)
    await points.async_save(OLD_POINTS)
    with pytest.raises(importer.ImportError_):
        stored.replace(conn, {POINTS: NEW_POINTS, SETTINGS: ["no", "object"]})
    assert await Store(conn, POINTS).async_load() == OLD_POINTS
    assert not stored.is_replaced(conn, POINTS) and not stored.is_replaced(conn, SETTINGS)
    await points.async_save({"points": [], "model": {}})
    assert await Store(conn, POINTS).async_load() == {"points": [], "model": {}}


async def test_the_next_connection_to_the_database_has_no_mark_and_reads_the_new_content(conn, path) -> None:
    stored.replace(conn, {POINTS: NEW_POINTS})
    later = db.open_database(path)
    try:
        assert not stored.is_replaced(later, POINTS)
        store = Store(later, POINTS)
        assert await store.async_load() == NEW_POINTS
        await store.async_save(OLD_POINTS)
        assert await Store(later, POINTS).async_load() == OLD_POINTS
    finally:
        later.close()


async def test_a_second_replace_of_the_same_store_writes_again(conn) -> None:
    stored.replace(conn, {POINTS: OLD_POINTS})
    assert stored.replace(conn, {POINTS: NEW_POINTS}) == [POINTS]
    assert await Store(conn, POINTS).async_load() == NEW_POINTS
