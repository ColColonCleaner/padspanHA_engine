# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A name that follows a rotating address, on screen only (label_follow.py).

2026-11-02, on the two options for a named device whose address rotates:
"Find a better way, none of these options is acceptable." The rule: evidence
before a link, a question when it falls one short, and a wrong link that can't
touch anything stored. Each rule has its test here, the forced wrong link last.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.padspan_ha import label_follow as LF
from custom_components.padspan_ha import snapshot_builder as SB
from custom_components.padspan_ha import telemetry as T
from custom_components.padspan_ha import ws_objects as WO
from custom_components.padspan_ha.const import (
    DATA_CALIBRATION,
    DATA_DEVICE_REGISTRY,
    DATA_MODEL,
    DATA_OBJECT_HISTORY,
    DATA_OBJECTS,
    DATA_SETTINGS,
    DOMAIN,
)
from custom_components.padspan_ha.merge_guard import MergeGuard
from custom_components.padspan_ha.presence_coordinator import PresenceCoordinator
from custom_components.padspan_ha.private_ble_resolver import PrivateBLEResolver

A, B, C = "4A:00:00:00:00:01", "5B:00:00:00:00:02", "6C:00:00:00:00:03"
PLACE = {"kit": -50.0, "off": -70.0, "hall": -82.0}
ELSEWHERE = {"kit": -90.0, "off": -60.0, "hall": -55.0}
NOON = 1_800_000_000.0
_ROOT = Path(__file__).resolve().parents[1]
_WWW = _ROOT / "custom_components" / "padspan_ha" / "www" / "padspan-ha"


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


class Air:
    """What the radios hear, poll by poll. heard() says an address sounded now."""

    def __init__(self, watched=(A), claimed=None, proven=None, state=None) -> None:
        self.t = NOON
        self.links = LF.LabelLinks(state)
        self.watched = {a: None for a in ([watched] if isinstance(watched, str) else watched)}
        self.claimed = set(self.watched) if claimed is None else set(claimed)
        self.proven = set(proven or ())
        self.heard_at: dict[str, tuple[float, dict]] = {}
        self.events: list[str] = []

    def heard(self, addr, place=PLACE, name="My Car", md=None, sd=None, su=None, kind=None) -> None:
        rec = {"address": addr, "name": name if name else addr, "manufacturer_data": md or {},
               "service_data": sd or {}, "service_uuids": su or []}
        if kind:
            rec["address_type"] = kind
        self.heard_at[addr] = (self.t, {"rec": rec, "place": dict(place)})

    def poll(self, dt=0.0) -> list[str]:
        self.t += dt
        records = {}
        for addr, (ts, entry) in self.heard_at.items():
            age = self.t - ts
            records[addr] = {**entry["rec"], "age_s": age, "last_seen": _iso(ts),
                             "sources": {s: {"rssi": r, "age_s": age} for s, r in entry["place"].items()}}
        out = self.links.step(self.t, records, self.watched, proven=self.proven, claimed=self.claimed)
        self.events += out
        return out

    def run(self, seconds, step=10.0, each=None) -> None:
        end = self.t + seconds
        while self.t < end:
            if each:
                each()
            self.poll(step)


def _hand_over(air: Air, new=B, old=A, **kw) -> None:
    """The old address is heard a while, stops, and the new one starts at once."""
    old_kw = kw.pop("old_kw", {})
    air.poll()
    air.run(30, each=lambda: air.heard(old, **old_kw))
    air.heard(new, **kw)
    air.run(400, each=lambda: air.heard(new, **kw))


def _asked_then_stopped(air: Air) -> None:
    """A question open on B, then B stops too."""
    air.poll()
    air.run(30, each=lambda: air.heard(A))
    air.heard(B, place=ELSEWHERE)
    air.run(280, each=lambda: air.heard(B, place=ELSEWHERE))
    assert air.links.asks[A]["a"] == B
    air.run(160)


# ── Rule 3: ask instead of guess ────────────────────────────────────────────

def _weak(air: Air) -> None:
    """Same maker, kind, moment and place; nothing to compare it by."""
    md = {"76": "0x10 0x05 0x01"}
    _hand_over(air, name="", md=md, old_kw={"name": "", "md": md})


