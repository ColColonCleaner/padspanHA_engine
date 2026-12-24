# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The diagnostics' commands of the engine's side (ws_diagnostics.py).

Each case that calls `system_critics`, `propagation_health` or `quiet_errors`, and the case of `geometry_critics`'s
source, came from a legacy file under tests/, which its docstring names. A case calls the command through
`commands.run`, and it asserts on the reply what the legacy case asserted on the connection, with the same values.
The legacy suite held no case of `auto_diagnostics`, `positioning_diag` or `location_health`: each case of those is
new, and its docstring says so.
"""
from __future__ import annotations

import asyncio
import copy
import inspect
import re
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from padspan_engine import commands, fabric_truth, snapshot_builder
from padspan_engine import quiet_errors as Q
from padspan_engine import ws_diagnostics as WD
from padspan_engine.adaptive_store import AdaptiveStore
from padspan_engine.const import (
    DATA_ADAPTIVE, DATA_CALIBRATION, DATA_FABRIC, DATA_LOCATION_TRUTH, DATA_MAPS, DATA_MODEL, DATA_SETTINGS, DOMAIN,
    VERSION,
)
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.storage import db, stored
from tests.engine.store_fakes import maps_store_with, seed_world_gauge

AUTO, POSITIONING, PROPAGATION, LOCATION, CRITICS, QUIET = (
    f"padspan_ha/{name}" for name in ("auto_diagnostics", "positioning_diag", "propagation_health", "location_health",
                                      "system_critics", "quiet_errors"))
PHONE = "02:00:00:5A:5A:41"
WATCH = "02:00:00:5A:5A:42"
TAG = "02:00:00:5A:5A:43"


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


def _result(reply: messages.Reply) -> dict:
    assert reply.ok, f"the command sent no result; error={reply.code}: {reply.error}"
    return reply.result


# ── system_critics: Health's "Problems found" in plain words (tests/test_plain_problems.py) ─────────────────────────

# Words for engineers: never in a title, message or action, only in detail.
JARGON = re.compile(r"\bLOO\b|leave-one-out|\bRSSI\b|variance|dBm|fabric|consensus|propagation|"
                    r"bidirectional|fingerprint|\bpolls?\b|reliability|\bHA area\b|oscillat", re.I)
GO_TARGETS = {"measure": {"map_id"}, "calibrate": set(), "layout": {"floor_id"},
              "receivers": {"source"}, "adaptive_learning": set()}


def _maps():
    return [
        {"id": "ground", "name": "Ground", "floor_id": "main", "room_bounds": {"Kitchen": {}}},
        {"id": "attic", "name": "Attic", "floor_id": "upper"},
    ]


def _plain_engine(database, tmp_path, *, points, maps, adaptive=None, pc=None) -> Engine:
    calib = MagicMock()
    calib.data = {"points": points}
    calib.async_prepare_model = AsyncMock()
    calib.compute_model.return_value = {"coverage_by_map": {
        "ground": {"loo_accuracy": {"mean_error_m": 3.0, "max_error_m": 5.5}, "point_count": 9},
        "attic": {"loo_accuracy": None, "point_count": 2},
    }}
    mdl = MagicMock()
    mdl.data = {"floors": [{"id": "main", "name": "Main Floor"}, {"id": "upper", "name": "Upper Floor"}]}
    mdl.room_geometry_m.return_value = {}
    dom = {DATA_CALIBRATION: calib, DATA_MODEL: mdl, DATA_MAPS: maps_store_with(maps),
           DATA_FABRIC: MagicMock(), DATA_SETTINGS: SimpleNamespace(data={})}
    if adaptive is not None:
        dom[DATA_ADAPTIVE] = adaptive
    if pc is not None:
        dom["presence_coordinator"] = pc
    engine = _engine(database, tmp_path)
    engine.data[DOMAIN] = dom
    return engine


async def _critics(engine: Engine) -> dict:
    return _result(await commands.run(engine, CRITICS, {}))


@pytest.fixture
def every_check(monkeypatch, database, tmp_path):
    """A house where every kind of check has something to say."""
    monkeypatch.setattr(fabric_truth, "map_geometry_faults", lambda maps, mdl: [
        {"map_id": "", "name": "", "floor_id": "", "terms": ["no_world_frame"]},
        {"map_id": "ground", "name": "Ground", "floor_id": "main", "terms": ["unreadable"]},
        {"map_id": "ground", "name": "Ground", "floor_id": "main", "terms": ["unplaced"]},
        {"map_id": "attic", "name": "Attic", "floor_id": "upper", "terms": ["unplaced"]},
    ])
    monkeypatch.setattr(fabric_truth, "room_footprint_faults", lambda geo, maps, mdl: [
        {"floor_id": "main", "map_id": "ground", "map_name": "Ground", "room_w_m": 14.0, "room_h_m": 9.0,
         "map_w_m": 10.0, "map_h_m": 8.0, "terms": ["oversized"], "footprint_frac": 1.4},
        {"floor_id": "upper", "map_id": "attic", "map_name": "Attic", "room_w_m": 2.0, "room_h_m": 2.0,
         "map_w_m": 10.0, "map_h_m": 8.0, "terms": ["undersized"], "footprint_frac": 0.2},
    ])
    monkeypatch.setattr(fabric_truth, "room_divergence_faults", lambda geo, maps, mdl: [
        {"map_id": "ground", "map_name": "Ground", "floor_id": "main", "rooms": ["Kitchen", "Hall"],
         "ratio_x": 1.8, "ratio_y": 1.8, "terms": ["group_offset"]},
    ])

    async def _snap(engine):
        return {"ble": {"radios": [{"source": "AA:BB", "name": "Hall proxy"}]}}
    monkeypatch.setattr(snapshot_builder, "_live_snapshot", _snap)
    adaptive = SimpleNamespace(data={
        "lately": {"day": "", "moves": {"Kitchen": {"Hall": 8}, "Hall": {"Kitchen": 6}},
                   "bounces": {"Kitchen": {"Hall": 30}, "Hall": {"Kitchen": 25}}},
        "room_fingerprints": {"Kitchen": {"AA:BB": {"n": 20, "var": 40.0}}},
        "stats": {"total_observations": 0},
    })
    pc = SimpleNamespace(_scanner_reliability={"AA:BB": 0.5}, _scanner_agree={"AA:BB": [1, 0] * 10})
    return _plain_engine(database, tmp_path, points=[{"collected_at": "2026-01-01T00:00:00+00:00"}], maps=_maps(),
                         adaptive=adaptive, pc=pc)


async def test_every_check_speaks_plainly_and_keeps_its_figures(every_check) -> None:
    """From tests/test_plain_problems.py, test_every_check_speaks_plainly_and_keeps_its_figures."""
    res = await _critics(every_check)
    critics = res["critics"]
    assert {c["category"] for c in critics} == {"room_confusion", "map_quality", "map_geometry", "room_footprint",
                                                "room_divergence", "scanner", "calibration", "propagation"}
    for c in critics:
        for k in ("title", "message", "action", "detail"):
            assert isinstance(c.get(k), str) and c[k].strip(), (k, c)
        for k in ("title", "message", "action"):
            assert not JARGON.search(c[k]), (k, c[k])
        go = c.get("go")
        assert go and go["to"] in GO_TARGETS and GO_TARGETS[go["to"]] <= set(go), c
    # The figures an expert wants are all still there, in the detail line.
    detail = " ".join(c["detail"] for c in critics)
    for figure in ("Leave-one-out mean error 3.00 m", "worst 5.50 m", "RSSI variance 40.0 dBm",
                   "Reliability 0.50", "50% agreement", "over 20 polls", "straight back",
                   "Rooms span 14.0m × 9.0m", "×1.8 across", "not a placement"):
        assert figure in detail, figure
    # A floor by its name, never its id.
    fp = [c for c in critics if c["category"] == "room_footprint"]
    assert any("Main Floor" in c["title"] for c in fp) and not any("‘main’" in c["title"] for c in fp)


async def test_a_sentence_with_a_name_in_it_comes_with_its_template(every_check) -> None:
    """From tests/test_plain_problems.py, test_a_sentence_with_a_name_in_it_comes_with_its_template.

    So the panel can say it in its own language (views/ui_error.js serverText, 2026-11-21): beside the English,
    the template it was filled from and the values, which are the names, never translated."""
    critics = (await _critics(every_check))["critics"]
    templated = 0
    for c in critics:
        for k in ("title", "message", "action"):
            if f"{k}_key" in c:
                templated += 1
                assert c[f"{k}_key"].format(**c["args"]) == c[k] != c[f"{k}_key"], (k, c)
    assert templated >= 18, templated
    by = {c["title"]: c for c in critics}
    mix = by["Hall and Kitchen get mixed up"]
    assert mix["title_key"] == "{room_a} and {room_b} get mixed up" and mix["args"] == {"room_a": "Hall", "room_b": "Kitchen"}
    assert by["Receiver “Hall proxy” often points to the wrong room"]["args"] == {"receiver": "Hall proxy"}
    assert by["Positions on “Ground” are often off"]["args"] == {"plan": "Ground", "metres": 3.0}


async def test_each_problem_names_the_screen_that_fixes_it(every_check) -> None:
    """From tests/test_plain_problems.py, test_each_problem_names_the_screen_that_fixes_it."""
    critics = (await _critics(every_check))["critics"]
    go = {(c["category"], c["go"]["to"]) for c in critics}
    assert go == {("room_confusion", "calibrate"), ("map_quality", "calibrate"), ("map_geometry", "measure"),
                  ("room_footprint", "layout"), ("room_divergence", "layout"), ("scanner", "receivers"),
                  ("calibration", "calibrate"), ("propagation", "calibrate"), ("propagation", "adaptive_learning")}
    by_title = {c["title"]: c["go"] for c in critics}
    assert by_title["PadSpan can't read where “Ground” goes"] == {"to": "measure", "map_id": "ground"}
    assert by_title["No floor plan has a scale, so the map stays empty"]["map_id"] == "ground"
    assert by_title["Receiver “Hall proxy” often points to the wrong room"] == {"to": "receivers", "source": "AA:BB"}
    assert {c["go"]["floor_id"] for c in critics if c["go"]["to"] == "layout"} == {"main", "upper"}


async def test_a_new_house_is_told_its_next_steps_not_a_critical_problem(monkeypatch, database, tmp_path) -> None:
    """From tests/test_plain_problems.py, test_a_new_house_is_told_its_next_steps_not_a_critical_problem.

    A plan just uploaded and nobody calibrated: two next steps, no alarm."""
    monkeypatch.setattr(fabric_truth, "map_geometry_faults", lambda maps, mdl: [
        {"map_id": "attic", "name": "Attic", "floor_id": "upper", "terms": ["unplaced"]}])
    monkeypatch.setattr(fabric_truth, "room_footprint_faults", lambda geo, maps, mdl: [])
    monkeypatch.setattr(fabric_truth, "room_divergence_faults", lambda geo, maps, mdl: [])
    engine = _plain_engine(database, tmp_path, points=[], maps=[{"id": "attic", "name": "Attic", "floor_id": "upper"}])
    engine.data[DOMAIN][DATA_CALIBRATION].compute_model.return_value = {"coverage_by_map": {}}
    res = await _critics(engine)
    assert res["summary"]["critical"] == 0 and res["summary"]["warning"] == 0, res["critics"]
    titles = [c["title"] for c in res["critics"]]
    assert titles == ["Next step: calibrate", "Next step: set the scale of “Attic”"], titles
    assert all(c["severity"] == "info" for c in res["critics"])


async def test_a_plan_with_rooms_on_it_and_no_scale_is_still_a_problem(every_check) -> None:
    """From tests/test_plain_problems.py, test_a_plan_with_rooms_on_it_and_no_scale_is_still_a_problem."""
    unplaced = [c for c in (await _critics(every_check))["critics"]
                if c["category"] == "map_geometry" and c["go"]["to"] == "measure" and "scale" in c["title"]
                and "No floor plan" not in c["title"]]
    sev = {c["title"]: c["severity"] for c in unplaced}
    assert sev == {"“Ground” has rooms or receivers but no scale": "warning",
                   "Next step: set the scale of “Attic”": "info"}, sev


# ── system_critics: rooms that get mixed up (tests/test_mixed_up_rooms.py) ──────────────────────────────────────────

async def _mixed(database, tmp_path, moves, bounces):
    ad = object.__new__(AdaptiveStore)
    ad.data = {"lately": {"day": "", "moves": moves, "bounces": bounces}}
    ad.engine = None
    engine = _engine(database, tmp_path)
    engine.data[DOMAIN] = {DATA_ADAPTIVE: ad}
    got = _result(await commands.run(engine, CRITICS, {}))
    return [(c["severity"], c["title"]) for c in got["critics"] if c["category"] == "room_confusion"], got["confusion_matrix"]


WEEK = {"Kitchen": {"Living Room": 70, "Hall": 20}, "Living Room": {"Kitchen": 68, "Bedroom": 14}, "Bedroom": {"Living Room": 15}}


async def test_an_ordinary_week_of_walking_about_is_no_fault(database, tmp_path):
    """From tests/test_mixed_up_rooms.py, test_an_ordinary_week_of_walking_about_is_no_fault."""
    assert await _mixed(database, tmp_path, WEEK, {}) == ([], [])
    # Somebody fetching something now and then is not one either.
    assert await _mixed(database, tmp_path, WEEK, {"Kitchen": {"Living Room": 25}, "Hall": {"Kitchen": 6}}) == ([], [])


async def test_flicker_is(database, tmp_path):
    """From tests/test_mixed_up_rooms.py, test_flicker_is."""
    critics, rows = await _mixed(database, tmp_path, WEEK, {"Office": {"Living Room": 180}, "Living Room": {"Office": 20},
                                                            "Bedroom": {"Hall": 12}})
    assert critics == [("critical", "Living Room and Office get mixed up"), ("warning", "Bedroom and Hall get mixed up")]
    assert [(r["room_a"], r["room_b"], r["count"]) for r in rows] == [("Living Room", "Office", 200), ("Bedroom", "Hall", 12)]


# ── system_critics: a receiver by its display name (tests/test_receiver_beacon_reliability.py) ─────────────────────

async def test_health_names_a_receiver_by_its_display_name(database, tmp_path) -> None:
    """From tests/test_receiver_beacon_reliability.py, test_health_names_a_receiver_by_its_display_name.

    The scanner's own name holds its address. The critic and its row take the display name, and a receiver with no
    display name falls back to its scanner name."""
    radios = [{"source": "aa:bb", "display_name": "Kiosk - Office", "name": "02:00:00:5A:5A:01"},
              {"source": "cc:dd", "name": "Hall Proxy"}]
    coord = SimpleNamespace(_scanner_reliability={"aa:bb": 0.5, "cc:dd": 0.65},
                            _scanner_agree={"aa:bb": [0] * 12, "cc:dd": [1, 0] * 6})
    engine = _engine(database, tmp_path)
    engine.data[DOMAIN] = {"presence_coordinator": coord}
    with patch("padspan_engine.snapshot_builder._live_snapshot", AsyncMock(return_value={"ble": {"radios": radios}})):
        out = _result(await commands.run(engine, CRITICS, {}))
    named = {c["go"]["source"]: c for c in out["critics"] if c["category"] == "scanner"}
    assert named["aa:bb"]["severity"] == "critical"
    assert "“Kiosk - Office”" in named["aa:bb"]["title"]
    assert "02:00:00:5A:5A:01" not in named["aa:bb"]["title"]
    assert "“Hall Proxy”" in named["cc:dd"]["title"] and named["cc:dd"]["severity"] == "warning"


# ── system_critics: the floor plans and the rooms drawn on them ──────────────────────────────────────────────────────

async def test_the_health_critic_says_the_rooms_diverge(database, tmp_path) -> None:
    """From tests/test_room_divergence.py, test_the_health_critic_says_so."""
    from padspan_engine.fabric_store import FabricStore
    from tests.engine.test_room_divergence import _BOUNDS, _fabric_from, _map, _mdl

    m = _map(copy.deepcopy(_BOUNDS))
    mdl = _mdl([m])
    fab = FabricStore.__new__(FabricStore)
    fab.engine = MagicMock(); fab.store = AsyncMock()
    fab.data = {"floors": {"main": {"committed": False, "committed_at": None,
                                    "rooms": _fabric_from(_BOUNDS, mdl, m, scale=1 / 0.55)}},
                "history": []}
    mdl.fabric = fab
    engine = _engine(database, tmp_path)
    engine.data[DOMAIN] = {DATA_MODEL: mdl, DATA_MAPS: maps_store_with([m]), DATA_FABRIC: fab,
                           DATA_SETTINGS: SimpleNamespace(data={})}
    dv = [c for c in _result(await commands.run(engine, CRITICS, {}))["critics"] if c["category"] == "room_divergence"]
    assert len(dv) == 1
    assert dv[0]["severity"] == "warning"
    assert "Main Floor" in dv[0]["title"]
    assert "Map placements" in dv[0]["action"]


def _footprint_engine(database, tmp_path, transforms: dict, maps: list[dict], geometry: dict) -> Engine:
    from tests.engine.test_room_footprint_faults import _store

    mdl = _store(transforms, maps)
    ms = maps_store_with(maps)
    fab = MagicMock()
    fab.rooms_flat.return_value = geometry
    mdl.fabric = fab
    engine = _engine(database, tmp_path)
    engine.data[DOMAIN] = {DATA_MODEL: mdl, DATA_MAPS: ms, DATA_FABRIC: fab,
                           DATA_SETTINGS: SimpleNamespace(data={"telemetry_enabled": True})}
    return engine


async def test_the_health_critic_reports_the_footprint_mismatch(database, tmp_path) -> None:
    """From tests/test_room_footprint_faults.py, test_the_health_critic_reports_the_mismatch."""
    from tests.engine.test_room_footprint_faults import _MAP_H, _MAP_W, _ROOM_H, _ROOM_W, _map, _room, _transform

    maps = [_map("main_floor", "Main Floor")]
    engine = _footprint_engine(database, tmp_path, {"main_floor": _transform(_MAP_W, _MAP_H)}, maps,
                               {"kitchen": _room(_ROOM_W, _ROOM_H)})
    fp = [c for c in _result(await commands.run(engine, CRITICS, {}))["critics"] if c["category"] == "room_footprint"]
    assert len(fp) == 1, fp
    assert fp[0]["severity"] == "warning"
    assert "Main Floor" in fp[0]["title"]
    assert "redraw" in fp[0]["action"].lower()


async def test_oversized_is_reported_critical(database, tmp_path) -> None:
    """From tests/test_room_footprint_faults.py, test_oversized_is_reported_critical."""
    from tests.engine.test_room_footprint_faults import _map, _room, _transform

    maps = [_map("main_floor", "Main Floor")]
    engine = _footprint_engine(database, tmp_path, {"main_floor": _transform(6.0, 5.0)}, maps,
                               {"kitchen": _room(10.0, 8.0)})
    fp = [c for c in _result(await commands.run(engine, CRITICS, {}))["critics"] if c["category"] == "room_footprint"]
    assert len(fp) == 1
    assert fp[0]["severity"] == "critical"


_GOOD = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
         "scale_y_m": 15.0, "rotation_rad": 0.0, "shear_rad": 0.0}


def _unreadable_map(mid: str, name: str, *, is_master: bool) -> dict:
    return {"id": mid, "floor_id": "main", "name": name,
            "image": {"width": 1600, "height": 1200},
            "stack": {"is_master": is_master, "scale": 1.0, "scale_x_adj": 1.0,
                      "ref_ar": 0.75, "rotation": 0, "x_offset": 0, "y_offset": 0}}


async def test_the_health_critic_says_the_placement_cannot_be_read(database, tmp_path) -> None:
    """From tests/test_unreadable_placement.py, test_the_health_critic_says_the_placement_cannot_be_read.

    A fault with no numeric term in it renders a sentence with nothing in the middle unless something names it. Its
    own critic, because its cause and its repair are its own."""
    from padspan_engine.model_store import ModelStore

    maps = [_unreadable_map("master", "Ground", is_master=True), _unreadable_map("sub", "Annex", is_master=False)]
    mdl = ModelStore.__new__(ModelStore)
    mdl.engine = MagicMock(); mdl.store = AsyncMock(); mdl.fabric = None
    mdl.data = {"map_transforms": {"master": {**_GOOD, "reference_measurements": [{"m": 1}]},
                                   "sub": {**_GOOD, "scale_x_m": None}}}
    seed_world_gauge(mdl, maps)
    ms = maps_store_with(maps)
    ms.get_map = lambda mid: next((m for m in maps if m.get("id") == mid), None)
    ms.store = AsyncMock(); ms.async_update_map = AsyncMock()
    fab = MagicMock(); fab.rooms_flat.return_value = {}
    engine = _engine(database, tmp_path)
    engine.data[DOMAIN] = {DATA_MODEL: mdl, DATA_MAPS: ms, DATA_FABRIC: fab,
                           DATA_SETTINGS: SimpleNamespace(data={"telemetry_enabled": True})}
    geo = [c for c in _result(await commands.run(engine, CRITICS, {}))["critics"] if c["category"] == "map_geometry"]
    assert len(geo) == 1, geo
    # Said plainly to the owner, the record's own words kept for the expert
    # (2026-11-21): either way, never a sentence with nothing in the middle.
    assert "can't read where" in geo[0]["title"] and "damaged" in geo[0]["message"]
    assert "not a placement" in geo[0]["detail"]
    for k in ("message", "detail"):
        assert "— ." not in geo[0][k], geo[0][k]


def test_the_geometry_critics_name_no_receiver():
    """From tests/test_location_truth.py, test_the_geometry_critics_name_no_receiver. The Overview's one thing to do
    (location_truth_store._action) takes the worst of these, and it is never a receiver."""
    src = inspect.getsource(WD.geometry_critics)
    assert '"to": "receivers"' not in src and src.count("critics.append") == 5


# ── propagation_health and system_critics: the leave-one-out in the executor (tests/test_loo_off_the_loop.py) ──────

def _house(database, tmp_path, points: list[dict]) -> tuple[Engine, Any, list[str]]:
    from tests.engine.test_calibration_store import _make_store

    jobs: list[str] = []

    async def _job(fn, *args):
        jobs.append(getattr(fn, "__name__", repr(fn)))
        return fn(*args)

    store = _make_store(points=points)
    engine = _engine(database, tmp_path)
    engine.data[DOMAIN] = {DATA_CALIBRATION: store, DATA_SETTINGS: SimpleNamespace(data={})}
    engine.async_add_executor_job = _job
    store.engine = engine
    return engine, store, jobs


@pytest.mark.parametrize("name", [PROPAGATION, CRITICS])
async def test_each_health_check_compares_the_points_in_the_executor(database, tmp_path, name: str) -> None:
    """From tests/test_loo_off_the_loop.py, test_each_health_check_compares_the_points_in_the_executor, for the two
    handlers of ws_diagnostics.py. The case of ws_fabric_health stays in the legacy file."""
    from tests.engine.test_calibration_store import _random_points

    engine, store, jobs = _house(database, tmp_path, _random_points(30, 21))
    _result(await commands.run(engine, name, {}))
    assert "_loo_knn" in jobs


# ── quiet_errors (tests/test_quiet_errors.py) ────────────────────────────────────────────────────────────────────────

@pytest.fixture
def clock(monkeypatch):
    """The helper's clock, moved by hand: clock.t += seconds."""
    class _Clock:
        t = 1_800_000_000.0
    monkeypatch.setattr(Q, "time", SimpleNamespace(time=lambda: _Clock.t))
    return _Clock


