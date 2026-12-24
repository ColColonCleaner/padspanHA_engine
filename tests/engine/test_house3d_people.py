# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard: a person deleted in Home Assistant takes their figure along, of the engine's side (house3d_people.py).

The legacy files tests/test_house3d_people.py and tests/test_live_aboard_panel.py called the listener of Home
Assistant's event, which wrote the 3D file and the setting itself. The listener stays with the bridge, and it sends
each deleted and each renamed person to the engine with a command that only the bridge sends. A case here calls that
command through `commands.run` on the engine's database, and it asserts what the legacy case asserted on the file.
The first eight cases came from the legacy files. Each other case is new, and its docstring says so.

Held with the bridge, in the legacy file: which events the listener takes (a `person.` entity, the action `remove`
or a new entity id), that nothing reads the states, and that the listener is set up once and taken down.
"""
from __future__ import annotations

import asyncio
import copy
import json
import sqlite3
from pathlib import Path

import pytest

from padspan_engine import commands
from padspan_engine import house3d_builders as B
from padspan_engine import house3d_people as HP
from padspan_engine import house3d_store as H
from padspan_engine.const import DATA_HOUSE3D, DATA_SETTINGS, DOMAIN, HOUSE3D_STORE_KEY
from padspan_engine.context import Engine
from padspan_engine.settings_store import SettingsStore
from padspan_engine.storage import db, stored

_WIN = {"kind": "window", "floor_id": "main", "a_m": [2.1, -9.23], "b_m": [3.3, -9.23], "sill_m": 0.9, "head_m": 2.1}


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


async def _engine(database, tmp_path, **settings) -> Engine:
    """An engine with the real settings store on its database, and `settings` over the defaults."""
    engine = Engine(database=database, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {}
    st = SettingsStore(engine)
    await st.async_load()
    if settings:
        await st.async_set(**settings)
    engine.data[DOMAIN][DATA_SETTINGS] = st
    return engine


def _figure(**params) -> dict:
    fig = B.data()["figure"]
    base = {p["key"]: p["def"] for p in fig["params"]}
    base["colors"] = dict(fig["colors"])
    return {"params": {**base, **params}, "origin": "build"}


async def _two(engine: Engine) -> dict:
    """A 3D file with two figures, a window and a light height. Returns it as the store reads it."""
    data = {**H.empty(), "figures": {"person.alex": _figure(), "person.jordan": _figure()},
            "openings": {"win_5e6f7a8b": dict(_WIN)}, "lights": {"light.kitchen": {"z_m": 1.5}}}
    await stored.Store(engine.database, HOUSE3D_STORE_KEY).async_save(data)
    return copy.deepcopy((await H.async_get_store(engine)).data)


async def _stored(engine: Engine) -> dict:
    """What a new store reads from the database: the file as it is, with no memory of this engine."""
    again = H.House3dStore(engine)
    return await again.async_load()


def _stamp(engine: Engine):
    return engine.database.execute("SELECT updated_at FROM json_rows WHERE name = ?", (HOUSE3D_STORE_KEY,)).fetchone()


async def _removed(engine: Engine, entity_id: str) -> dict:
    reply = await commands.run(engine, HP.REMOVED, {"entity_id": entity_id})
    assert reply.ok, f"{reply.code}: {reply.error}"
    return reply.result


async def _renamed(engine: Engine, old: str, new: str) -> dict:
    reply = await commands.run(engine, HP.RENAMED, {"old_entity_id": old, "entity_id": new})
    assert reply.ok, f"{reply.code}: {reply.error}"
    return reply.result


# ═══ a deleted person ═════════════════════════════════════════════════════════

async def test_a_deleted_person_takes_their_figure_and_nothing_else(database, tmp_path) -> None:
    engine = await _engine(database, tmp_path)
    before = await _two(engine)
    assert await _removed(engine, "person.alex") == {"figure": True, "carries": False}
    after = await _stored(engine)
    assert after["figures"] == {"person.jordan": before["figures"]["person.jordan"]}
    assert {k: v for k, v in after.items() if k != "figures"} == {k: v for k, v in before.items() if k != "figures"}
    assert engine.data[DOMAIN][DATA_HOUSE3D].data == after, "memory is what the file holds"


async def test_the_figure_goes_even_while_live_aboard_is_off(database, tmp_path) -> None:
    """Deleting the person is the owner's own act and the figure is personal:
    it goes whatever the switch says (the file is otherwise never written off)."""
    engine = await _engine(database, tmp_path, atlas_3d_enabled=False)
    await _two(engine)
    assert H.enabled(engine) is False
    assert (await _removed(engine, "person.alex"))["figure"] is True
    assert list((await _stored(engine))["figures"]) == ["person.jordan"]


async def test_only_when_the_file_has_that_figure(database, tmp_path) -> None:
    engine = await _engine(database, tmp_path)
    await _two(engine)
    stamp = _stamp(engine)
    assert await _removed(engine, "person.visitor") == {"figure": False, "carries": False}
    assert _stamp(engine) == stamp, "no figure, no write"


async def test_a_house_with_no_file_reads_and_writes_nothing(database, tmp_path) -> None:
    engine = await _engine(database, tmp_path)
    assert await _removed(engine, "person.alex") == {"figure": False, "carries": False}
    assert await _renamed(engine, "person.alex", "person.g") == {"figure": False, "carries": False}
    assert _stamp(engine) is None, "the store is not written"
    assert DATA_HOUSE3D not in engine.data[DOMAIN], "the store is not even loaded"


async def test_an_unreadable_or_newer_file_is_left_alone(database, tmp_path, monkeypatch) -> None:
    engine = await _engine(database, tmp_path)
    before = await _two(engine)
    engine.data[DOMAIN].pop(DATA_HOUSE3D, None)
    stamp = _stamp(engine)

    async def _fails(self):
        raise sqlite3.OperationalError("disk I/O error")

    with monkeypatch.context() as patch:
        patch.setattr(stored.Store, "async_load", _fails)
        assert (await _removed(engine, "person.alex"))["figure"] is False
        assert (await _renamed(engine, "person.alex", "person.g"))["figure"] is False
    assert await _stored(engine) == before and _stamp(engine) == stamp
    newer = {**before, "schema": 2}
    await stored.Store(engine.database, HOUSE3D_STORE_KEY).async_save(newer)
    engine.data[DOMAIN].pop(DATA_HOUSE3D, None)
    stamp = _stamp(engine)
    assert (await _removed(engine, "person.alex"))["figure"] is False
    assert await _stored(engine) == newer and _stamp(engine) == stamp


async def test_a_failed_write_keeps_the_figure(database, tmp_path, monkeypatch) -> None:
    engine = await _engine(database, tmp_path)
    before = await _two(engine)

    async def _fails(self, data):
        raise sqlite3.OperationalError("database or disk is full")

    with monkeypatch.context() as patch:
        patch.setattr(stored.Store, "async_save", _fails)
        assert (await _removed(engine, "person.alex"))["figure"] is False
    assert await _stored(engine) == before
    assert "person.alex" in engine.data[DOMAIN][DATA_HOUSE3D].data["figures"], "memory unchanged"


async def test_it_takes_its_turn_with_a_save(database, tmp_path) -> None:
    """The store's lock: a Save in flight and the removal both land. The legacy case ran the editor's Save, which
    is a handler of the bridge. This one holds the store's lock for a Save of its own, as each Save does."""
    engine = await _engine(database, tmp_path)
    await _two(engine)
    store = await H.async_get_store(engine)
    order = []

    async def save() -> None:
        async with store.lock:
            order.append("save starts")
            await asyncio.sleep(0.05)
            new = copy.deepcopy(store.data)
            new["lights"]["light.den"] = {"z_m": 2.0}
            assert await store.async_write(new)
            order.append("save ends")

    async def remove() -> None:
        await asyncio.sleep(0.01)          # the Save holds the lock by now
        order.append("removal asked")
        assert (await _removed(engine, "person.alex"))["figure"] is True
        order.append("removal ends")

    await asyncio.gather(save(), remove())
    assert order == ["save starts", "removal asked", "save ends", "removal ends"], "the removal waited for the Save"
    after = await _stored(engine)
    assert list(after["figures"]) == ["person.jordan"] and after["lights"]["light.den"] == {"z_m": 2.0}
    assert after["lights"]["light.kitchen"] == {"z_m": 1.5}


