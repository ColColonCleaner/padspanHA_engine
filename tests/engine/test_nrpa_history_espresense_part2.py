# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Throwaway addresses heard only by ESPresense leave the history too (#91): the engine's form of the cases of the
legacy file tests/test_nrpa_history_espresense.py that ran the snapshot build with ESPresense's cache.

The legacy cases ran the legacy build on the house of the legacy harness
tests/golden_snapshot.py, and they patched the clock of the legacy ESPresense
module. Here the house is the harness's own house, as the reference set
`snapshot_builds` holds it (reference/build_replay.py, make_house), with no
advertisement of Home Assistant, as the legacy harness gave none. The engine's
ESPresense class reads the feed's clock (bluetooth_live.time), so the
simulated clock sets that clock at each change. The opt-in report's count is
the engine's `report.bump`, which takes the place of the legacy telemetry's.
Each assertion is the legacy case's.
"""
from __future__ import annotations

import asyncio
import copy
import json
import random
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator
from unittest.mock import MagicMock

import pytest

from padspan_engine import bluetooth_live as _bl
from padspan_engine import espresense_mqtt as em
from padspan_engine import report
from padspan_engine import snapshot_builder as SB
from padspan_engine.const import DATA_CALIBRATION, DATA_ESPRESENSE_MQTT, DATA_OBJECT_HISTORY, DATA_OBJECTS, DATA_SETTINGS, DOMAIN
from padspan_engine.private_ble_resolver import PrivateBLEResolver
from padspan_engine.storage import stored
from tests.engine.reference import build_replay
from tests.legacy_worktree import needs_legacy_worktree

SET = "snapshot_builds"
CROWD = "sd:0xfef1"
PUBLIC = "24:0A:C4:11:22:33"        # an Espressif board: public, first byte < 0x40, 0x02 clear
RESOLVABLE = "5C:11:22:33:44:55"    # top two bits 01: a phone's resolvable address
# The two clocks of the legacy harness's simulated clock at its second 0 (tests/room_speed_sim.Clock, MONO0 and EPOCH0),
# which the reference set's house holds as `clock`.
MONO0, EPOCH0 = 10_000.0, 1_790_000_000.0


class _Clock:
    """The legacy harness's simulated clock. Each change of `t` sets the feed's clock too, which the engine's
    ESPresense class reads in place of its own."""

    def __init__(self) -> None:
        self.t = 0.0

    @property
    def t(self) -> float:
        return self._t

    @t.setter
    def t(self, value: float) -> None:
        self._t = float(value)
        _bl.time.set(self.monotonic(), self.time())

    def monotonic(self) -> float:
        return MONO0 + self._t

    def time(self) -> float:
        return EPOCH0 + self._t

    def perf_counter(self) -> float:
        return self._t

    def thread_time(self) -> float:
        return self._t

    def now(self) -> datetime:
        return datetime.fromtimestamp(EPOCH0 + self._t, tz=timezone.utc)


class _Msg:
    def __init__(self, topic: str, payload: str) -> None:
        self.topic, self.payload = topic, payload


def _nrpa(rng: random.Random, bit02: bool) -> str:
    """A non-resolvable private address: top two bits 00, the rest random,
    with the 0x02 bit of the first byte as asked."""
    b = [rng.randrange(256) for _ in range(6)]
    b[0] = (b[0] & 0x3D) | (0x02 if bit02 else 0)
    return ":".join(f"{x:02X}" for x in b)


def _crowd(n: int = 40) -> list[str]:
    rng = random.Random(91)
    return [_nrpa(rng, bool(i % 2)) for i in range(n)]


def _inputs(folder: Path) -> dict:
    house = json.loads((folder / "inputs.json").read_text(encoding="utf-8"))
    clock = house["clock"]
    if (clock["monotonic_at_0"], clock["wall_at_0"]) != (MONO0, EPOCH0):
        raise AssertionError(f"the reference set's clocks start at {clock}, the legacy harness's at {(MONO0, EPOCH0)}")
    return house


class _House:
    def __init__(self, folder: Path, data_dir: Path, monkeypatch: pytest.MonkeyPatch, history: dict | None,
                 followed: list | None, labels: dict | None) -> None:
        self.clock = _Clock()
        house = _inputs(folder)
        self.engine, self.stores = build_replay.make_house(house, data_dir)
        # The legacy cases gave the build a resolver with no phone key, so this one holds none.
        self.resolver = PrivateBLEResolver(self.engine)
        dom = self.engine.data[DOMAIN]
        if history is not None:
            self.stores["history"].saved = copy.deepcopy(history)
        if followed:
            dom[DATA_SETTINGS].data["followed_addrs"] = list(followed)
        for addr, label in (labels or {}).items():
            dom[DATA_OBJECTS]._data[addr.upper()] = {"label": label}
        self.esp = em.EspresenseMqtt(MagicMock())
        dom[DATA_ESPRESENSE_MQTT] = self.esp
        self.bumped: list[tuple[str, int]] = []
        monkeypatch.setattr(report, "bump", lambda _h, event, n=1: self.bumped.append((event, n)) or True)
        self.build: Any = None

    def hear(self, mac: str, esp_id: str, node: str = "kitchen", rssi: int = -80) -> None:
        """One ESPresense devices/ message, as the node sends it."""
        payload = {"mac": mac.replace(":", "").lower(), "id": esp_id, "rssi": f"{rssi}.00",
                   "distance": "5.10", "rssi@1m": -59}
        self.esp._on_device_message(_Msg(f"espresense/devices/{esp_id}/{node}", json.dumps(payload)))

    @property
    def history(self) -> dict:
        return self.engine.data[DOMAIN].get(DATA_OBJECT_HISTORY) or {}


@contextmanager
def _house(monkeypatch: pytest.MonkeyPatch, folder: Path, data_dir: Path, history: dict | None = None,
           followed: list | None = None, labels: dict | None = None) -> Iterator[_House]:
    h = _House(folder, data_dir, monkeypatch, history, followed, labels)
    loop = asyncio.new_event_loop()
    h.engine.bound_loop = loop
    live = _bl.BluetoothLive(h.engine)

    async def _resolver(_engine: Any) -> PrivateBLEResolver:
        return h.resolver

    monkeypatch.setattr(SB, "time", h.clock)
    monkeypatch.setattr(SB.dt_util, "utcnow", h.clock.now)
    monkeypatch.setattr(SB, "get_bluetooth_live", lambda _engine: live)
    monkeypatch.setattr(SB, "_get_ble_resolver", _resolver)
    monkeypatch.setattr("time.time", h.clock.time)
    try:
        def _build():
            snap = loop.run_until_complete(SB._build_live_snapshot(h.engine))
            SB.ensure_ads_enriched(h.engine, snap)    # the build as a screen gets it (T0389 A188)
            return snap
        h.build = _build
        yield h
    finally:
        loop.close()
        stored.Store.waiting.clear()
        h.engine.database.close()


def _listed(snap: dict) -> set[str]:
    return {str(o.get("address")) for o in snap["objects"]["list"] if o.get("kind") == "ble"}


def _in_history(h: _House) -> set[str]:
    return {str(r.get("address")) for r in h.history.values()}


@pytest.fixture(autouse=True)
def _own_feed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each case sets a feed clock of its own, so no case leaves the shared clock at its time."""
    monkeypatch.setattr(_bl, "time", _bl.BridgeClock())