def _crowded(monkeypatch, budget, watched=5, others=50) -> Air:
    """Devices that each stop and start again on a new address, among others."""
    monkeypatch.setattr(LF, "SCAN_BUDGET", budget)
    olds = [f"4A:00:00:00:01:{i:02X}" for i in range(watched)]
    air = Air(watched=olds)
    air.poll()

    def all_old():
        for i, old in enumerate(olds):
            air.heard(old, name=f"Device {i}")
        for i in range(others):
            air.heard(f"7A:00:00:00:02:{i:02X}", name=f"Stranger {i}")
    air.run(30, each=all_old)
    return air


def _start_new(air: Air, watched=5) -> dict:
    news = {f"4A:00:00:00:01:{i:02X}": f"5B:00:00:00:03:{i:02X}" for i in range(watched)}

    def all_new():
        for i, new in enumerate(news.values()):
            air.heard(new, name=f"Device {i}")
    all_new()
    air.run(10, each=all_new)
    return news, all_new


# ── Rule 3b: what a No covers, and how often it asks ────────────────────────
# The owner, by form, 2026-11-03: "That device, for a week". No more questions about
# that named device for 7 days, clear evidence can still link it, and otherwise at
# most 1 question per named device per day. It was 95 a day at 15-minute rotations.

ONE_RECEIVER = {"kit": -50.0}       # a link can never happen, so each rotation could ask
ROTATE_S = 900.0
DAY = 86400.0
D = "4D:00:00:00:00:04"


class Rotor:
    """A device on a new address every 15 minutes, keeping its name. Its old address
    stops at once, as a rotation does."""

    def __init__(self, air: Air, name="My Car", place=ONE_RECEIVER, prefix="5B") -> None:
        self.air, self.name, self.place, self.prefix = air, name, place, prefix
        self.n, self.cur, self.since = 0, None, 0.0

    def tick(self) -> None:
        if self.cur is None or self.air.t - self.since >= ROTATE_S:
            if self.cur:
                del self.air.heard_at[self.cur]
            self.n += 1
            self.cur = f"{self.prefix}:00:00:00:{self.n >> 8:02X}:{self.n & 0xFF:02X}"
            self.since = self.air.t
        self.air.heard(self.cur, name=self.name, place=self.place)


def _run_rotors(air: Air, seconds: float, rotors, roots=(A), answer=None, step=30.0) -> list[tuple[float, str, str]]:
    """Runs the rotations. Every question put up, as (when, device, address)."""
    roots = [roots] if isinstance(roots, str) else list(roots)
    asked: list[tuple[float, str, str]] = []
    shown = {root: (air.links.asks.get(root) or {}).get("ts") for root in roots}
    end = air.t + seconds
    while air.t < end:
        for rotor in rotors:
            rotor.tick()
        air.poll(step)
        for root in roots:
            ask = air.links.asks.get(root)
            if ask and ask["ts"] != shown[root]:
                shown[root] = ask["ts"]
                asked.append((ask["ts"], root, ask["a"]))
                if answer is not None:
                    assert air.links.answer(root, ask["a"], answer, air.t) is True
    return asked


def _first_stopped(air: Air, addr=A, place=ONE_RECEIVER, name="My Car") -> None:
    air.poll()
    air.run(30, each=lambda: air.heard(addr, place=place, name=name))
    del air.heard_at[addr]


def _restarted(air: Air, last_heard: float, drop=()) -> None:
    """The file as saved, a new run, and the first address known from its history."""
    state = json.loads(json.dumps(air.links.to_state()))
    for name in drop:
        state.pop(name)
    air.links = LF.LabelLinks(state)
    air.watched = {A: {"name": "My Car", "address": A, "_last_seen_ts": last_heard, "_cache_age_s": 0.0}}


@pytest.mark.asyncio
async def test_a_no_through_the_websocket_is_saved_with_the_links(monkeypatch) -> None:
    links = LF.LabelLinks({"asks": {A: {"a": B, "why": "gap", "ts": NOON}}})
    house = _house(monkeypatch, links=links)
    monkeypatch.setattr(WO, "_bump", lambda h, e, n=1: None)
    monkeypatch.setattr(WO, "_invalidate_snapshot_cache", lambda h: None)
    conn, sent = _conn()
    await WO.ws_label_link_answer(house.hass, conn, {"id": 1, "key": f"ble:{A}", "address": B, "same": False})
    assert sent["result"]["same"] is False
    saved = house.hass.data[DOMAIN][SB._LABEL_LINKS_STORE].saved
    assert LF.LabelLinks(saved).quiet[A] == links.quiet[A] and saved["refused"][A] == [B]


