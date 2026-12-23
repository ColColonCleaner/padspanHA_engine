"""Unit tests for pure helper/math functions in calibration_store.py."""

from __future__ import annotations

import math
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.padspan_ha.calibration_store import (
    CalibrationStore,
    GRID_N,
    KNN_K,
    SIGMA_CELLS,
    _gaussian,
    _mean,
    _std,
    _summarize_room_confusion,
)
from custom_components.padspan_ha.random_forest import RandomForestLocator


# ---------------------------------------------------------------------------
# Inline helpers — self-contained, no conftest dependency
# ---------------------------------------------------------------------------


def _make_store(points: list[dict] | None = None) -> CalibrationStore:
    """Create a CalibrationStore backed by mocks with optional seed data."""
    hass = MagicMock()
    store = CalibrationStore.__new__(CalibrationStore)
    store.hass = hass
    store.store = AsyncMock()
    store.store.async_load = AsyncMock(return_value=None)
    store.store.async_save = AsyncMock()
    store.data = {"points": list(points or []), "model": {}}
    store._rf = RandomForestLocator()
    store._model = None
    return store


def _make_point(
    *,
    map_id: str = "map1",
    x_frac: float = 0.5,
    y_frac: float = 0.5,
    x_m: float | None = None,
    y_m: float | None = None,
    room: str = "living",
    readings: dict[str, float] | None = None,
) -> dict:
    """Build a calibration point dict with scanner_readings from a {source: rssi} map."""
    scanner_readings = []
    for src, rssi in (readings or {}).items():
        scanner_readings.append({
            "source": src,
            "name": src,
            "rssi_samples": [rssi],
            "mean_rssi": rssi,
            "std_rssi": 0.0,
            "sample_count": 1,
        })
    out = {
        "id": f"cp_{x_frac}_{y_frac}",
        "map_id": map_id,
        "x_frac": x_frac,
        "y_frac": y_frac,
        "floor_id": "floor1",
        "room": room,
        "label": "",
        "device_id": "dev1",
        "collected_at": "2026-01-15T12:00:00+00:00",
        "duration_s": 15,
        "scanner_readings": scanner_readings,
    }
    # Points are metre-native now. Synthetic fixtures derive metres from the
    # fraction they were written with (10 m map) unless told otherwise, so a
    # test that only cares about RSSI still gets a locatable point.
    out["x_m"] = x_m if x_m is not None else round(x_frac * 10.0, 3)
    out["y_m"] = y_m if y_m is not None else round(y_frac * 10.0, 3)
    return out


# ---------------------------------------------------------------------------
# Tests: async_clear_map dirty-check (detached points must persist)
# ---------------------------------------------------------------------------


class TestClearMap:
    """Tests for CalibrationStore.async_clear_map()."""

    async def test_detached_points_are_persisted(self) -> None:
        """When every point on the map has metres (detach, not delete), the
        map_id='' mutation must still be saved and coverage invalidated."""
        pt = _make_point(map_id="mapA", readings={"s1": -50.0})
        pt["x_m"] = 3.0
        pt["y_m"] = 4.0
        store = _make_store(points=[pt])
        store.data["model"] = {"coverage_by_map": {"mapA": {"grid": []}}}

        removed = await store.async_clear_map("mapA")

        assert removed == 0  # detached, not deleted
        assert store.data["points"][0]["map_id"] == ""
        store.store.async_save.assert_awaited_once()
        assert "mapA" not in store.data["model"]["coverage_by_map"]

    async def test_untouched_map_does_not_save(self) -> None:
        """Clearing a map with no points must not persist or retrain."""
        pt = _make_point(map_id="mapA", readings={"s1": -50.0})
        store = _make_store(points=[pt])

        removed = await store.async_clear_map("mapZ")

        assert removed == 0
        store.store.async_save.assert_not_awaited()

    async def test_clear_button_deletes_metre_points(self) -> None:
        """Settings' per-map Clear asks to delete the points; detaching kept
        them in k-NN while hiding them from the map, and reported 0."""
        pt = _make_point(map_id="mapA", readings={"s1": -50.0})
        pt["x_m"] = 3.0
        other = _make_point(map_id="mapB", readings={"s1": -60.0})
        other["x_m"] = 1.0
        store = _make_store(points=[pt, other])

        removed = await store.async_clear_map("mapA", delete=True)

        assert removed == 1
        assert [p["map_id"] for p in store.data["points"]] == ["mapB"]

    async def test_ws_clear_map_deletes(self) -> None:
        from unittest.mock import AsyncMock, MagicMock, patch
        from custom_components.padspan_ha import ws_calibration
        cal = MagicMock()
        cal.async_clear_map = AsyncMock(return_value=2)
        conn = MagicMock()
        with patch.object(ws_calibration, "_get_cal_store", AsyncMock(return_value=cal)):
            await ws_calibration.ws_calibration_clear_map(
                MagicMock(), conn, {"id": 1, "map_id": "mapA"})
        cal.async_clear_map.assert_awaited_once_with("mapA", delete=True)