async def test_diagnostics_gives_an_administrator_each_site_with_its_last_error(database, tmp_path, clock):
    """From tests/test_quiet_errors.py, test_diagnostics_gives_an_administrator_each_site_with_its_last_error."""
    try:
        raise ValueError("Kitchen has no floor")
    except Exception:
        Q.note("snapshot:areas")
    Q.COUNTS["presence:poll_interval"] += 3
    reply = await commands.run(_engine(database, tmp_path), QUIET, {})
    assert reply == messages.Reply(ok=True, result={"sites": [
        {"site": "presence:poll_interval", "count": 3, "type": "", "text": "", "at": None},
        {"site": "snapshot:areas", "count": 1, "type": "ValueError", "text": "Kitchen has no floor", "at": clock.t},
    ]})


# ── auto_diagnostics (new) ───────────────────────────────────────────────────────────────────────────────────────────

async def test_the_quick_checks_with_no_coordinator_say_to_restart(database, tmp_path):
    """New. With no config holder ("coordinator"), one check fails and the one recommendation is a restart."""
    out = _result(await commands.run(_engine(database, tmp_path), AUTO, {}))
    assert out == {
        "version": VERSION,
        "summary": {"total": 1, "passed": 0, "failed": 1, "ok": False},
        "checks": [{"name": "coordinator", "ok": False, "detail": "Coordinator missing"}],
        "recommendations": ["Restart Home Assistant after installing the integration."],
    }


