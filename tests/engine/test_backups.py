# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The automatic backup before a risky change, as an engine command asks the bridge for it (backups.py).

Each case is new. The legacy function wrote the backup itself, and its cases are the bridge's. These cases hold what
the engine's function sends and what it gives back: the request's data, the id, and None for each way in which no
backup is there.
"""
from __future__ import annotations

import asyncio

import pytest

from padspan_engine import backups
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.storage import db, stored


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield Engine(database=connection, data_dir=tmp_path / "data")
    stored.Store.waiting.clear()
    connection.close()


async def test_the_engine_asks_the_bridge_with_the_legacy_arguments_and_gives_the_backups_id(engine) -> None:
    engine.bridge.handler = lambda _type, _data: messages.Result(ok=True, result="bk_0123456789ab")
    made = await backups._auto_backup(engine, "Before clearing calibration", ["padspan_ha.calibration"])
    assert made == "bk_0123456789ab"
    assert [(r.type, r.data) for r in engine.bridge.asked] == [("auto_backup", {
        "note": "Before clearing calibration", "store_keys": ["padspan_ha.calibration"], "mark_absent": False, "slot": None,
        "exact": False, "slot_keep": 1})]
    await backups._auto_backup(engine, "x" * 300, ("padspan_ha.fabric", "padspan_ha.maps"), mark_absent=True, slot="plan",
                               exact=True, slot_keep=6)
    assert engine.bridge.asked[1].data == {"note": "x" * 200, "store_keys": ["padspan_ha.fabric", "padspan_ha.maps"],
                                          "mark_absent": True, "slot": "plan", "exact": True, "slot_keep": 6}


@pytest.mark.parametrize("answer", [messages.Result(ok=False, error="the disk is full"), messages.Result(ok=True, result=None),
                                    messages.Result(ok=True, result=""), messages.Result(ok=True, result=True)])
async def test_no_backup_gives_none_and_says_so_in_the_log(engine, caplog, answer) -> None:
    engine.bridge.handler = lambda _type, _data: answer
    assert await backups._auto_backup(engine, "Before clearing calibration", ["padspan_ha.calibration"]) is None
    assert "The automatic backup (Before clearing calibration) was not made" in caplog.text


async def test_a_bridge_that_gives_no_answer_in_time_is_no_backup(engine, monkeypatch) -> None:
    """The engine waits for this request longer than for another one, and a wait that ran out is no backup."""
    monkeypatch.setattr(messages, "AUTO_BACKUP_TIMEOUT_S", 0.05)
    assert await backups._auto_backup(engine, "Before clearing calibration", ["padspan_ha.calibration"]) is None
    assert engine.bridge.counts["timeouts"] == 1
    number, request = engine.bridge.take()[0]
    assert request.type == "auto_backup" and number == 1


async def test_the_bridges_result_ends_the_wait_with_the_id(engine) -> None:
    waiting = asyncio.ensure_future(backups._auto_backup(engine, "Before a restore", ["padspan_ha.model"]))
    await asyncio.sleep(0)
    number, _request = engine.bridge.take()[0]
    assert engine.bridge.answer(number, messages.Result(ok=True, result="bk_aaaaaaaaaaaa")) is True
    assert await waiting == "bk_aaaaaaaaaaaa"
