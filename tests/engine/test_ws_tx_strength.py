# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The commands for each device's own strength at 1m, of the engine's side (ws_tx_strength.py).

The first two cases came from the legacy file tests/test_tx_strength.py, which called each websocket handler with a
connection. A case here calls the command through `commands.run`, and it asserts on the reply what the legacy case
asserted on the connection. Each other case is new, and its docstring says so.
"""
from __future__ import annotations

import math
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from padspan_engine import commands
from padspan_engine import ws_tx_strength as ws
from padspan_engine.calibration_store import CalibrationStore
from padspan_engine.const import DATA_CALIBRATION, DATA_MODEL, DOMAIN, NOT_LOADED_MESSAGE
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.storage import db, stored

HOUSE = -59.0
GET, DEVICE_SET, TYPE_SET, FROM_PIN = (f"padspan_ha/tx_strength_{verb}" for verb in ("get", "device_set", "type_set", "from_pin"))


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


def _engine_with_cal(database, tmp_path):
    """The legacy case's calibration store: its data, and a save that counts its calls."""
    engine = _engine(database, tmp_path)
    cal = SimpleNamespace(data={"points": []}, store=SimpleNamespace(async_save=AsyncMock()))
    engine.data[DOMAIN][DATA_CALIBRATION] = cal
    return engine, cal


def _result(reply: messages.Reply) -> dict:
    assert reply.ok, f"the command sent no result; error={reply.code}: {reply.error}"
    return reply.result


def _receivers():
    """Three receivers on the pin's floor and one on another floor, with what each reads for a tag that sends -65dBm
    at 1m from (2.0, 2.0)."""
    rx = {"a": (0.0, 0.0, "main"), "b": (6.0, 0.0, "main"), "c": (0.0, 6.0, "main"), "up": (1.0, 1.0, "upper")}
    reads = {s: -65.0 - 25.0 * math.log10(math.hypot(2.0 - p[0], 2.0 - p[1])) for s, p in rx.items() if p[2] == "main"}
    reads["up"] = -40.0                                         # another floor's receiver says nothing here
    coord = SimpleNamespace(_scanner_positions=rx, _scanner_abs_z={s: 1.0 for s in rx}, _floor_bases={"main": 0.0},
                            _pl_fits={})
    return coord, reads


async def test_the_commands_set_and_clear_a_devices_value_and_a_types_amount(database, tmp_path):
    engine, cal = _engine_with_cal(database, tmp_path)
    await commands.run(engine, DEVICE_SET, {"key": "ble:AA", "rssi_1m": -63.04})
    out = _result(await commands.run(engine, TYPE_SET, {"device_type": "nut", "amount_db": -2}))
    assert cal.data["tx_1m"] == {"devices": {"ble:AA": -63.0}, "types": {"nut": -2.0}}
    assert out["types"]["nut"] == -2.0 and out["types"]["tile"] == 2.0 and out["types_set"] == ["nut"]
    await commands.run(engine, DEVICE_SET, {"key": "ble:AA", "rssi_1m": None})
    await commands.run(engine, TYPE_SET, {"device_type": "nut", "amount_db": None})
    assert cal.data["tx_1m"] == {"devices": {}, "types": {}}
    assert cal.store.async_save.await_count == 4


def test_a_pinned_devices_value_is_worked_out_from_the_receivers_on_its_floor():
    coord, reads = _receivers()
    pin = {"x_m": 2.0, "y_m": 2.0, "floor_id": "main"}
    assert ws.pin_value(coord, pin, reads, HOUSE, 2.5) == -65.0


async def test_the_read_gives_each_types_default_with_no_store(database, tmp_path):
    """New. The legacy handler gave the state with no calibration store, and so does the command."""
    out = _result(await commands.run(_engine(database, tmp_path), GET, {}))
    assert out["devices"] == {} and out["types_set"] == []
    assert out["types"] == out["type_defaults"] and out["types"]["tile"] == 2.0