@pytest.fixture
def house_set(reference_set) -> Path:
    return reference_set(SET)


@needs_legacy_worktree
def test_the_crowd_espresense_hears_leaves_the_history_and_the_list(monkeypatch: pytest.MonkeyPatch, house_set, tmp_path) -> None:
    """The tester's house: ESPresense alone, a crowd of `sd:0xfef1` NRPAs.
    Before the fix every one with the 0x02 bit clear stayed in the history."""
    crowd = _crowd()
    with _house(monkeypatch, house_set, tmp_path) as h:
        h.clock.t = 10.0
        for a in crowd:
            h.hear(a, CROWD)
        h.hear(PUBLIC, "240ac4112233", rssi=-60)
        h.hear(RESOLVABLE, CROWD, rssi=-70)
        first = h.build()
        # Listed while on the air, and never written into the history.
        assert set(crowd) <= _listed(first)
        assert not set(crowd) & _in_history(h), sorted(set(crowd) & _in_history(h))[:5]
        # Ten minutes on, still within the window: still listed.
        h.clock.t = 10.0 + 10 * 60
        assert set(crowd) <= _listed(h.build())
        # Sixteen: gone from the list (still in ESPresense's 4-hour cache).
        h.clock.t = 10.0 + 16 * 60
        later = h.build()
        assert not set(crowd) & _listed(later), sorted(set(crowd) & _listed(later))[:5]
        assert not set(crowd) & _in_history(h)
        assert later["raw_counts"].get("nrpa_dropped", 0) >= len(crowd)
        # The public board and the resolvable address stay, as any device does.
        assert {PUBLIC, RESOLVABLE} <= _listed(later)
        assert {PUBLIC, RESOLVABLE} <= _in_history(h)