async def test_the_quick_checks_count_the_rooms_drawn_on_the_maps_and_report_the_last_error(database, tmp_path):
    """New. An empty room_tag_map is no fault where the maps have rooms: the rooms of each map count once. A recorded
    error fails its check and adds its recommendation."""
    engine = _engine(database, tmp_path)
    coord = SimpleNamespace(room_tag_map={}, last_error=None)
    maps = [{"id": "ground", "name": "Ground", "room_bounds": {"Kitchen": {}, "Hall": {}}},
            {"id": "upper", "name": "Upper", "room_bounds": {"Hall": {}, "Office": {}}}]
    engine.data[DOMAIN] = {"coordinator": coord, DATA_MAPS: maps_store_with(maps)}
    out = _result(await commands.run(engine, AUTO, {}))
    assert out["checks"] == [{"name": "coordinator", "ok": True, "detail": "Coordinator present"},
                             {"name": "room_tag_map", "ok": True, "detail": "3 rooms loaded (map room boundaries)"},
                             {"name": "last_error", "ok": True, "detail": "No errors recorded"}]
    assert out["summary"] == {"total": 3, "passed": 3, "failed": 0, "ok": True} and out["recommendations"] == []

    coord.room_tag_map, coord.last_error = {"Den": [f"ble:{PHONE}"]}, "The poll timed out"
    out = _result(await commands.run(engine, AUTO, {}))
    assert out["checks"][1] == {"name": "room_tag_map", "ok": True, "detail": "1 rooms loaded (room_tag_map)"}
    assert out["checks"][2] == {"name": "last_error", "ok": False, "detail": "The poll timed out"}
    assert out["summary"] == {"total": 3, "passed": 2, "failed": 1, "ok": False}
    assert out["recommendations"] == ["Fix the last_error and re-run diagnostics."]


