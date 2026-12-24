# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard's 3D file on the engine's database (house3d_store.py, house3d_library.py).

The legacy tests of the store give it a stand-in for Home Assistant's Store, and most of them run through the
websocket handlers, which stay with the bridge. These cases use the real database: what one store saved, a second
store loads; the importer's rows load with the tolerant read; nothing loads the store at the engine's start; a read
that fails while the rows are there keeps nothing; a write that fails changes nothing; and the two restores keep what
the house shared to the library.
"""
from __future__ import annotations

import asyncio
import copy
import json
import sqlite3

import pytest

from padspan_engine import house3d_library, house3d_store as H, start
from padspan_engine import quiet_errors as Q
from padspan_engine.const import DATA_HOUSE3D, DATA_SETTINGS, DOMAIN, HOUSE3D_STORE_KEY
from padspan_engine.context import Engine
from padspan_engine.storage import db, importer, stored

_PIECE = {"id": "fur_00000001", "recipe": {"kind": "sofa", "params": {}, "colors": [], "width_m": 2.0, "depth_m": 0.9,
                                           "height_m": 0.8}, "label": "Example sofa", "floor_id": "main", "x_m": 1.0,
          "y_m": 2.0}
_SHARED = {"prefix": "abcdef", "submissions": {"sub_abcdef0000000001": {
    "owner_token": "example-owner-token", "library_id": "lib_000000000001"}}}


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    (tmp_path / "config" / ".storage").mkdir(parents=True)
    yield Engine(database=connection, data_dir=tmp_path / "data", config_dir=tmp_path / "config")
    stored.Store.waiting.clear()
    connection.close()


def _house(**sections) -> dict:
    return {**H.empty(), **copy.deepcopy(sections)}


async def _rows(engine: Engine):
    return await stored.Store(engine.database, HOUSE3D_STORE_KEY).async_load()


def _stamp(engine: Engine):
    return engine.database.execute("SELECT updated_at FROM json_rows WHERE name = ?", (HOUSE3D_STORE_KEY,)).fetchone()


async def test_a_save_survives_a_new_store_on_the_same_database(engine) -> None:
    first = H.House3dStore(engine)
    assert first._raw_store.key == HOUSE3D_STORE_KEY == "padspan_ha.house3d", "its own store, by its legacy name"
    assert await first.async_load() == H.empty()
    assert await H.async_file_exists(engine) is False, "a load reads; it writes nothing"
    new = _house(pieces={"fur_00000001": _PIECE}, lights={"light.example": {"z_m": 2.4}})
    assert await first.async_write(new) is True
    assert first.data == H.normalise(new)
    assert await H.async_file_exists(engine) is True
    again = H.House3dStore(engine)
    loaded = await again.async_load()
    assert loaded == H.normalise(new) and loaded["pieces"]["fur_00000001"]["label"] == "Example sofa"
    assert loaded["lights"] == {"light.example": {"z_m": 2.4}}


async def test_the_importers_rows_load_with_the_tolerant_read_and_a_load_writes_nothing(engine) -> None:
    """A legacy file from before the railings were choices: its stair on "auto" is stamped on read, its unknown key
    stays, and its broken section reads as empty. The rows stay as the importer wrote them."""
    stair = {"id": "fur_00000002", "recipe": {"kind": "stairs", "params": {"shape": "straight", "style": "closed",
                                                                            "rail": "auto"},
                                              "colors": [], "width_m": 1.0, "depth_m": 3.0, "height_m": 2.6},
             "floor_id": "main", "x_m": 0.0, "y_m": 0.0}
    legacy = {"schema": 1, "pieces": {"fur_00000001": _PIECE, "fur_00000002": stair}, "lights": [1, 2],
              "openings": {}, "devices": {}, "figures": {}, "library": {"terms_version": 1, **_SHARED},
              "from_a_newer_version": {"k": 1}}
    path = engine.config_dir / ".storage" / HOUSE3D_STORE_KEY
    path.write_text(json.dumps({"version": 1, "minor_version": 1, "key": HOUSE3D_STORE_KEY, "data": legacy}),
                    encoding="utf-8")
    outcome = importer.import_store(engine.database, path, importer.mappers()[HOUSE3D_STORE_KEY])
    assert outcome.action == importer.IMPORTED
    stamp = _stamp(engine)
    assert await H.async_file_exists(engine) is True
    data = (await H.async_get_store(engine)).data
    assert data["pieces"]["fur_00000001"] == _PIECE and data["from_a_newer_version"] == {"k": 1}
    assert data["library"]["submissions"] == _SHARED["submissions"]
    assert data["lights"] == {}, "a broken section reads as empty"
    assert data["rails_chosen"] is False, "a file from before the railings were choices"
    params = data["pieces"]["fur_00000002"]["recipe"]["params"]
    assert (params["rail"], params["rail_style"]) == ("both", "single_bar"), "the rail that auto drew"
    assert _stamp(engine) == stamp and (await _rows(engine))["lights"] == [1, 2], "a load never writes"


async def test_the_engines_start_does_not_load_it_and_the_first_use_loads_it_once(engine, monkeypatch) -> None:
    await start.start(engine)
    assert DATA_HOUSE3D not in engine.data[DOMAIN], "the start does not load it"
    assert await _rows(engine) is None
    loads = []
    real = H.House3dStore.async_load

    async def _counted(self):
        loads.append(self)
        await asyncio.sleep(0)
        return await real(self)

    monkeypatch.setattr(H.House3dStore, "async_load", _counted)
    one, two = await asyncio.gather(H.async_get_store(engine), H.async_get_store(engine))
    assert one is two is engine.data[DOMAIN][DATA_HOUSE3D] and len(loads) == 1, "one first load at a time"
    assert await H.async_get_store(engine) is one and len(loads) == 1
    assert await _rows(engine) is None, "loading never writes"


async def test_a_read_that_fails_while_the_rows_are_there_keeps_nothing(engine, monkeypatch) -> None:
    await stored.Store(engine.database, HOUSE3D_STORE_KEY).async_save(_house(pieces={"fur_00000001": _PIECE}))
    real = stored.Store.async_load

    async def _fails(self):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(stored.Store, "async_load", _fails)
    with pytest.raises(H.ReadFailed):
        await H.async_get_store(engine)
    assert DATA_HOUSE3D not in engine.data[DOMAIN], "nothing kept"
    monkeypatch.setattr(stored.Store, "async_load", real)
    assert (await H.async_get_store(engine)).data["pieces"]["fur_00000001"]["label"] == "Example sofa"


async def test_a_read_that_fails_with_no_rows_is_the_empty_house(engine, monkeypatch) -> None:
    async def _fails(self):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(stored.Store, "async_load", _fails)
    assert (await H.async_get_store(engine)).data == H.empty()


async def test_an_unanswerable_check_of_the_rows_counts_as_yes(tmp_path) -> None:
    connection = db.open_database(tmp_path / db.DATABASE_NAME)
    connection.close()
    engine = Engine(database=connection, data_dir=tmp_path)
    assert await H.async_file_exists(engine) is True
    assert Q.COUNTS["house3d_store:file_exists"] == 1


async def test_a_write_that_fails_changes_neither_the_rows_nor_the_memory(engine, monkeypatch) -> None:
    store = await H.async_get_store(engine)
    before = _house(pieces={"fur_00000001": _PIECE})
    assert await store.async_write(before) is True

    async def _fails(self, data):
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(stored.Store, "async_save", _fails)
    assert await store.async_write(H.empty()) is False
    assert store.data == H.normalise(before), "memory keeps what the rows hold"
    assert (await _rows(engine))["pieces"] == {"fur_00000001": _PIECE}


async def test_a_newer_padspans_file_is_read_and_kept_whole(engine) -> None:
    newer = {"schema": 7, "pieces": [{"id": "fur_00000001"}], "rooms3d": {"k": 1}}
    await stored.Store(engine.database, HOUSE3D_STORE_KEY).async_save(newer)
    store = await H.async_get_store(engine)
    assert store.data == newer and H.writable(store.data) is False
    with pytest.raises(H.NewerFile):
        H.apply_edit(store.data, {"lights": {"light.example": {"z_m": 1.0}}})


async def test_the_switch_reads_the_engines_settings(engine) -> None:
    assert H.enabled(engine) is False

    class _Settings:
        data = {"atlas_3d_enabled": True}

    engine.data.setdefault(DOMAIN, {})[DATA_SETTINGS] = _Settings()
    assert H.enabled(engine) is True


async def test_restoring_there_was_no_file_takes_the_rows_and_the_cached_store_away(engine) -> None:
    await stored.Store(engine.database, HOUSE3D_STORE_KEY).async_save(_house(pieces={"fur_00000009": _PIECE}))
    await H.async_get_store(engine)
    await H.async_restore_absent(engine)
    assert await _rows(engine) is None and await H.async_file_exists(engine) is False
    assert DATA_HOUSE3D not in engine.data[DOMAIN]
    assert (await H.async_get_store(engine)).data == H.empty()


async def test_restoring_there_was_no_file_keeps_what_this_house_shared(engine) -> None:
    await stored.Store(engine.database, HOUSE3D_STORE_KEY).async_save(
        _house(pieces={"fur_00000009": _PIECE}, library={"terms_version": 1, **_SHARED}))
    await H.async_restore_absent(engine)
    kept = await _rows(engine)
    assert kept["pieces"] == {} and kept["library"]["submissions"] == _SHARED["submissions"]
    assert kept["library"]["prefix"] == "abcdef" and kept["library"]["pending_shares"] == []


async def test_a_restore_keeps_the_furniture_for_a_backup_with_none_and_the_live_shares(engine) -> None:
    await stored.Store(engine.database, HOUSE3D_STORE_KEY).async_save(
        _house(pieces={"fur_00000001": _PIECE}, library=copy.deepcopy(_SHARED)))
    older = {"schema": 1, "pieces": {}, "lights": {"light.example": {"z_m": 1.0}},
             "library": {"prefix": "abcdef", "submissions": {"sub_abcdef00000000ff": {"owner_token": "ff"}}}}
    out = await H.async_restore_data(engine, older)
    assert out["pieces"] == {"fur_00000001": _PIECE}, "a backup with no furniture keeps the furniture there is now"
    assert out["lights"] == {"light.example": {"z_m": 1.0}}
    assert out["library"]["submissions"] == _SHARED["submissions"], "the live shares win"
    exact = await H.async_restore_data(engine, older, exact=True)
    assert exact["pieces"] == {}, "a net taken just before pieces were added means there were none"
    with_pieces = {**older, "pieces": {"fur_00000002": dict(_PIECE, id="fur_00000002")}}
    assert list((await H.async_restore_data(engine, with_pieces))["pieces"]) == ["fur_00000002"]
    newer = {"schema": 7, "pieces": {}}
    assert await H.async_restore_data(engine, newer) is newer, "a newer PadSpan's backup is restored as it is"


def test_carried_over_keeps_the_live_shares_and_leaves_a_newer_file_alone() -> None:
    into = {"schema": 1, "pieces": {}, "library": {"terms_version": 1, "pending_shares": [{"submission_id": "x"}]}}
    out = house3d_library.carried_over({"library": copy.deepcopy(_SHARED)}, into)
    assert out["library"] == {"terms_version": 1, **_SHARED, "pending_shares": []}
    assert house3d_library.carried_over({"library": {}}, into) is into, "nothing shared: nothing changes"
    newer = {"schema": 7, "library": {}}
    assert house3d_library.carried_over({"library": copy.deepcopy(_SHARED)}, newer) is newer
