# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The two commands that write Live Aboard's file, of the engine's side (ws_house3d.py).

The legacy suite calls the websocket handlers of house3d_edit and house3d_clear from about 30 test files, with a
connection and a stand-in for Home Assistant's store. Those cases wait in their legacy files for their port. The
cases here hold each rule of the two handlers themselves on the engine's database: the switch, the gate of PadSpan Pro
and of the add-on maps, a file that cannot be read, a newer PadSpan's file, a bad edit, a write that fails, the safety
backup before a removal, and what a removal keeps. A legacy case gave the settings a licence key. The engine holds no
key, so a case here gives the engine the bridge's answer in the input `features`.
"""
from __future__ import annotations

import copy
import sqlite3
from types import SimpleNamespace

import pytest

from padspan_engine import commands, licence
from padspan_engine import house3d_store as H
from padspan_engine import ws_house3d as W
from padspan_engine.const import DATA_FABRIC, DATA_HOUSE3D, DATA_SETTINGS, DOMAIN, HOUSE3D_STORE_KEY
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.storage import db, stored

EDIT, CLEAR = "padspan_ha/house3d_edit", "padspan_ha/house3d_clear"
_WIN = {"kind": "window", "floor_id": "main", "a_m": [2.1, -9.23], "b_m": [3.3, -9.23], "sill_m": 0.9, "head_m": 2.1}
_SOFA = {"id": "fur_1a2b3c4d", "recipe": {"kind": "sofa", "params": {"seats": 3, "arms": "slim", "legs": "tapered"},
                                          "colors": ["#5b6b7a", "#c8b89a"],
                                          "width_m": 2.2, "depth_m": 0.9, "height_m": 0.8},
         "origin": "build", "label": "", "library_id": None, "submission_id": None,
         "floor_id": "main", "x_m": 3.412, "y_m": 1.25, "z_m": 0.0, "rotation": 90.0,
         "entity_id": None, "entity_reg_id": None}
_SHARED = {"prefix": "abcdef", "submissions": {"sub_abcdef0000000001": {
    "owner_token": "example-owner-token", "library_id": "lib_000000000001"}}}
PRO = {"tier": "pro", "addons": list(licence.ADDONS)}
MAPS = {"tier": "free", "addons": ["maps"]}


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _engine(database, tmp_path, answer: dict | None = PRO, on: bool = True, backup: messages.Result | None = None) -> Engine:
    """An engine with the Live Aboard switch as `on`, the bridge's licence answer `answer`, and a bridge that gives
    `backup` for a request, or the id of a backup."""
    engine = Engine(database=database, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {DATA_SETTINGS: SimpleNamespace(data={"atlas_3d_enabled": on})}
    if answer is not None:
        licence.take_input(engine, answer)
    engine.bridge.handler = lambda kind, data: backup or messages.Result(ok=True, result="bk_0000000000000001")
    return engine


async def _seed(engine: Engine, **sections) -> None:
    await stored.Store(engine.database, HOUSE3D_STORE_KEY).async_save({**H.empty(), **copy.deepcopy(sections)})
    engine.data[DOMAIN].pop(DATA_HOUSE3D, None)


async def _stored(engine: Engine):
    """What the database holds for the 3D file, or None for a file that was never written."""
    return await stored.Store(engine.database, HOUSE3D_STORE_KEY).async_load()


def _result(reply: messages.Reply):
    assert reply.ok, f"the command sent no result; error={reply.code}: {reply.error}"
    return reply.result


def _refused(reply: messages.Reply) -> tuple[str, str]:
    assert not reply.ok, f"the command sent a result: {reply.result}"
    return reply.code, reply.error


def _backups(engine: Engine) -> list[dict]:
    return [request.data for request in engine.bridge.asked if request.type == "auto_backup"]


# ═══ the switch and the gates ═════════════════════════════════════════════════

async def test_refused_while_off_and_nothing_is_read_or_written(database, tmp_path) -> None:
    engine = _engine(database, tmp_path, on=False)
    for name, data in ((EDIT, {"openings": {"win_5e6f7a8b": _WIN}}), (CLEAR, {}), (CLEAR, {"only": "pieces"})):
        assert _refused(await commands.run(engine, name, data)) == (W.OFF_CODE, W.OFF_MESSAGE)
    assert await _stored(engine) is None and DATA_HOUSE3D not in engine.data[DOMAIN], "the store is not even loaded"
    assert _backups(engine) == []


@pytest.mark.parametrize("answer", [None, {"tier": "free", "addons": []}, {"tier": "bright", "addons": ["audio"]}])
async def test_below_pro_it_is_as_if_off_whatever_the_switch_says(database, tmp_path, answer) -> None:
    engine = _engine(database, tmp_path, answer=answer)
    for name, data in ((EDIT, {"openings": {"win_5e6f7a8b": _WIN}}), (CLEAR, {}), (CLEAR, {"only": "pieces"})):
        assert _refused(await commands.run(engine, name, data)) == (W.OFF_CODE, W.PRO_MESSAGE)
    assert await _stored(engine) is None


async def test_the_addon_maps_without_pro_saves_its_own_work_alone(database, tmp_path) -> None:
    """Advanced map creation saves what a scan's import and a photo read bring: openings, and pieces and figures
    with the origin `import` or `photo`. Each other part of the 3D house is PadSpan Pro's."""
    engine = _engine(database, tmp_path, answer=MAPS)
    scanned = {**_SOFA, "origin": "import"}
    out = _result(await commands.run(engine, EDIT, {"openings": {"win_5e6f7a8b": _WIN}, "pieces": {"fur_1a2b3c4d": scanned}}))
    assert list(out["data"]["openings"]) == ["win_5e6f7a8b"] and out["data"]["pieces"]["fur_1a2b3c4d"]["origin"] == "import"
    built = {**_SOFA, "id": "fur_00000002"}
    for data in ({"lights": {"light.den": {"z_m": 2.0}}},                       # a section that is not the add-on's
                 {"pieces": {"fur_00000002": built}},                           # a piece that a person built
                 {"openings": {"win_5e6f7a8b": _WIN}, "rails_chosen": True},    # the add-on's work with another key
                 {"heights_set": ["light.den"]}):
        assert _refused(await commands.run(engine, EDIT, data)) == (W.OFF_CODE, W.PRO_MESSAGE), data
    # A piece that Pro built stays Pro's: the add-on can neither change it nor remove it.
    await _seed(engine, pieces={"fur_00000002": built, "fur_1a2b3c4d": scanned})
    assert _refused(await commands.run(engine, EDIT, {"pieces": {"fur_00000002": None}}))[1] == W.PRO_MESSAGE
    assert _refused(await commands.run(engine, EDIT, {"pieces": {"fur_00000002": {**built, "origin": "import"}}}))[1] == W.PRO_MESSAGE
    out = _result(await commands.run(engine, EDIT, {"pieces": {"fur_1a2b3c4d": None}}))
    assert list(out["data"]["pieces"]) == ["fur_00000002"], "the scan's own piece goes"
    # The whole house is Pro's to remove. The furniture is the add-on's too, because a scan's import made some of it.
    assert _refused(await commands.run(engine, CLEAR, {})) == (W.OFF_CODE, W.PRO_MESSAGE)
    assert _result(await commands.run(engine, CLEAR, {"only": "pieces"}))["cleared"] is True


