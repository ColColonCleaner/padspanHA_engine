# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard on by default, once, from the moment that the 3D house's basics are free (settings_store.py,
free_basics_3d_once).

The legacy build ran the rule in its settings load and at each settings read, and the rule read the licence key's
text. The engine holds no key. The bridge says in the input `features` whether the install holds one (`has_key`), and
the engine runs the rule at its start, after each input `features`, and when the topic `settings` makes its state.

Five cases came from the legacy suite, each in the engine's form: three from tests/test_free_basics.py and two from
tests/test_free_basics_dec1.py. The other cases are new. Each case uses the engine's real database.
"""
from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

import pytest

from padspan_engine import house3d_store, inputs, licence, quiet_errors, settings_store as ss, start, topics
from padspan_engine.const import DATA_SETTINGS, DOMAIN, FREE_BASICS_FROM_TS, HOUSE3D_STORE_KEY, SETTINGS_STORE_KEY
from padspan_engine.context import Engine
from padspan_engine.storage import db, stored
from padspan_engine.storage.importer import engine_part_of_settings

MOMENT = float(FREE_BASICS_FROM_TS)
STAMP = "atlas_3d_default_v1_applied"
SWITCH = "atlas_3d_enabled"
# The settings file of a stable install of the release 0.38.274, as the legacy suite holds it.
STABLE = Path(__file__).resolve().parents[1] / "fixtures" / "settings_0_38_274.json"


@pytest.fixture
def new_engine(tmp_path):
    """Makes an engine with its own database and its own config folder, under a name. A case can make several."""
    connections = []

    def make(name: str) -> Engine:
        connection = db.open_database(tmp_path / name / "data" / db.DATABASE_NAME)
        (tmp_path / name / "config" / ".storage").mkdir(parents=True)
        connections.append(connection)
        return Engine(database=connection, data_dir=tmp_path / name / "data", config_dir=tmp_path / name / "config")

    yield make
    stored.Store.waiting.clear()
    for connection in connections:
        connection.close()


def _at(monkeypatch, moment: float) -> None:
    monkeypatch.setattr(licence, "_clock", lambda: moment)


async def _store(engine: Engine) -> ss.SettingsStore:
    store = ss.SettingsStore(engine)
    await store.async_load()
    engine.data.setdefault(DOMAIN, {})[DATA_SETTINGS] = store
    return store


async def _install_from_before(engine: Engine, **settings) -> ss.SettingsStore:
    """An upgraded install: the legacy settings file is in .storage, and the tables hold its engine keys."""
    (engine.config_dir / ".storage" / SETTINGS_STORE_KEY).write_text("{}", encoding="utf-8")
    await stored.Store(engine.database, SETTINGS_STORE_KEY).async_save({SWITCH: False, **settings})
    return await _store(engine)


def _answer(engine: Engine, has_key: bool) -> None:
    licence.take_input(engine, {"tier": "pro" if has_key else "free", "addons": [], "has_key": has_key})


def _saved(engine: Engine) -> dict:
    return {key: json.loads(value) for table in ("settings_choices", "settings_state")
            for key, value in engine.database.execute(f"SELECT key, value FROM {table}")}


async def _tasks_end(engine: Engine) -> None:
    await asyncio.gather(*engine.background_tasks)
    await asyncio.sleep(0)


# ═══ The rule, from tests/test_free_basics.py ═════════════════════════════════

async def test_before_the_moment_live_aboard_stays_as_stored_and_no_stamp_is_written(new_engine) -> None:
    """Port of tests/test_free_basics.py::test_off_live_aboard_stays_as_stored_and_no_marker_is_written. The tests'
    day is before the moment (conftest)."""
    engine = new_engine("before")
    store = await _install_from_before(engine)
    _answer(engine, False)
    assert await store.async_free_basics_3d_once() is False and store.free_basics_3d_start() is False
    assert store.data[SWITCH] is False
    assert STAMP not in store.data and STAMP not in _saved(engine)


async def test_from_the_moment_live_aboard_comes_on_once_where_it_was_never_a_choice(new_engine, monkeypatch) -> None:
    """Port of tests/test_free_basics.py::test_on_live_aboard_comes_on_once_where_it_was_never_a_choice."""
    _at(monkeypatch, MOMENT)
    # A new install: on.
    engine = new_engine("new")
    store = await _store(engine)
    assert store.data[SWITCH] is False, "the load turns nothing on: the rule waits for the bridge's answer"
    _answer(engine, False)
    assert await store.async_free_basics_3d_once() is True
    assert store.data[SWITCH] is True and store.data[STAMP] is True
    # An existing install with no key never had the 3D house: on, and saved.
    engine = new_engine("no key")
    store = await _install_from_before(engine)
    _answer(engine, False)
    assert await store.async_free_basics_3d_once() is True
    assert store.data[SWITCH] is True
    assert _saved(engine)[SWITCH] is True and _saved(engine)[STAMP] is True
    # One with a key could have chosen off: it keeps it.
    engine = new_engine("key")
    store = await _install_from_before(engine)
    _answer(engine, True)
    assert await store.async_free_basics_3d_once() is True
    assert store.data[SWITCH] is False and store.data[STAMP] is True
    assert _saved(engine)[SWITCH] is False and _saved(engine)[STAMP] is True
    # Once: an off chosen after it stays off.
    engine = new_engine("once")
    store = await _install_from_before(engine, **{STAMP: True})
    _answer(engine, False)
    assert await store.async_free_basics_3d_once() is False
    assert store.data[SWITCH] is False


async def test_live_aboard_never_comes_on_over_a_choice(new_engine, monkeypatch) -> None:
    """Port of tests/test_free_basics.py::test_on_live_aboard_never_comes_on_over_a_choice: the once turns Live Aboard
    on only where off was never a choice, so never on an install whose 3D store was written."""
    _at(monkeypatch, MOMENT)
    asked: list[Engine] = []
    real = house3d_store.async_file_exists

    async def file_exists(engine: Engine) -> bool:
        asked.append(engine)
        return await real(engine)
    monkeypatch.setattr(house3d_store, "async_file_exists", file_exists)
    # No key, the 3D store there: it had Live Aboard on and turned it off. Kept off, and the once is spent.
    engine = new_engine("written")
    store = await _install_from_before(engine)
    _answer(engine, False)
    await stored.Store(engine.database, HOUSE3D_STORE_KEY).async_save({"pieces": []})
    assert await house3d_store.async_file_exists(engine) is True
    asked.clear()
    assert await store.async_free_basics_3d_once() is True and asked == [engine]
    assert store.data[SWITCH] is False and _saved(engine)[STAMP] is True
    # The once spent: a later call never looks for the store again.
    asked.clear()
    assert await store.async_free_basics_3d_once() is False and asked == []
    # No key, no store: on, as before.
    engine = new_engine("never written")
    store = await _install_from_before(engine)
    _answer(engine, False)
    assert await store.async_free_basics_3d_once() is True and asked == [engine]
    assert store.data[SWITCH] is True


# ═══ The bridge's answer on the key ═══════════════════════════════════════════

async def test_the_rule_waits_for_the_bridges_answer_on_the_key(new_engine, monkeypatch) -> None:
    _at(monkeypatch, MOMENT)
    engine = new_engine("waits")
    store = await _install_from_before(engine)
    assert licence.has_key(engine) is None, "no input `features` came yet"
    assert await store.async_free_basics_3d_once() is False and store.free_basics_3d_start() is False
    # An answer with no value on the key, and each value that is not true or false, say nothing on the key.
    licence.take_input(engine, {"tier": "pro", "addons": []})
    assert licence.has_key(engine) is None
    for value in ("yes", 1, 0, None, "MADE-UP-KEY", [True]):
        licence.take_input(engine, {"tier": "pro", "addons": [], "has_key": value})
        assert licence.has_key(engine) is None, value
    assert await store.async_free_basics_3d_once() is False
    assert store.data[SWITCH] is False and STAMP not in store.data and STAMP not in _saved(engine)
    _answer(engine, False)
    assert licence.has_key(engine) is False
    assert await store.async_free_basics_3d_once() is True and store.data[SWITCH] is True


async def test_an_input_features_runs_the_rule_as_one_task(new_engine, monkeypatch) -> None:
    _at(monkeypatch, MOMENT)
    engine = new_engine("input")
    store = await _install_from_before(engine)
    message = {"tier": "free", "addons": [], "has_key": False}
    assert inputs.apply(engine, "features", message) is True
    assert len(engine.background_tasks) == 1
    # A second input while the task runs starts no second task.
    assert inputs.apply(engine, "features", message) is True
    assert len(engine.background_tasks) == 1
    await _tasks_end(engine)
    assert store.data[SWITCH] is True and _saved(engine)[SWITCH] is True and _saved(engine)[STAMP] is True
    # The once is spent: a later input starts nothing.
    assert inputs.apply(engine, "features", message) is True
    assert not engine.background_tasks and ss.free_basics_3d_start(engine) is False


async def test_the_engines_start_runs_the_rule_when_the_bridges_answer_came_before_it(new_engine, monkeypatch) -> None:
    _at(monkeypatch, MOMENT)
    engine = new_engine("answer first")
    (engine.config_dir / ".storage" / SETTINGS_STORE_KEY).write_text("{}", encoding="utf-8")
    await stored.Store(engine.database, SETTINGS_STORE_KEY).async_save({SWITCH: False})
    _answer(engine, False)
    started = await start.start(engine)
    assert started.failed == {}
    assert engine.data[DOMAIN][DATA_SETTINGS].data[SWITCH] is True and _saved(engine)[STAMP] is True
    # With no answer before the start, the start changes nothing, and the first answer runs the rule.
    engine = new_engine("start first")
    (engine.config_dir / ".storage" / SETTINGS_STORE_KEY).write_text("{}", encoding="utf-8")
    await stored.Store(engine.database, SETTINGS_STORE_KEY).async_save({SWITCH: False})
    started = await start.start(engine)
    store = engine.data[DOMAIN][DATA_SETTINGS]
    assert started.failed == {} and store.data[SWITCH] is False and STAMP not in store.data
    inputs.apply(engine, "features", {"tier": "free", "addons": [], "has_key": False})
    await _tasks_end(engine)
    assert store.data[SWITCH] is True and _saved(engine)[STAMP] is True


# ═══ An install that runs across the moment, from tests/test_free_basics_dec1.py ═══

async def test_live_aboard_comes_on_with_the_next_state_of_the_topic_settings_from_the_moment(new_engine, monkeypatch) -> None:
    """Port of tests/test_free_basics_dec1.py::test_live_aboard_comes_on_with_the_first_settings_read_from_the_moment:
    an install that loaded before the moment and never started again. The legacy read ran the rule before its answer.
    The topic's state function starts the rule as a task, and the next state holds what the rule changed."""
    _at(monkeypatch, MOMENT - 1)
    engine = new_engine("topic")
    store = await _install_from_before(engine)
    _answer(engine, False)
    got = topics.state(engine, "settings", "administrator")["settings"]
    assert got[SWITCH] is False and STAMP not in got
    assert not engine.background_tasks and STAMP not in _saved(engine)
    _at(monkeypatch, MOMENT)
    topics.state(engine, "settings", "member")
    assert len(engine.background_tasks) == 1
    await _tasks_end(engine)
    got = topics.state(engine, "settings", "administrator")["settings"]
    assert got[SWITCH] is True and got[STAMP] is True
    assert _saved(engine)[SWITCH] is True and _saved(engine)[STAMP] is True
    # A later off stays off: a state starts no task and saves nothing.
    await store.async_set(**{SWITCH: False})
    saves: list[dict] = []
    real = store.store.async_save

    async def save(data: dict) -> None:
        saves.append(data)
        await real(data)
    monkeypatch.setattr(store.store, "async_save", save)
    got = topics.state(engine, "settings", "administrator")["settings"]
    assert got[SWITCH] is False and not engine.background_tasks and saves == []