@needs_legacy_worktree
def test_looked_after_throwaways_stay(monkeypatch: pytest.MonkeyPatch, house_set, tmp_path) -> None:
    crowd = _crowd()
    clear = [a for a in crowd if not int(a[:2], 16) & 0x02]
    followed, labelled = clear[0], clear[1]
    with _house(monkeypatch, house_set, tmp_path, followed=[followed], labels={labelled: "Gym tag"}) as h:
        h.clock.t = 10.0
        for a in crowd:
            h.hear(a, CROWD)
        h.build()
        h.clock.t = 10.0 + 16 * 60
        later = h.build()
        assert _listed(later) & set(crowd) == {followed, labelled}
        assert _in_history(h) & set(crowd) == {followed, labelled}
        # The gauge: what the history holds of them, someone's only.
        assert later["raw_counts"].get("nrpa_in_history") == 2


# ── The backlog an earlier version saved ─────────────────────────────────────

def _row(addr: str, silent_s: float, **kw: Any) -> dict:
    """A history row as versions since 0.38.307 wrote it for an ESPresense
    device: its age when last heard, and when that build ran."""
    return {"key": f"ble:{addr}", "kind": "ble", "address": addr, "name": CROWD, "espresense_id": CROWD,
            "rssi": -85, "age_s": 30.0, "_cache_age_s": 30.0, "sources": [], "manufacturer_data": {},
            "service_data": {}, "service_uuids": [], "_first_seen": EPOCH0 - 86400.0,
            "_last_seen_ts": EPOCH0 - silent_s + 30.0, **kw}


def _backlog(folder: Path) -> tuple[dict, list[str], str, str]:
    """The legacy `_backlog`. The house's own history file is the legacy harness's HISTORY_ON_DISK."""
    crowd = _crowd(60)
    clear = [a for a in crowd if not int(a[:2], 16) & 0x02]
    labelled, followed = clear[0], clear[1]
    hist = {**_inputs(folder)["object_history_file"]}
    for a in crowd:
        hist[f"ble:{a}"] = _row(a, 2 * 3600)
    hist[f"ble:{labelled}"]["user_label"] = "Gym tag"
    # One an older version wrote without its times.
    for f in ("_last_seen_ts", "_cache_age_s", "_first_seen"):
        hist[f"ble:{crowd[-1]}"].pop(f)
    hist[f"ble:{PUBLIC}"] = {**_row(PUBLIC, 2 * 3600), "name": "esp32", "espresense_id": "240ac4112233"}
    return hist, crowd, labelled, followed