# ═══ the edit ═════════════════════════════════════════════════════════════════

async def test_the_first_save_creates_the_file_and_the_answer_holds_the_file_and_its_counts(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    assert await _stored(engine) is None
    out = _result(await commands.run(engine, EDIT, {"openings": {"win_5e6f7a8b": _WIN}, "lights": {"light.den": {"z_m": 2.0}},
                                                   "pieces": {"fur_1a2b3c4d": _SOFA}}))
    store = engine.data[DOMAIN][DATA_HOUSE3D]
    assert out == {"data": store.data, "counts": store.counts()}
    assert out["data"]["lights"] == {"light.den": {"z_m": 2.0}} and out["counts"]["pieces"] == 1
    saved = await _stored(engine)
    assert saved["pieces"]["fur_1a2b3c4d"]["recipe"]["kind"] == "sofa" and list(saved["openings"]) == ["win_5e6f7a8b"]
    # An entry of None removes, and each other entry stays.
    out = _result(await commands.run(engine, EDIT, {"lights": {"light.den": None}}))
    assert out["data"]["lights"] == {} and list(out["data"]["pieces"]) == ["fur_1a2b3c4d"]


async def test_the_answer_never_holds_an_owner_token(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    await _seed(engine, library={"terms_version": 1, **_SHARED})
    out = _result(await commands.run(engine, EDIT, {"lights": {"light.den": {"z_m": 2.0}}}))
    assert "example-owner-token" not in repr(out)
    assert out["data"]["library"]["submissions"] == {"sub_abcdef0000000001": {"library_id": "lib_000000000001"}}
    assert (await _stored(engine))["library"]["submissions"] == _SHARED["submissions"], "the token stays in the file"


async def test_a_bad_edit_is_refused_with_the_stores_sentence_and_nothing_is_written(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    bad = {"openings": {"win_5e6f7a8b": {**_WIN, "kind": "portal"}}, "lights": {"light.den": {"z_m": 2.0}}}
    code, message = _refused(await commands.run(engine, EDIT, bad))
    with pytest.raises(H.EditError) as caught:
        H.apply_edit(H.empty(), bad)
    assert (code, message) == ("invalid", str(caught.value)) and message
    assert await _stored(engine) is None, "one bad entry, and nothing of the edit is written"


async def test_a_failed_write_changes_nothing(database, tmp_path, monkeypatch) -> None:
    engine = _engine(database, tmp_path)
    await _seed(engine, lights={"light.kitchen": {"z_m": 1.5}})
    before = await _stored(engine)

    async def _fails(self, data):
        raise sqlite3.OperationalError("database or disk is full")

    with monkeypatch.context() as patch:
        patch.setattr(stored.Store, "async_save", _fails)
        assert _refused(await commands.run(engine, EDIT, {"lights": {"light.den": {"z_m": 2.0}}})) == (
            "save_failed", "Could not save Live Aboard. Nothing was changed.")
    assert await _stored(engine) == before
    assert engine.data[DOMAIN][DATA_HOUSE3D].data["lights"] == {"light.kitchen": {"z_m": 1.5}}, "memory unchanged"
    # The removal's write fails the same way, after its safety backup, which is kept.
    await _seed(engine, pieces={"fur_1a2b3c4d": _SOFA})
    before = await _stored(engine)
    with monkeypatch.context() as patch:
        patch.setattr(stored.Store, "async_save", _fails)
        assert _refused(await commands.run(engine, CLEAR, {})) == (
            "save_failed", "Could not empty Live Aboard's file. Nothing was removed; the safety backup is kept.")
    assert len(_backups(engine)) == 1 and await _stored(engine) == before


async def test_a_newer_padspans_file_is_kept_whole_and_never_written(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    newer = {"schema": 7, "pieces": [{"id": "fur_00000001"}], "rooms3d": {"k": 1}}
    await stored.Store(engine.database, HOUSE3D_STORE_KEY).async_save(newer)
    code, message = _refused(await commands.run(engine, EDIT, {"lights": {"light.den": {"z_m": 2.0}}}))
    assert (code, message) == (W.NEWER_CODE, H.NEWER_MESSAGE)
    for data in ({}, {"only": "pieces"}):
        assert _refused(await commands.run(engine, CLEAR, data)) == (W.NEWER_CODE, H.NEWER_MESSAGE)
    assert await _stored(engine) == newer and _backups(engine) == []


async def test_a_file_that_cannot_be_read_is_never_written_over(database, tmp_path, monkeypatch) -> None:
    engine = _engine(database, tmp_path)
    await _seed(engine, pieces={"fur_1a2b3c4d": _SOFA})
    before = await _stored(engine)
    real = stored.Store.async_load

    async def _fails(self):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(stored.Store, "async_load", _fails)
    for name, data in ((EDIT, {"lights": {"light.den": {"z_m": 2.0}}}), (CLEAR, {}), (CLEAR, {"only": "pieces"})):
        assert _refused(await commands.run(engine, name, data)) == (W.READ_CODE, W.READ_MESSAGE)
    monkeypatch.setattr(stored.Store, "async_load", real)
    assert await _stored(engine) == before and _backups(engine) == []
    # A read that succeeds ends the refusal.
    assert _result(await commands.run(engine, EDIT, {"lights": {"light.den": {"z_m": 2.0}}}))["counts"]["pieces"] == 1


async def test_a_save_that_writes_a_height_takes_its_device_off_the_fabric_stores_list(database, tmp_path) -> None:
    """heights_set names the devices whose height the Save wrote into the 3D file. Each one that the fabric store
    lists as out of date leaves that list, in one fabric write, and the answer holds the list as it is then."""
    engine = _engine(database, tmp_path)
    gone, writes = ["light.den", "light.hall"], []

    async def _update(**kw):
        writes.append(kw)
        for eid in kw["file_heights_set"]:
            gone.remove(eid)

    engine.data[DOMAIN][DATA_FABRIC] = SimpleNamespace(light_heights_gone=lambda: list(gone), async_spatial_update=_update)
    out = _result(await commands.run(engine, EDIT, {"lights": {"light.den": {"z_m": 2.0}}, "heights_set": ["light.den", "light.porch"]}))
    assert out["light_heights_gone"] == ["light.hall"]
    assert writes == [{"file_heights_set": ["light.den"], "op": "house3d_heights"}]
    # A device that is not on the list makes no fabric write, and a Save with no heights_set has no such key.
    out = _result(await commands.run(engine, EDIT, {"lights": {"light.porch": {"z_m": 1.0}}, "heights_set": ["light.porch"]}))
    assert out["light_heights_gone"] == ["light.hall"] and len(writes) == 1
    assert "light_heights_gone" not in _result(await commands.run(engine, EDIT, {"lights": {"light.den": None}}))
    # With no fabric store the list is empty.
    del engine.data[DOMAIN][DATA_FABRIC]
    out = _result(await commands.run(engine, EDIT, {"lights": {"light.den": {"z_m": 2.0}}, "heights_set": ["light.den"]}))
    assert out["light_heights_gone"] == []


# ═══ the removal ══════════════════════════════════════════════════════════════

async def test_a_file_that_was_never_written_has_nothing_to_clear(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    for data in ({}, {"only": "pieces"}):
        assert _result(await commands.run(engine, CLEAR, data)) == {"cleared": True, "backup_id": None}
    assert await _stored(engine) is None and _backups(engine) == [], "no backup and no new file"
    # A written file with no furniture: "Remove all furniture" has nothing to remove, and takes no backup.
    await _seed(engine, lights={"light.kitchen": {"z_m": 1.5}})
    stamp = engine.database.execute("SELECT updated_at FROM json_rows WHERE name = ?", (HOUSE3D_STORE_KEY,)).fetchone()
    assert _result(await commands.run(engine, CLEAR, {"only": "pieces"})) == {"cleared": True, "backup_id": None}
    assert _backups(engine) == []
    assert engine.database.execute("SELECT updated_at FROM json_rows WHERE name = ?", (HOUSE3D_STORE_KEY,)).fetchone() == stamp


async def test_remove_everything_takes_a_backup_first_and_keeps_what_the_house_shared(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    await _seed(engine, pieces={"fur_1a2b3c4d": _SOFA}, lights={"light.kitchen": {"z_m": 1.5}},
                library={"terms_version": 1, **_SHARED})
    assert _result(await commands.run(engine, CLEAR, {})) == {"cleared": True, "backup_id": "bk_0000000000000001"}
    asked = _backups(engine)
    assert len(asked) == 1 and asked[0]["store_keys"] == [HOUSE3D_STORE_KEY]
    assert asked[0]["note"] == "Before removing everything in Live Aboard"
    after = await _stored(engine)
    assert after["pieces"] == {} and after["lights"] == {}
    assert after["library"]["submissions"] == _SHARED["submissions"] and after["library"]["prefix"] == "abcdef"


async def test_remove_all_furniture_takes_a_backup_first_and_keeps_each_other_section(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    await _seed(engine, pieces={"fur_1a2b3c4d": _SOFA}, lights={"light.kitchen": {"z_m": 1.5}},
                openings={"win_5e6f7a8b": _WIN})
    assert _result(await commands.run(engine, CLEAR, {"only": "pieces"})) == {"cleared": True, "backup_id": "bk_0000000000000001"}
    assert _backups(engine)[0]["note"] == "Before removing all furniture in Live Aboard"
    after = await _stored(engine)
    assert after["pieces"] == {} and after["lights"] == {"light.kitchen": {"z_m": 1.5}} and list(after["openings"]) == ["win_5e6f7a8b"]


async def test_no_backup_no_removal(database, tmp_path) -> None:
    engine = _engine(database, tmp_path, backup=messages.Result(ok=False, error="the bridge made no backup"))
    await _seed(engine, pieces={"fur_1a2b3c4d": _SOFA})
    before = await _stored(engine)
    for data in ({}, {"only": "pieces"}):
        assert _refused(await commands.run(engine, CLEAR, data)) == (
            "backup_failed", "Could not take the safety backup — nothing was removed.")
    assert await _stored(engine) == before and len(_backups(engine)) == 2
