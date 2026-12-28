# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's house of beacons that send one iBeacon id: its stores on the engine's database, the air that its
receivers hear, and the engine's snapshot build at each poll.

The store of labels, the registry of devices, the object history, the guest tags and the record of the shared ids are
the engine's own stores on the engine's database. The settings, the fabric's pins and the model are stand-ins of the
same kind as the legacy house's, and `kept` holds what they saved across a restart. The bridge keeps the alert
settings: `alerts` is the bridge's copy, the engine gets their rules as the input message `alert_rules` at each start,
and the bridge answers the request `alert_move` with the rule of alert_rules.moved. After a move the engine's own
rule set says what the bridge did (shared_beacons._move_alert), so the house sends no message between two starts.

Used by tests/engine/test_shared_beacons_part2.py, tests/engine/test_ws_objects.py and, through test_ws_objects.py,
tests/engine/test_ws_calibration.py.
"""
from __future__ import annotations

import asyncio
import copy
import time
from types import SimpleNamespace
from typing import Any

from padspan_engine import alert_rules
from padspan_engine import snapshot_builder as SB
from padspan_engine.const import (DATA_ALERTS, DATA_DEVICE_REGISTRY, DATA_FABRIC, DATA_MODEL, DATA_OBJECTS,
                                  DATA_SETTINGS, DOMAIN, FABRIC_STORE_KEY, OBJECT_HISTORY_STORE_KEY, OBJECT_STORE_KEY,
                                  SETTINGS_STORE_KEY)
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.device_registry import DEVICE_REGISTRY_STORE_KEY, DeviceRegistry
from padspan_engine.object_store import ObjectStore
from padspan_engine.private_ble_resolver import PrivateBLEResolver
from padspan_engine.settings_store import DEFAULT_SETTINGS
from padspan_engine.storage import stored

T0 = 1_800_000_000.0
POLL = 5.0
FACTORY = "e2c56db5-dffb-48d2-b060-d0f5a71096e0"        # a maker's default, shared by many beacons
ROOMS = {"kit": "Kitchen", "off": "Office", "hall": "Hall", "bed": "Bedroom"}


def _ib(uuid: str, major: int, minor: int, tx: int = -59) -> str:
    raw = bytes([2, 0x15]) + bytes.fromhex(uuid.replace("-", "")) + major.to_bytes(2, "big") + minor.to_bytes(2, "big")
    return " ".join(f"0x{b:02X}" for b in raw + tx.to_bytes(1, "big", signed=True))


class Air:
    """Who sends what, and when: `period` seconds apart from `on` until `off`."""

    def __init__(self) -> None:
        self.senders: list[dict] = []

    def add(self, mac, at, ident=(FACTORY, 5, 6), *, on=0.0, off=1e12, period=1.0, said=None, name="", eddystone_first=0.0):
        self.senders.append({"mac": mac, "at": at, "ident": ident, "on": on, "off": off, "period": period,
                             "said": said, "name": name, "eddy": eddystone_first})
        return self.senders[-1]

    def adverts(self, t: float) -> list[dict]:
        out = []
        for s in self.senders:
            last_t = min(t, s["off"])
            if last_t < s["on"]:
                continue
            age = t - (s["on"] + ((last_t - s["on"]) // s["period"]) * s["period"])
            if age > 14400:
                continue
            sent_id = t - s["on"] >= s["eddy"]
            for source, rssi in s["at"].items():
                out.append({"address": s["mac"], "source": source, "rssi": rssi, "age_s": age, "name": s["name"],
                            "manufacturer_data": {"76": _ib(*s["ident"])} if sent_id and s["ident"] else {},
                            "service_data": {} if sent_id else {"0000feaa-0000-1000-8000-00805f9b34fb": _UID_FRAME},
                            "service_uuids": [], "connectable": False, "address_type": s["said"]})
        newest: dict = {}       # one row for each address and receiver, as Home Assistant keeps them
        for a in sorted(out, key=lambda a: a["age_s"]):
            newest.setdefault((a["address"], a["source"]), a)
        return list(newest.values())


# An Eddystone-UID frame, the same from every beacon of the pack.
_UID_FRAME = " ".join(["0x00", "0xE8"] + ["0x41"] * 10 + ["0x42"] * 6)


class House:
    """PadSpan's stores as the engine holds them, loaded from the engine's database at each start.

    `labels`, `history` and the registry's file are written to the database only when the database holds no such
    store yet. `followed`, `pins` and `alerts` start the stand-ins and the bridge's alert settings. `rooms` gives the
    room of each receiver."""

    def __init__(self, monkeypatch, database, data_dir, *, labels=None, followed=(), pins=None, alerts=None, history=None,
                 rooms=None) -> None:
        self.air, self.rooms = Air(), rooms or ROOMS
        # Seconds since the start, and how far the clock has been put forward or back since.
        self.t, self.put = 0.0, 0.0
        monkeypatch.setattr(time, "time", lambda: T0 + self.t + self.put)
        monkeypatch.setattr(time, "monotonic", lambda: 1000.0 + self.t)
        self.monkeypatch, self.database, self.data_dir, self.engine = monkeypatch, database, data_dir, None
        self.saves: dict[str, int] = {}
        self._count_saves()
        self.loop = asyncio.new_event_loop()
        self.kept: dict[str, Any] = {
            SETTINGS_STORE_KEY: {**DEFAULT_SETTINGS, "mac_rotation_bridging": True, "followed_addrs": list(followed)},
            FABRIC_STORE_KEY: {"beacon_positions_m": copy.deepcopy(pins or {})}}
        self._alerts: dict[str, Any] = copy.deepcopy(alerts or {})
        for key, data in ((OBJECT_STORE_KEY, {k.upper(): {"label": v} for k, v in (labels or {}).items()}),
                          (DEVICE_REGISTRY_STORE_KEY, {"devices": {}}), (OBJECT_HISTORY_STORE_KEY, history)):
            if data is not None and not self._call(stored.Store(database, key).async_written()):
                self.write_file(key, data)
        self.start()

    labels = property(lambda self: self.engine.data[DOMAIN][DATA_OBJECTS]._data)
    settings = property(lambda self: self.engine.data[DOMAIN][DATA_SETTINGS].data)
    pins = property(lambda self: self.engine.data[DOMAIN][DATA_FABRIC].data.setdefault("beacon_positions_m", {}))
    alerts = property(lambda self: self._alerts)
    # The engine's own rule of each alert, by the alert's key.
    rules = property(lambda self: dict(self.engine.data[DOMAIN][DATA_ALERTS].data))
    registry = property(lambda self: self.engine.data[DOMAIN][DATA_DEVICE_REGISTRY]._devices)
    shared = property(lambda self: self.engine.data[DOMAIN]["shared_beacons"])

    def _call(self, coro) -> Any:
        return self.loop.run_until_complete(coro)

    def _count_saves(self) -> None:
        """Counts each save of each store by its key: each `async_save` and each `async_delay_save`. The store still
        saves."""
        saves, save, delay_save = self.saves, stored.Store.async_save, stored.Store.async_delay_save

        async def _save(store, data) -> None:
            saves[store.key] = saves.get(store.key, 0) + 1
            await save(store, data)

        def _delay_save(store, data_func, delay=0) -> None:
            saves[store.key] = saves.get(store.key, 0) + 1
            delay_save(store, data_func, delay)
        self.monkeypatch.setattr(stored.Store, "async_save", _save)
        self.monkeypatch.setattr(stored.Store, "async_delay_save", _delay_save)

    def file(self, key: str) -> Any:
        """What the database holds for a store, after each delayed save is written. None for a store that was never
        written."""
        stored.flush_all()
        return self._call(stored.Store(self.database, key).async_load())

    def write_file(self, key: str, data: Any) -> None:
        """Writes a store's data to the database, as a store object saves it."""
        self._call(stored.Store(self.database, key).async_save(copy.deepcopy(data)))

    def start(self) -> None:
        """The engine (re)started: memory is gone, the database is not. Each delayed save is written first, as at the
        engine's stop."""
        if self.engine is not None:
            self.kept[SETTINGS_STORE_KEY] = copy.deepcopy(self.settings)
            self.kept[FABRIC_STORE_KEY] = {"beacon_positions_m": copy.deepcopy(self.pins)}
            stored.flush_all()
            for key, data in ((OBJECT_STORE_KEY, self.labels), (DEVICE_REGISTRY_STORE_KEY, {"devices": self.registry})):
                self.write_file(key, data)
        engine = self.engine = Engine(database=self.database, data_dir=self.data_dir)
        engine.bridge.handler = self._bridge
        objects, reg = ObjectStore(engine), DeviceRegistry(engine)
        for store in (objects, reg):
            self._call(store.async_load())
        settings = SimpleNamespace(data=copy.deepcopy(self.kept[SETTINGS_STORE_KEY]))
        settings.get = lambda k, d=None: settings.data.get(k, d)

        async def _set(**kw):
            settings.data = {**settings.data, **kw}
            self.kept[SETTINGS_STORE_KEY] = copy.deepcopy(settings.data)
        settings.async_set = _set
        fabric = SimpleNamespace(data=copy.deepcopy(self.kept[FABRIC_STORE_KEY]))
        model = SimpleNamespace(beacon_positions_m=lambda: dict(self.pins))

        async def _pin(key, x_m, y_m, floor_id, room="", kind="", label="", map_id=None, **_kw):
            if self.pin_fails:
                raise OSError("the disk is full")
            self.pins[key] = {"x_m": x_m, "y_m": y_m, "floor_id": floor_id, "room": room, "kind": kind, "label": label}

        async def _unpin(key):
            self.pins.pop(key, None)
        self.pin_fails = False
        model.async_set_beacon_position_m, model.async_remove_beacon_position_m = _pin, _unpin
        engine.data[DOMAIN] = {DATA_SETTINGS: settings, DATA_OBJECTS: objects, DATA_DEVICE_REGISTRY: reg,
                               DATA_FABRIC: fabric, DATA_MODEL: model}
        self._send_rules()
        resolver = PrivateBLEResolver(engine)

        async def _res(_e):
            return resolver
        bl = SimpleNamespace(
            known_type=lambda _a: None,
            get_snapshot=lambda max_ads=5000, max_age_s=14400: {
                "radios": [{"source": s, "name": s, "area_name": r} for s, r in self.rooms.items()],
                "advertisements": self.heard(max_age_s), "diag": {"ok": True, "errors": []}})
        self.monkeypatch.setattr(SB, "get_bluetooth_live", lambda _e: bl)
        self.monkeypatch.setattr(SB, "_get_ble_resolver", _res)

    def _send_rules(self) -> None:
        """The bridge's input message `alert_rules` at the engine's start, with the rule of each alert setting."""
        alert_rules.take_input(self.engine, {"rules": alert_rules.rules_of(self._alerts)})

    def _bridge(self, request_type: str, data: dict[str, Any]) -> messages.Result:
        """The bridge's answer to a request of the engine. It moves an alert by the rule of alert_rules.moved, and it
        does no other act."""
        if request_type != "alert_move":
            return messages.Result(ok=False, error=f"this house's bridge does no {request_type}")
        after = alert_rules.moved(self._alerts, data["old"], data["new"], data["own"])
        if after is None:
            return messages.Result(ok=True, result=False)
        self._alerts = after
        return messages.Result(ok=True, result=True)

    # What an advert's age reads after the clock was put right: worked out again from the receiver's own
    # count (True), or from the clock time it was noted at, so wrong by the step (False).
    recounted = True
    put_at = 0.0

    def heard(self, max_age_s: float) -> list[dict]:
        rows = self.air.adverts(self.t)
        for r in rows:
            if not self.recounted and self.t - r["age_s"] < self.put_at:
                r["age_s"] += self.put
        return sorted((r for r in rows if r["age_s"] <= max_age_s), key=lambda r: r["age_s"])

    def at(self, t: float) -> dict:
        """One poll at `t` seconds: {object key: object}."""
        self.t = t
        self.snap = self._call(SB._build_live_snapshot(self.engine))
        self.diag = self.snap["objects"]["summary"]["resolver"]
        assert not self.diag["errors"], self.diag["errors"]
        return {o["key"]: o for o in self.snap["objects"]["list"]}

    def run(self, start: float, end: float, each=None, step: float = POLL) -> dict:
        t, objs = start, {}
        while t <= end:
            objs = self.at(t)
            if each:
                each(t, objs)
            t += step
        return objs