async def test_the_quick_checks_with_no_rooms_anywhere_say_to_draw_them(database, tmp_path):
    """New. No room_tag_map and no map with rooms: the room check fails with the recommendation to draw them."""
    engine = _engine(database, tmp_path)
    engine.data[DOMAIN] = {"coordinator": SimpleNamespace(room_tag_map=None, last_error=None)}
    out = _result(await commands.run(engine, AUTO, {}))
    assert out["checks"][1] == {"name": "room_tag_map", "ok": False, "detail": "No room/tag data loaded"}
    assert out["recommendations"] == ["Draw your rooms in Mapping (Edit or Layout) so PadSpan has rooms to place devices in."]
    assert out["summary"]["ok"] is False


# ── positioning_diag (new) ───────────────────────────────────────────────────────────────────────────────────────────

async def test_the_positioning_report_with_no_solver_is_empty(database, tmp_path):
    """New. No solver, no model store and no Bluetooth feed: each part of the answer is empty."""
    out = _result(await commands.run(_engine(database, tmp_path), POSITIONING, {}))
    assert out == {"devices": [], "stats": {"total": 0, "active": 0, "spatial_ok": 0, "outside_all": 0},
                   "ble_seed": {"method": "no_bluetooth_live", "scanner_count": 0, "device_readings": 0, "error": ""},
                   "all_room_geometry": {}, "scanner_positions": 0}