@pytest.mark.asyncio
async def test_a_factory_reset_clears_the_week(monkeypatch) -> None:
    import homeassistant.helpers.storage as hs

    from custom_components.padspan_ha.ws_factory_reset import ws_factory_reset
    from tests.test_maker_lookup_reset import _Store as Disk
    from tests.test_telemetry import _hass

    Disk.files = {}
    monkeypatch.setattr(hs, "Store", Disk)
    hass = _hass()
    links = await SB._label_links(hass)
    links.asks[A] = {"a": B, "why": "gap", "ts": NOON}
    assert links.answer(A, B, False, NOON) is True
    SB._label_links_save(hass, links)
    assert Disk.files["padspan_ha.label_links"]["quiet"][A] == NOON + LF.NO_QUIET_S

    await ws_factory_reset(hass, MagicMock(), {"id": 1, "confirm": "FACTORY RESET"})

    after = await SB._label_links(hass)
    assert after is not links and after.quiet == {} and after.refused == {}


# ── Rule 4: the pointer to the real fix ─────────────────────────────────────

def _row(addr, **kw) -> dict:
    return {"key": f"ble:{addr}", "kind": "ble", "address": addr, "name": addr, "rssi": -80, "age_s": 500.0, **kw}


def test_it_points_at_the_existing_private_ble_help() -> None:
    src = (_WWW / "views" / "device_name.js").read_text(encoding="utf-8")
    assert 'act.showHelp("private_ble")' in src
    assert "private_ble: {" in (_WWW / "help_content.js").read_text(encoding="utf-8")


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


def _house(monkeypatch, *, links=None, labels=None, followed=(), points=(), pins=()):
    settings = {"followed_addrs": list(followed), "mac_rotation_bridging": False}
    clock = {"t": NOON}
    hass = SimpleNamespace(data={}, states=SimpleNamespace(async_all=lambda *a: [], get=lambda e: None),
                           config_entries=SimpleNamespace(async_entries=lambda *a: []))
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

    async def panel(built):
        conn = MagicMock()

        async def _snap(_h):
            return built

        with patch.object(SB, "_live_snapshot", _snap), \
                patch("custom_components.padspan_ha.perf_sampler.note_snapshot_request", lambda h: None):
            await SB.ws_live_snapshot(hass, conn, {"id": 1})
        return conn.send_result.call_args[0][1]["snapshot"]

    return SimpleNamespace(hass=hass, build=build, panel=panel, clock=clock)


def _stored(hass) -> str:
    """Everything that holds calibration or identity, to the byte."""
    dom = hass.data[DOMAIN]
    return json.dumps({"cal": dom[DATA_CALIBRATION].data, "labels": dom[DATA_OBJECTS].labels,
                       "reg": dom[DATA_DEVICE_REGISTRY].devices, "settings": dom[DATA_SETTINGS].data,
                       "history": dom[DATA_OBJECT_HISTORY]}, sort_keys=True, default=str)


POINTS = [{"id": "p1", "device_id": f"ble:{A}", "map_id": "m", "x_frac": 0.25, "y_frac": 0.5, "source": "auto",
           "scanner_readings": [{"source": "kit", "mean_rssi": -50.5, "std_rssi": 1.5}]}]
BOTH = lambda now: _ads(A, PLACE, "My Car", 900.0, now) + _ads(B, ELSEWHERE, "My Car", 1.0, now)  # noqa: E731


@pytest.mark.asyncio
async def test_a_forced_wrong_link_changes_nothing_the_stores_or_the_presence_poll_see(monkeypatch) -> None:
    """B is another device entirely, in another part of the house. Run the same
    polls with the wrong link and without: what _live_snapshot hands the presence
    poll, and everything stored, must be the same to the byte."""
    def run_points():
        return [dict(p) for p in POINTS]

    plain = _house(monkeypatch, points=run_points())
    wrong = _house(monkeypatch, points=run_points(), links=_linked())
    for at in (0.0, 10.0, 20.0):
        built_plain = await plain.build(at, BOTH(NOON + at))
        built_wrong = await wrong.build(at, BOTH(NOON + at))
        for built in (built_plain, built_wrong):
            built.pop("generated_at", None)
        assert json.dumps(built_wrong["objects"], sort_keys=True, default=str) == \
            json.dumps(built_plain["objects"], sort_keys=True, default=str)
    assert _stored(wrong.hass) == _stored(plain.hass)

    # The panel's copy does change, and the build it came from doesn't.
    before = json.dumps(built_wrong["objects"], sort_keys=True, default=str)
    shown = await wrong.panel(built_wrong)
    rows = {o["key"]: o for o in shown["objects"]["list"]}
    assert rows[f"ble:{A}"]["label_link"]["address"] == B and f"ble:{B}" not in rows
    assert json.dumps(built_wrong["objects"], sort_keys=True, default=str) == before
    assert _stored(wrong.hass) == _stored(plain.hass)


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


