# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Honest accuracy (0.38.165): held-out score, the better method, "unsure",
and motion sensors + usual moves as a tie-breaker.

The score the Calibration tab has always shown is leave-one-out: one point
out, every other point in, including the dozens of near-copies a pinned
beacon records at the same spot. A near-copy answers for the point left out,
so the score reads close to perfect on the spots that were walked and says
nothing about the spots that were not. The held-out score takes out every
point within 1.5 m of the test spot (and the rest of a beacon's own points),
which is the test the evidence asks for.

The three new settings are off by default and, off, the pipeline must give
exactly what 0.38.164 gave: the golden digest below was recorded from
0.38.164's code on the same synthetic walk.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from datetime import timedelta
from typing import Any
from unittest.mock import MagicMock, patch

from padspan_engine import presence_coordinator as pc_mod
from padspan_engine.calibration_store import CalibrationStore
from padspan_engine.const import (
    DATA_CALIBRATION, DATA_MODEL, DATA_SETTINGS, DOMAIN,
)
from padspan_engine.presence_coordinator import PresenceCoordinator
from padspan_engine.random_forest import RandomForestLocator


# ── a small house: Kitchen | Hall | Office along one floor ───────────────────

SCANNERS = {
    "k1": (1.0, 1.0), "k2": (4.0, 3.0), "h1": (6.5, 2.0),
    "o1": (10.0, 1.0), "o2": (12.0, 3.0),
}
S2A = {"k1": "Kitchen", "k2": "Kitchen", "h1": "Hall", "o1": "Office", "o2": "Office"}
S2F = {s: "main" for s in SCANNERS}
ROOMS = {"Kitchen", "Hall", "Office"}


def room_at(x: float, y: float, _floor: str = "main") -> str:
    if not (0.0 <= y <= 4.0) or not (0.0 <= x <= 13.0):
        return ""
    return "Kitchen" if x < 5.0 else "Hall" if x < 8.0 else "Office"


def rssi_at(x: float, y: float, rng: random.Random, sd: float = 2.0) -> dict[str, float]:
    out = {}
    for s, (sx, sy) in SCANNERS.items():
        d = max(0.5, math.hypot(x - sx, y - sy))
        out[s] = round(-59.0 - 25.0 * math.log10(d) + rng.gauss(0.0, sd), 1)
    return out


def cal_point(i: int, x: float, y: float, readings: dict[str, float], **extra) -> dict:
    p = {
        "id": f"p{i}", "map_id": "m", "floor_id": "main", "x_m": x, "y_m": y,
        "room": room_at(x, y), "label": "",
        "scanner_readings": [
            {"source": s, "name": s, "rssi_samples": [v], "mean_rssi": v,
             "std_rssi": 0.0, "sample_count": 5}
            for s, v in readings.items()
        ],
    }
    p.update(extra)
    return p


def calibration_points(seed: int = 3) -> list[dict]:
    """A walked grid, plus a pinned beacon's pile of near-copies."""
    rng = random.Random(seed)
    pts: list[dict] = []
    i = 0
    for x in (1.0, 3.0, 6.0, 7.5, 9.5, 11.5):
        for y in (1.0, 3.0):
            pts.append(cal_point(i, x, y, rssi_at(x, y, rng)))
            i += 1
    for _ in range(40):
        pts.append(cal_point(i, 2.0, 2.0, rssi_at(2.0, 2.0, rng, sd=0.5),
                             label="[auto] Beacon", device_id="b1"))
        i += 1
    return pts


def make_store(points: list[dict]) -> CalibrationStore:
    store = CalibrationStore.__new__(CalibrationStore)
    store.engine = MagicMock()
    store.engine.data = {DOMAIN: {}}
    store.store = MagicMock()
    store.data = {"points": list(points), "model": {}}
    store._rf = RandomForestLocator()
    store._model = None
    return store


def make_coord(settings: dict[str, Any] | None = None) -> PresenceCoordinator:
    hass = MagicMock()
    st = MagicMock()
    st.data = {"kalman_q": 0.125, "kalman_r": 8.0, **(settings or {})}
    model = MagicMock()
    model.beacon_room_from_geometry.side_effect = lambda x, y, f: room_at(x, y, f)
    cal = make_store(calibration_points())
    cal.engine = hass
    hass.data = {DOMAIN: {DATA_SETTINGS: st, DATA_MODEL: model, DATA_CALIBRATION: cal}}
    c = PresenceCoordinator(hass)
    c.update_interval = timedelta(seconds=10)
    c._pending_room_changes = []
    c._use_metres = True
    c._scanner_positions = {s: (x, y, "main") for s, (x, y) in SCANNERS.items()}
    c._floor_stack_idx = {"main": 0}
    c._floor_bases = {"main": 0.0}
    c._scanner_abs_z = {s: 2.3 for s in SCANNERS}
    c._floor_bounds = {"main": (0.0, 0.0, 13.0, 4.0)}
    c._room_centroids = {"Kitchen": (2.5, 2.0, "main"), "Hall": (6.5, 2.0, "main"),
                         "Office": (10.5, 2.0, "main")}
    return c


def walk(coord: PresenceCoordinator, seed: int = 11) -> list[Any]:
    """Two devices, 60 polls: one walks Kitchen -> Office and back, one sits
    in the Hall; every seventh poll only two scanners hear the walker."""
    rng = random.Random(seed)
    clock = [1000.0]
    rows: list[Any] = []
    with patch.object(pc_mod.time, "monotonic", lambda: clock[0]):
        for t in range(60):
            clock[0] += 10.0
            x = 1.0 + 11.0 * (t / 30.0) if t < 30 else 12.0 - 11.0 * ((t - 30) / 30.0)
            r1 = rssi_at(x, 2.0, rng, sd=3.0)
            if t % 7 == 3:
                r1 = dict(sorted(r1.items(), key=lambda kv: -kv[1])[:2])
            r2 = rssi_at(6.5, 1.5, rng, sd=3.0)
            for key, addr, r in (("walker", "AA:00:00:00:00:01", r1),
                                 ("sitter", "AA:00:00:00:00:02", r2)):
                room = coord._smooth_room(key, addr, {addr: r}, S2A, 3, 2, S2F, ROOMS)
                rows.append([
                    key, room, coord._room_confidence.get(key),
                    coord._rssi_margin_confidence.get(key),
                    coord._knn_position.get(key), coord._spatial_position.get(key),
                    coord._last_candidate.get(key),
                ])
    return rows


def digest(rows: list[Any]) -> str:
    return hashlib.sha256(json.dumps(rows, sort_keys=True, default=str).encode()).hexdigest()


# Recorded from 0.38.164's presence_coordinator on walk() above, and again
# when room changes got faster (November 2026: the Kalman stage follows a move
# at once and discounts a lone fade, a seldom-heard scanner is held for its own
# gaps, a clear move next door takes half the vote), and once more when
# receiver reliability stopped marking a receiver wrong for every object in
# another room: every room, confidence and position of the walk is what it
# was, and only the per-room signal scores kept for diagnostics moved (they no
# longer carry the weakening of receivers that had done nothing wrong), and once
# more on 2026-12-11 when a pinned beacon's copies of one spot became one
# fingerprint: every room and solver position of the walk is what it was; only the
# fingerprint's own position moved, in 9 of 120 rows, and once more on 2026-12-17
# (Projects T0389 A190) when the trained model's place became the one the map draws,
# kept at any confidence: every room, confidence, solver position and candidate of the
# walk is what it was (compared row by row), and the fingerprint's position is now kept
# below the room threshold too, and once more on 2026-12-17 (Projects T0389 A195) when
# a fingerprint neighbour's weight fell with the 8th power of its RMS distance
# (calibration_store.knn_weight): every room, confidence, solver position and candidate
# of the walk is what it was (compared row by row), and only the fingerprint's position
# moved, in all 120 rows, and once more when the model's query took each receiver whose
# grace still holds its last real reading (presence_coordinator._KNN_QUERY_HELD, Projects
# T0389 A198): every room, confidence, solver position and candidate is what it was, and
# the fingerprint's position moved in 56 of 120 rows, with the same median error against
# the walk's true places, and once more when the model's place became one 3D place
# (calibration_store.knn_locate, Projects T0389 A200): with z_m taken out of each model place,
# the walk gives the earlier digest, so only z_m (the carry height, 1.0) joined each of the 120
# rows. With the three settings off, the pipeline must give exactly this.
GOLDEN_0_38_164 = "3d020354084880cda8a8c41b3a4c5e9f84d60bc6d71903445c94be90cad59010"


def test_settings_off_give_exactly_what_0_38_164_gave():
    assert digest(walk(make_coord())) == GOLDEN_0_38_164


def test_settings_explicitly_off_are_the_same_as_absent():
    off = {"positioning_pick_better": False, "positioning_unsure": False,
           "positioning_sensor_fusion": False}
    assert digest(walk(make_coord(off))) == GOLDEN_0_38_164


def test_a_preferred_method_chosen_while_the_setting_is_off_changes_no_room():
    # The hourly held-out run also feeds the opt-in report, so it can pick a
    # method in a house that never turned Pick the better method on.
    c = make_coord()
    c._preferred_method = "knn"
    assert digest(walk(c)) == GOLDEN_0_38_164


def test_the_trained_model_draws_the_dot_and_the_solve_only_where_it_has_none():
    """The owner, 2026-12-17 (Projects T0389 A190): one place per device, the trained model's. With enough calibration
    points the map draws the fingerprint place, whatever Pick the better method says; the spatial solve draws only a
    device the model has no place for, or a house with too few points for the model."""
    c = make_coord()
    c._knn_position = {"walker": {"x_m": 2.0, "y_m": 2.0, "floor_id": "main", "source": "knn"}}
    c._spatial_position = {"walker": {"x_m": 6.0, "y_m": 2.0, "floor_id": "main", "source": "spatial"},
                           "sitter": {"x_m": 6.5, "y_m": 1.5, "floor_id": "main", "source": "spatial"}}
    assert c._prefer_knn_now() is True
    assert c._drawn_position("walker") is c._knn_position["walker"]
    assert c._drawn_position("sitter") is c._spatial_position["sitter"]
    walked = make_coord()
    rows = walk(walked)
    # The model's place is kept at any confidence, so the walker has one at every poll after its first match.
    assert sum(1 for r in rows if r[0] == "walker" and r[4]) >= 55
    c.engine.data[DOMAIN][DATA_CALIBRATION].data["points"] = c.engine.data[DOMAIN][DATA_CALIBRATION].data["points"][:4]
    assert c._prefer_knn_now() is False
    assert c._drawn_position("walker") is c._spatial_position["walker"]


def test_pick_better_on_changes_the_walk_and_unsure_on_leaves_it():
    # Unsure leaves this walk as it is. Its few_scanners rule counts the receivers whose grace holds a reading
    # (_live_fresh), and every poll of the walk keeps three or more. Its far_fingerprint rule moved the walk's
    # two-receiver polls until the model's query took held readings too (Projects T0389 A198): those polls no
    # longer look like a poor match. test_unsure_keeps_the_room_and_says_why and
    # test_unsure_lets_go_when_the_same_new_room_keeps_coming run the setting on cases that trigger it.
    assert digest(walk(make_coord({"positioning_unsure": True}))) == GOLDEN_0_38_164
    c = make_coord({"positioning_pick_better": True})
    c._preferred_method = "knn"
    rows = walk(c)
    assert digest(rows) != GOLDEN_0_38_164
    assert any((r[6] or {}).get("source") == "knn" for r in rows)

from padspan_engine import heldout as H  # noqa: E402


# ── the held-out score ───────────────────────────────────────────────────────

def _site() -> H.SpatialSite:
    return H.SpatialSite(positions={s: (x, y, "main") for s, (x, y) in SCANNERS.items()},
                         fit_sources=set(SCANNERS), ref=-59.0, n_exp=2.5,
                         abs_z={s: 2.3 for s in SCANNERS}, floor_bases={"main": 0.0})


def test_the_held_out_test_never_changes_calibration_data():
    import copy
    pts = calibration_points()
    before = copy.deepcopy(pts)
    H.evaluate(pts, room_at=room_at, site=_site(), source_area=S2A)
    assert pts == before
    c = make_coord()
    cal = c.engine.data[DOMAIN][DATA_CALIBRATION]
    snap = copy.deepcopy(cal.data)
    c._last_source_to_area = dict(S2A)
    res = c.heldout_compute()
    assert res and res["knn"] and res["spatial"]
    assert cal.data == snap


def test_the_refresh_runs_only_while_something_uses_it():
    c = make_coord()
    c.engine.async_create_task = MagicMock()
    c._maybe_refresh_heldout()
    c.engine.async_create_task.assert_not_called()
    for key in ("positioning_pick_better", "telemetry_enabled"):
        c = make_coord({key: True})
        c.engine.async_create_task = MagicMock()
        c._maybe_refresh_heldout()
        assert c.engine.async_create_task.call_count == 1
        c.engine.async_create_task.call_args.args[0].close()


def test_a_failing_run_waits_like_a_good_one_instead_of_every_poll():
    import asyncio
    c = make_coord({"positioning_pick_better": True})
    calls = []

    async def boom(fn, *a):
        calls.append(fn)
        raise RuntimeError("no")
    c.engine.async_add_executor_job = boom
    asyncio.run(c.async_heldout(3600.0))
    assert len(calls) == 1 and c._heldout is None and c._heldout_mono > 0
    asyncio.run(c.async_heldout(3600.0))
    assert len(calls) == 1 and not c._heldout_running
    c.engine.async_create_task = MagicMock()
    c._maybe_refresh_heldout()
    c.engine.async_create_task.assert_not_called()


def test_the_executor_gets_copies_taken_on_the_event_loop():
    import asyncio
    c = make_coord()
    c._last_source_to_area = dict(S2A)
    seen = []

    async def run(fn, *a):
        # The loop goes on changing the coordinator while the job runs.
        c._scanner_positions.clear()
        c._last_source_to_area.clear()
        c.engine.data[DOMAIN][DATA_CALIBRATION].data["points"] = []
        seen.append(fn)
        return fn(*a)
    c.engine.async_add_executor_job = run
    res = asyncio.run(c.async_heldout())
    assert getattr(seen[0], "func", None) is H.evaluate     # not a bound method reading self
    assert res and res["knn"]["spots"] == 13 and res["spatial"]


# ── unsure ───────────────────────────────────────────────────────────────────

def test_unsure_keeps_the_room_and_says_why():
    c = make_coord({"positioning_unsure": True})
    addr = "AA:00:00:00:00:09"
    with patch.object(pc_mod.time, "monotonic", lambda: 5000.0):
        for _ in range(4):
            c._smooth_room("d", addr, {addr: rssi_at(1.5, 2.0, random.Random(1), 0.5)},
                           S2A, 3, 2, S2F, ROOMS)
        assert c._confirmed_room["d"] == "Kitchen" and "d" not in c._room_unsure
        office = dict(sorted(rssi_at(11.5, 2.0, random.Random(2), 0.5).items(),
                             key=lambda kv: -kv[1])[:2])
        for _ in range(6):
            c._smooth_room("d", addr, {addr: office}, S2A, 3, 2, S2F, ROOMS)
    assert c._room_unsure["d"] == "few_scanners"
    assert c._confirmed_room["d"] == "Kitchen"


def test_unsure_lets_go_when_the_same_new_room_keeps_coming():
    # A device in a corner only two scanners hear must still change rooms.
    c = make_coord({"positioning_unsure": True})
    addr = "AA:00:00:00:00:09"
    office = dict(sorted(rssi_at(11.5, 2.0, random.Random(2), 0.5).items(),
                         key=lambda kv: -kv[1])[:2])
    with patch.object(pc_mod.time, "monotonic", lambda: 5000.0):
        for _ in range(4):
            c._smooth_room("d", addr, {addr: rssi_at(1.5, 2.0, random.Random(1), 0.5)},
                           S2A, 3, 2, S2F, ROOMS)
        held = []
        for _ in range(12):
            c._smooth_room("d", addr, {addr: office}, S2A, 3, 2, S2F, ROOMS)
            held.append(c._confirmed_room["d"])
    assert held[:pc_mod._UNSURE_HOLD_POLLS - 1] == ["Kitchen"] * (pc_mod._UNSURE_HOLD_POLLS - 1)
    assert held[-1] == "Office" and c._room_unsure["d"] == "few_scanners"


# ── sensor fusion + the transition prior ─────────────────────────────────────

def _fusion_coord(corr: dict[str, Any], prior: dict[str, float] | None = None):
    from padspan_engine.const import DATA_ADAPTIVE
    c = make_coord({"positioning_sensor_fusion": True})
    c._room_corroborated = lambda r: corr.get(r)
    ad = MagicMock()
    ad.transition_prior.return_value = prior or {}
    c.engine.data[DOMAIN][DATA_ADAPTIVE] = ad
    return c


def test_fusion_breaks_a_near_tie_toward_the_room_with_motion():
    c = _fusion_coord({"Hall": True, "Kitchen": False})
    assert c._fusion_nudge("Kitchen", "Kitchen", {"Kitchen": -60.0, "Hall": -62.0}) == "Hall"


def test_fusion_never_picks_a_room_the_radios_put_far_behind_or_do_not_hear():
    c = _fusion_coord({"Office": True, "Garden": True, "Kitchen": False})
    assert c._fusion_nudge("Kitchen", None, {"Kitchen": -60.0, "Office": -70.0}) == "Kitchen"


def test_fusion_keeps_the_candidate_on_an_even_score():
    c = _fusion_coord({})
    assert c._fusion_nudge("Kitchen", "Kitchen", {"Kitchen": -60.0, "Hall": -61.0}) == "Kitchen"


def test_fusion_uses_the_learned_moves():
    # From the Hall this device has gone to the Office, never to the Kitchen.
    c = _fusion_coord({}, prior={"Office": 1.0, "Kitchen": 0.0})
    assert c._fusion_nudge("Kitchen", "Hall", {"Kitchen": -60.0, "Office": -61.0}) == "Office"


def test_fusion_on_in_a_house_with_no_sensors_changes_nothing():
    c = make_coord({"positioning_sensor_fusion": True})
    c._room_corroborated = lambda r: None
    assert digest(walk(c)) == GOLDEN_0_38_164
