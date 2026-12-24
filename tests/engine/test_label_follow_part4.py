# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A name that follows a rotating address, on screen only (label_follow.py).

2026-11-02, on the two options for a named device whose address rotates:
"Find a better way, none of these options is acceptable." The rule: evidence
before a link, a question when it falls one short, and a wrong link that can't
touch anything stored. Each rule has its test here, the forced wrong link last.

The two cases of a person's answers over the websocket (the commands `label_link_answer`, `label_link_undo` and
`label_link_hint_off`) are in tests/engine/test_ws_objects.py.

The four cases that read the screen's copy of a build (snapshot_builder.screen_copy) are in
tests/engine/test_label_follow.py.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from padspan_engine import ha_views
from padspan_engine import label_follow as LF
from padspan_engine import snapshot_builder as SB
from padspan_engine.storage import db, stored
from padspan_engine.const import (
    DATA_CALIBRATION,
    DATA_DEVICE_REGISTRY,
    DATA_MODEL,
    DATA_OBJECT_HISTORY,
    DATA_OBJECTS,
    DATA_SETTINGS,
    DOMAIN,
    LABEL_LINKS_STORE_KEY,
)
from padspan_engine.presence_coordinator import PresenceCoordinator
from padspan_engine.private_ble_resolver import PrivateBLEResolver

A, B, C = "4A:00:00:00:00:01", "5B:00:00:00:00:02", "6C:00:00:00:00:03"
PLACE = {"kit": -50.0, "off": -70.0, "hall": -82.0}
ELSEWHERE = {"kit": -90.0, "off": -60.0, "hall": -55.0}
NOON = 1_800_000_000.0


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


# ── Rule 2: the screen, and only the screen ─────────────────────────────────

def _linked(by="evidence") -> LF.LabelLinks:
    return LF.LabelLinks({"links": {A: {"path": [{"a": B, "by": by, "ts": NOON}]}}})


class _Labels:
    def __init__(self, labels):
        self.labels = dict(labels)

    def get(self, k):
        return {"label": self.labels[k]} if k in self.labels else None

    def get_label(self, k):
        return self.labels.get(k)

    def all(self):
        return {k: {"label": v} for k, v in self.labels.items()}


class _Registry:
    def __init__(self):
        self.devices: dict = {}

    def resolve(self, key):
        return None

    def get(self, pid):
        return self.devices.get(pid)

    def get_label(self, pid):
        return None

    def get_label_by_key(self, key):
        return None

    def resolve_or_create(self, key, kind="mac", persist=False):
        return "ps_" + hashlib.sha1(str(key).encode()).hexdigest()[:12]

    def all_labeled(self):
        return {}


class _Store:
    def __init__(self):
        self.saved = None

    async def async_load(self):
        return self.saved

    async def async_save(self, data):
        self.saved = data

    def async_delay_save(self, func, delay):
        self.saved = func()


def _ads(addr, place, name, age, now):
    return [{"address": addr, "name": name, "source": s, "rssi": r, "age_s": age, "last_seen": _iso(now - age),
             "manufacturer_data": {}, "service_data": {}, "service_uuids": [], "connectable": None}
            for s, r in place.items()]


_DATABASE = None


@pytest.fixture(autouse=True)
def _engine_database(tmp_path):
    """The engine's database, for a store that a build makes itself."""
    global _DATABASE
    _DATABASE = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield
    stored.Store.waiting.clear()
    _DATABASE.close()
    _DATABASE = None


def _house(monkeypatch, *, links=None, labels=None, followed=(), points=(), pins=()):
    """The legacy helper's house, with the engine's empty views of Home Assistant's registries and the engine's
    database, as the build reads them in the engine."""
    settings = {"followed_addrs": list(followed), "mac_rotation_bridging": False}
    clock = {"t": NOON}
    hass = SimpleNamespace(data={}, states=SimpleNamespace(async_all=lambda *a: [], get=lambda e: None),
                           config_entries=SimpleNamespace(async_entries=lambda *a: []),
                           areas=ha_views.Areas(), floors=ha_views.Floors(), devices=ha_views.Devices(),
                           entities=ha_views.Entities(), database=_DATABASE)
    hass.data[DOMAIN] = {
        DATA_SETTINGS: SimpleNamespace(data=settings, get=lambda k, d=None: settings.get(k, d)),
        DATA_OBJECTS: _Labels({A: "My Car"} if labels is None else labels),
        DATA_DEVICE_REGISTRY: _Registry(),
        DATA_CALIBRATION: SimpleNamespace(data={"points": [dict(p) for p in points], "model": {}}),
        DATA_MODEL: SimpleNamespace(beacon_positions_m=lambda: dict(pins)),
        DATA_OBJECT_HISTORY: {},
        "_obj_hist_store": _Store(),
        SB._LABEL_LINKS: links if links is not None else LF.LabelLinks(),
        SB._LABEL_LINKS_STORE: _Store(),
    }
    live = {"ads": []}
    bl = SimpleNamespace(get_snapshot=lambda max_ads=5000, max_age_s=14400: {
        "radios": [{"source": s, "name": s} for s in PLACE],
        "advertisements": sorted([dict(a) for a in live["ads"]], key=lambda a: a["age_s"]),
        "diag": {"ok": True, "errors": []}})
    resolver = PrivateBLEResolver(hass)

    async def _res(_h):
        return resolver

    async def build(at, ads):
        # Set for each build: two houses in one test share the module.
        monkeypatch.setattr(SB, "get_bluetooth_live", lambda _h: bl)
        monkeypatch.setattr(SB, "_get_ble_resolver", _res)
        monkeypatch.setattr(SB.time, "time", lambda: clock["t"])
        clock["t"] = NOON + at
        live["ads"] = ads
        return await SB._build_live_snapshot(hass)

    return SimpleNamespace(engine=hass, build=build, clock=clock)