async def test_a_renamed_person_keeps_their_figure_and_deleting_them_later_still_takes_it(database, tmp_path) -> None:
    """Review of the person listener: a rename moves the figure to the new
    entity id (one write, read back); a figure already under the new id is
    kept. Left under the old id, deleting the person later left it behind."""
    engine = await _engine(database, tmp_path)
    before = await _two(engine)
    assert (await _renamed(engine, "person.alex", "person.g"))["figure"] is True
    after = await _stored(engine)
    assert after["figures"] == {"person.g": before["figures"]["person.alex"], "person.jordan": before["figures"]["person.jordan"]}
    stamp = _stamp(engine)
    assert (await _renamed(engine, "person.g", "person.jordan"))["figure"] is False   # jordan has hers: kept
    assert await _stored(engine) == after and _stamp(engine) == stamp
    assert (await _removed(engine, "person.g"))["figure"] is True
    assert set((await _stored(engine))["figures"]) == {"person.jordan"}, "the renamed person's figure was left behind"


async def test_what_a_person_carried_follows_a_rename_and_goes_with_a_delete(database, tmp_path) -> None:
    """Review: a renamed person's picks were left under the old id (they
    silently stopped placing them) and a deleted one's stayed for good."""
    engine = await _engine(database, tmp_path)                 # no Live Aboard file: only the settings change
    st = engine.data[DOMAIN][DATA_SETTINGS]
    await st.async_set(atlas_3d_carries={"person.alex": ["irk:0a1b2c3d4e"], "person.sam": ["ble:keys"]})
    writes = []
    real = st.async_set

    async def _set(**kw):
        writes.append(sorted(kw))
        return await real(**kw)
    st.async_set = _set
    assert await _renamed(engine, "person.alex", "person.alexandra") == {"figure": False, "carries": True}
    assert st.data["atlas_3d_carries"] == {"person.alexandra": ["irk:0a1b2c3d4e"], "person.sam": ["ble:keys"]}
    assert writes == [["atlas_3d_carries"]], "one settings write, of that key alone"
    assert await _removed(engine, "person.sam") == {"figure": False, "carries": True}
    assert st.data["atlas_3d_carries"] == {"person.alexandra": ["irk:0a1b2c3d4e"]}
    # Renamed onto someone who has picks of their own: theirs are kept.
    await real(atlas_3d_carries={"person.a": ["k1"], "person.b": ["k2"]})
    assert (await _renamed(engine, "person.a", "person.b"))["carries"] is True
    assert st.data["atlas_3d_carries"] == {"person.b": ["k2"]}
    # A person with no picks: nothing written.
    writes.clear()
    assert await _removed(engine, "person.zed") == {"figure": False, "carries": False}
    assert writes == [] and st.data["atlas_3d_carries"] == {"person.b": ["k2"]}
    # The setting is in the engine's database, so a new settings store reads the same.
    again = SettingsStore(engine)
    await again.async_load()
    assert again.data["atlas_3d_carries"] == {"person.b": ["k2"]}


