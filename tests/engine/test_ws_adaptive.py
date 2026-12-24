# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The adaptive learning store's commands of the engine's side (ws_adaptive.py).

The legacy build held no test that called one of these three handlers. Each case here is new. It calls the command
through `commands.run`, on the real adaptive store and the engine's database.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from padspan_engine import commands
from padspan_engine.adaptive_store import AdaptiveStore
from padspan_engine.const import DATA_ADAPTIVE, DATA_LOCATION_TRUTH, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.storage import db, stored

STATUS, FINGERPRINTS, RESET = (f"padspan_ha/adaptive_{verb}" for verb in ("status_get", "fingerprints_get", "reset"))
EMPTY = {"fingerprints": {}, "scanner_best": {}, "total_observations": 0}


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _engine(database, tmp_path) -> Engine:
    engine = Engine(database=database, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {}
    return engine


async def _engine_with_store(database, tmp_path):
    engine = _engine(database, tmp_path)
    store = AdaptiveStore(engine)
    await store.async_load()
    engine.data[DOMAIN][DATA_ADAPTIVE] = store
    return engine, store


def _learned(store: AdaptiveStore) -> None:
    """Two rooms that two receivers hear. One receiver's count in the Office is under the 5 that the drawing needs."""
    store.data["room_fingerprints"] = {
        "Office": {"S1": {"mean": -61.24, "var": 4.0, "n": 12}, "S2": {"mean": -80.0, "var": 4.0, "n": 4}},
        "Kitchen": {"S1": {"mean": -75.5, "var": 4.0, "n": 9}, "S2": {"mean": -58.96, "var": 4.0, "n": 30}},
        "Broken": "not a table",
    }
    store.data["stats"] = {"total_observations": 55, "learning_since": None}


def _result(reply: messages.Reply) -> dict:
    assert reply.ok, f"the command sent no result; error={reply.code}: {reply.error}"
    return reply.result


async def test_each_read_gives_its_empty_answer_with_no_store(database, tmp_path):
    engine = _engine(database, tmp_path)
    assert _result(await commands.run(engine, STATUS, {})) == {"adaptive": {}}
    assert _result(await commands.run(engine, FINGERPRINTS, {})) == EMPTY
    assert _result(await commands.run(engine, RESET, {})) == {"ok": True}


async def test_the_status_gives_the_stores_summary_and_the_held_rooms(database, tmp_path):
    engine, store = await _engine_with_store(database, tmp_path)
    _learned(store)
    out = _result(await commands.run(engine, STATUS, {}))["adaptive"]
    assert out == {**store.summary(), "held_rooms": []}
    assert out["rooms_learned"] == 3 and out["total_observations"] == 55
    engine.data[DOMAIN][DATA_LOCATION_TRUTH] = SimpleNamespace(wrong=frozenset({"Office", "Attic"}))
    assert _result(await commands.run(engine, STATUS, {}))["adaptive"]["held_rooms"] == ["Attic", "Office"]


async def test_the_fingerprints_hold_each_mean_with_5_observations_and_each_receivers_best(database, tmp_path):
    engine, store = await _engine_with_store(database, tmp_path)
    _learned(store)
    out = _result(await commands.run(engine, FINGERPRINTS, {}))
    assert out == {"fingerprints": {"Office": {"S1": -61.2}, "Kitchen": {"S1": -75.5, "S2": -59.0}},
                   "scanner_best": {"S1": -61.2, "S2": -59.0}, "total_observations": 55}


async def test_fingerprints_that_do_not_read_give_the_empty_answer(database, tmp_path):
    """A stored value of a wrong kind costs the drawing, never the command: the legacy handler sent the empty answer."""
    engine, store = await _engine_with_store(database, tmp_path)
    store.data["room_fingerprints"] = {"Office": {"S1": {"mean": "loud", "n": 12}}}
    assert _result(await commands.run(engine, FINGERPRINTS, {})) == EMPTY


async def test_the_reset_clears_what_the_store_learned_in_the_engines_database(database, tmp_path):
    engine, store = await _engine_with_store(database, tmp_path)
    _learned(store)
    await store._save()
    assert _result(await commands.run(engine, RESET, {})) == {"ok": True}
    assert store.data["room_fingerprints"] == {}
    again = AdaptiveStore(engine)
    await again.async_load()
    assert again.data["room_fingerprints"] == {} and again.data["stats"].get("total_observations", 0) == 0
    assert _result(await commands.run(engine, FINGERPRINTS, {})) == EMPTY
