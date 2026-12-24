# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A big Bluetooth crowd (#91): past HOLD_STRANGERS_OVER strangers in the
object history, each live update carries what was heard in the last 15
minutes, everything someone looks after and every entity. The older strangers
stay in the history and come on request (snapshot_builder.held_objects,
padspan_ha/objects_held), each as the list showed it before, folded by the
guessing merges as it was. Once on it stays on down to HOLD_STRANGERS_UNDER.
Below the count nothing changes (tests/test_golden_snapshot.py holds the house
without a crowd byte for byte).

Built in the golden house (tests/golden_snapshot.py) with strangers added to
its history file, as the bench for #91 does. The crowd's first byte is 0xC4:
a static random address, not a throwaway one, and with 0x02 clear none of the
guessing merges takes it, so each is one row in either list. FOLD and
FOLD_HELD are strangers the merges do take (one maker payload on random
addresses, D4): one group led by a device heard a minute ago, one with no
member heard for hours.

The half of the history's case for the command `objects_clear_history` is in tests/engine/test_ws_objects.py
(`test_clearing_the_history_lets_go_of_what_was_kept_about_its_rows`). The factory reset's half stays here.

The rules of the crowd are in the engine's snapshot_builder.py, and the cases of the engine's build are in
tests/engine/test_big_crowd_engine.py and tests/engine/test_big_crowd_engine_part2.py, on the engine form of this
crowd (tests/engine/big_crowd.py). The cases below are the parts that stay with the bridge: the bridge's report
text, the factory reset, the registration of the two websocket handlers, and the report's field.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace as NS

import pytest

from custom_components.padspan_ha import snapshot_builder as SB
from custom_components.padspan_ha import telemetry as T
from custom_components.padspan_ha.const import DATA_OBJECT_HISTORY, DOMAIN
from tests import golden_snapshot as gsn
from tests import golden_tools as gt
from tests import room_speed_sim as sim

pytestmark = gt.FULL_EDITION_ONLY

# Not heard for 15 minutes or more at the first build, each looked after one way.
LABELLED_ONLY = "C4:EE:00:00:00:01"      # a label in the store, none in its row
FOLLOWED = "C4:EE:00:00:00:02"           # followed
HA_DEVICE = "C4:EE:00:00:00:03"          # on a Home Assistant device
LINKED = "C4:EE:00:00:00:04"             # with a linked entity
SOON = "C4:EE:00:00:00:05"               # a stranger 14 minutes old at the first build
NOW = "C4:EE:00:00:00:06"                # a stranger 2 minutes old
FOLD_LEAD = "D6:EE:00:00:00:07"          # heard a minute ago; FOLD's payload
FOLD_MD = {"117": "0x42 0x04 0x01 0x80 0x20 0x60"}
FOLD_HELD_MD = {"6": "0x01 0x09 0x20 0x02 0x22"}
# One listed device (heard a minute ago) and held ones each merge kind folds
# together (D2 an Eddystone ID, the held one louder; D3 a name; D5 Apple's
# kind of advert, D6 a service, D7 nothing at all, all three with no
# receiver's reading, so the same "scanner set").
EDDY = {"0000feaa-0000-1000-8000-00805f9b34fb": "0x00 0xe7" + " 0x11" * 10 + " 0x22" * 6}
MERGE_KINDS = {
    "D2": ("E2:EE:00:00:00:%02X", dict(service_data=EDDY)),
    "D3": ("DA:EE:00:00:01:%02X", dict(name="Galaxy Buds2")),
    "D5": ("DA:EE:00:00:02:%02X", dict(manufacturer_data={"76": "0x10 0x05 0x01 0x1c 0x2a 0x3b"}, sources=[])),
    "D6": ("DA:EE:00:00:03:%02X", dict(service_uuids=["0000fe9f-0000-1000-8000-00805f9b34fb"], sources=[])),
    "D7": ("DA:EE:00:00:04:%02X", dict(sources=[])),
}


def _row(addr: str, age_s: float, **extra) -> dict:
    seen = sim.Clock.EPOCH0 - age_s
    return {"key": "ble:" + addr, "kind": "ble", "address": addr, "name": addr, "rssi": -82,
            "sources": [{"source": gsn.OFFICE, "rssi": -82, "age_s": 0.0}], "manufacturer_data": {},
            "service_data": {}, "service_uuids": [], "connectable": False, "identified": False,
            "linked_entities": [], "device": None, "_first_seen": seen - 600.0, "_last_seen_ts": seen,
            "_cache_age_s": 0.0, **extra}