async def test_the_figure_and_what_the_person_carried_change_in_one_command(database, tmp_path) -> None:
    """New: the legacy listener started one task for the figure and one for the picks. The command does both, and
    its result says which of the two was written."""
    engine = await _engine(database, tmp_path, atlas_3d_carries={"person.alex": ["irk:0a1b2c3d4e"]})
    await _two(engine)
    assert await _renamed(engine, "person.alex", "person.g") == {"figure": True, "carries": True}
    assert "person.g" in (await _stored(engine))["figures"]
    assert engine.data[DOMAIN][DATA_SETTINGS].data["atlas_3d_carries"] == {"person.g": ["irk:0a1b2c3d4e"]}
    assert await _removed(engine, "person.g") == {"figure": True, "carries": True}
    assert engine.data[DOMAIN][DATA_SETTINGS].data["atlas_3d_carries"] == {}


async def test_a_fault_of_one_change_does_not_stop_the_other_and_fails_the_command(database, tmp_path, monkeypatch) -> None:
    """New: the legacy tasks were apart, so a fault of the settings write left the figure's removal whole. The
    command runs both to their ends, and then its reply says that it failed."""
    engine = await _engine(database, tmp_path, atlas_3d_carries={"person.alex": ["irk:0a1b2c3d4e"]})
    await _two(engine)

    async def _fails(**kw):
        raise RuntimeError("a made-up fault of the settings write")

    monkeypatch.setattr(engine.data[DOMAIN][DATA_SETTINGS], "async_set", _fails)
    reply = await commands.run(engine, HP.REMOVED, {"entity_id": "person.alex"})
    assert not reply.ok and reply.code == commands.FAILED and "a made-up fault" in reply.error
    assert list((await _stored(engine))["figures"]) == ["person.jordan"], "the figure went although the picks did not"


