# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's command settings_set (ws_settings.py) against the record of the legacy handler.

tests/golden/settings/settings_set.jsonl holds what the legacy handler ws_settings_set did for each case of
tests/golden_settings.py. This file replays each record that the engine's part can answer, and it compares the
refusal, each call of the store's async_set with its engine keys, the case key's value after the call, the answer's
`written`, and each effect of a kind that the engine's part does, in the record's order.

The records that are not replayed, each class with its count:

    the schema refused the message             307   the bridge validates the message
    the error unauthorized                     59    the bridge checks each access rule
    the error admin_only                       203   the bridge checks Enhanced security
    the error report_locked                    1     the bridge reads the licence
    a record of one key of the bridge          255   the bridge's own key
    several keys, one of them the bridge's     4     the engine refuses a key of the bridge

The replayed records: 823. Of these, 768 end with no error, 43 with `invalid`, 9 with `invalid_format`, and 3 carry
several keys.

Each distinct effect of the replayed records, by its kind, with its count and its side:

    settings saved to disk                                 770   engine
    snapshot cache dropped                                 770   engine
    object labelled: <a followed key> = <its label>        10    engine
    object state cleared: <an unfollowed key>              2     engine
    report counter: showcase_on                            4     engine
    report counter: showcase_forest_default                2     engine
    report counter: plan_build_setting:on                  1     engine
    report counter: plan_build_setting:off                 1     engine
    task started: async_move_heights                       2     engine
    background task started: _async_rf_background          2     engine
    guest tags re-read                                     2     engine
    report: install id made sure of                        3     bridge
    report: usage and error windows started again          3     bridge
    report: run log kept                                   3     bridge
    report: run log removed                                2     bridge
    task started: _revalidate_license                      1     bridge

The record went through JSON, so each value of the engine goes through the same plain form (tests/golden_tools.py,
plain) before the comparison. The test reads each Bluetooth address of the oracle's stand-ins from the records.
"""
from __future__ import annotations

import copy
import inspect
import json
import math
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from padspan_engine import commands, guest_tags, licence, report
from padspan_engine import ws_settings as W
from padspan_engine.calibration_store import CalibrationStore
from padspan_engine.const import DATA_CALIBRATION, DATA_OBJECTS, DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.settings_store import DEFAULT_SETTINGS, SettingsStore
from padspan_engine.storage import db, stored
from padspan_engine.storage.importer import belongs_to_the_bridge
from padspan_engine.ws_common import _DATA_SNAPSHOT_CACHE

REPO = Path(__file__).resolve().parents[2]
ORACLE = REPO / "tests" / "golden" / "settings" / "settings_set.jsonl"
COMMAND = "padspan_ha/settings_set"
NOW = 1_790_000_000.0
SEVERAL = "(several keys)"
HOME = {"country": "CA", "latitude": 50.0, "longitude": -125.0}
PRO = {"tier": "pro", "addons": list(licence.ADDONS)}
SKIPPED_CODES = ("unauthorized", "admin_only", "report_locked")
ENGINE_KINDS = ("settings saved to disk", "snapshot cache dropped", "object labelled: ", "object state cleared: ",
                "report counter: ", "task started: async_move_heights", "background task started: ",
                "guest tags re-read")
BRIDGE_KINDS = ("report: ", "task started: _revalidate_license")
CLASSES = {"schema refused": 307, "error unauthorized": 59, "error admin_only": 203, "error report_locked": 1,
           "bridge key": 255, "several with a bridge key": 4, "replayed": 823}
REPLAYED = {"none": 768, "invalid": 43, "invalid_format": 9, "several": 3}
# Each replayed record that the engine answers differently, by (key, case, as, from), with the reason.
EXPECTED_FAILURES: dict[tuple[str, str, str, str], str] = {}


def records() -> list[dict[str, Any]]:
    return [json.loads(line) for line in ORACLE.read_text(encoding="utf-8").splitlines()]


def ident(record: dict[str, Any]) -> tuple[str, str, str, str]:
    return record["key"], record["case"], record["as"], json.dumps(record.get("from"), sort_keys=True)


def message(record: dict[str, Any]) -> dict[str, Any]:
    return _unplain(record.get("received", record["sent"]))


def kind(record: dict[str, Any]) -> str:
    """The class of a record: replayed, or the reason that the engine's part does not answer it."""
    if record["schema"] == "refused":
        return "schema refused"
    if record.get("error") and record["error"][0] in SKIPPED_CODES:
        return "error " + record["error"][0]
    if record["key"] != SEVERAL and belongs_to_the_bridge(record["key"]):
        return "bridge key"
    if record["key"] == SEVERAL and any(belongs_to_the_bridge(k) for k in message(record)):
        return "several with a bridge key"
    return "replayed"