def _random_points(n: int, seed: int) -> list[dict]:
    """Walked points as a house has them: 2-8 of 10 scanners each, rooms, weights,
    some readings equal so distances tie."""
    import random  # noqa: PLC0415
    rng = random.Random(seed)
    out = []
    for i in range(n):
        srcs = rng.sample([f"s{k}" for k in range(10)], rng.randint(2, 8))
        p = _make_point(x_m=round(rng.uniform(0, 12), 2), y_m=round(rng.uniform(0, 9), 2),
                        room=rng.choice(["Kitchen", "Hall", "Office", ""]),
                        readings={s: float(rng.choice([-60, -65, -70, -72.5, -80])) for s in srcs})
        p["id"] = f"cp_{i}"
        if i % 7 == 0:
            p["weight"] = 2.0
        out.append(p)
    return out


def _loo_as_it_was(store: CalibrationStore) -> dict | None:
    """loo_accuracy's k-NN path in its plain, slow form: the reference the faster one must equal exactly. Each point
    is answered without its spot (T0389): none of its own pinned beacon's [auto] copies, and no point within
    heldout.HELDOUT_RADIUS_M of it on its floor."""
    from custom_components.padspan_ha.calibration_store import (  # noqa: PLC0415
        KNN_WEIGHT_POWER, MISSING_SCANNER_PENALTY_DB, is_beacon_auto_point,
    )
    from custom_components.padspan_ha.heldout import HELDOUT_RADIUS_M  # noqa: PLC0415
    pts = [p for p in store.data.get("points", []) if p.get("x_m") is not None and p.get("y_m") is not None]
    if len(pts) < KNN_K + 1:
        return None
    excl = store.excluded_sources()
    errors_m, room_pairs = [], []

    def _same_spot(a: dict, b: dict) -> bool:
        dev = str(a.get("device_id") or "") if is_beacon_auto_point(a.get("label")) else ""
        if dev and is_beacon_auto_point(b.get("label")) and str(b.get("device_id") or "") == dev:
            return True
        return (str(a.get("floor_id") or "") == str(b.get("floor_id") or "")
                and math.hypot(float(a["x_m"]) - float(b["x_m"]), float(a["y_m"]) - float(b["y_m"])) <= HELDOUT_RADIUS_M)

    for i, pt in enumerate(pts):
        loo_pts = [p for j, p in enumerate(pts) if j != i and not _same_spot(pt, p)]
        query = store._readings_to_map(pt, excl)
        if not query:
            continue
        scored = []
        for p2 in loo_pts:
            fp = store._readings_to_map(p2, excl)
            shared = set(query.keys()) & set(fp.keys())
            if not shared:
                continue
            q_mean = sum(query[s] for s in shared) / len(shared)
            p_mean = sum(fp[s] for s in shared) / len(shared)
            sq_sum = sum(((query[s] - q_mean) - (fp[s] - p_mean)) ** 2 for s in shared)
            # Missing on either side, as the live match (knn_locate) counts it (T0389).
            missing = max(0, len(query) - len(shared)) + max(0, len(fp) - len(shared))
            scored.append(((sq_sum + missing * MISSING_SCANNER_PENALTY_DB ** 2) / (len(shared) + missing), p2))
        if not scored:
            continue
        scored.sort(key=lambda t: t[0])
        top_k = scored[:KNN_K]
        tw = wx = wy = 0.0
        for d, p2 in top_k:
            # The match's neighbour weight, written out (calibration_store.knn_weight).
            w = 1.0 / (math.sqrt(d) ** KNN_WEIGHT_POWER + 1e-3)
            wx += w * float(p2["x_m"])
            wy += w * float(p2["y_m"])
            tw += w
        if tw < 1e-10:
            continue
        errors_m.append(math.sqrt((wx / tw - float(pt["x_m"])) ** 2 + (wy / tw - float(pt["y_m"])) ** 2))
        true_room = str(pt.get("room") or "")
        if true_room:
            room_w: dict[str, float] = {}
            for d, p2 in top_k:
                rm = str(p2.get("room") or "")
                if rm:
                    room_w[rm] = room_w.get(rm, 0.0) + float(p2.get("weight") or 1.0) / (math.sqrt(d) + 1.0)
            if room_w:
                room_pairs.append((true_room, max(room_w, key=lambda r: room_w[r])))
    if not errors_m:
        return None
    errors_m.sort()
    out = {"algorithm": "knn", "mean_error_m": round(_mean(errors_m), 3),
           "median_error_m": round(errors_m[len(errors_m) // 2], 3), "max_error_m": round(errors_m[-1], 3),
           "point_count": len(errors_m)}
    if room_pairs:
        out["room_confusion"] = _summarize_room_confusion(room_pairs)
    return out


# ---------------------------------------------------------------------------
# Tests: loo_accuracy algorithm awareness (RF out-of-bag validation)
# ---------------------------------------------------------------------------


def _grid_points() -> list[dict]:
    """8 metre-space points on a 2-scanner gradient for RF training."""
    pts = []
    for i in range(8):
        f = i / 7.0
        pts.append(_make_point(
            x_frac=round(f, 3),
            y_frac=round(f, 3),
            x_m=round(f * 10.0, 3),
            y_m=round(f * 10.0, 3),
            room="kitchen" if f < 0.5 else "bedroom",
            readings={"s1": -40.0 - 40.0 * f, "s2": -80.0 + 40.0 * f},
        ))
    return pts


# ---------------------------------------------------------------------------
# Tests: async_remap_from_metres safety (issue #56 — corner pile-up)
# ---------------------------------------------------------------------------


class _FakeModel:
    """Model stub whose metres_to_map_frac returns preset fracs per (x_m, y_m)."""

    def __init__(self, mapping):
        self._mapping = mapping

    def metres_to_map_frac(self, x_m, y_m, map_id):
        return self._mapping.get((x_m, y_m))


def _remap_point(x_m: float, y_m: float, map_id: str = "map1", x_frac: float = 0.5, y_frac: float = 0.5) -> dict:
    p = _make_point(map_id=map_id, x_frac=x_frac, y_frac=y_frac)
    p["x_m"] = x_m
    p["y_m"] = y_m
    return p


# ---------------------------------------------------------------------------
# End-to-end chain repro (issue #56): a 3D-alignment-style save demotes the
# master map, the transform recompute rebases the origin from stack offsets,
# and the calibration remap — driven by the REAL ModelStore math, not a stub —
# must refuse to destroy the points.
# ---------------------------------------------------------------------------

from custom_components.padspan_ha.model_store import ModelStore  # noqa: E402


def _real_model(transform: dict) -> ModelStore:
    m = ModelStore.__new__(ModelStore)
    m.hass = MagicMock()
    m.store = AsyncMock()
    m.store.async_save = AsyncMock()
    m.data = {"map_transforms": {"map1": dict(transform)}}
    return m


# ---------------------------------------------------------------------------
# A point is on a floor: the room's, else the plan's, never blank by default
# ---------------------------------------------------------------------------


class _FabricModel:
    """Just enough ModelStore for floor resolution."""

    def room_geometry_m(self):
        return {"South Suite": {"floor_id": "basement", "type": "poly", "points_m": []}}

    def room_meta(self):
        return {"Pantry": {"floor_id": "main"}}

    def floor_base_elevations_m(self):
        return {"basement": 0.0, "main": 3.0, "upper": 5.3}


# ---------------------------------------------------------------------------
# Replace Scanner / Relearn Radio retrain the forest
# ---------------------------------------------------------------------------


class TestSwapAndRelearn:
    """The forest's scanner columns are fixed when it is trained; both tools
    changed the readings without retraining it. Now the forest is marked out
    of date, and trains again (in the background, never waited for) when the
    positioning setting uses it (test_rf_background.py)."""

    @staticmethod
    async def _call(handler, store, msg, algorithm="knn"):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, MagicMock, patch
        from custom_components.padspan_ha import ws_calibration
        from custom_components.padspan_ha.const import DATA_SETTINGS, DOMAIN
        conn = MagicMock()
        store.hass.data = {DOMAIN: {DATA_SETTINGS: SimpleNamespace(data={"positioning_algorithm": algorithm})}}
        store.hass.async_create_background_task = MagicMock(side_effect=lambda coro, *a, **kw: coro.close())
        store._async_train_rf = AsyncMock()
        store.compute_model = MagicMock(side_effect=lambda **kw: setattr(store, "_stale_at_compute", store.rf_stale))
        with patch.object(ws_calibration, "_get_cal_store", AsyncMock(return_value=store)):
            await getattr(ws_calibration, handler)(MagicMock(), conn, msg)
        return conn

    @pytest.mark.parametrize("algorithm", ["knn", "rf"])
    async def test_swap_marks_the_forest_and_keeps_new_scanners_own_reading(self, algorithm) -> None:
        both = _make_point(readings={"old": -60.0, "new": -70.0})
        only_old = _make_point(x_frac=0.2, readings={"old": -65.0})
        store = _make_store(points=[both, only_old])
        conn = await self._call("ws_calibration_swap_radio", store,
                                {"id": 1, "old_source": "old", "new_source": "new"}, algorithm)
        store._async_train_rf.assert_not_awaited()      # never waited for
        assert store.rf_stale
        assert store.hass.async_create_background_task.call_count == (algorithm == "rf")
        assert [r["source"] for r in both["scanner_readings"]] == ["new"]
        assert both["scanner_readings"][0]["mean_rssi"] == -70.0
        assert [r["source"] for r in only_old["scanner_readings"]] == ["new"]
        res = conn.send_result.call_args.args[1]
        assert res["updated_readings"] == 1 and res["dropped_readings"] == 1

    @pytest.mark.parametrize("algorithm", ["knn", "rf"])
    async def test_relearn_marks_the_forest_before_the_model_is_computed(self, algorithm) -> None:
        store = _make_store(points=[_make_point(readings={"s1": -60.0})])
        await self._call("ws_calibration_relearn_radio", store,
                         {"id": 1, "source": "s1", "gain_db": 3}, algorithm)
        store._async_train_rf.assert_not_awaited()
        assert store._stale_at_compute is True          # its accuracy is not reported as today's
        assert store.hass.async_create_background_task.call_count == (algorithm == "rf")



# ═══ 0.38.177: the refusal has a reason the report can count, and the tab
# says a floor needs measuring before anyone stands still for a capture ════

async def test_the_no_scale_refusal_is_its_own_error_and_counted_as_such(monkeypatch):
    from custom_components.padspan_ha import ws_calibration as W
    from custom_components.padspan_ha.calibration_store import NoScaleError
    assert issubclass(NoScaleError, ValueError)        # old callers catching ValueError still do
    counted = []
    monkeypatch.setattr(W, "_bump", lambda _h, name, n=1: counted.append(name))
    for exc, word in ((NoScaleError("This map has no metre scale yet"), "calibration_save_refused_no_scale"),
                      (RuntimeError("disk full"), "calibration_save_failed_other")):
        cal = MagicMock()
        cal.async_add_point = AsyncMock(side_effect=exc)
        monkeypatch.setattr(W, "_get_cal_store", AsyncMock(return_value=cal))
        conn = MagicMock()
        await _call_save(W, conn)
        conn.send_error.assert_called_once()
        assert counted[-1] == word


async def _call_save(W, conn):
    import inspect
    fn = W.ws_calibration_save_point
    while hasattr(fn, "__wrapped__"):
        fn = fn.__wrapped__
    res = fn(MagicMock(), conn, {"id": 1, "point": {}})
    if inspect.isawaitable(res):
        await res


def test_the_calibration_tab_checks_the_floor_is_measured_before_a_capture():
    """The guide only moves past Setup with a measured floor; Pin & Listen and
    Roam show the way to Measure instead of collecting points that will be
    refused (an install's first day, 2026-10-24: seven refused saves)."""
    from pathlib import Path
    js = (Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha" / "www" / "padspan-ha"
          / "views" / "calibration.js").read_text(encoding="utf-8")
    assert "const ready = !!(cs.deviceId && cs.mapId && _floorScaled(ctx, cs.mapId));" in js
    helper = js[js.index("function _floorScaled("):js.index("function _noScaleCard(")]
    # Run for real: before model_get answers, nothing is blocked, even with an
    # empty map_transforms already there (the stable review, 2026-10-29).
    import json as _json, shutil as _sh, subprocess as _sp
    node = _sh.which("node")
    if node:
        # Pin & Listen and Roam, drawn (tests/js/beacon_tune_lists.mjs, T0389): the way to Measure on an unmeasured
        # floor, none on a measured one, nothing blocked before the model answers. Either check removed fails it.
        root = Path(__file__).resolve().parents[1]
        res = _sp.run([node, str(root / "tests" / "js" / "beacon_tune_lists.mjs"), str(root).replace("\\", "/")],
                      capture_output=True, text=True, encoding="utf-8", timeout=120)
        lines = [ln for ln in res.stdout.strip().splitlines() if ln.startswith("{")]
        assert lines, res.stderr[-3000:]
        gate = {k: v for k, v in _json.loads(lines[-1])["cases"].items() if k.startswith("scale gate:")}
        assert len(gate) == 3 and all(v == "ok" for v in gate.values()), gate
        cases = [({"_modelLoaded": False, "model": {"map_transforms": {}}}, "m1", True),
                 ({"_modelLoaded": True, "model": {"map_transforms": {}}}, "m1", False),
                 ({"_modelLoaded": True, "model": {"map_transforms": {"m1": {"scale_x_m": 10}}}}, "m1", True),
                 ({"_modelLoaded": True, "model": {}}, "m1", True)]
        code = helper + "\n" + "".join(f"console.log(JSON.stringify(_floorScaled({{state: {_json.dumps(st)}}}, {_json.dumps(mid)})));\n"
                                        for st, mid, _ in cases)
        out = _sp.run([node, "-e", code], capture_output=True, text=True, timeout=60).stdout.split()
        assert out == [_json.dumps(want) for *_, want in cases], out



async def test_a_clear_on_purpose_is_counted_and_moves_the_reports_marker(monkeypatch):
    """So the next report does not read cleared points as lost."""
    import inspect
    from types import SimpleNamespace
    from custom_components.padspan_ha import ws_calibration as W
    from custom_components.padspan_ha.const import DATA_SETTINGS, DOMAIN
    counted = []
    monkeypatch.setattr(W, "_bump", lambda _h, name, n=1: counted.append(name))
    sets = {}

    async def _set(**kw):
        sets.update(kw)
    hass = MagicMock()
    hass.data = {DOMAIN: {DATA_SETTINGS: SimpleNamespace(data={}, async_set=_set)}}
    for cmd, word, msg in (("ws_calibration_clear", "calibration_cleared_all", {"id": 1}),
                           ("ws_calibration_clear_map", "calibration_cleared_map", {"id": 2, "map_id": "m1"})):
        cal = MagicMock()
        cal.data = {"points": [{"id": "keep"}] if cmd.endswith("_map") else []}
        cal.async_clear_all = AsyncMock(return_value=38)
        cal.async_clear_map = AsyncMock(return_value=3)
        monkeypatch.setattr(W, "_get_cal_store", AsyncMock(return_value=cal))
        fn = getattr(W, cmd)
        while hasattr(fn, "__wrapped__"):
            fn = fn.__wrapped__
        res = fn(hass, MagicMock(), msg)
        if inspect.isawaitable(res):
            await res
        assert counted[-1] == word
        assert sets["calibration_points_seen"] == len(cal.data["points"])