@pytest.mark.parametrize("has_key", [False, True])
async def test_a_stable_0_38_274_install_before_and_from_the_moment(new_engine, monkeypatch, has_key) -> None:
    """The engine's part of tests/test_free_basics_dec1.py::test_a_stable_0_38_274_install_before_and_from_the_moment:
    the settings as 0.38.274 saved them, with Live Aboard never chosen. Before the moment nothing changes. From it,
    Live Aboard comes on once for an install with no key, and an install with a key keeps what it has."""
    settings = engine_part_of_settings(json.loads(STABLE.read_text(encoding="utf-8")))
    assert settings and STAMP not in settings and settings.get(SWITCH, False) is False
    _at(monkeypatch, MOMENT - 1)
    engine = new_engine("stable")
    store = await _install_from_before(engine, **settings)
    _answer(engine, has_key)
    assert await store.async_free_basics_3d_once() is False
    assert store.data[SWITCH] is False and STAMP not in store.data, "the stamp written before the moment"
    _at(monkeypatch, MOMENT)
    assert await store.async_free_basics_3d_once() is True
    assert store.data[SWITCH] is (not has_key) and store.data[STAMP] is True
    assert _saved(engine)[SWITCH] is (not has_key) and _saved(engine)[STAMP] is True


# ═══ A save that fails ════════════════════════════════════════════════════════

async def test_a_save_that_fails_is_counted_and_the_next_save_writes_the_change(new_engine, monkeypatch) -> None:
    _at(monkeypatch, MOMENT)
    engine = new_engine("save fails")
    store = await _install_from_before(engine)
    _answer(engine, False)
    real = store.store.async_save

    async def fail(_data: dict) -> None:
        raise sqlite3.OperationalError("a made-up failure")
    monkeypatch.setattr(store.store, "async_save", fail)
    assert await store.async_free_basics_3d_quiet() is False
    assert quiet_errors.COUNTS["settings_store:free_basics_3d_once"] == 1
    assert store.data[SWITCH] is True and store.data[STAMP] is True, "the change stays in the store's memory"
    assert _saved(engine)[SWITCH] is False and STAMP not in _saved(engine)
    monkeypatch.setattr(store.store, "async_save", real)
    await store.async_set(kalman_r=9.0)
    assert _saved(engine)[SWITCH] is True and _saved(engine)[STAMP] is True