@needs_legacy_worktree
def test_the_backlog_is_purged_once_and_saved(monkeypatch: pytest.MonkeyPatch, house_set, tmp_path) -> None:
    hist, crowd, labelled, followed = _backlog(house_set)
    with _house(monkeypatch, house_set, tmp_path, history=hist, followed=[followed], labels={labelled: "Gym tag"}) as h:
        h.clock.t = 10.0
        first = h.build()
        strangers = set(crowd) - {labelled, followed}
        assert not strangers & _in_history(h)
        assert {labelled, followed, PUBLIC, "C4:00:00:00:00:99"} <= _in_history(h)
        # Saved, the smaller history, in the same build.
        saved = h.stores["history"].saved
        assert not strangers & {r.get("address") for r in saved.values()}
        assert {labelled, followed, PUBLIC} <= {r.get("address") for r in saved.values()}
        # Counted once: the purge, not the per-build drop.
        purged = [n for e, n in h.bumped if e == "nrpa_history_purged"]
        assert purged == [len(strangers)]
        assert first["raw_counts"]["nrpa_history_purged"] == len(strangers)
        assert first["raw_counts"]["nrpa_in_history"] == 2
        h.clock.t = 20.0
        second = h.build()
        assert [e for e, _n in h.bumped].count("nrpa_history_purged") == 1
        # Still in the live snapshot's raw_counts for the rest of the run.
        assert second["raw_counts"]["nrpa_history_purged"] == len(strangers)
        assert "nrpa_history_dropped" not in second["raw_counts"]


@needs_legacy_worktree
def test_the_purge_waits_until_it_can_tell_whose_they_are(monkeypatch: pytest.MonkeyPatch, house_set, tmp_path) -> None:
    hist, crowd, labelled, followed = _backlog(house_set)
    with _house(monkeypatch, house_set, tmp_path, history=hist, followed=[followed], labels={labelled: "Gym tag"}) as h:
        dom = h.engine.data[DOMAIN]
        calibration = dom.pop(DATA_CALIBRATION)     # one store still loading: MergeGuard guards all
        h.clock.t = 10.0
        h.build()
        assert set(crowd) <= _in_history(h)
        assert "nrpa_history_purged" not in {e for e, _n in h.bumped}
        dom[DATA_CALIBRATION] = calibration
        h.clock.t = 20.0
        h.build()
        assert _in_history(h) & set(crowd) == {labelled, followed}
        assert [e for e, _n in h.bumped].count("nrpa_history_purged") == 1


@needs_legacy_worktree
def test_a_row_saved_while_the_stores_loaded_is_evicted_and_counted(monkeypatch: pytest.MonkeyPatch, house_set, tmp_path) -> None:
    crowd = _crowd(10)
    with _house(monkeypatch, house_set, tmp_path) as h:
        dom = h.engine.data[DOMAIN]
        calibration = dom.pop(DATA_CALIBRATION)
        h.clock.t = 10.0
        for a in crowd:
            h.hear(a, CROWD)
        h.build()
        assert set(crowd) <= _in_history(h)      # nobody can say yet that they are strangers
        dom[DATA_CALIBRATION] = calibration
        h.clock.t = 20.0
        snap = h.build()
        assert not set(crowd) & _in_history(h)
        # Fresh rows: the per-build eviction counts them, not the backlog purge.
        assert snap["raw_counts"]["nrpa_history_dropped"] == len(crowd)
        assert ("nrpa_history_dropped", len(crowd)) in h.bumped
        assert "nrpa_history_purged" not in snap["raw_counts"]


# ── A row that throws is kept, and the purge is still done once ──────────────

def test_one_bad_row_is_kept_and_the_rest_evicted() -> None:
    rows = {f"ble:{a}": _row(a, 3600) for a in _crowd(6)}
    bad = next(iter(rows))

    def stranger(row: dict) -> bool:
        if row["key"] == bad:
            raise ValueError("a row of an odd shape")
        return True

    assert SB.evict_nrpa_strangers(rows, stranger) == (5, 0, 1)
    assert list(rows) == [bad]


@needs_legacy_worktree
def test_a_row_that_throws_does_not_make_every_build_rescan(monkeypatch: pytest.MonkeyPatch, house_set, tmp_path) -> None:
    from padspan_engine.merge_guard import MergeGuard
    hist, crowd, labelled, followed = _backlog(house_set)
    bad = crowd[3]          # 0x02 set: neither the labelled nor the followed one
    real = MergeGuard.__call__

    def guard(self, obj):
        if obj.get("address") == bad:
            raise ValueError("a row of an odd shape")
        return real(self, obj)

    monkeypatch.setattr(MergeGuard, "__call__", guard)
    noted: list[str] = []
    monkeypatch.setattr(SB, "_quiet_error", lambda site: noted.append(site))
    with _house(monkeypatch, house_set, tmp_path, history=hist, followed=[followed], labels={labelled: "Gym tag"}) as h:
        h.clock.t = 10.0
        first = h.build()
        assert _in_history(h) & set(crowd) == {labelled, followed, bad}
        assert first["raw_counts"]["nrpa_history_purged"] == len(crowd) - 3
        assert "snapshot:nrpa_history_row" in noted
        assert h.engine.data[DOMAIN][SB._NRPA_PURGE_DONE] is True
        h.clock.t = 20.0
        h.build()
        assert [e for e, _n in h.bumped].count("nrpa_history_purged") == 1


