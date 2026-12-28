"""Start with a rough house from your Home Assistant rooms (starter_house.py, ws_maps.ws_maps_starter_house).

The owner's gap pick 1 (2026-11-23): with no drawing, one box room per Home Assistant area, laid out per floor, named
as its area, sized by a guess from its devices, on a blank floor marked as a rough start. The layout is pure and tested
as such; the command runs in the REAL maps, model, fabric and calibration stores, on disk, with a synthetic house (no
real house's areas or plans are in the repo). Never calibration; never a room or a plan that is already there; a second
press makes nothing.

The cases of the layout are in tests/engine/test_starter_house_part2.py, because starter_house.py is the engine's. The
cases of the command (the preview, a press, a second press, the rooms and plans that are there, and the access rule
with no licence check) are in tests/engine/test_ws_maps_starter_house.py, because the command maps_starter_house is
the engine's.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from custom_components.padspan_ha import ai_wizard as W
from custom_components.padspan_ha import starter_house as S
from custom_components.padspan_ha import telemetry as T
from custom_components.padspan_ha import ws_maps as WM
from custom_components.padspan_ha.calibration_store import CalibrationStore
from custom_components.padspan_ha.const import (CALIBRATION_STORE_KEY, DATA_CALIBRATION, DATA_FABRIC, DATA_MAPS, DATA_MODEL,
                                                DATA_SETTINGS, DOMAIN, FABRIC_STORE_KEY, MAPS_STORE_KEY, MODEL_STORE_KEY)
from custom_components.padspan_ha.fabric_store import FabricStore
from custom_components.padspan_ha.maps_store import MapsStore
from custom_components.padspan_ha.model_store import ModelStore
from tests.test_house3d_edit import disk  # noqa: F401  (the on-disk store fixture)
from tests.test_house3d_store import _run

_ROOT = Path(__file__).resolve().parents[1]
_WWW = _ROOT / "custom_components" / "padspan_ha" / "www" / "padspan-ha"
_NODE = shutil.which("node")

FLOORS = [{"id": "ground", "name": "Ground floor", "level": 0}, {"id": "upper", "name": "Upstairs", "level": 1},
          {"id": "__outside__", "name": "Outside", "level": None}]
AREAS = [{"id": "a_k", "name": "Kitchen", "floor_id": "ground"}, {"id": "a_l", "name": "Living room", "floor_id": "ground"},
         {"id": "a_h", "name": "Hall", "floor_id": "ground"}, {"id": "a_b", "name": "Bedroom", "floor_id": "upper"},
         {"id": "a_t", "name": "Bathroom", "floor_id": "upper"}, {"id": "a_g", "name": "Garage", "floor_id": None},
         {"id": "a_y", "name": "Yard", "floor_id": "__outside__"}]
DEVICES = {"a_k": 9, "a_l": 30, "a_h": 1}


def _boxes(p):
    return {r["name"]: r for f in p["floors"] for r in f["rooms"]}


def _overlap(a, b) -> bool:
    (ax0, ay0), (ax1, ay1) = a[0], a[2]
    (bx0, by0), (bx1, by1) = b[0], b[2]
    return ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1


# ═══ the command, in the real stores ═════════════════════════════════════════

class _Settings:
    def __init__(self):
        self.data = {"telemetry_enabled": True}

    async def async_save(self):
        return None

    async def async_set(self, **kw):
        self.data.update(kw)


def _house(monkeypatch, tmp_path, disk, *, maps=(), rooms=None):  # noqa: F811
    h = SimpleNamespace(states=SimpleNamespace(get=lambda eid: None), bus=SimpleNamespace(async_fire=lambda *a, **k: None))

    async def _exec(fn, *a):
        return fn(*a)
    h.async_add_executor_job = _exec
    h.async_create_task = lambda coro: _run(coro) if hasattr(coro, "send") else None
    h.data = {DOMAIN: {DATA_SETTINGS: _Settings()}}
    fab = FabricStore(h)
    fab.store = disk(h, 1, FABRIC_STORE_KEY)
    for fid, rs in (rooms or {}).items():
        fab.data["floors"][fid] = {"committed": False, "committed_at": None, "frame_offset_m": {"dx_m": 0.0, "dy_m": 0.0, "rotation_rad": 0.0},
                                   "rooms": {r: {"type": "poly", "points_m": [[0, 0], [2, 0], [2, 2], [0, 2]], "floor_id": fid,
                                                 "committed_by": "correction", "revision": 1} for r in rs}}
    mdl = ModelStore.__new__(ModelStore)
    mdl.hass, mdl.store = h, disk(h, 1, MODEL_STORE_KEY)
    mdl.data = {"map_transforms": {}, "floors": [dict(f) for f in FLOORS], "room_meta": {"Kitchen": {"floor_id": "ground", "color": "#123456"}},
                "room_adjacency": {}, "world_gauge": {"m_per_unit": None, "source_map_id": None}, "scanners": {}}
    mdl.fabric = fab
    ms = MapsStore.__new__(MapsStore)
    ms.hass, ms.data, ms.store, ms.maps_dir = h, {"maps": [dict(m) for m in maps]}, disk(h, 1, MAPS_STORE_KEY), tmp_path
    cal = CalibrationStore.__new__(CalibrationStore)
    cal.hass, cal.store, cal._model = h, disk(h, 1, CALIBRATION_STORE_KEY), mdl
    cal.data = {"points": [{"id": "p1", "map_id": "old", "x": 0.5, "y": 0.5, "room": "Kitchen", "samples": [{"AA": -60}]}], "model": {}}
    h.data[DOMAIN].update({DATA_FABRIC: fab, DATA_MODEL: mdl, DATA_MAPS: ms, DATA_CALIBRATION: cal})
    for st in (mdl, ms, cal, fab):
        _run(st.store.async_save(st.data))
    monkeypatch.setattr(S, "house_floors", lambda hass: [dict(f) for f in FLOORS])
    monkeypatch.setattr(W, "ha_areas", lambda hass: [dict(a) for a in AREAS])
    monkeypatch.setattr(S, "_devices_per_area", lambda hass: dict(DEVICES))
    conn = SimpleNamespace(user=SimpleNamespace(is_admin=True), result=None, error=None)
    conn.send_result = lambda _id, r: setattr(conn, "result", r)
    conn.send_error = lambda _id, code, text: setattr(conn, "error", (code, text))
    return h, conn, fab, mdl, ms, cal


def _call(h, conn, **msg):
    conn.result = conn.error = None
    _run(WM.ws_maps_starter_house(h, conn, {"id": 3, "type": "padspan_ha/maps_starter_house", **msg}))
    return conn.result if conn.error is None else {"error": conn.error}


def _bytes(tmp_path, key):
    p = tmp_path / ".storage" / key
    return p.read_bytes() if p.is_file() else b""


def test_the_counters_are_allowed_and_the_panel_sends_only_them():
    import re
    words = {"offered", "previewed", "nothing", "made", "no_floor", "reshape", "upload", "replaced",
             "rooms_1", "rooms_2_3", "rooms_4_6", "rooms_7_12", "rooms_gt12"}
    assert set(T.STARTER_HOUSE_WORDS) == words and all(T.event_allowed(f"starter_house:{w}") for w in words)
    assert not T.event_allowed("starter_house:rooms_0") and not T.event_allowed("starter_house:Kitchen")
    rj = (_WWW / "views" / "rough_plan.js").read_text(encoding="utf-8")
    wb = (_WWW / "views" / "wizard_build.js").read_text(encoding="utf-8")
    sent = set(re.findall(r'starterTel\(ctx, "([a-z_]+)"\)', rj)) | set(re.findall(r'telemetryEvent\("starter_house:([a-z_]+)"\)', wb))
    assert 'starterTel(ctx, r.ok ? "previewed" : "nothing")' in rj           # the preview's answer, either way
    sent |= {"previewed", "nothing"}
    server = {"made", "no_floor"} | {w for w in words if w.startswith("rooms_")}
    assert sent | server == words and not sent & server, sorted(sent)
    ib = (_WWW / "views" / "installbase.js").read_text(encoding="utf-8")
    assert 'a === "starter_house"' in ib and all(f"{w}:" in ib for w in words)
    if (_ROOT / "server" / "telemetry_summary.py").is_file():
        import importlib.util
        spec = importlib.util.spec_from_file_location("telemetry_summary", _ROOT / "server" / "telemetry_summary.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        assert set(mod._STARTER_HOUSE) == T.STARTER_HOUSE_EVENTS


@pytest.mark.skipif(_NODE is None, reason="node is not installed")
def test_the_panel_harness():
    res = subprocess.run([_NODE, str(_ROOT / "tests" / "js" / "starter_house.mjs"), str(_WWW)], capture_output=True, text=True, timeout=180)
    lines = [ln for ln in res.stdout.splitlines() if ln.startswith("{")]
    assert lines, f"the harness itself failed:\n{res.stderr[-3000:]}"
    out = json.loads(lines[-1])
    assert out["cases"] and not out["failures"], json.dumps(out["failures"], indent=1)


# ═══ the boxes never block the plan path (coordinator, 2026-11-24) ═══════════
# Untouched boxes are placeholders there: "Let Claude draw your rooms" is still offered once a real plan is uploaded
# for the floor, Edit opens on Rooms (the JS harness), Setup's rooms step is still to do; a reshaped box is a room.
# They stay rooms for positioning and devices (the fabric is not touched by any of this).

_BOX = [[1.0, 1.0], [4.5, 1.0], [4.5, 4.5], [1.0, 4.5]]


def test_the_rooms_helper_is_offered_over_a_rough_house_once_a_real_plan_is_there(monkeypatch):
    from custom_components.padspan_ha import licence as L
    from tests.test_ai_wizard import _NOW, _stuck_house
    monkeypatch.setattr(L, "edition", lambda: "full")
    base = W.facts(_stuck_house(), now=_NOW)               # a real plan on "main", no rooms: the helper's own baseline
    want = (W.offer_reason(base, "push"), W.offer_reason(base, "pull"))
    assert want[0] == "offer"
    h = _stuck_house()
    rough = {"id": "s1", "name": "Main (rough start)", "floor_id": "main", "kind": "blank", "created": "2026-01-01T00:00:00+00:00",
             "receivers": [], "room_bounds": {}, "starter": {"made": "2026-01-01", "rooms": {"Kitchen": _BOX}}}
    h.data[DOMAIN][DATA_MAPS].data["maps"].insert(0, rough)
    h.data[DOMAIN][DATA_FABRIC].data["floors"] = {"main": {"rooms": {"Kitchen": {"type": "poly", "points_m": [list(p) for p in _BOX],
                                                                                  "floor_id": "main", "committed_by": "external_import"}}}}
    f = W.facts(h, now=_NOW)
    assert f["rooms"] is False and f["floor_no_rooms"] is True and f["indoor_plans"] == 1, "the rough plan is no plan to read, its box no room"
    assert (W.offer_reason(f, "push"), W.offer_reason(f, "pull")) == want
    assert W.stuck_word(W.setup_state(h)) == "plan_no_rooms"
    # The rough plan alone: nothing for the helper to read.
    only = _stuck_house()
    only.data[DOMAIN][DATA_MAPS].data["maps"] = [dict(rough)]
    only.data[DOMAIN][DATA_FABRIC].data["floors"] = h.data[DOMAIN][DATA_FABRIC].data["floors"]
    assert W.offer_reason(W.facts(only, now=_NOW), "push") == "no_plan"
    # The box reshaped (Mapping → Layout): a room, and the helper leaves the house alone as for any room.
    h.data[DOMAIN][DATA_FABRIC].data["floors"]["main"]["rooms"]["Kitchen"]["points_m"] = [[1, 1], [5, 1], [5, 4.5], [1, 4.5]]
    f = W.facts(h, now=_NOW)
    assert f["rooms"] is True and f["floor_no_rooms"] is False and W.offer_reason(f, "push") == "has_rooms"