BOTH = lambda now: _ads(A, PLACE, "My Car", 900.0, now) + _ads(B, ELSEWHERE, "My Car", 1.0, now)  # noqa: E731


@pytest.mark.asyncio
async def test_a_forced_wrong_link_mixes_nothing_into_an_auto_point(monkeypatch) -> None:
    """presence_coordinator.py:4273, the path a wrong merge could poison: a pinned
    device's point reads every address in all_addresses. It gets the build's row,
    which a link never touches, so B's signal can't get in."""
    house = _house(monkeypatch, links=_linked())
    built = await house.build(0.0, BOTH(NOON))
    row = next(o for o in built["objects"]["list"] if o["key"] == f"ble:{A}")
    assert B not in (row.get("all_addresses") or []) and "label_link" not in row

    hass = MagicMock()
    cal = MagicMock()
    cal.async_add_point = AsyncMock()
    cal.async_prune_auto_points = AsyncMock()
    hass.data = {DOMAIN: {DATA_CALIBRATION: cal, DATA_MODEL: MagicMock(),
                          DATA_SETTINGS: SimpleNamespace(data={"beacon_auto_calibrate": True})}}
    coord = PresenceCoordinator(hass)
    pinned = {f"ble:{A}": {"room": "Garage", "x_m": 1.0, "y_m": 2.0, "floor_id": "main"}}
    rssi = {A: {"kit": -50.0, "off": -70.0}, B: {"kit": -90.0, "off": -60.0, "hall": -55.0}}
    import time as _t
    for _ in range(12):
        await coord._inject_beacon_calibration(_t.monotonic() + 1e6, pinned, {f"ble:{A}": row}, rssi, {})
    assert cal.async_add_point.await_count >= 1
    point = cal.async_add_point.await_args.args[0]
    assert point["device_id"] == f"ble:{A}"
    assert {r["source"]: set(r["rssi_samples"]) for r in point["scanner_readings"]} == {"kit": {-50.0}, "off": {-70.0}}


@pytest.mark.asyncio
@pytest.mark.parametrize("device,followed_on", [
    ({"manufacturer": "PadSpan HA"}, True),      # its own row in HA: PadSpan quoting itself (HA 2026.8+)
    ({"manufacturer": "Bermuda"}, False),        # another integration knows this address
])
async def test_a_named_devices_own_row_in_ha_isnt_an_identity(monkeypatch, device, followed_on) -> None:
    from padspan_engine.device_detail import is_own_device
    if followed_on:
        assert is_own_device(device)
    house = _house(monkeypatch)
    ads = _ads(A, PLACE, "My Car", 1.0, NOON)
    records = {A: {"address": A, "name": "My Car", "age_s": 1.0, "last_seen": _iso(NOON - 1.0),
                   "sources": {a["source"]: {"rssi": a["rssi"], "age_s": 1.0} for a in ads}}}
    links = house.engine.data[DOMAIN][SB._LABEL_LINKS]
    links.links[A] = {"path": [{"a": B, "by": "you", "ts": NOON}]}
    await SB._label_follow_step(house.engine, records, {}, set(), {A: device}, {})
    assert (A in links.links) is followed_on


@pytest.mark.asyncio
async def test_nothing_is_forgotten_while_the_stores_are_still_loading(monkeypatch) -> None:
    house = _house(monkeypatch, links=_linked())
    dom = house.engine.data[DOMAIN]
    labels = dom.pop(DATA_OBJECTS)
    await house.build(0.0, BOTH(NOON))
    assert dom[SB._LABEL_LINKS].current(A) == B
    dom[DATA_OBJECTS] = labels