@needs_legacy_worktree
@pytest.mark.parametrize("order", [("sd", "exp"), ("exp", "sd")], ids=["sd-first", "exp-first"])
def test_an_id_that_changes_kind_never_leaks_a_row(monkeypatch: pytest.MonkeyPatch, order: tuple, house_set, tmp_path) -> None:
    """Two nodes disagree: one names it by its service data, the other by a
    kind a public address can have. Once any node has said `sd:`, it stays
    one whichever id is freshest. (Heard only as `exp:`, nothing says what it
    is yet: it is kept as before until a node does.)"""
    addr = "1C:4E:22:33:44:55"
    ids = {"sd": CROWD, "exp": "exp:20"}
    with _house(monkeypatch, house_set, tmp_path) as h:
        t = 10.0
        for n in range(4):
            kind = order[n % 2]
            h.clock.t = t
            h.hear(addr, ids[kind], node="kitchen" if kind == "sd" else "lounge")
            h.clock.t = t + 1
            snap = h.build()
            assert addr in _listed(snap)
            if n or kind == "sd":
                assert addr not in _in_history(h), f"build {n}: freshest id {ids[kind]}"
            t += 30.0
        h.clock.t = t + 16 * 60
        later = h.build()
        assert addr not in _listed(later) and addr not in _in_history(h)
        assert addr not in h.esp._seen and addr not in h.esp._random_kind


# ── ESPresense lets go of them at the source ─────────────────────────────────

NODES = ("kitchen", "lounge", "office")
SPAN = 4 * 3600.0


def _fill(h: _House, n: int, now: float) -> list[tuple[str, float]]:
    """n throwaway addresses heard by every node, evenly over ESPresense's
    4 hours, the oldest first: the street outside the tester's house."""
    rng = random.Random(7)
    out = []
    for i in range(n):
        a = _nrpa(rng, bool(i % 2))
        t = now - SPAN + SPAN * i / n
        h.clock.t = t
        for node in NODES:
            h.hear(a, CROWD, node=node, rssi=-85)
        out.append((a, t))
    return out


@needs_legacy_worktree
def test_espresense_keeps_only_the_last_15_minutes(monkeypatch: pytest.MonkeyPatch, house_set, tmp_path) -> None:
    now = SPAN + 10.0
    at = now + 4.5          # the build: half a gap (9 s) off any address's 15-minute mark
    calls = [0]
    real_detail = SB._apply_detail

    def _counting(o, *a, **kw):
        calls[0] += 1
        return real_detail(o, *a, **kw)

    monkeypatch.setattr(SB, "_apply_detail", _counting)
    with _house(monkeypatch, house_set, tmp_path) as h:
        heard = _fill(h, 1600, now)
        # Someone's, among the oldest: followed and labelled.
        old_mine, old_labelled = heard[2][0], heard[3][0]
        h.engine.data[DOMAIN][DATA_SETTINGS].data["followed_addrs"] = [old_mine]
        h.engine.data[DOMAIN][DATA_OBJECTS]._data[old_labelled] = {"label": "Gym tag"}
        # Not throwaways, as long unheard: a public board (its MAC as its id)
        # and a phone ESPresense knows by its key, on a resolvable address.
        h.clock.t = now - 3600
        h.hear(PUBLIC, "240ac4112233")
        h.hear(RESOLVABLE, "irk:9f2c")
        recent = {a for a, t in heard if at - t <= SB._NRPA_LISTED_S}
        timed_out = {a for a, t in heard if at - t > SPAN}         # past the 4 hours: gone as before
        assert len(timed_out) == 1
        h.clock.t = at
        calls[0] = 0
        first = h.build()
        first_calls = calls[0]
        old = len(heard) - len(recent) - len(timed_out) - 2
        assert first["raw_counts"]["nrpa_espresense_pruned"] == old
        assert ("nrpa_espresense_pruned", old) in h.bumped
        # The cache: the last 15 minutes, someone's, and the rest as before.
        assert set(h.esp._seen) == recent | {old_mine, old_labelled, PUBLIC, RESOLVABLE}
        assert h.esp._random_kind == (recent | {old_mine, old_labelled})
        # The next build works on that alone.
        h.clock.t = at + 4
        calls[0] = 0
        second = h.build()
        esp_ads = [a for a in second["ble"]["advertisements"] if str(a.get("source")).startswith("espresense_")]
        assert {a["address"] for a in esp_ads} == recent | {old_mine, old_labelled, PUBLIC, RESOLVABLE}
        assert calls[0] < first_calls / 5, (calls[0], first_calls)
        assert second["raw_counts"].get("nrpa_dropped", 0) <= 1
        assert {old_mine, old_labelled, PUBLIC, RESOLVABLE} <= _listed(second)
        assert recent <= _listed(second)


