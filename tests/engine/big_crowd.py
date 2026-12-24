# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine form of the big crowd of the legacy file tests/test_big_crowd.py.

The legacy fixture changed three names of the legacy harness tests/golden_snapshot.py (HISTORY_ON_DISK, LABELS and
SETTINGS), and ran the harness's six builds of the legacy build. Here the house is the file `inputs.json` of the
reference set `snapshot_builds`, which the legacy harness wrote. A copy of the set gets the same extra history rows,
the same label and the same followed addresses. Then reference/build_replay.py runs the engine's build at the same
six moments, on the same advertisements.

`builds` wraps the engine's `_build_live_snapshot` for the run, as the legacy `_builds` wrapped the legacy one, and
takes the same record after each build: the snapshot, the held answer, the held state, the held adverts and the
count of the history's strangers.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Callable

import pytest

from padspan_engine import snapshot_builder as SB
from padspan_engine.const import DATA_OBJECT_HISTORY, DOMAIN
from tests.engine.reference import build_replay

# The reference set that holds the house and the six builds of the legacy harness.
SET = "snapshot_builds"

# The harness's wall clock at its second 0 (the value `clock.wall_at_0` of inputs.json). Each history row of the
# crowd takes its times from it, as the legacy rows took them from tests/room_speed_sim.Clock.EPOCH0.
EPOCH0 = 1_790_000_000.0

# A receiver of the harness's house (tests/golden_snapshot.OFFICE).
OFFICE = "AA:00:00:00:00:03"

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


def row(addr: str, age_s: float, **extra) -> dict:
    """A history row of a device last heard `age_s` before the first build (the legacy `_row`)."""
    seen = EPOCH0 - age_s
    return {"key": "ble:" + addr, "kind": "ble", "address": addr, "name": addr, "rssi": -82,
            "sources": [{"source": OFFICE, "rssi": -82, "age_s": 0.0}], "manufacturer_data": {},
            "service_data": {}, "service_uuids": [], "connectable": False, "identified": False,
            "linked_entities": [], "device": None, "_first_seen": seen - 600.0, "_last_seen_ts": seen,
            "_cache_age_s": 0.0, **extra}


def crowd(n: int) -> dict:
    """n strangers last heard 1 to 20 hours before the first build; a radio
    said the address type of every third (type_known_pc counts them)."""
    out = {}
    for i in range(n):
        addr = "C4:5A:%02X:%02X:%02X:%02X" % ((i >> 16) & 0xFF, (i >> 8) & 0xFF, i & 0xFF, (i * 7) & 0xFF)
        out["ble:" + addr] = row(addr, 3600.0 + (i * 37) % (19 * 3600), **({"address_type": "random"} if i % 3 == 0 else {}))
    return out


def folding() -> dict:
    """Strangers the guessing merges fold: 30 on FOLD_MD (their lead heard a
    minute ago, so listed) and 20 on FOLD_HELD_MD, all hours old."""
    out = {"ble:" + FOLD_LEAD: row(FOLD_LEAD, 60.0, manufacturer_data=dict(FOLD_MD))}
    for i in range(30):
        a = "D6:5A:00:00:01:%02X" % i
        out["ble:" + a] = row(a, 3600.0 + 97 * i, manufacturer_data=dict(FOLD_MD))
    for i in range(20):
        a = "D6:5A:00:00:02:%02X" % i
        out["ble:" + a] = row(a, 5000.0 + 97 * i, manufacturer_data=dict(FOLD_HELD_MD))
    for shape, extra in MERGE_KINDS.values():
        for i, age in enumerate((60.0, 4000.0, 6000.0)):
            a = shape % i
            one = row(a, age, **{k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v)
                                 for k, v in extra.items()})
            if shape.startswith("E2"):
                one["rssi"] = -95 if i == 0 else -45      # the held ones louder: one of them leads
            out["ble:" + a] = one
    return out


def change_house(house: dict[str, Any], n: int, extra: dict | None = None, followed: tuple[str, ...] = ()) -> None:
    """The legacy `_house` on the house of inputs.json: the history file with the crowd, the folding rows, `extra`
    and the rows looked after, the label of LABELLED_ONLY, and the followed addresses (`followed`, then FOLLOWED).
    The rows go in the order in which the legacy fixture put them."""
    history = {**house["object_history_file"], **crowd(n), **folding(), **(extra or {})}
    history.update({"ble:" + a: row(a, age) for a, age in (
        (LABELLED_ONLY, 7200.0), (FOLLOWED, 7200.0), (SOON, 840.0), (NOW, 120.0))})
    history["ble:" + HA_DEVICE] = row(HA_DEVICE, 7200.0, device={"id": "d_x", "name": "Fridge"})
    history["ble:" + LINKED] = row(LINKED, 7200.0, linked_entities=["sensor.fridge_door"])
    house["object_history_file"] = history
    # The object store keeps each label under its key in upper case, as the harness made it.
    house["labels"][LABELLED_ONLY.upper()] = {"label": "Spare remote"}
    house["settings"]["followed_addrs"] = [*house["settings"]["followed_addrs"], *followed, FOLLOWED]