async def test_the_positioning_report_shows_each_labelled_device_that_a_receiver_hears(database, tmp_path):
    """New. A key that starts with `__` is no device. A device that no receiver hears counts in the total alone. An
    unlabelled device that a receiver hears counts as active, and only a labelled one gets a row, with its four
    loudest receivers, its vote window and the solver's last decision."""
    engine = _engine(database, tmp_path)
    pc = SimpleNamespace(
        data={"__meta": {}, f"ble:{PHONE}": {"kind": "ble", "address": PHONE.lower(), "user_label": "Phone"},
              f"ble:{WATCH}": {"kind": "ble", "address": WATCH, "name": "Watch"},
              f"ble:{TAG}": {"kind": "ble", "address": TAG, "user_label": "Keys"}},
        _scanner_positions={"s1": (1.0, 2.0, "main"), "s2": (4.0, 2.0, "main")},
        _ema_rssi={PHONE: {"s1": -61.26, "s2": -70.0, "s3": -80.0, "s4": -85.0, "s5": -90.0}, WATCH: {"s1": -75.0}},
        _confirmed_room={f"ble:{PHONE}": "Office"},
        _spatial_debug={f"ble:{PHONE}": "computed:(2.0,2.1)>Office"},
        _last_candidate={f"ble:{PHONE}": {"candidate": "Office", "source": "spatial", "spatial_xy": (2.04, 2.13, "main"),
                                          "spatial_room": "Office", "rssi_top3": [("Office", -61.26), ("Hall", -70.04)]}},
        _room_votes={f"ble:{PHONE}": ["Office", "Office", "Hall"]})
    model = SimpleNamespace(get_scanner_mappings=lambda: ({"s1": "Office", "s2": "Hall", "s3": "Den"}, {"s3": "upper"}),
                            room_geometry_m=lambda: {"Office": {"floor_id": "main"}, "Hall": {}, "Broken": "x"})
    engine.data[DOMAIN] = {"presence_coordinator": pc, DATA_MODEL: model}
    out = _result(await commands.run(engine, POSITIONING, {}))
    assert out["stats"] == {"total": 3, "active": 2, "spatial_ok": 1, "outside_all": 0}
    assert out["devices"] == [{
        "label": "Phone", "kind": "ble", "confirmed": "Office", "candidate": "Office", "cand_source": "spatial",
        "spatial_room": "Office", "spatial_xy": "(2.0,2.1)@main", "spatial_debug": "computed:(2.0,2.1)>Office",
        "rssi_top3": [["Office", -61.3], ["Hall", -70.0]], "votes": ["Office", "Office", "Hall"],
        "scanners": [{"room": "Office", "rssi": -61.3, "floor": "main"}, {"room": "Hall", "rssi": -70.0, "floor": "main"},
                     {"room": "Den", "rssi": -80.0, "floor": "upper"}, {"room": "?", "rssi": -85.0, "floor": "?"}],
        "ema_count": 5, "ema_with_pos": 2,
    }]
    assert out["all_room_geometry"] == {"Office": "main", "Hall": "?"}
    assert out["scanner_positions"] == 2
    assert out["ble_seed"]["method"] == "no_bluetooth_live"


