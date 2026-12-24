# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard, the 3D house — build step 1: the switch and the empty store, through the commands of the engine's side.

The cases came from the legacy file tests/test_house3d_store.py, which called the websocket handlers of house3d_clear
and house3d_edit with a connection, a stand-in for Home Assistant's store, and a stand-in for the legacy `_auto_backup`.
Each case here keeps its legacy name, its docstring and each assertion that has an engine form: the command runs
through `commands.run`, the file is the store's rows, and the safety backup is the engine's request `auto_backup` to
the bridge.

What stays in the legacy file: the settings' own rules, the store's version in Home Assistant, the read house3d_get,
the backups, restores and factory resets of the bridge, the Bright import, the usage report, the registration, and the
form of a failed write that Home Assistant's store swallows (the engine's store raises when its transaction fails).
"""
from __future__ import annotations

import asyncio
import copy

import pytest

from padspan_engine import commands
from padspan_engine import house3d_store as H
from padspan_engine import ws_house3d as W
from padspan_engine.const import HOUSE3D_STORE_KEY
from padspan_engine.contract import messages
from padspan_engine.storage import stored
from tests.engine.house3d_commands import (CLEAR, EDIT, _backups, _engine, _result, _saves, _seed, _store, _stored,
                                           _tier, database)  # noqa: F401

_PIECE = {"id": "fur_1", "recipe": {"kind": "sofa", "width_m": 2.2}, "label": "Mum's old couch",
          "floor_id": "main", "x_m": 1.0, "y_m": 2.0}


# ═══ normally off: nothing loads, nothing writes ══════════════════════════════

async def test_clear_is_refused_while_off_and_touches_nothing(database, tmp_path, monkeypatch):
    engine = _engine(database, tmp_path, on=False)
    await _seed(engine, {**H.empty(), "pieces": {"fur_1": dict(_PIECE)}})
    writes = _saves(monkeypatch)
    reply = await commands.run(engine, CLEAR, {})
    assert reply.code == W.OFF_CODE
    assert _backups(engine) == [] and writes == []
    assert (await _stored(engine))["pieces"]["fur_1"]["label"] == "Mum's old couch"


async def test_clear_when_on_backs_up_first_then_empties(database, tmp_path, monkeypatch):
    engine = _engine(database, tmp_path)
    await _seed(engine, {**H.empty(), "pieces": {"fur_1": dict(_PIECE)}})
    events: list = []

    def _bk(kind, data):
        events.append(("backup", tuple(data["store_keys"])))
        return messages.Result(ok=True, result="bk_1")

    engine.bridge.handler = _bk
    real = stored.Store.async_save

    async def _save(self, data):
        events.append(("save", self.key))
        return await real(self, data)

    monkeypatch.setattr(stored.Store, "async_save", _save)
    assert _result(await commands.run(engine, CLEAR, {})) == {"cleared": True, "backup_id": "bk_1"}
    assert await _stored(engine) == H.empty()
    order = [ev for ev in events if ev[0] in ("backup", "save")]
    assert order[0] == ("backup", (HOUSE3D_STORE_KEY,)), "the backup is taken before anything is emptied"


@pytest.mark.parametrize("tier", ["free", "bright"])
async def test_below_pro_clear_is_as_if_off(database, tmp_path, monkeypatch, tier):
    before = {**H.empty(), "pieces": {"fur_1": dict(_PIECE)}}
    engine = _engine(database, tmp_path)
    _tier(engine, tier)
    await _seed(engine, copy.deepcopy(before))
    writes = _saves(monkeypatch)
    reply = await commands.run(engine, CLEAR, {})
    assert reply.code == W.OFF_CODE and reply.error == W.PRO_MESSAGE
    assert _backups(engine) == [] and writes == [] and await _stored(engine) == before


async def test_clear_leaves_a_newer_padspans_file_alone(database, tmp_path, monkeypatch):
    """After a downgrade: no backup and no write, so the newer version finds
    its file as it left it."""
    newer = {"schema": 2, "pieces": [{"id": "fur_1"}], "rooms3d": {"k": 1}}
    engine = _engine(database, tmp_path)
    await _seed(engine, copy.deepcopy(newer))
    writes = _saves(monkeypatch)
    reply = await commands.run(engine, CLEAR, {})
    assert reply.code == "house3d_newer"
    assert _backups(engine) == [] and writes == [] and await _stored(engine) == newer
    assert _store(engine).data == newer


@pytest.mark.parametrize("how", ["raised"])
async def test_a_clear_whose_write_fails_removes_nothing(database, tmp_path, monkeypatch, how):
    """A write that raises (SafeStore catches it), or one Home Assistant's
    Store swallows (it logs the error and returns normally; the old file
    stays): the answer is save_failed, and the file and the memory keep it all."""
    before = {**H.empty(), "pieces": {"fur_1": dict(_PIECE)}}
    engine = _engine(database, tmp_path)
    await _seed(engine, copy.deepcopy(before))

    async def _save(self, data):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(stored.Store, "async_save", _save)
    reply = await commands.run(engine, CLEAR, {})
    assert reply.code == "save_failed"
    assert await _stored(engine) == before
    assert _store(engine).data == before, "memory keeps it all too"


async def test_an_edit_never_lands_between_a_clears_backup_and_the_clear(database, tmp_path):
    """The edit waits for the clear: it is in the clear's backup, or saved
    after the clear, and never lost between the two."""
    engine = _engine(database, tmp_path)
    await _seed(engine, {**H.empty(), "lights": {"light.a": {"z_m": 1.0}}})
    store = await H.async_get_store(engine)
    taken = []

    async def _ask(request_type, data=None, timeout_s=None):
        taken.append(copy.deepcopy(store.data))
        await asyncio.sleep(0)       # a backup takes a while
        await asyncio.sleep(0)
        return messages.Result(ok=True, result="bk_1")

    engine.bridge.ask = _ask
    clear, edit = await asyncio.gather(commands.run(engine, CLEAR, {}),
                                       commands.run(engine, EDIT, {"lights": {"light.b": {"z_m": 2.0}}}))
    assert _result(clear)["cleared"] is True and edit.ok
    on_disk = await _stored(engine)
    assert "light.b" in on_disk["lights"] or any("light.b" in t["lights"] for t in taken), \
        "the edit is on disk or in the clear's backup"
    assert _store(engine).data == on_disk


async def test_clear_with_no_file_takes_no_backup_and_writes_nothing(database, tmp_path, monkeypatch):
    engine = _engine(database, tmp_path)
    writes = _saves(monkeypatch)
    assert _result(await commands.run(engine, CLEAR, {})) == {"cleared": True, "backup_id": None}
    assert _backups(engine) == [] and writes == [], "no empty safety backup, no new file"
    assert _store(engine).data == H.empty(), "the copy in memory is the empty house"