def test_nothing_that_stores_or_alerts_reads_a_link() -> None:
    """The separation by construction: who may even name this module."""
    pkg = _ROOT / "custom_components" / "padspan_ha"
    readers = {p.name for p in pkg.glob("*.py")
               if p.name != "label_follow.py"
               and any(w in p.read_text(encoding="utf-8") for w in ("label_follow", "label_links", "label_link", "_label_links"))}
    # quiet_errors.py only lists the names of snapshot_builder.py's counted handlers (SITES). phone_report.py
    # reads how far a followed phone's link has moved, for the opt-in report's counts, and writes nothing.
    assert readers == {"snapshot_builder.py", "ws_objects.py", "ws_factory_reset.py", "websocket.py", "telemetry.py", "const.py",
                       "quiet_errors.py", "phone_report.py"}
    for name in ("presence_coordinator.py", "calibration_store.py", "capture_store.py", "adaptive_store.py",
                 "device_registry.py", "object_store.py", "alert_store.py", "movement_store.py", "traceback_store.py",
                 "ws_follow.py", "sensor.py", "device_tracker.py", "ws_calibration.py", "ws_capture.py"):
        src = (pkg / name).read_text(encoding="utf-8")
        assert "label_link" not in src and "label_follow" not in src, name


def test_the_panels_calibration_never_reads_a_link() -> None:
    """Calibration's own capture matches adverts by address and all_addresses in
    the browser, so a link must stay out of those fields and out of that screen."""
    assert "label_link" not in (_WWW / "views" / "calibration.js").read_text(encoding="utf-8")
    src = (_ROOT / "custom_components" / "padspan_ha" / "label_follow.py").read_text(encoding="utf-8")
    fields = src.split("_LIVE_FIELDS = (")[1].split(")")[0]
    for identity in ('"address"', '"all_addresses"', '"key"', '"canonical_id"', '"padspan_id"', '"user_label"', '"identified"'):
        assert identity not in fields


@pytest.mark.asyncio
async def test_a_real_hand_over_through_the_builder_and_the_panel(monkeypatch) -> None:
    """Named A stops, B starts in the same place: the screen has one row by evening,
    the history still holds A with its label, and nothing else was told."""
    house = _house(monkeypatch)
    now = NOON
    for at in (0.0, 10.0, 20.0, 30.0):
        await house.build(at, _ads(A, PLACE, "My Car", 1.0, NOON + at))
    built = None
    for at in range(40, 400, 10):
        built = await house.build(float(at), _ads(A, PLACE, "My Car", at - 30 + 1.0, NOON + at)
                                  + _ads(B, PLACE, "My Car", 1.0, NOON + at))
    links = house.hass.data[DOMAIN][SB._LABEL_LINKS]
    assert links.current(A) == B
    assert {o["key"] for o in built["objects"]["list"]} >= {f"ble:{A}", f"ble:{B}"}
    shown = await house.panel(built)
    rows = {o["key"]: o for o in shown["objects"]["list"]}
    assert f"ble:{B}" not in rows
    assert rows[f"ble:{A}"]["user_label"] == "My Car" and rows[f"ble:{A}"]["age_s"] < 10
    assert rows[f"ble:{A}"]["address"] == A
    assert house.hass.data[DOMAIN][SB._LABEL_LINKS_STORE].saved["links"][A]["path"][0]["a"] == B
    assert now == NOON