@pytest.mark.parametrize(("name", "data"), [(DEVICE_SET, {"key": "ble:AA", "rssi_1m": -63.0}),
                                            (TYPE_SET, {"device_type": "nut", "amount_db": -2.0})])
async def test_a_set_with_no_store_is_refused_with_the_legacy_code_and_sentence(database, tmp_path, name, data):
    """New. The legacy handler sent the error `not_loaded` with the sentence for a store that did not load."""
    reply = await commands.run(_engine(database, tmp_path), name, data)
    assert (reply.ok, reply.code, reply.error) == (False, "not_loaded", NOT_LOADED_MESSAGE)


async def test_a_set_reaches_the_engines_database(database, tmp_path):
    """New. The real calibration store on the engine's database: a second store that loads holds each value."""
    engine = _engine(database, tmp_path)
    cal = CalibrationStore(engine)
    await cal.async_setup_fast()
    engine.data[DOMAIN][DATA_CALIBRATION] = cal
    _result(await commands.run(engine, DEVICE_SET, {"key": "ble:AA", "rssi_1m": -63.04}))
    _result(await commands.run(engine, TYPE_SET, {"device_type": "nut", "amount_db": -2}))
    again = CalibrationStore(engine)
    await again.async_setup_fast()
    assert again.data["tx_1m"] == {"devices": {"ble:AA": -63.0}, "types": {"nut": -2.0}}
    assert _result(await commands.run(engine, GET, {}))["devices"] == {"ble:AA": -63.0}


async def test_a_set_with_a_value_that_is_no_number_fails_the_command_alone(database, tmp_path):
    """New. The bridge validates the fields. A value of a wrong kind gets a reply, and the store keeps its data."""
    engine, cal = _engine_with_cal(database, tmp_path)
    reply = await commands.run(engine, DEVICE_SET, {"key": "ble:AA", "rssi_1m": "loud"})
    assert (reply.ok, reply.code) == (False, commands.INVALID)
    reply = await commands.run(engine, DEVICE_SET, {"rssi_1m": -63.0})
    assert (reply.ok, reply.code) == (False, commands.INVALID)
    assert "tx_1m" not in cal.data or cal.data["tx_1m"] == {"devices": {}, "types": {}}
    assert cal.store.async_save.await_count == 0


async def test_the_value_from_a_pin_comes_from_the_solvers_readings(database, tmp_path):
    """New. The command reads the pin from the model store and the smoothed readings from the solver, under the
    address that the solve used."""
    engine = _engine(database, tmp_path)
    coord, reads = _receivers()
    coord._kalman_addr_key = {"tag": "02:00:00:5A:5A:09"}
    coord._ema_rssi = {"02:00:00:5A:5A:09": reads}
    pin = {"x_m": 2.0, "y_m": 2.0, "floor_id": "main"}
    engine.data[DOMAIN].update({"presence_coordinator": coord,
                                DATA_MODEL: SimpleNamespace(beacon_positions_m=lambda: {"tag": pin})})
    assert _result(await commands.run(engine, FROM_PIN, {"key": "tag"})) == {"rssi_1m": -65.0, "why": None, "receivers": 4}
    assert _result(await commands.run(engine, FROM_PIN, {"key": "other"})) == {"rssi_1m": None, "why": "not_pinned"}
    coord._ema_rssi = {}
    assert _result(await commands.run(engine, FROM_PIN, {"key": "tag"})) == {"rssi_1m": None, "why": "too_few_receivers",
                                                                             "receivers": 0}


async def test_the_value_from_a_pin_with_no_solver_says_not_pinned(database, tmp_path):
    """New. The legacy handler gave `not_pinned` with no solver and with no model store."""
    assert _result(await commands.run(_engine(database, tmp_path), FROM_PIN, {"key": "tag"})) == {"rssi_1m": None,
                                                                                                "why": "not_pinned"}
