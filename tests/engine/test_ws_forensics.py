# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's three commands of Forensics (ws_forensics.py): the query, the recorder's counts and the clear.

Each case is new. No legacy test called the body of one of the three handlers: the legacy suite holds their access
rules and the words of the usage report alone. A case here runs the command through `commands.run`, on the stores that
the engine's start makes on an SQLite database. The object history is the engine's cache of what it knows of each
device, and a case sets it as the solver's poll fills it.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from padspan_engine import commands, start
from padspan_engine import ws_forensics as W
from padspan_engine.command_registry import INVALID
from padspan_engine.const import (DATA_FORENSICS, DATA_OBJECT_HISTORY, DATA_OBJECTS, DATA_SETTINGS, DOMAIN,
                                  FORENSICS_STORE_KEY)
from padspan_engine.context import Engine
from padspan_engine.storage import db, stored

QUERY, STATS, CLEAR = "padspan_ha/forensics_query", "padspan_ha/forensics_stats", "padspan_ha/forensics_clear"
KEYS, PHONE, TAG, LAMP = "02:00:00:5A:5A:01", "02:00:00:5A:5A:02", "02:00:00:5A:5A:03", "02:00:00:5A:5A:04"
T0 = 1_790_000_000


@pytest.fixture
async def engine(tmp_path):
    """An engine after its real start, with a recorder that holds three devices: the keys for ten minutes, the phone
    under a rotating address for one minute, and a tag two hours later."""
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    (tmp_path / "config" / ".storage").mkdir(parents=True)
    made = Engine(database=connection, data_dir=tmp_path / "data", config_dir=tmp_path / "config")
    started = await start.start(made)
    assert started.failed == {}, started.failed
    recorder = made.data[DOMAIN][DATA_FORENSICS]
    recorder.addrs = {
        KEYS: {"name": "", "sessions": [[T0, T0 + 600, -58, ["office_receiver"]]]},
        PHONE: {"name": "Phone", "sessions": [[T0 + 100, T0 + 160, -70, ["hall_receiver"]]]},
        TAG: {"name": "Tag", "sessions": [[T0 + 7200, T0 + 7260, -80, ["hall_receiver"]]]},
    }
    yield made
    stored.Store.waiting.clear()
    connection.close()


async def _result(engine: Engine, name: str, **data):
    reply = await commands.run(engine, name, data)
    assert reply.ok, f"{reply.code}: {reply.error}"
    return reply.result


# ── The query ───────────────────────────────────────────────────────────────

async def test_the_query_gives_each_device_with_a_session_in_the_window_by_its_dwell(engine) -> None:
    out = await _result(engine, QUERY, from_ts=T0, to_ts=T0 + 1000)
    assert [r["address"] for r in out["recorded"]] == [KEYS, PHONE], "the longest dwell first, and the tag is outside"
    keys = out["recorded"][0]
    assert (keys["dwell_s"], keys["session_count"], keys["max_rssi"], keys["sources"]) == (600.0, 1, -58, ["office_receiver"])
    assert out["recording_oldest_ts"] == T0 and out["retention_days"] == W.retention_days(engine)


async def test_a_window_given_backwards_is_the_same_window(engine) -> None:
    forwards = await _result(engine, QUERY, from_ts=T0, to_ts=T0 + 1000)
    assert await _result(engine, QUERY, from_ts=T0 + 1000, to_ts=T0) == forwards


async def test_a_recorded_device_takes_its_label_and_its_maker_from_what_the_engine_knows(engine) -> None:
    """The label comes from the object store, by the address or by the key with the prefix. The maker and the kind
    come from the object history, and a field that the recorder holds is not replaced."""
    held = engine.data[DOMAIN]
    await held[DATA_OBJECTS].async_set(f"ble:{KEYS}", "Front door keys")
    held[DATA_OBJECT_HISTORY] = {f"ble:{KEYS}": {"company_name": "Example Maker", "device_type": "tracker", "name": "EX-1"},
                                 f"ble:{PHONE}": {"name": "Another name", "company_name": "Phone Maker"}}
    keys, phone = (await _result(engine, QUERY, from_ts=T0, to_ts=T0 + 1000))["recorded"]
    assert (keys["user_label"], keys["company_name"], keys["device_type"], keys["name"]) == ("Front door keys", "Example Maker", "tracker", "EX-1")
    assert (phone["name"], phone["company_name"]) == ("Phone", "Phone Maker"), "the recorder's own name stays"
    assert keys["best_name"] and "what_it_is" in keys and "user_label" not in phone