def test_named_and_followed_comes_from_all_three_places_and_only_plain_addresses() -> None:
    saved = {"ps_1": {"label": "Bag", "identities": [{"kind": "mac", "value": f"ble:{C}"}]},
             "ps_2": {"label": "Phone", "identities": [{"kind": "irk", "value": "irk:abc"}, {"kind": "mac", "value": "AA:AA:AA:AA:AA:AA"}]},
             "ps_3": {"label": "Tag", "identities": [{"kind": "ibeacon", "value": "ibeacon:u:1:2"}]}}
    dom = {DATA_SETTINGS: SimpleNamespace(data={"followed_addrs": [B.lower(), "IBEACON:U:1:2"]}),
           DATA_OBJECTS: _Labels({A: "My Car", "IBEACON:X:1:2": "Beacon"}),
           DATA_DEVICE_REGISTRY: SimpleNamespace(all_labeled=lambda: saved)}
    assert SB._named_or_followed(dom) == {A, B, C}


@pytest.mark.asyncio
@pytest.mark.parametrize("device,followed_on", [
    ({"manufacturer": "PadSpan HA"}, True),      # its own row in HA: PadSpan quoting itself (HA 2026.8+)
    ({"manufacturer": "Bermuda"}, False),        # another integration knows this address
])
async def test_a_named_devices_own_row_in_ha_isnt_an_identity(monkeypatch, device, followed_on) -> None:
    from custom_components.padspan_ha.device_detail import is_own_device
    if followed_on:
        assert is_own_device(device)
    house = _house(monkeypatch)
    ads = _ads(A, PLACE, "My Car", 1.0, NOON)
    records = {A: {"address": A, "name": "My Car", "age_s": 1.0, "last_seen": _iso(NOON - 1.0),
                   "sources": {a["source"]: {"rssi": a["rssi"], "age_s": 1.0} for a in ads}}}
    links = house.hass.data[DOMAIN][SB._LABEL_LINKS]
    links.links[A] = {"path": [{"a": B, "by": "you", "ts": NOON}]}
    await SB._label_follow_step(house.hass, records, {}, set(), {A: device}, {})
    assert (A in links.links) is followed_on


@pytest.mark.asyncio
async def test_nothing_is_forgotten_while_the_stores_are_still_loading(monkeypatch) -> None:
    house = _house(monkeypatch, links=_linked())
    dom = house.hass.data[DOMAIN]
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
    dom = house.hass.data[DOMAIN]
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
@pytest.mark.parametrize("hours", [25.0, 72.0])
async def test_a_moved_name_stays_on_screen_long_after_the_first_address_stops(monkeypatch, root, hours) -> None:
    """Labels are stored under the plain address and a row looks itself up as ble:...,
    so a row aged out after a day, and with no row the notes went too for two shapes."""
    state = {"links": {root: {"path": [{"a": B, "by": "evidence", "ts": NOON - hours * 3600.0 + 60.0}]}},
             "refused": {root: [C]}, "moves": {root: 1}, "quiet": {root: NOON + 3600.0}}
    links = LF.LabelLinks(json.loads(json.dumps(state)))
    house = _house(monkeypatch, links=links, labels={root: "My Car"})
    house.hass.data[DOMAIN][DATA_OBJECT_HISTORY] = _silent_since(root, hours)
    for at in (0.0, 10.0):
        built = await house.build(at, _ads(B, PLACE, "My Car", 1.0, NOON + at))
    rows = {o["key"]: o for o in (await house.panel(built))["objects"]["list"]}
    assert f"ble:{B}" not in rows, "the new address is folded into the name's row"
    assert rows[f"ble:{root}"]["user_label"] == "My Car" and rows[f"ble:{root}"]["label_link"]["address"] == B
    assert links.current(root) == B and links.refused[root] == [C] and links.quiet[root] == NOON + 3600.0


@pytest.mark.asyncio
@pytest.mark.parametrize("root", SHAPES)
async def test_a_no_is_kept_with_the_named_row_whatever_the_address_looks_like(monkeypatch, root) -> None:
    """A named device's row is kept however long it is silent (its label is
    found under the plain address), with or without a link to show; the No
    someone gave stays with it."""
    state = {"refused": {root: [C]}, "quiet": {root: NOON + 3600.0}}
    links = LF.LabelLinks(json.loads(json.dumps(state)))
    house = _house(monkeypatch, links=links, labels={root: "My Car"})
    dom = house.hass.data[DOMAIN]
    dom[DATA_OBJECT_HISTORY] = _silent_since(root, 25.0)
    for at in (0.0, 10.0):
        await house.build(at, [])
    assert dom[DATA_OBJECT_HISTORY][f"ble:{root}"]["user_label"] == "My Car"
    assert links.refused[root] == [C] and links.quiet[root] == NOON + 3600.0