def test_espresense_caps_its_adverts_by_address_the_newest_kept() -> None:
    clock = _Clock()
    esp = em.EspresenseMqtt(MagicMock())
    for i in range(30):
        clock.t = float(i)
        for node in ("kitchen", "lounge"):
            payload = json.dumps({"mac": f"c4000000{i:04x}", "id": f"c4000000{i:04x}", "rssi": "-70"})
            esp._on_device_message(_Msg(f"espresense/devices/x/{node}", payload))
    clock.t = 40.0
    snap = esp.get_snapshot(max_age_s=14400, max_ads=10)
    addrs = [a["address"] for a in snap["advertisements"]]
    assert len(addrs) == 20 and len(set(addrs)) == 10           # both nodes' readings, ten addresses
    assert set(addrs) == {em._normalize_mac(f"c4000000{i:04x}") for i in range(20, 30)}
    assert snap["diag"]["capped"] == 20


@needs_legacy_worktree
def test_the_build_caps_espresense_as_it_caps_home_assistants(monkeypatch: pytest.MonkeyPatch, house_set, tmp_path) -> None:
    monkeypatch.setattr(SB._low_memory, "snapshot_ads", lambda _h: 25)
    with _house(monkeypatch, house_set, tmp_path) as h:
        rng = random.Random(3)
        for i in range(60):
            h.clock.t = 10.0 + i
            h.hear(_nrpa(rng, True), CROWD)
        h.clock.t = 80.0
        snap = h.build()
        esp_addrs = {a["address"] for a in snap["ble"]["advertisements"]
                     if str(a.get("source")).startswith("espresense_")}
        assert len(esp_addrs) == 25


# ── forget() and the cap, round 2 ────────────────────────────────────────────

@needs_legacy_worktree
def test_an_advert_that_arrives_while_the_build_runs_is_kept(monkeypatch: pytest.MonkeyPatch, house_set, tmp_path) -> None:
    crowd = _crowd(8)
    with _house(monkeypatch, house_set, tmp_path) as h:
        h.clock.t = 10.0
        for a in crowd:
            h.hear(a, CROWD)
        h.clock.t = 10.0 + 20 * 60
        back = crowd[0]
        real = h.esp.get_snapshot

        def _fetch_then_heard(*a, **kw):
            snap = real(*a, **kw)
            h.hear(back, CROWD)          # lands after the fetch, before forget()
            return snap

        monkeypatch.setattr(h.esp, "get_snapshot", _fetch_then_heard)
        snap = h.build()
        assert back in h.esp._seen and back in h.esp._random_kind
        assert set(h.esp._seen) & set(crowd) == {back}
        assert snap["raw_counts"]["nrpa_espresense_pruned"] == len(crowd) - 1