@pytest.mark.parametrize(("name", "data"), [
    (HP.REMOVED, {}), (HP.REMOVED, {"entity_id": "light.person_alex"}), (HP.REMOVED, {"entity_id": 7}),
    (HP.RENAMED, {"entity_id": "person.g"}), (HP.RENAMED, {"old_entity_id": "light.alex", "entity_id": "person.g"}),
    (HP.RENAMED, {"old_entity_id": "person.alex", "entity_id": "device_tracker.g"}),
    (HP.RENAMED, {"old_entity_id": "person.alex", "entity_id": "person.alex"}),
])
async def test_a_command_that_names_no_person_changes_nothing(database, tmp_path, name, data) -> None:
    """New: the bridge's listener sends an event of a `person.` entity alone. The engine checks the ids again, and
    it refuses each other one before it reads the 3D file or the setting."""
    engine = await _engine(database, tmp_path, atlas_3d_carries={"light.person_alex": ["k"], "person.alex": ["k"]})
    before = await _two(engine)
    reply = await commands.run(engine, name, data)
    assert not reply.ok and reply.code == commands.INVALID
    assert await _stored(engine) == before
    assert engine.data[DOMAIN][DATA_SETTINGS].data["atlas_3d_carries"] == {"light.person_alex": ["k"], "person.alex": ["k"]}


def test_the_two_commands_are_the_bridges_and_no_legacy_command() -> None:
    """New: the two names are in the table of the commands that the conversion adds, with the bridge as the sender.
    The legacy listener sends them with the bridge's own send, and no websocket handler holds either name."""
    root = Path(__file__).resolve().parents[2]
    added = {row["type"]: row for row in json.loads((root / "tools/conversion/tables/commands-added.json").read_text(encoding="utf-8"))["commands"]}
    assert {added[name]["sender"] for name in (HP.REMOVED, HP.RENAMED)} == {"bridge"}
    legacy = {row["type"] for row in json.loads((root / "tools/conversion/tables/commands.json").read_text(encoding="utf-8"))["commands"]}
    assert not {HP.REMOVED, HP.RENAMED} & legacy
    listener = (root / "custom_components/padspan_ha/house3d_people.py").read_text(encoding="utf-8")
    assert 'send(hass, REMOVED, {"entity_id": entity_id})' in listener
    assert 'send(hass, RENAMED, {"old_entity_id": old, "entity_id": entity_id})' in listener
    assert "websocket_command" not in listener