async def test_a_label_is_found_under_the_key_with_the_prefix_with_no_history_of_the_device(engine) -> None:
    """The object store keeps a label under the device's key, which is its address with the prefix `ble:`. The
    recorder holds the address alone, and the engine knows nothing else of the device."""
    held = engine.data[DOMAIN]
    await held[DATA_OBJECTS].async_set(f"ble:{KEYS}", "Front door keys")
    held[DATA_OBJECT_HISTORY] = {}
    keys = (await _result(engine, QUERY, from_ts=T0, to_ts=T0 + 1000))["recorded"][0]
    assert keys["user_label"] == "Front door keys"


async def test_a_rotating_address_is_found_through_its_identity_in_the_history(engine) -> None:
    """The history holds a phone with a private address under its identity key, with each address that it used. The
    recorded address takes that entry's label, by the entry's canonical id."""
    held = engine.data[DOMAIN]
    await held[DATA_OBJECTS].async_set("irk:example", "My phone")
    held[DATA_OBJECT_HISTORY] = {"irk:example": {"address": "02:00:00:5A:5A:09", "all_addresses": [PHONE.lower()],
                                                 "canonical_id": "irk:example", "device_type": "phone"}}
    phone = (await _result(engine, QUERY, from_ts=T0, to_ts=T0 + 1000))["recorded"][1]
    assert (phone["address"], phone["user_label"], phone["device_type"]) == (PHONE, "My phone", "phone")


async def test_possible_devices_are_given_only_for_a_window_that_starts_before_the_recording(engine) -> None:
    """A device that the history saw around the window, with no recorded session, is possible. For a window that the
    recorder covers whole, the list is suppressed, because each device that is alive now would be in it."""
    engine.data[DOMAIN][DATA_OBJECT_HISTORY] = {
        f"ble:{LAMP}": {"address": LAMP, "name": "Lamp", "kind": "ble", "_first_seen": T0 - 5000, "_last_seen_ts": T0 + 50},
        "ble:earlier": {"address": "02:00:00:5A:5A:05", "_first_seen": T0 - 9000, "_last_seen_ts": T0 - 8000},
        "ble:no-times": {"address": "02:00:00:5A:5A:06"},
        f"ble:{KEYS}": {"address": KEYS.lower(), "_first_seen": T0 - 100, "_last_seen_ts": T0 + 100},
        "irk:example": {"address": "02:00:00:5A:5A:09", "all_addresses": [PHONE], "_first_seen": T0 - 100, "_last_seen_ts": T0 + 200},
    }
    before = await _result(engine, QUERY, from_ts=T0 - 1000, to_ts=T0 + 1000)
    assert before["possible_suppressed"] is False
    assert [(p["key"], p["address"], p["name"], p["first_seen"], p["last_seen"]) for p in before["possible"]] == [
        (f"ble:{LAMP}", LAMP, "Lamp", T0 - 5000, T0 + 50)], "the recorded ones, the one outside and the one with no times are left out"
    covered = await _result(engine, QUERY, from_ts=T0 + 10, to_ts=T0 + 1000)
    assert covered["possible_suppressed"] is True and covered["possible"] == []


async def test_the_possible_list_is_the_newest_five_hundred(engine) -> None:
    engine.data[DOMAIN][DATA_OBJECT_HISTORY] = {
        f"ble:n{i}": {"address": f"n{i}", "_first_seen": T0 - 5000, "_last_seen_ts": T0 + i} for i in range(520)}
    possible = (await _result(engine, QUERY, from_ts=T0 - 1000, to_ts=T0 + 1000))["possible"]
    assert len(possible) == 500 and possible[0]["last_seen"] == T0 + 519 and possible[-1]["last_seen"] == T0 + 20


