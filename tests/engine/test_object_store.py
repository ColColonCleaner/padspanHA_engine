"""Unit tests for padspan_engine.object_store.

The first cases are the legacy suite's, on a store with a stand-in for its
place in the database. The last cases use the engine's database.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from padspan_engine.context import Engine
from padspan_engine.object_store import ObjectStore, is_address_label, is_generic_beacon_label
from padspan_engine.storage import db


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_store() -> ObjectStore:
    """Create an ObjectStore backed by mocks."""
    store = ObjectStore.__new__(ObjectStore)
    store.engine = MagicMock()
    store._store = AsyncMock()
    store._store.async_load = AsyncMock(return_value=None)
    store._store.async_save = AsyncMock()
    store._data = {}
    return store


# ---------------------------------------------------------------------------
# Tests: set / get / delete lifecycle
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_set_and_get_label() -> None:
    """Setting a label stores it, and get returns it."""
    store = _make_store()
    await store.async_set("aa:bb:cc:dd:ee:ff", "Front Door Beacon")

    entry = store.get("AA:BB:CC:DD:EE:FF")
    assert entry is not None
    assert entry["label"] == "Front Door Beacon"
    assert "tagged_at" in entry


@pytest.mark.asyncio
async def test_mac_normalised_to_uppercase() -> None:
    """MAC addresses are stored and looked up in uppercase."""
    store = _make_store()
    await store.async_set("ab:cd:ef:01:23:45", "Tag1")

    # Look up with lowercase -- get() also uppercases
    assert store.get("ab:cd:ef:01:23:45") is not None
    # Internal storage uses uppercase key
    assert "AB:CD:EF:01:23:45" in store._data


@pytest.mark.asyncio
async def test_delete_label() -> None:
    """Deleting a label removes it from the store."""
    store = _make_store()
    await store.async_set("11:22:33:44:55:66", "OldTag")
    await store.async_delete("11:22:33:44:55:66")
    assert store.get("11:22:33:44:55:66") is None


@pytest.mark.asyncio
async def test_delete_nonexistent_is_noop() -> None:
    """Deleting a MAC that was never set does not raise."""
    store = _make_store()
    await store.async_delete("FF:FF:FF:FF:FF:FF")  # should not raise


@pytest.mark.asyncio
async def test_all_returns_copy() -> None:
    """all() returns all entries and does not expose the internal dict."""
    store = _make_store()
    await store.async_set("aa:aa:aa:aa:aa:aa", "A")
    await store.async_set("bb:bb:bb:bb:bb:bb", "B")

    result = store.all()
    assert len(result) == 2
    assert "AA:AA:AA:AA:AA:AA" in result
    assert "BB:BB:BB:BB:BB:BB" in result

    # Mutating the returned dict should not affect the store
    result.pop("AA:AA:AA:AA:AA:AA")
    assert store.get("AA:AA:AA:AA:AA:AA") is not None


@pytest.mark.asyncio
async def test_get_missing_returns_none() -> None:
    """get() for an unknown MAC returns None."""
    store = _make_store()
    assert store.get("00:00:00:00:00:00") is None


# ---------------------------------------------------------------------------
# Tests: label string edge cases
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_empty_label() -> None:
    """An empty string label is accepted (the UI might allow clearing)."""
    store = _make_store()
    await store.async_set("CC:CC:CC:CC:CC:CC", "")
    entry = store.get("CC:CC:CC:CC:CC:CC")
    assert entry is not None
    assert entry["label"] == ""


@pytest.mark.asyncio
async def test_long_label_stored_as_is() -> None:
    """ObjectStore does not truncate labels itself (UI may do so)."""
    store = _make_store()
    long_label = "Z" * 5000
    await store.async_set("DD:DD:DD:DD:DD:DD", long_label)
    entry = store.get("DD:DD:DD:DD:DD:DD")
    assert entry is not None
    assert entry["label"] == long_label


@pytest.mark.asyncio
async def test_overwrite_label() -> None:
    """Setting a label twice overwrites the first."""
    store = _make_store()
    await store.async_set("EE:EE:EE:EE:EE:EE", "First")
    await store.async_set("EE:EE:EE:EE:EE:EE", "Second")
    entry = store.get("EE:EE:EE:EE:EE:EE")
    assert entry is not None
    assert entry["label"] == "Second"


# ---------------------------------------------------------------------------
# Tests: async_load
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_async_load_with_existing_data() -> None:
    """async_load populates _data from the underlying store."""
    store = _make_store()
    store._store.async_load = AsyncMock(
        return_value={"AA:BB:CC:DD:EE:FF": {"label": "Saved", "tagged_at": "2026-01-01T00:00:00"}}
    )
    await store.async_load()
    assert store.get("AA:BB:CC:DD:EE:FF") is not None
    assert store.get("AA:BB:CC:DD:EE:FF")["label"] == "Saved"


@pytest.mark.asyncio
async def test_async_load_with_none() -> None:
    """async_load starts with empty dict when store returns None."""
    store = _make_store()
    store._store.async_load = AsyncMock(return_value=None)
    await store.async_load()
    assert store.all() == {}


# ---------------------------------------------------------------------------
# Tests: the engine's database behind the store
# ---------------------------------------------------------------------------


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield Engine(database=connection, data_dir=tmp_path / "data")
    connection.close()


@pytest.mark.asyncio
async def test_a_label_is_in_the_database_after_its_save_and_a_new_store_loads_it(engine) -> None:
    store = ObjectStore(engine)
    await store.async_load()
    assert store.all() == {}
    await store.async_set("02:00:00:5a:5a:01", "Example Keys")
    again = ObjectStore(engine)
    await again.async_load()
    assert again.get_label("02:00:00:5A:5A:01") == "Example Keys"
    assert again.get("02:00:00:5A:5A:01")["tagged_at"].endswith("+00:00")
    assert engine.database.execute("SELECT key, label FROM objects").fetchall() == [("02:00:00:5A:5A:01", "Example Keys")]


@pytest.mark.asyncio
async def test_a_deleted_label_leaves_the_database_too(engine) -> None:
    store = ObjectStore(engine)
    await store.async_set("02:00:00:5A:5A:01", "Example Keys")
    await store.async_set("02:00:00:5A:5A:02", "Example Wallet")
    await store.async_delete("02:00:00:5A:5A:01")
    again = ObjectStore(engine)
    await again.async_load()
    assert sorted(again.all()) == ["02:00:00:5A:5A:02"]


@pytest.mark.asyncio
async def test_a_label_that_is_only_an_address_is_not_saved_and_the_old_label_stays(engine) -> None:
    store = ObjectStore(engine)
    await store.async_set("02:00:00:5A:5A:01", "Example Keys")
    await store.async_set("02:00:00:5A:5A:01", "02:00:00:5A:5A:01")
    assert store.get_label("02:00:00:5A:5A:01") == "Example Keys"


@pytest.mark.asyncio
async def test_stored_data_of_the_wrong_kind_starts_the_store_empty(engine) -> None:
    with engine.database:
        engine.database.execute("INSERT INTO json_rows (name, data, updated_at) VALUES (?, ?, 0)",
                                ("padspan_ha.objects", '{"rest": ["a list"], "collections": {}, "order": []}'))
    store = ObjectStore(engine)
    await store.async_load()
    assert store.all() == {}


def test_a_label_that_names_nothing_is_told_apart() -> None:
    assert is_address_label(" 02:00:00:5A:5A:01 ") and not is_address_label("Example Keys")
    assert is_generic_beacon_label("iBeacon 5e5e5e5e") and not is_generic_beacon_label("iBeacon Front Door")