@pytest.mark.asyncio
async def test_no_row_no_question_so_the_report_doesnt_count_one_nobody_saw(monkeypatch) -> None:
    links = LF.LabelLinks()
    house = _house(monkeypatch, links=links)
    bumped: list[str] = []
    monkeypatch.setattr(T, "bump", lambda h, e, n=1: bumped.append(e))
    dom = house.hass.data[DOMAIN]
    dom[DATA_OBJECT_HISTORY] = _silent_since(A, 23.9)
    await house.build(0.0, _ads(A, PLACE, "My Car", 86040.0, NOON))     # it knows how A sounded
    links._last[A] = {"ts": NOON - 25 * 3600.0, "rssi": {}, "rec": {"name": "My Car", "address": A}}
    dom[DATA_OBJECT_HISTORY] = {}
    await house.build(10.0, [])
    await house.build(20.0, _ads(B, PLACE, "My Car", 1.0, NOON + 20.0))
    await house.build(30.0, _ads(B, PLACE, "My Car", 1.0, NOON + 30.0))
    assert A not in links.asks and "label_link_asked" not in bumped and A not in links.quiet


@pytest.mark.asyncio
async def test_an_open_question_keeps_the_row_it_shows_on(monkeypatch) -> None:
    links = LF.LabelLinks({"asks": {A: {"a": B, "why": "gap", "ts": NOON - 600.0}}})
    house = _house(monkeypatch, links=links)
    house.hass.data[DOMAIN][DATA_OBJECT_HISTORY] = _silent_since(A, 25.0)
    built = await house.build(0.0, _ads(B, PLACE, "My Car", 1.0, NOON))
    rows = {o["key"]: o for o in (await house.panel(built))["objects"]["list"]}
    assert rows[f"ble:{A}"]["label_asking"]["address"] == B and rows[f"ble:{B}"]["label_ask"]["label"] == "My Car"


@pytest.mark.asyncio
async def test_the_first_panel_read_after_a_restart_has_the_links(monkeypatch) -> None:
    house = _house(monkeypatch, links=_linked())
    dom = house.hass.data[DOMAIN]
    del dom[DATA_OBJECT_HISTORY]
    del dom[SB._LABEL_LINKS]
    dom[SB._LABEL_LINKS_STORE] = None
    with patch("homeassistant.helpers.storage.Store", lambda *a, **k: SimpleNamespace(
            async_load=AsyncMock(return_value=_linked().to_state()))):
        await house.build(0.0, [])
    assert dom[SB._LABEL_LINKS].current(A) == B


# ── A person's answers, over the websocket ──────────────────────────────────

def _conn():
    sent: dict = {}
    return SimpleNamespace(send_result=lambda i, r: sent.update(result=r),
                           send_error=lambda i, c, m: sent.update(error=c)), sent


@pytest.mark.asyncio
async def test_the_websocket_answers_and_the_report_counts(monkeypatch) -> None:
    links = LF.LabelLinks({"asks": {A: {"a": B, "why": "gap", "ts": NOON}}})
    house = _house(monkeypatch, links=links)
    bumped: list[str] = []
    monkeypatch.setattr(WO, "_bump", lambda h, e, n=1: bumped.append(e))
    monkeypatch.setattr(WO, "_invalidate_snapshot_cache", lambda h: None)
    conn, sent = _conn()
    await WO.ws_label_link_answer(house.hass, conn, {"id": 1, "key": f"ble:{A}", "address": B.lower(), "same": True})
    assert sent["result"]["current"] == B and links.current(A) == B and bumped == ["label_link_yes"]
    conn, sent = _conn()
    await WO.ws_label_link_undo(house.hass, conn, {"id": 2, "key": f"ble:{A}"})
    assert sent["result"]["current"] == A and links.current(A) == A and bumped[-1] == "label_link_undone"
    conn, sent = _conn()
    await WO.ws_label_link_undo(house.hass, conn, {"id": 3, "key": f"ble:{A}"})
    assert sent["error"] == "not_linked"
    conn, sent = _conn()
    await WO.ws_label_link_answer(house.hass, conn, {"id": 4, "key": f"ble:{A}", "address": B, "same": False})
    assert sent["error"] == "not_open"
    conn, sent = _conn()
    await WO.ws_label_link_hint_off(house.hass, conn, {"id": 5, "key": f"ble:{A}"})
    assert A in links.hint_off
    assert house.hass.data[DOMAIN][SB._LABEL_LINKS_STORE].saved["hint_off"] == [A]


