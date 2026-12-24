# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The maps store on the engine's database, with its pictures in Home Assistant's config folder (maps_store.py).

The legacy tests of the store give it a stand-in for its store. These cases use the real database: what one store
saved, a second store loads. They also hold where the pictures are: in `<config>/padspan_ha/maps`, where they were, or
under the engine's data folder when the engine has no config folder.
"""
from __future__ import annotations

import base64
import struct
import zlib
from pathlib import Path

import pytest

from padspan_engine.const import MAPS_DIR, MAPS_STORE_KEY
from padspan_engine.context import Engine
from padspan_engine.maps_store import MapsStore, legacy_maps_dir_for, maps_dir_for
from padspan_engine.storage import db, stored


def _png(width: int = 2, height: int = 2) -> str:
    """A whole PNG picture of one grey level, as base64."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    rows = b"".join(b"\x00" + b"\x80" * width for _ in range(height))
    picture = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    return base64.b64encode(picture).decode()


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield Engine(database=connection, data_dir=tmp_path / "data", config_dir=tmp_path / "config")
    stored.Store.waiting.clear()
    connection.close()


async def _rows(engine: Engine) -> object:
    return await stored.Store(engine.database, MAPS_STORE_KEY).async_load()


async def test_the_pictures_are_in_the_config_folder_and_a_second_store_loads_the_map_from_the_database(engine, tmp_path) -> None:
    assert maps_dir_for(engine) == tmp_path / "config" / Path(MAPS_DIR)
    maps = MapsStore(engine)
    await maps.async_setup()
    info = await maps.async_add_map(name="Example floor", filename="example.png", mime="image/png", width=2, height=2,
                                    png_base64=_png())
    picture = tmp_path / "config" / Path(MAPS_DIR) / info["image"]["filename"]
    assert picture.is_file()

    again = MapsStore(engine)
    await again.async_setup()
    (loaded,) = again.list_maps()
    assert (loaded["id"], loaded["name"], loaded["image"]["filename"]) == (info["id"], "Example floor", info["image"]["filename"])
    assert again.image_file(loaded["image"]["filename"], must_exist=True) == picture.resolve()
    # A delete removes the record from the database and the picture from the folder.
    await again.async_delete_map(info["id"])
    assert not picture.exists() and (await _rows(engine))["maps"] == []


async def test_a_setup_saves_once_and_a_later_setup_with_no_change_writes_nothing(engine) -> None:
    first = MapsStore(engine)
    await first.async_setup()
    assert await _rows(engine) == {"maps": []}
    stamp = engine.database.execute("SELECT updated_at FROM json_rows WHERE name = ?", (MAPS_STORE_KEY,)).fetchone()
    for _ in range(3):
        again = MapsStore(engine)
        await again.async_setup()
    assert engine.database.execute("SELECT updated_at FROM json_rows WHERE name = ?", (MAPS_STORE_KEY,)).fetchone() == stamp


async def test_an_engine_with_no_config_folder_keeps_the_pictures_under_its_data_folder(tmp_path) -> None:
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    try:
        engine = Engine(database=connection, data_dir=tmp_path / "data")
        assert maps_dir_for(engine) == tmp_path / "data" / Path(MAPS_DIR)
        maps = MapsStore(engine)
        await maps.async_setup()
        info = await maps.async_add_map(name="Example floor", filename="example.png", mime="image/png", width=2, height=2,
                                        png_base64=_png())
        assert (tmp_path / "data" / Path(MAPS_DIR) / info["image"]["filename"]).is_file()
        assert (maps.legacy_moved, maps.legacy_left) == (0, 0)
    finally:
        stored.Store.waiting.clear()
        connection.close()


async def test_a_picture_in_the_public_folder_moves_to_the_private_one_at_the_setup(engine, tmp_path) -> None:
    """Up to an old release the pictures were under `www/`, which Home Assistant serves with no login."""
    public = legacy_maps_dir_for(engine)
    assert public == tmp_path / "config" / "www" / Path(MAPS_DIR)
    public.mkdir(parents=True)
    (public / "old.png").write_bytes(b"an example picture")
    (public / "notes.txt").write_text("no picture", encoding="utf-8")
    maps = MapsStore(engine)
    await maps.async_setup()
    assert (maps.legacy_moved, maps.legacy_left) == (1, 0)
    assert (maps_dir_for(engine) / "old.png").read_bytes() == b"an example picture"
    assert not (public / "old.png").exists() and (public / "notes.txt").exists()