@pytest.mark.asyncio
@pytest.mark.parametrize("root", ["4A:00:00:00:00:01", "0A:00:00:00:00:01", "CA:00:00:00:00:01"])
async def test_a_restart_keeps_a_link_and_its_answers_whatever_the_address_looks_like(monkeypatch, root) -> None:
    """The first build after a restart reads the history only later on. Until then an
    address off the air that a radio called random, and that isn't rotating-shaped,
    looked unwatched, and its link, No answers and Undo were wiped and saved so."""
    state = {"links": {root: {"path": [{"a": B, "by": "evidence", "ts": NOON - 3600}]}}, "refused": {root: [C]},
             "moves": {root: 2}, "undone": {root: {"a": C, "ts": NOON - 3600}}}
    links = LF.LabelLinks(json.loads(json.dumps(state)))
    house = _house(monkeypatch, links=links, labels={root: "My Car"})
    dom = house.engine.data[DOMAIN]
    del dom[DATA_OBJECT_HISTORY]
    dom["_obj_hist_store"].saved = {f"ble:{root}": {
        "key": f"ble:{root}", "address": root, "kind": "ble", "user_label": "My Car", "address_type": "random",
        "name": "My Car", "_last_seen_ts": NOON - 7200.0, "_cache_age_s": 0.0, "sources": {}}}
    for at in (0.0, 10.0):
        await house.build(at, [])
        assert DATA_OBJECT_HISTORY in dom and links.current(root) == B
        assert links.refused[root] == [C] and links.moves[root] == 2 and links.undone[root]["a"] == C
    assert dom[SB._LABEL_LINKS_STORE].saved is None, "nothing changed, so nothing was saved"


SHAPES = ["4A:00:00:00:00:01", "0A:00:00:00:00:01", "CA:00:00:00:00:01"]


def _silent_since(root: str, hours: float) -> dict:
    """The first address's history row, as a day's silence finds it."""
    return {f"ble:{root}": {"key": f"ble:{root}", "address": root, "kind": "ble", "user_label": "My Car",
                            "identified": True, "address_type": "random", "name": "My Car",
                            "_last_seen_ts": NOON - hours * 3600.0, "_cache_age_s": 0.0, "sources": {}}}


@pytest.mark.asyncio
@pytest.mark.parametrize("root", SHAPES)
async def test_a_no_is_kept_with_the_named_row_whatever_the_address_looks_like(monkeypatch, root) -> None:
    """A named device's row is kept however long it is silent (its label is
    found under the plain address), with or without a link to show; the No
    someone gave stays with it."""
    state = {"refused": {root: [C]}, "quiet": {root: NOON + 3600.0}}
    links = LF.LabelLinks(json.loads(json.dumps(state)))
    house = _house(monkeypatch, links=links, labels={root: "My Car"})
    dom = house.engine.data[DOMAIN]
    dom[DATA_OBJECT_HISTORY] = _silent_since(root, 25.0)
    for at in (0.0, 10.0):
        await house.build(at, [])
    assert dom[DATA_OBJECT_HISTORY][f"ble:{root}"]["user_label"] == "My Car"
    assert links.refused[root] == [C] and links.quiet[root] == NOON + 3600.0


@pytest.mark.asyncio
async def test_the_first_panel_read_after_a_restart_has_the_links(monkeypatch) -> None:
    house = _house(monkeypatch, links=_linked())
    dom = house.engine.data[DOMAIN]
    del dom[DATA_OBJECT_HISTORY]
    del dom[SB._LABEL_LINKS]
    dom[SB._LABEL_LINKS_STORE] = None
    # The legacy case gave Home Assistant's store class a stand-in that loads the links. The engine's build loads
    # them from their store on the engine's database, so the links are saved there first.
    await stored.Store(_DATABASE, LABEL_LINKS_STORE_KEY).async_save(_linked().to_state())
    await house.build(0.0, [])
    assert dom[SB._LABEL_LINKS].current(A) == B
    assert dom[SB._LABEL_LINKS_STORE] is not None, "the build did not take the links' store"


@pytest.mark.asyncio
@pytest.mark.parametrize("stronger", [True, False])
async def test_a_followed_device_keeps_its_own_row_every_poll(monkeypatch, stronger) -> None:
    """The review: a followed, unnamed device next to a same-named one had its row
    only some polls. The stronger read 121 of 240, the weaker 0 of 120."""
    a, b = "DA:00:00:00:00:01", "DA:00:00:00:00:02"
    house = _house(monkeypatch, labels={}, followed=[a])
    strong, weak = {"kit": -55.0}, {"kit": -78.0}
    for at in range(0, 200, 10):
        built = await house.build(float(at), _ads(a, strong if stronger else weak, "EX90", 1.0 if at % 20 else 2.0, NOON + at)
                                  + _ads(b, weak if stronger else strong, "EX90", 2.0 if at % 20 else 1.0, NOON + at))
        keys = {o["key"] for o in built["objects"]["list"]}
        assert f"ble:{a}" in keys, at