@needs_legacy_worktree
def test_forget_skips_an_address_heard_within_the_window(monkeypatch: pytest.MonkeyPatch, house_set, tmp_path) -> None:
    with _house(monkeypatch, house_set, tmp_path) as h:
        old, fresh = "1C:00:00:00:00:01", "1C:00:00:00:00:02"
        h.clock.t = 0.0
        h.hear(old, CROWD)
        h.hear(fresh, CROWD)
        h.clock.t = 1000.0
        h.hear(fresh, CROWD, node="lounge")           # one node heard it again
        assert h.esp.forget([old, fresh, "1C:00:00:00:00:03"], SB._NRPA_LISTED_S) == 1
        assert set(h.esp._seen) == {fresh}


def _protect(h: _House, linked: str, calibrated: str) -> None:
    dom = h.engine.data[DOMAIN]
    dom[SB._LABEL_LINKS].links[linked] = {"path": []}
    dom[DATA_CALIBRATION].data["points"].append({"id": "cp_91", "device_id": calibrated, "label": "",
                                                 "room": "Lounge"})


@needs_legacy_worktree
@pytest.mark.parametrize("cap", [0, 25], ids=["within-the-cap", "past-the-cap"])
def test_a_name_link_and_a_calibration_point_survive_forget(monkeypatch: pytest.MonkeyPatch, cap: int, house_set, tmp_path) -> None:
    if cap:
        monkeypatch.setattr(SB._low_memory, "snapshot_ads", lambda _h: cap)
    crowd = _crowd(60)
    linked, calibrated = crowd[0], crowd[1]           # the oldest: past any cap
    with _house(monkeypatch, house_set, tmp_path) as h:
        for i, a in enumerate(crowd):
            h.clock.t = 10.0 + i
            h.hear(a, CROWD)
        _protect(h, linked, calibrated)
        h.clock.t = 10.0 + 60 * 60
        h.build()
        assert set(h.esp._seen) & set(crowd) == {linked, calibrated}


@needs_legacy_worktree
def test_a_cache_bigger_than_the_cap_drains(monkeypatch: pytest.MonkeyPatch, house_set, tmp_path) -> None:
    """More quiet throwaway addresses than one build carries: all of them go
    anyway, judged by the same rule, so a street busier than the cap drains."""
    monkeypatch.setattr(SB._low_memory, "snapshot_ads", lambda _h: 25)
    rng = random.Random(5)
    quiet = [_nrpa(rng, bool(i % 2)) for i in range(120)]
    fresh = [_nrpa(rng, bool(i % 2)) for i in range(10)]
    with _house(monkeypatch, house_set, tmp_path, followed=[quiet[0]]) as h:
        for i, a in enumerate(quiet):
            h.clock.t = 10.0 + i
            h.hear(a, CROWD)
        h.clock.t = 10.0 + 3600
        for a in fresh:
            h.hear(a, CROWD)
        # Public and resolvable, as long unheard: never forgotten.
        h.clock.t = 20.0
        h.hear(PUBLIC, "240ac4112233")
        h.hear(RESOLVABLE, CROWD)
        h.clock.t = 10.0 + 3600 + 5
        sizes = []
        for n in range(3):
            snap = h.build()
            esp_addrs = {a["address"] for a in snap["ble"]["advertisements"]
                         if str(a.get("source")).startswith("espresense_")}
            assert len(esp_addrs) <= 25
            sizes.append(len(h.esp._seen))
            h.clock.t += 5
        assert set(h.esp._seen) == set(fresh) | {quiet[0], PUBLIC, RESOLVABLE}
        assert sizes[-1] == len(fresh) + 3


@needs_legacy_worktree
def test_low_memory_mode_carries_2000_espresense_addresses(monkeypatch: pytest.MonkeyPatch, house_set, tmp_path) -> None:
    monkeypatch.setattr(SB._low_memory, "enabled", lambda _h: True)
    assert SB._low_memory.snapshot_ads(None) == 2000
    rng = random.Random(9)
    with _house(monkeypatch, house_set, tmp_path) as h:
        for i in range(2100):
            h.clock.t = 10.0 + i * 0.01
            h.hear(_nrpa(rng, True), CROWD)
        h.clock.t = 40.0
        snap = h.build()
        esp_addrs = {a["address"] for a in snap["ble"]["advertisements"]
                     if str(a.get("source")).startswith("espresense_")}
        assert len(esp_addrs) == 2000
