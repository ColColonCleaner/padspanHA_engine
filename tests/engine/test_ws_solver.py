# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The solver's two commands of the engine's side (ws_solver.py): `suspend_databases` and `unsuspend_databases`.

Each case is new. The legacy build held a case of the access rule of `suspend_databases` alone
(tests/test_enhanced_security.py), and that rule stays with the bridge. One case here runs each command on the real
solver class with the real settings store, and one holds the legacy answer with no solver.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from padspan_engine import commands
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.presence_coordinator import PresenceCoordinator
from padspan_engine.settings_store import SettingsStore
from padspan_engine.storage import db, stored

SUSPEND, UNSUSPEND = "padspan_ha/suspend_databases", "padspan_ha/unsuspend_databases"


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


async def test_a_suspension_reaches_the_solver_with_its_minutes_and_an_end_takes_it_back(database, tmp_path):
    engine = Engine(database=database, data_dir=tmp_path / "data")
    settings = SettingsStore(engine)
    await settings.async_load()
    engine.data[DOMAIN] = {DATA_SETTINGS: settings}
    solver = engine.data[DOMAIN]["presence_coordinator"] = PresenceCoordinator(engine)
    assert not solver.suspended
    reply = await commands.run(engine, SUSPEND, {"minutes": 30})
    assert (reply.ok, reply.result) == (True, {"ok": True, "minutes": 30, "suspended": True})
    assert solver.suspended and settings.data.get("databases_suspended")
    reply = await commands.run(engine, UNSUSPEND, {})
    assert (reply.ok, reply.result) == (True, {"ok": True, "suspended": False})
    assert not solver.suspended and "databases_suspended" not in settings.data


async def test_the_minutes_default_to_60_and_no_solver_gives_the_legacy_answer():
    asked: list[int] = []
    engine = SimpleNamespace(data={DOMAIN: {"presence_coordinator": SimpleNamespace(suspend_databases=asked.append)}})
    # The bridge's schema gives `minutes` its default. A command with no such field keeps the legacy read's default.
    reply = await commands.run(engine, SUSPEND, {})
    assert reply.result == {"ok": True, "minutes": 60, "suspended": True} and asked == [60]
    bare = SimpleNamespace(data={})
    for name in (SUSPEND, UNSUSPEND):
        reply = await commands.run(bare, name, {"minutes": 5})
        assert (reply.ok, reply.result) == (True, {"ok": False, "error": "Coordinator not ready"}), name