# ── location_health (new) ────────────────────────────────────────────────────────────────────────────────────────────

async def test_the_location_health_of_a_house_with_no_checks_says_nothing(database, tmp_path):
    """New. The store on the engine's database holds no day: no week and nothing to do, and the history is empty."""
    engine = _engine(database, tmp_path)
    assert _result(await commands.run(engine, LOCATION, {"history": False})) == {"week": None, "action": None}
    assert _result(await commands.run(engine, LOCATION, {"history": True})) == {"week": None, "action": None, "days": {}}
    assert _result(await commands.run(engine, LOCATION, {})) == {"week": None, "action": None}


async def test_the_location_health_of_a_week_that_went_well_gives_its_days_without_their_rooms(database, tmp_path):
    """New. Six robovac checks today, each right: the week is well, there is nothing to do, and the history holds the
    day without its rooms. A history that is no true or false is refused as the bridge's schema refuses it."""
    from padspan_engine.location_truth_store import LocationTruthStore, today

    engine = _engine(database, tmp_path)
    store = LocationTruthStore(engine)
    day = today()
    store.data = {"days": {day: {"dock": {"n": 6, "floor": 6, "room_n": 6, "room": 6, "m": 1.5, "rooms": {"Den": [6, 6, 6]}}}}}
    engine.data[DOMAIN][DATA_LOCATION_TRUTH] = store
    out = _result(await commands.run(engine, LOCATION, {"history": True}))
    assert out["week"] == {"source": "robovac", "checks": 6, "floor_pc": 100, "room_pc": 100, "well": True}
    assert out["action"] is None
    assert out["days"] == {day: {"dock": {"n": 6, "floor": 6, "room_n": 6, "room": 6, "m": 1.5}}}
    refused = await commands.run(engine, LOCATION, {"history": "yes"})
    assert (refused.ok, refused.code, refused.error) == (False, "invalid_format", "the command needs the field history")


async def test_the_commands_run_together_on_one_engine(database, tmp_path):
    """New. Each of the six commands answers on an engine with no stores, as its legacy handler answered with none."""
    engine = _engine(database, tmp_path)
    replies = await asyncio.gather(*(commands.run(engine, name, {}) for name in (AUTO, POSITIONING, PROPAGATION,
                                                                                LOCATION, CRITICS, QUIET)))
    assert all(r.ok for r in replies), [(r.code, r.error) for r in replies]
    assert replies[2].result["grade"] == "F" and replies[4].result["summary"]["healthy"] is True
