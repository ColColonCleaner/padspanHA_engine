# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A label that is only a Bluetooth address is never saved. Both label stores
skip such a save with no error and no change, so a label the device already
holds stays."""

from __future__ import annotations
from unittest.mock import AsyncMock, MagicMock

import pytest
from padspan_engine.object_store import ObjectStore, is_address_label

ADDR = "D0:B4:5A:5A:5A:1A"


def _object_store() -> ObjectStore:
    store = ObjectStore.__new__(ObjectStore)
    store.engine = MagicMock()
    store._store = AsyncMock()
    store._store.async_save = AsyncMock()
    store._data = {}
    return store


def test_is_address_label():
    for text in (ADDR, ADDR.lower(), ADDR.replace(":", "-"), f"  {ADDR} "):
        assert is_address_label(text), text
    for text in ("Climate - AC Condenser", "", None, "F0:D5:7D:76:56", f"{ADDR} kitchen"):
        assert not is_address_label(text), text


@pytest.mark.asyncio
async def test_the_object_store_skips_an_address_label():
    store = _object_store()
    await store.async_set(ADDR, ADDR)
    assert store.get(ADDR) is None
    store._store.async_save.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_object_store_keeps_the_old_label_on_an_address_save():
    store = _object_store()
    await store.async_set(ADDR, "Freezer meter")
    await store.async_set(ADDR, ADDR.lower())
    assert store.get_label(ADDR) == "Freezer meter"


@pytest.mark.asyncio
async def test_the_object_store_saves_a_name():
    store = _object_store()
    await store.async_set(ADDR, "Climate - AC Condenser")
    assert store.get_label(ADDR) == "Climate - AC Condenser"