def side(effect: str) -> str:
    if effect.startswith(ENGINE_KINDS):
        return "engine"
    if effect.startswith(BRIDGE_KINDS):
        return "bridge"
    raise AssertionError(f"an effect of no known kind: {effect}")


def _key(k: Any) -> str:
    if isinstance(k, str):
        return k
    if isinstance(k, (frozenset, set)):
        return "|".join(sorted(_key(x) for x in k))
    if isinstance(k, tuple):
        return "|".join(_key(x) for x in k)
    return repr(k)


def _plain(value: Any) -> Any:
    """A value in the form that the oracle stored it: tests/golden_tools.py, plain, with every digit."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else {"__float__": repr(value)}
    if isinstance(value, dict):
        return {_key(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return {"__set__": sorted((_plain(v) for v in value), key=lambda v: json.dumps(v, sort_keys=True))}
    raise TypeError(f"no stored form for {value!r:.200}")


def line(value: Any) -> str:
    """One value as the oracle's text, with its key order."""
    return json.dumps(_plain(value), ensure_ascii=True, separators=(",", ":"), allow_nan=False)


def _unplain(value: Any) -> Any:
    """A stored message as the handler got it: a float that is not finite was stored as {"__float__": text}."""
    if isinstance(value, dict):
        if set(value) == {"__float__"}:
            return float(value["__float__"])
        return {k: _unplain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_unplain(v) for v in value]
    return value


_FROM_A_SET = ("object labelled: ", "object state cleared: ")


def in_a_fixed_order(effects: list[str]) -> list[str]:
    """The oracle's order (tests/golden_settings.py, _in_a_fixed_order): each run of the objects followed or
    unfollowed in one message is sorted, because a Python set gives them in an order that changes from run to run."""
    out: list[str] = []
    i = 0
    while i < len(effects):
        prefix = next((p for p in _FROM_A_SET if effects[i].startswith(p)), None)
        j = i + 1
        while prefix and j < len(effects) and effects[j].startswith(prefix):
            j += 1
        out.extend(sorted(effects[i:j]))
        i = j
    return out


def _coro_name(coro: Any) -> str:
    """A coroutine handed to the loop, as the oracle wrote it: the function's own name and its plain arguments."""
    args = {k: v for k, v in inspect.getcoroutinelocals(coro).items()
            if isinstance(v, (str, int, float, bool)) or v is None}
    coro.close()
    return coro.__name__ + ("(" + ", ".join(f"{k}={v!r}" for k, v in args.items()) + ")" if args else "")


def advertisements(all_records: list[dict[str, Any]]) -> list[dict[str, str]]:
    """The oracle's two advertisements: the phone with the name "Tile", and the tag with no name. The phone is the
    value of the case "as meant" of locate_self_key, and the tag is the other followed key of the case "one
    unfollowed" of followed_addrs."""
    phone = next(r["sent"]["locate_self_key"] for r in all_records
                 if r["key"] == "locate_self_key" and r["case"] == "as meant" and r["as"] == "admin")
    held = next(r["from"]["followed_addrs"] for r in all_records
                if r["key"] == "followed_addrs" and r["case"] == "one unfollowed")
    tag = next(k for k in held if k != phone)
    return [{"address": phone, "name": "Tile"}, {"address": tag, "name": ""}]


def test_each_class_of_the_records_has_its_count() -> None:
    """Each record is replayed or skipped for one stated reason, and each count is as the docstring says."""
    found: dict[str, int] = {}
    replayed: dict[str, int] = {}
    for r in records():
        found[kind(r)] = found.get(kind(r), 0) + 1
        if kind(r) == "replayed":
            sort = "several" if r["key"] == SEVERAL else (r["error"][0] if r.get("error") else "none")
            replayed[sort] = replayed.get(sort, 0) + 1
    assert found == CLASSES
    assert replayed == REPLAYED


def test_each_effect_of_the_replayed_records_has_a_side() -> None:
    """Each effect of a replayed record is of a kind that the docstring's table names."""
    for r in records():
        if kind(r) == "replayed":
            for effect in r["effects"]:
                side(effect)


@pytest.fixture
def engine_house(tmp_path):
    """An engine on its own database with the settings store, and the oracle's stand-ins for each other object."""
    connection = db.open_database(tmp_path / db.DATABASE_NAME)
    engine = Engine(database=connection, data_dir=tmp_path, config_dir=None)
    engine.data[DOMAIN] = {DATA_SETTINGS: SettingsStore(engine)}
    yield engine
    stored.Store.waiting.clear()
    connection.close()