async def test_the_query_is_counted_while_the_report_is_on(engine) -> None:
    await _result(engine, QUERY, from_ts=T0, to_ts=T0 + 1000)
    assert "forensics_query" not in engine.counts
    await engine.data[DOMAIN][DATA_SETTINGS].async_set(telemetry_enabled=True)
    await _result(engine, QUERY, from_ts=T0, to_ts=T0 + 1000)
    assert engine.counts["forensics_query"] == 1


async def test_with_no_recorder_the_query_gives_empty_lists(engine) -> None:
    del engine.data[DOMAIN][DATA_FORENSICS]
    out = await _result(engine, QUERY, from_ts=T0, to_ts=T0 + 1000)
    assert (out["recorded"], out["possible"], out["possible_suppressed"], out["recording_oldest_ts"]) == ([], [], False, None)


@pytest.mark.parametrize("data", [{"to_ts": T0}, {"from_ts": T0}, {"from_ts": "soon", "to_ts": T0}, {"from_ts": True, "to_ts": T0}])
async def test_the_query_refuses_a_time_that_is_absent_or_no_number(engine, data) -> None:
    reply = await commands.run(engine, QUERY, data)
    assert not reply.ok and reply.code == INVALID


# ── The counts and the clear ────────────────────────────────────────────────

async def test_the_counts_are_the_recorders(engine) -> None:
    assert await _result(engine, STATS) == {"addr_count": 3, "session_count": 3, "oldest_ts": T0, "newest_ts": T0 + 7260}
    del engine.data[DOMAIN][DATA_FORENSICS]
    assert await _result(engine, STATS) == {"addr_count": 0, "session_count": 0, "oldest_ts": None, "newest_ts": None}


async def test_the_clear_removes_each_session_from_the_recorder_and_from_the_database(engine, caplog) -> None:
    recorder = engine.data[DOMAIN][DATA_FORENSICS]
    await recorder.store.async_save({"addrs": recorder.addrs})
    assert len((await stored.Store(engine.database, FORENSICS_STORE_KEY).async_load())["addrs"]) == 3
    with caplog.at_level("INFO", logger="padspan_engine.ws_forensics"):
        assert await _result(engine, CLEAR) == {"ok": True, "removed": 3}
    assert recorder.addrs == {} and (await stored.Store(engine.database, FORENSICS_STORE_KEY).async_load())["addrs"] == {}
    assert "Forensics data cleared (3 addresses removed)" in caplog.text
    assert await _result(engine, CLEAR) == {"ok": True, "removed": 0}
    del engine.data[DOMAIN][DATA_FORENSICS]
    assert await _result(engine, CLEAR) == {"ok": True, "removed": 0}


# ── The two sides ───────────────────────────────────────────────────────────

def test_the_legacy_handlers_forward_and_the_licence_commands_stay_with_the_bridge() -> None:
    root = Path(__file__).resolve().parents[2]
    rows = {row["type"]: row for row in json.loads((root / "tools/conversion/tables/commands.json").read_text(encoding="utf-8"))["commands"]}
    assert {rows[name]["side"] for name in (QUERY, STATS, CLEAR)} == {"engine"}
    legacy = (root / "custom_components/padspan_ha/ws_forensics.py").read_text(encoding="utf-8")
    assert legacy.count("await forward(hass, connection, msg)") == 3
    for name in ("ws_forensics_license_reveal", "ws_licence_homes", "ws_forensics_license_activate", "ws_trial_start"):
        assert f"async def {name}(" in legacy, name
    engines = (root / "custom_components/padspan_ha/engine/padspan_engine/ws_forensics.py").read_text(encoding="utf-8")
    assert "forensics_license" not in engines and "licence_homes" not in engines and "trial_start" not in engines
    assert "homeassistant" not in engines