def _crowd(n: int) -> dict:
    """n strangers last heard 1 to 20 hours before the first build; a radio
    said the address type of every third (type_known_pc counts them)."""
    out = {}
    for i in range(n):
        addr = "C4:5A:%02X:%02X:%02X:%02X" % ((i >> 16) & 0xFF, (i >> 8) & 0xFF, i & 0xFF, (i * 7) & 0xFF)
        out["ble:" + addr] = _row(addr, 3600.0 + (i * 37) % (19 * 3600), **({"address_type": "random"} if i % 3 == 0 else {}))
    return out


def _folding() -> dict:
    """Strangers the guessing merges fold: 30 on FOLD_MD (their lead heard a
    minute ago, so listed) and 20 on FOLD_HELD_MD, all hours old."""
    out = {"ble:" + FOLD_LEAD: _row(FOLD_LEAD, 60.0, manufacturer_data=dict(FOLD_MD))}
    for i in range(30):
        a = "D6:5A:00:00:01:%02X" % i
        out["ble:" + a] = _row(a, 3600.0 + 97 * i, manufacturer_data=dict(FOLD_MD))
    for i in range(20):
        a = "D6:5A:00:00:02:%02X" % i
        out["ble:" + a] = _row(a, 5000.0 + 97 * i, manufacturer_data=dict(FOLD_HELD_MD))
    for shape, extra in MERGE_KINDS.values():
        for i, age in enumerate((60.0, 4000.0, 6000.0)):
            a = shape % i
            row = _row(a, age, **{k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v)
                                  for k, v in extra.items()})
            if shape.startswith("E2"):
                row["rssi"] = -95 if i == 0 else -45      # the held ones louder: one of them leads
            out["ble:" + a] = row
    return out


def _house(monkeypatch, n: int, extra: dict | None = None) -> None:
    history = {**gsn.HISTORY_ON_DISK, **_crowd(n), **_folding(), **(extra or {})}
    history.update({"ble:" + a: _row(a, age) for a, age in (
        (LABELLED_ONLY, 7200.0), (FOLLOWED, 7200.0), (SOON, 840.0), (NOW, 120.0))})
    history["ble:" + HA_DEVICE] = _row(HA_DEVICE, 7200.0, device={"id": "d_x", "name": "Fridge"})
    history["ble:" + LINKED] = _row(LINKED, 7200.0, linked_entities=["sensor.fridge_door"])
    monkeypatch.setattr(gsn, "HISTORY_ON_DISK", history)
    monkeypatch.setattr(gsn, "LABELS", {**gsn.LABELS, LABELLED_ONLY: "Spare remote"})
    monkeypatch.setattr(gsn, "SETTINGS", {**gsn.SETTINGS, "followed_addrs": [*gsn.SETTINGS["followed_addrs"], FOLLOWED]})


def _builds(monkeypatch, n: int, over: int | None = None, under: int | None = None,
            start_on: bool = False, extra: dict | None = None, prep=None) -> list[dict]:
    """The golden house's six builds with n strangers (and `extra` history
    rows): each build's snapshot, its held state, the held answer and adverts
    at that moment and the history's strangers. `start_on`: the switch was
    on before. `prep(hass)`: run before the first build."""
    _house(monkeypatch, n, extra)
    if over is not None:
        monkeypatch.setattr(SB, "HOLD_STRANGERS_OVER", over)
    if under is not None:
        monkeypatch.setattr(SB, "HOLD_STRANGERS_UNDER", under)
    orig = SB._build_live_snapshot
    out: list[dict] = []

    async def build(hass):
        if start_on and not out:
            hass.data[DOMAIN][SB._HOLD_ON] = True
        if prep is not None and not out:
            prep(hass)
        snap = await orig(hass)
        answer = await SB.held_objects(hass)
        hs = hass.data[DOMAIN].get(SB._HELD)
        out.append({"snap": snap, "held": answer["list"], "log": answer["log"], "hs": hs,
                    "held_keys": list(hs["ts"]) if hs else [],
                    "hass": hass,
                    "held_ads": list(await SB.held_adverts(hass)),
                    "strangers": SB._history_strangers(hass.data[DOMAIN][DATA_OBJECT_HISTORY])})
        return snap
    monkeypatch.setattr(SB, "_build_live_snapshot", build)
    gsn.run()
    return out


@pytest.fixture(scope="module")
def big():
    mp = pytest.MonkeyPatch()
    try:
        return _builds(mp, 2500)
    finally:
        mp.undo()


