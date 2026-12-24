# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The fixtures and helpers of the ported legacy cases of Live Aboard's three commands of the engine's side:
padspan_ha/house3d_edit and padspan_ha/house3d_clear (ws_house3d.py), and padspan_ha/house3d_import_preview
(ws_house3d_import.py). This module holds no test.

A legacy case made a stand-in for Home Assistant, wrote the 3D file as `.storage/padspan_ha.house3d`, called the
websocket handler with a connection, and counted the writes of its store. A ported case makes an engine on its own
database, seeds the store's rows, runs the command through `commands.run`, and reads the rows back. The helpers keep
the legacy helpers' names and answers: `_edit` gives the result, or `{"error": code, "message": sentence}`, as
`tests/test_house3d_edit.py::_edit` did, and `_clear` gives the result, or `{"error": code}`, as
`tests/test_house3d_pieces.py::_clear` did.

The engine holds no licence key. A legacy case gave the settings a key, and its port gives the engine the bridge's
answer for that key in the input `features` (`ANSWERS`). A legacy case with no key gives no answer.
"""
from __future__ import annotations

import copy
from types import SimpleNamespace
from typing import Any

import pytest

from padspan_engine import commands, licence
from padspan_engine.const import DATA_HOUSE3D, DATA_SETTINGS, DOMAIN, HOUSE3D_STORE_KEY
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.storage import db, stored

EDIT, CLEAR, PREVIEW = "padspan_ha/house3d_edit", "padspan_ha/house3d_clear", "padspan_ha/house3d_import_preview"
BACKUP_ID = "bk_0000000000000001"
PRO = {"tier": "pro", "addons": list(licence.ADDONS)}
# The bridge's answer for each kind of key of a legacy case. "free" is an install with no key: no answer.
ANSWERS: dict[str, dict | None] = {
    "pro": PRO,
    "free": None,
    "bright": {"tier": "bright", "addons": []},
    "maps": {"tier": "free", "addons": ["maps"]},
    "audio": {"tier": "free", "addons": ["audio"]},
    "vacuum": {"tier": "free", "addons": ["vacuum"]},
}


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _engine(database, tmp_path, answer: dict | None = PRO, on: bool = True, backup: messages.Result | None = None,
            **settings) -> Engine:
    """An engine with the Live Aboard switch as `on`, `settings` over that, the bridge's licence answer `answer`, and a
    bridge that gives `backup` for a request, or the id of a backup."""
    engine = Engine(database=database, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {DATA_SETTINGS: SimpleNamespace(data={"atlas_3d_enabled": on, **settings})}
    if answer is not None:
        licence.take_input(engine, answer)
    engine.bridge.handler = lambda kind, data: backup or messages.Result(ok=True, result=BACKUP_ID)
    return engine


def _tier(engine: Engine, who: str) -> None:
    """The bridge's answer for the legacy case's key `who` (ANSWERS), in place of the answer the engine had."""
    answer = ANSWERS[who]
    if answer is None:
        engine.data[DOMAIN].pop(licence.FEATURES, None)
    else:
        licence.take_input(engine, answer)


async def _seed(engine: Engine, data: Any, key: str = HOUSE3D_STORE_KEY) -> None:
    """The store `key` holds `data` exactly, as the legacy `_seed` wrote a store's file, and the next use reads it."""
    await stored.Store(engine.database, key).async_save(copy.deepcopy(data))
    engine.data.setdefault(DOMAIN, {}).pop(DATA_HOUSE3D, None)


async def _stored(engine: Engine, key: str = HOUSE3D_STORE_KEY) -> Any:
    """What the database holds for a store, or None for a store that was never written."""
    return await stored.Store(engine.database, key).async_load()


def _stamp(engine: Engine, key: str = HOUSE3D_STORE_KEY):
    """The time of the store's last write, or None for a store that was never written: each write stamps its row."""
    row = engine.database.execute("SELECT updated_at FROM json_rows WHERE name = ?", (key,)).fetchone()
    return row[0] if row else None


def _others(engine: Engine) -> dict:
    """Each row of each table of the database but the 3D file's: what a command of the 3D file must never change."""
    out = {}
    for (table,) in engine.database.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name").fetchall():
        if table.startswith("house3d_"):
            continue
        rows = engine.database.execute(f'SELECT * FROM "{table}"').fetchall()
        if table == "json_rows":
            rows = [row for row in rows if row[0] != HOUSE3D_STORE_KEY]
        out[table] = sorted(rows, key=repr)
    return out


def _saves(monkeypatch) -> list[str]:
    """The key of each store that `Store.async_save` writes from now on, in order: the legacy `disk.writes`."""
    keys: list[str] = []
    real = stored.Store.async_save

    async def _save(self, data):
        keys.append(self.key)
        return await real(self, data)

    monkeypatch.setattr(stored.Store, "async_save", _save)
    return keys


def _result(reply: messages.Reply):
    assert reply.ok, f"the command sent no result; error={reply.code}: {reply.error}"
    return reply.result


def _refused(reply: messages.Reply) -> tuple[str, str]:
    assert not reply.ok, f"the command sent a result: {reply.result}"
    return reply.code, reply.error


def _backups(engine: Engine) -> list[dict]:
    """The data of each request `auto_backup` that the engine sent the bridge, in order."""
    return [request.data for request in engine.bridge.asked if request.type == "auto_backup"]


async def _edit(engine: Engine, **sections) -> dict:
    """house3d_edit: its result, or {"error": code, "message": sentence}."""
    reply = await commands.run(engine, EDIT, sections)
    if not reply.ok:
        return {"error": reply.code, "message": reply.error}
    return reply.result


async def _clear(engine: Engine, **data) -> dict:
    """house3d_clear: its result, or {"error": code}."""
    reply = await commands.run(engine, CLEAR, data)
    if not reply.ok:
        return {"error": reply.code}
    return reply.result


def _store(engine: Engine):
    """The 3D file's store as the engine holds it in memory, or None when nothing loaded it."""
    return engine.data.get(DOMAIN, {}).get(DATA_HOUSE3D)