def builds(folder: Path, work: Path, mp: pytest.MonkeyPatch, n: int, over: int | None = None, under: int | None = None,
           start_on: bool = False, extra: dict | None = None, prep: Callable[[Any], None] | None = None,
           followed: tuple[str, ...] = ()) -> list[dict]:
    """The six builds of the reference set in `folder`, on the engine, with n strangers (and `extra` history rows):
    each build's snapshot, its held state, the held answer and adverts at that moment and the history's strangers.
    `start_on`: the switch was on before. `prep(engine)`: run before the first build. `followed`: more followed
    addresses. `over` and `under` go on `mp`, as in the legacy function. `work` is an empty folder for the copy of
    the set and the engine's data."""
    house_folder = work / "set"
    shutil.copytree(folder, house_folder)
    house = json.loads((house_folder / "inputs.json").read_text(encoding="utf-8"))
    if house["clock"]["wall_at_0"] != EPOCH0:
        raise AssertionError(f"the reference set's wall clock starts at {house['clock']['wall_at_0']}, the crowd's rows at {EPOCH0}")
    change_house(house, n, extra, followed)
    (house_folder / "inputs.json").write_text(json.dumps(house), encoding="utf-8", newline="\n")
    if over is not None:
        mp.setattr(SB, "HOLD_STRANGERS_OVER", over)
    if under is not None:
        mp.setattr(SB, "HOLD_STRANGERS_UNDER", under)
    orig = SB._build_live_snapshot
    out: list[dict] = []

    async def build(engine):
        if start_on and not out:
            engine.data[DOMAIN][SB._HOLD_ON] = True
        if prep is not None and not out:
            prep(engine)
        snap = await orig(engine)
        answer = await SB.held_objects(engine)
        hs = engine.data[DOMAIN].get(SB._HELD)
        out.append({"snap": snap, "held": answer["list"], "log": answer["log"], "hs": hs,
                    "held_keys": list(hs["ts"]) if hs else [],
                    "engine": engine,
                    "held_ads": list(await SB.held_adverts(engine)),
                    "strangers": SB._history_strangers(engine.data[DOMAIN][DATA_OBJECT_HISTORY])})
        return snap

    # The wrapper is in place for this run only, so a second run in one test wraps the engine's own build.
    run = pytest.MonkeyPatch()
    run.setattr(SB, "_build_live_snapshot", build)
    try:
        build_replay.replay_builds(house_folder, work / "data")
    finally:
        run.undo()
    return out


def keys(objs) -> set[str]:
    return {o.get("key") for o in objs}


def shown(b: dict) -> dict:
    """What the panel shows with the answer in: the update's devices, then
    the answer's, each key once."""
    out = {o["key"]: o for o in b["snap"]["objects"]["list"]}
    for o in b["held"]:
        assert o["key"] not in out, o["key"]
        out[o["key"]] = o
    return out


def as_before(b_new: dict, b_old: dict) -> None:
    """The update's devices and the answer's are the list before, row for row
    and field for field, but for the away marking the panel's update gives
    every row (ws_live_snapshot; the answer's held rows have it) and held_ts
    (a row's time, for the panel); the counts and the merges' report counts
    are the ones before."""
    old_rows = {o["key"]: o for o in b_old["snap"]["objects"]["list"]}
    now_shown = shown(b_new)
    assert set(now_shown) == set(old_rows), sorted(set(now_shown) ^ set(old_rows))[:6]
    held = keys(b_new["held"])
    for k, got in now_shown.items():
        got, want = dict(got), dict(old_rows[k])
        if k in held:
            assert got.pop("held_ts") == b_new["hs"]["ts"][k]
            assert got.pop("away") is True and got.pop("room") == ""
            want.pop("room", None)
            assert not {"_first_seen", "_last_seen_ts", "_cache_age_s"} & set(got)
        else:
            got.pop("held_ts", None)
        assert got == want, (k, sorted(f for f in set(got) | set(want) if got.get(f) != want.get(f)))
    sm, was = b_new["snap"]["objects"]["summary"], b_old["snap"]["objects"]["summary"]
    assert {k: v for k, v in sm.items() if not k.startswith("held_")} == was
    assert sm["total"] == len(old_rows)
    raw = dict(b_new["snap"].get("raw_counts") or {})
    assert raw.pop("objects_held") == sm["held_old"]
    assert raw == (b_old["snap"].get("raw_counts") or {})