@pytest.fixture(scope="module")
def before():
    """The same house with the switch out of reach: the list as it was."""
    mp = pytest.MonkeyPatch()
    try:
        return _builds(mp, 2500, over=10**9)
    finally:
        mp.undo()


def test_the_report_counts_a_builds_listed_and_held_devices_together_and_works_nothing_out(monkeypatch, big, before):
    """objects_total, objects_by_kind, object_detail and the rest count a
    build's update and its held answer together, as they counted the list
    before: the answer ensure_snapshot worked out and the update of its build,
    also when a build has landed since; the report itself works nothing out
    (no row finished on the event loop).

    The engine's part (snapshot_builder.held_for_report, the pair that the
    report counts) is in tests/engine/test_big_crowd_engine.py. Each assertion
    here reads the bridge's report text (telemetry.build_payload)."""
    from tests import test_telemetry as TT
    from custom_components.padspan_ha.const import DATA_SETTINGS

    def boom(*_a, **_k):
        raise AssertionError("the report worked held rows out")
    monkeypatch.setattr(SB, "_finish_held", boom)
    monkeypatch.setattr(SB, "_held_row", boom)

    def report(snap, answer_of):
        h = TT._hass()
        st = h.data[DOMAIN][DATA_SETTINGS]
        st.get = lambda k, d=None: st.data.get(k, d)      # as SettingsStore reads
        h.data[DOMAIN]["snapshot_cache"] = (0.0, snap)
        if answer_of is not None:
            h.data[DOMAIN][SB._HELD_ANSWER] = {"held": answer_of["hs"], "answer": {"list": answer_of["held"]}, "at": 0.0}
        return T.build_payload(h)["env"]
    for n in (0, 1):
        was = report(before[n]["snap"], None)
        # The answer is this build's, then an earlier one's (a build landed in between).
        for env in (report(big[n]["snap"], big[n]), report(big[n + 1]["snap"], big[n])):
            assert env["objects_total"] == was["objects_total"] == len(before[n]["snap"]["objects"]["list"])
            for k in ("objects_identified", "objects_by_kind", "object_detail"):
                assert env[k] == was[k], k


def test_a_factory_reset_lets_go_of_what_was_kept_about_its_rows(monkeypatch):
    """The engine's part (snapshot_builder.forget_history_memos) is in
    tests/engine/test_big_crowd_engine_part2.py. The factory reset is the
    bridge's."""
    import homeassistant.helpers.storage as _hs
    from unittest.mock import MagicMock
    from custom_components.padspan_ha.ws_factory_reset import ws_factory_reset
    from tests.test_conversion import _FakeStore
    from tests.test_telemetry import _hass
    monkeypatch.setattr(_hs, "Store", _FakeStore)
    loop = asyncio.new_event_loop()
    for call, msg in ((ws_factory_reset, {"id": 1, "confirm": "FACTORY RESET"}),):
        h = _hass()
        dom = h.data[DOMAIN]
        dom[DATA_OBJECT_HISTORY] = {"ble:" + NOW: _row(NOW, 60.0)}
        for k in SB._HISTORY_MEMOS:
            dom[k] = {"kept": True}
        dom[SB._HELD_LOG] = log = {"seq": 3, "events": [], "cur": {"ble:" + NOW: 1.0}}
        loop.run_until_complete(call(h, MagicMock(), msg))
        assert not set(SB._HISTORY_MEMOS) & set(dom), call.__name__
        # The log stays; the next build starts it again (a new epoch): a screen asks again.
        assert dom[SB._HELD_LOG] is log


def test_the_answer_comes_over_the_websocket():
    """The part of the legacy case that stays with the bridge: websocket.py
    registers the two handlers. The answers of the two commands are in
    tests/engine/test_big_crowd_engine.py (test_the_answer_comes_over_the_command)."""
    from custom_components.padspan_ha import websocket as W
    assert W.ws_objects_held is SB.ws_objects_held and W.ws_adverts_held is SB.ws_adverts_held


def test_the_report_field_for_the_held_strangers():
    assert T.PERF_METRICS["objects_held_n"] == ("obj_held", ("p50", "max"))
    from custom_components.padspan_ha import perf_sampler as ps
    hass = NS(data={DOMAIN: {"snapshot_cache": (0.0, {"raw_counts": {"objects_held": 8800}})}})
    assert ps.padspan_sizes(hass, {}, estimate=False)["obj_held"] == 8800