async def test_the_engine_answers_each_replayed_record_as_the_legacy_handler_did(engine_house, monkeypatch) -> None:
    """Each replayed record: the refusal, the calls of async_set with their engine keys, the case key's value after
    the call, the answer's `written`, and each effect of the engine's kinds, in order."""
    engine = engine_house
    every = records()
    box: dict[str, Any] = {"effects": [], "written": []}

    def note(text: str):
        def _f(*args, **kw):
            plain = [a for a in args[1:] if isinstance(a, (str, int, float, bool))]
            box["effects"].append(text + (": " + ", ".join(str(a) for a in plain) if plain else ""))
        return _f

    def _task(coro, *args, **kw):
        box["effects"].append("task started: " + _coro_name(coro))
        return SimpleNamespace(done=lambda: False)

    def _background(coro, *args, **kw):
        box["effects"].append("background task started: " + _coro_name(coro))
        return SimpleNamespace(done=lambda: False)

    real_invalidate = W._invalidate_snapshot_cache

    def _invalidate(eng):
        box["effects"].append("snapshot cache dropped")
        return real_invalidate(eng)

    live = SimpleNamespace(get_snapshot=lambda **kw: {"advertisements": advertisements(every)})
    monkeypatch.setattr(report, "bump", note("report counter"))
    monkeypatch.setattr(guest_tags, "refresh", note("guest tags re-read"))
    monkeypatch.setattr(W, "_invalidate_snapshot_cache", _invalidate)
    monkeypatch.setattr(W, "get_bluetooth_live", lambda _engine: live)
    monkeypatch.setattr(time, "time", lambda: NOW)
    monkeypatch.setattr(engine, "async_create_task", _task)
    monkeypatch.setattr(engine, "async_create_background_task", _background)

    st = engine.data[DOMAIN][DATA_SETTINGS]
    real_save, real_set = st.store.async_save, st.async_set

    async def _save(data):
        box["effects"].append("settings saved to disk")
        await real_save(data)

    async def _set(**kw):
        box["written"].append(copy.deepcopy(kw))
        return await real_set(**kw)

    monkeypatch.setattr(st.store, "async_save", _save)
    monkeypatch.setattr(st, "async_set", _set)

    async def _label(key, label):
        box["effects"].append(f"object labelled: {key} = {label!r}")

    differ: dict[tuple[str, str, str, str], list[str]] = {}
    replayed = 0
    for r in every:
        if kind(r) != "replayed":
            continue
        replayed += 1
        box["effects"], box["written"] = [], []
        start = r.get("from") or {}
        st.data = {**copy.deepcopy(DEFAULT_SETTINGS),
                   **{k: copy.deepcopy(v) for k, v in start.items() if not belongs_to_the_bridge(k)}}
        dom = engine.data[DOMAIN]
        dom["presence_coordinator"] = SimpleNamespace(
            clear_object_state=lambda key: box["effects"].append(f"object state cleared: {key}"))
        dom[DATA_OBJECTS] = SimpleNamespace(get=lambda key: None, async_set=_label)
        dom[DATA_CALIBRATION] = CalibrationStore(engine)
        dom[_DATA_SNAPSHOT_CACHE] = {"a": "cached snapshot"}
        if "forensics_license_key" in start:
            licence.take_input(engine, PRO)
        else:
            dom.pop(licence.FEATURES, None)
        engine.home = dict(HOME)

        reply = await commands.run(engine, COMMAND, {"id": 1, "type": COMMAND, **message(r)})
        problems: list[str] = []
        got_error = None if reply.ok else [reply.code, reply.error]
        if line(got_error) != line(r["error"]):
            problems.append(f"error {got_error!r} for {r['error']!r}")
        want_written = [{k: v for k, v in call.items() if not belongs_to_the_bridge(k)} for call in r["written"]]
        if line(box["written"]) != line(want_written):
            problems.append(f"written {line(box['written'])} for {line(want_written)}")
        if r["key"] != SEVERAL and line(st.data.get(r["key"], "<no such setting>")) != line(r["after"]):
            problems.append(f"after {line(st.data.get(r['key'], '<no such setting>'))} for {line(r['after'])}")
        if reply.ok and line(reply.result["written"]) != line(want_written[-1] if want_written else None):
            problems.append(f"answer {line(reply.result['written'])}")
        want_effects = [e for e in in_a_fixed_order(r["effects"]) if side(e) == "engine"]
        got_effects = in_a_fixed_order(box["effects"])
        if got_effects != want_effects:
            problems.append(f"effects {got_effects} for {want_effects}")
        if problems:
            differ[ident(r)] = problems
    assert replayed == CLASSES["replayed"]
    unexpected = {k: v for k, v in differ.items() if k not in EXPECTED_FAILURES}
    assert not unexpected, "\n".join(f"{k}: {v}" for k, v in unexpected.items())
    assert sorted(set(EXPECTED_FAILURES) - set(differ)) == [], "an expected failure passes now"