# ── Rule 6: Follow joins the guard ──────────────────────────────────────────

def _guard_hass(followed):
    settings = {"followed_addrs": list(followed)}
    hass = SimpleNamespace(data={DOMAIN: {
        DATA_SETTINGS: SimpleNamespace(data=settings, get=lambda k, d=None: settings.get(k, d)),
        DATA_OBJECTS: _Labels({}), DATA_DEVICE_REGISTRY: _Registry(),
        DATA_CALIBRATION: SimpleNamespace(data={"points": []}),
        DATA_MODEL: SimpleNamespace(beacon_positions_m=lambda: {}),
    }})
    return hass


@pytest.mark.parametrize("followed", [A, A.lower(), f"ble:{A}", f"BLE:{A}"])
def test_a_followed_device_is_guarded(followed) -> None:
    assert MergeGuard(_guard_hass([followed]))({"key": f"ble:{A}", "address": A}) is True


def test_anything_else_stays_free() -> None:
    assert MergeGuard(_guard_hass([B]))({"key": f"ble:{A}", "address": A}) is False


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


# ── Rule 7: the report, and what it says to people ──────────────────────────

_EVENTS = ("label_link_linked", "label_link_asked", "label_link_yes", "label_link_no", "label_link_undone",
           "label_link_wrong_after_undo", "label_link_old_back", "label_link_capped", "label_link_held")


def test_the_report_has_a_closed_count_for_each_and_a_plain_name() -> None:
    names = (_WWW / "views" / "installbase.js").read_text(encoding="utf-8")
    for event in _EVENTS:
        assert event in T.EVENTS
        assert f"{event}:" in names, event


def test_the_report_files_what_padspan_does_by_itself_apart_from_what_people_do() -> None:
    names = (_WWW / "views" / "installbase.js").read_text(encoding="utf-8")
    auto = {f"label_link_{n}" for n in re.search(r"label_link_\(([^)]*)\)", names).group(1).split("|")}
    assert auto == set(_EVENTS) - {"label_link_yes", "label_link_no", "label_link_undone"}


def test_the_help_says_it_in_all_four_languages() -> None:
    src = (_WWW / "help_content.js").read_text(encoding="utf-8")
    line = next(s for s in src.splitlines() if "This looks like" in s and "t(\"" in s)
    key = json.loads(line.strip().removeprefix("t(").rstrip(",").rstrip(")"))
    for lang in ("de", "fr", "nl"):
        table = json.loads((_WWW / "i18n" / lang / "help.json").read_text(encoding="utf-8"))
        assert table[key] and table[key] != key, lang


def test_the_note_says_what_it_is_in_plain_words() -> None:
    path = _ROOT / "changelog.d" / "label-follow.md"
    if not path.exists():
        pytest.skip("the note is gathered into CHANGELOG.md by the release, and Bright has neither")
    note = path.read_text(encoding="utf-8")
    assert note.startswith("# ") and "on screen" in note.lower() and "calibration" in note.lower()


_NODE = shutil.which("node")


@pytest.mark.skipif(_NODE is None, reason="node is not installed")
def test_the_quiet_lines_in_node() -> None:
    r = subprocess.run([_NODE, str(_ROOT / "tests" / "js" / "label_lines.mjs"), str(_ROOT).replace("\\", "/")],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr + r.stdout
    assert json.loads(r.stdout.strip().splitlines()[-1])["cases"] >= 8


def test_the_panel_keeps_the_lines_off_walls_and_basic_lists() -> None:
    """tests/js/panel_label_lines.mjs lifts panel.js's _labelLines with its wallScreen (T0389): never on a ?kiosk=1
    wall or a full-screen window left untouched two minutes, never in a Basic list, shown everywhere else. Each gate
    removed fails its case."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    res = subprocess.run([node, str(_ROOT / "tests" / "js" / "panel_label_lines.mjs"), str(_WWW)],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    lines = [ln for ln in res.stdout.strip().splitlines() if ln.startswith("{")]
    assert lines, res.stderr[-3000:]
    out = json.loads(lines[-1])
    assert len(out["cases"]) == 6 and not out["failures"], out
