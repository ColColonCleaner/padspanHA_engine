# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The calibration points' commands of the engine's side, and the models trained on them: the engine's part of the
legacy module `ws_calibration.py`.

- calibration_health_check: the data quality for the Health Reminder notification.
- calibration_unpinned_auto_remove: the automatic points of each beacon that is no longer pinned, after a backup.
- calibration_save_point / calibration_delete_point: one calibration point.
- calibration_room_walk_preview / _save / _remove: Walk a room (room_walk.py).
- calibration_clear / calibration_clear_map: each calibration point, or each one of a map, after a backup.
- object_evict: one object out of the solver's smoothed state.
- calibration_compute_model / calibration_retrain_rf: the model and the Random Forest, computed again.
- calibration_swap_radio / calibration_relearn_radio: a receiver's readings, given to another receiver or shifted.
- calibration_beacon_profiles: the signal profiles of each beacon, grouped by model.
- calibration_points: one page of the calibration points. The command is new (tools/conversion/tables/
  commands-added.json): the points are bulk data, which no topic holds.

Each other handler is the body of the legacy websocket handler of the same command (command_registry.py). The
legacy file keeps what the bridge needs: each command's schema and access rule, and the handler of the read that
the topic `calibration` replaces. `calibration_get` here is that read's body, and the legacy handler calls it
until Phase 3 removes the read. The legacy file imports `_get_cal_store`, `_unpinned` and `_note_points_seen` from
here.
"""

from __future__ import annotations

import logging
from typing import Any

from . import fabric_refresh
from .backups import _auto_backup
from .ble_enrichment import with_model_maker as _with_model_maker
from .calibration_store import CalibrationStore
from .command_registry import INVALID, CommandError, command, field_of
from .const import CALIBRATION_STORE_KEY, DATA_CALIBRATION, DATA_MAPS, DATA_MODEL, DATA_SETTINGS, DOMAIN, NOT_LOADED_MESSAGE
from .context import Engine
from .quiet_errors import note as _quiet_error
from .report import bump as _bump
from .shared_beacons import async_shared_beacons
from .snapshot_builder import _live_snapshot

_LOGGER = logging.getLogger(__name__)


@command("padspan_ha/calibration_health_check")
async def calibration_health_check(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Analyse calibration data quality for the Health Reminder notification.

    Checks:
      - Staleness: how many days since the last calibration capture
      - Scanner anomalies: scanners whose mean RSSI deviates >12 dBm from fleet avg
      - Sparse coverage: grid cells below 0.8 coverage score per map (top 3 worst)

    Returns has_issues=True if any check fails, enabling the UI health badge.
    """
    from datetime import datetime, timezone as _tz  # noqa: PLC0415

    st = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    settings: dict[str, Any] = (st.data or {}) if st else {}
    enabled = bool(settings.get("health_reminder_enabled", False))

    cal = engine.data.get(DOMAIN, {}).get(DATA_CALIBRATION)
    points: list[dict[str, Any]] = (cal.data.get("points") or []) if cal else []

    now_ts = datetime.now(_tz.utc).timestamp()

    # ── Staleness ──────────────────────────────────────────────────────────────
    stale_days: float | None = None
    if points:
        isos = [p.get("collected_at") or "" for p in points]
        latest_iso = max((s for s in isos if s), default="")
        if latest_iso:
            try:
                latest_ts = datetime.fromisoformat(latest_iso).timestamp()
                stale_days = round((now_ts - latest_ts) / 86400)
            except Exception:
                _quiet_error("ws_calibration:health_latest_point")
                pass

    # ── Per-scanner mean-RSSI anomalies ───────────────────────────────────────
    scanner_sum: dict[str, float] = {}
    scanner_cnt: dict[str, int] = {}
    for p in points:
        for r in (p.get("scanner_readings") or []):
            src = r.get("source")
            mean_rssi = r.get("mean_rssi")
            if src and mean_rssi is not None:
                scanner_sum[src] = scanner_sum.get(src, 0.0) + float(mean_rssi)
                scanner_cnt[src] = scanner_cnt.get(src, 0) + 1

    scanner_anomalies: list[dict[str, Any]] = []
    if scanner_sum:
        means = {s: scanner_sum[s] / scanner_cnt[s] for s in scanner_sum}
        grand_mean = sum(means.values()) / len(means)
        for src, mean in means.items():
            if scanner_cnt[src] < 3:
                continue
            dev = mean - grand_mean
            if abs(dev) > 12:
                direction = "above" if dev > 0 else "below"
                scanner_anomalies.append({
                    "scanner": src,
                    "deviation_db": round(dev, 1),
                    "message": (
                        f"'{src}' reads {abs(dev):.0f} dBm {direction} the fleet average "
                        f"({scanner_cnt[src]} calibration point(s)). "
                        "Consider re-running the walk-around near this scanner."
                    ),
                    "severity": "warning",
                })

    # ── Sparse coverage spots — top 3 least-covered positions per map ─────────
    maps_store = engine.data.get(DOMAIN, {}).get("maps")
    all_maps: list[dict[str, Any]] = []
    map_ids: list[str] = []
    if maps_store:
        try:
            all_maps = maps_store.data.get("maps") or []
            map_ids = [m["id"] for m in all_maps]
        except Exception:
            _quiet_error("ws_calibration:health_maps")
            pass
    map_name_lookup: dict[str, str] = {m["id"]: m.get("name", "") for m in all_maps}

    recommended_spots: list[dict[str, Any]] = []
    if cal and map_ids:
        for mid in map_ids:
            cov = cal.compute_coverage(mid)
            if cov["point_count"] == 0:
                continue  # no calibration data for this map yet
            grid = cov["grid"]
            n = cov["grid_n"]
            # Collect cells below 0.8 coverage, sorted worst-first; return up to 3
            cells = sorted(
                ((grid[cy * n + cx], cx, cy) for cy in range(n) for cx in range(n)),
                key=lambda t: t[0],
            )
            count = 0
            for score, cx, cy in cells:
                if score >= 0.8 or count >= 3:
                    break
                recommended_spots.append({
                    "map_id": mid,
                    "map_name": map_name_lookup.get(mid, ""),
                    "x_frac": round((cx + 0.5) / n, 3),
                    "y_frac": round((cy + 0.5) / n, 3),
                    "coverage_score": round(score, 3),
                })
                count += 1

    has_issues = bool(scanner_anomalies) or bool(recommended_spots) or (
        stale_days is not None and stale_days > 60
    )

    # ── Per-scanner summary for the UI ────────────────────────────────────────
    # Includes name from live radios, point count, and mean RSSI.
    # From the live snapshot: the config holder ('coordinator') has no .data,
    # so every scanner was listed by the last 12 characters of its MAC.
    live_radios: list[dict[str, Any]] = []
    try:
        live_radios = ((await _live_snapshot(engine)).get("ble") or {}).get("radios") or []
    except Exception:
        _quiet_error("ws_calibration:health_live_radios")
        pass
    radio_name_map: dict[str, str] = {}
    for _r in live_radios:
        _src = _r.get("source") or ""
        _nm = _r.get("name") or _r.get("area_name") or _r.get("area") or ""
        if _src and _nm:
            radio_name_map[_src] = _nm

    scanner_summary: list[dict[str, Any]] = []
    for src in sorted(scanner_sum.keys(), key=lambda s: scanner_cnt.get(s, 0), reverse=True):
        cnt = scanner_cnt[src]
        mean = round(scanner_sum[src] / cnt, 1) if cnt else 0
        scanner_summary.append({
            "source": src,
            "name": radio_name_map.get(src, ""),
            "point_count": cnt,
            "mean_rssi": mean,
        })

    return {
        "enabled": enabled,
        "point_count": len(points),
        "stale_days": stale_days,
        "scanner_anomalies": scanner_anomalies,
        "scanner_summary": scanner_summary,
        "recommended_spots": recommended_spots,
        "has_issues": has_issues,
    }


async def _get_cal_store(engine: Engine) -> CalibrationStore:
    """Lazily initialize and return the CalibrationStore.

    Creates and loads the store on first access.  Subsequent calls return
    the cached instance from hass.data.
    """
    domain_data = engine.data.setdefault(DOMAIN, {})
    if DATA_CALIBRATION not in domain_data:
        store = CalibrationStore(engine)
        # Phase 3: wire ModelStore for metre conversions
        _mdl = domain_data.get(DATA_MODEL)
        if _mdl:
            store.set_model_store(_mdl)
        await store.async_setup()
        domain_data[DATA_CALIBRATION] = store
    return domain_data[DATA_CALIBRATION]


def _pins(engine: Engine) -> dict[str, dict] | None:
    """The pins that take automatic points: every stored pin, the ones that PadSpan keeps at each receiver included
    (model_store.async_sync_receiver_beacon_pins). A receiver's beacon once had no stored pin, so its points read
    as left by an unpinned beacon, and the Model tab's remove took them (T0389: 9 receiver beacons, 234 points).
    None when the pins cannot be read. Then no automatic point is called a leftover: an empty answer here would
    offer every pinned beacon's points for removal."""
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    try:
        return dict(mdl.beacon_positions_m() or {}) if mdl is not None else None
    except Exception:
        _quiet_error("ws_calibration:pins")
        return None


def _auto_points(cal) -> dict[str, int]:
    got = cal.unpinned_auto(None)          # no pins named: every beacon's
    return {"beacons": len(got), "points": sum(got.values())}


def _heldout(engine: Engine) -> dict[str, Any] | None:
    """The cached result; a stale one is recomputed in the background, so
    opening the tab never waits on the held-out run."""
    coord = engine.data.get(DOMAIN, {}).get("presence_coordinator")
    if coord is None or not hasattr(coord, "heldout_cached"):
        return None
    try:
        return coord.heldout_cached()
    except Exception:
        _quiet_error("ws_calibration:heldout")
        return None


async def calibration_get(engine: Engine) -> dict[str, Any]:
    """Return all calibration points and the cached model stats."""
    cal = await _get_cal_store(engine)
    await async_shared_beacons(engine)       # whose points are whose: unpinned_auto reads it
    return {
        "points": cal.list_points(),
        "model": cal.data.get("model") or {},
        # Beside the score above, never instead of it: the same estimators
        # tested on spots they have not seen (heldout.py). Read-only.
        "heldout": _heldout(engine),
        # The radio model positions use, and what the house's own test said (fabric_refresh.py).
        "radio": fabric_refresh.summary(engine),
        # Automatic points of beacons that are no longer pinned (CalibrationStore.unpinned_auto): the Model tab offers
        # to remove them.
        "unpinned_auto": _unpinned(cal, engine),
        # Every point PadSpan took by itself from a pinned beacon: Calibration tells their owner once what they are.
        "auto_points": _auto_points(cal),
    }


# The largest page of the calibration points, and the page with no `limit`.
POINTS_PAGE_MAX = 500
POINTS_PAGE = 200


@command("padspan_ha/calibration_points")
async def calibration_points(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """One page of the calibration points, in the store's order. The points are bulk data, so the topic `calibration`
    does not hold them (topics.py), and a client reads them here: `after` is the place to start from, 0 with none,
    and `limit` the size of the page, POINTS_PAGE with none and POINTS_PAGE_MAX at most.

    The result holds `points`, the page; `total`, the count of the points; `next`, the place of the next page, or
    null after the last point; and `revision`, the store's number that goes up at each change of the points. The
    topic holds the same number as `points_revision`. A client that gets another revision in a later page starts
    again from the place 0.

    The command is new: the legacy read `calibration_get` gave each point in one reply."""
    after, limit = data.get("after", 0), data.get("limit", POINTS_PAGE)
    for name, value in (("after", after), ("limit", limit)):
        if isinstance(value, bool) or not isinstance(value, int):
            raise CommandError(INVALID, f"the command needs the field {name}")
    cal = await _get_cal_store(engine)
    points = cal.list_points()
    start, size = max(0, after), max(1, min(limit, POINTS_PAGE_MAX))
    page = points[start:start + size]
    end = start + len(page)
    return {"points": page, "total": len(points), "next": end if end < len(points) else None, "revision": cal.points_revision}


def _unpinned(cal, engine: Engine) -> dict[str, int]:
    pins = _pins(engine)
    left = cal.unpinned_auto(pins) if pins is not None else {}
    return {"beacons": len(left), "points": sum(left.values())}


@command("padspan_ha/calibration_unpinned_auto_remove")
async def calibration_unpinned_auto_remove(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Remove the automatic points of every beacon that is no longer pinned, after a calibration backup (none: nothing
    is removed). Never a point collected by hand, never the robot's, never a pinned beacon's."""
    cal = await _get_cal_store(engine)
    await async_shared_beacons(engine)       # whose points are whose: unpinned_auto reads it
    pins = _pins(engine)
    if pins is None:
        raise CommandError("no_model", NOT_LOADED_MESSAGE)
    left = cal.unpinned_auto(pins)
    if not left:
        return {"ok": True, "removed": 0, "unpinned_auto": {"beacons": 0, "points": 0}}
    if not await _auto_backup(engine, "Before the automatic points of unpinned beacons were removed", [CALIBRATION_STORE_KEY]):
        raise CommandError("backup_failed", _CLEAR_BACKUP_FAILED)
    removed = await cal.async_remove_auto(set(left))
    _bump(engine, "unpinned_auto_removed")
    coord = engine.data.get(DOMAIN, {}).get("presence_coordinator")
    if coord is not None and hasattr(coord, "heldout_rerun"):
        coord.heldout_rerun()
    return {"ok": True, "removed": removed, "unpinned_auto": _unpinned(cal, engine)}


@command("padspan_ha/calibration_save_point")
async def calibration_save_point(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Save one calibration point (position + per-scanner RSSI readings)."""
    cal = await _get_cal_store(engine)
    point = field_of(data, "point", dict)
    try:
        saved = await cal.async_add_point(point)
        _total = len(cal.data.get("points", []))
        _scanners = len({r.get("source") for p in cal.data.get("points", [])
                         for r in (p.get("scanner_readings") or []) if r.get("source")})
        _LOGGER.info(
            "Calibration point saved: id=%s map=%s room=%s scanners=%d samples=%d (total: %d pts, %d scanners)",
            saved.get("id", "?"), saved.get("map_id", "?")[:20],
            saved.get("room") or "(none)", len(saved.get("scanner_readings") or []),
            sum(len(r.get("rssi_samples", [])) for r in (saved.get("scanner_readings") or [])),
            _total, _scanners,
        )
        _bump(engine, "calibration_point_added")
        return {
            "ok": True, "point": saved,
            "total_points": _total, "total_scanners": _scanners,
        }
    except Exception as e:
        # Why, as a word (0.38.177): the floor has no metre scale, or anything else.
        from .calibration_store import NoScaleError  # noqa: PLC0415
        if isinstance(e, NoScaleError):
            # A refusal, not a failure: the panel shows the user why and what
            # to do (measure the map), so the log only repeats it per click.
            _LOGGER.debug("Calibration point refused: %s", e)
            _bump(engine, "calibration_save_refused_no_scale")
        else:
            _LOGGER.warning("Calibration point could not be saved: %s", e)
            _bump(engine, "calibration_save_failed_other")
        raise CommandError("save_failed", str(e))


def _room_walk_on(engine: Engine) -> bool:
    st = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    return (getattr(st, "data", None) or {}).get("calibration_room_walk") is True


@command("padspan_ha/calibration_room_walk_preview")
async def calibration_room_walk_preview(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Walk a room: the summary shown before Save (room_walk.py). Read-only."""
    from . import room_walk as _rw  # noqa: PLC0415
    if not _room_walk_on(engine):
        raise CommandError("off", "Walk a room is off in Settings")
    cal = await _get_cal_store(engine)
    excluded = cal.excluded_sources()
    polls = _rw.clean_polls(field_of(data, "polls", list), excluded)
    return _rw.summarize(polls, str(field_of(data, "room"))[:120], cal.list_points(), excluded)


@command("padspan_ha/calibration_room_walk_save")
async def calibration_room_walk_save(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Save a walk the user confirmed, as room_walk points at the room's
    centre. replace=True swaps out only this room's earlier walk."""
    from . import room_walk as _rw  # noqa: PLC0415
    if not _room_walk_on(engine):
        raise CommandError("off", "Walk a room is off in Settings")
    cal = await _get_cal_store(engine)
    polls = _rw.clean_polls(field_of(data, "polls", list), cal.excluded_sources())
    if len(polls) < _rw.MIN_POLLS:
        raise CommandError("too_short", "The walk is too short to save; walk the room again.")
    # The room's middle from the fabric, in metres (never the photo).
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    geo = ((mdl.room_geometry_m() if mdl else {}) or {}).get(field_of(data, "room"))
    centre = _rw.room_centre_m(geo)
    if centre is None:
        raise CommandError("no_room", "This room has no shape in the floor plan yet.")
    frac = None
    if mdl and data.get("map_id", "") and hasattr(mdl, "metres_to_map_frac"):
        frac = mdl.metres_to_map_frac(centre[0], centre[1], data.get("map_id", ""))
    slices = _rw.slice_readings(polls)
    per_s = max(5, int(data.get("duration_s", 90)) // max(1, len(slices)))
    pts = [{
        "map_id": data.get("map_id", "") if frac else "", "x_frac": frac[0] if frac else 0.5,
        "y_frac": frac[1] if frac else 0.5, "x_m": centre[0], "y_m": centre[1],
        "floor_id": str(geo.get("floor_id") or ""), "device_id": data.get("device_id", ""),
        "duration_s": per_s, "scanner_readings": readings,
    } for readings in slices]
    # The last score from before the walk, as it stands (never waited for);
    # the one after it is worked out in the background and read on the next look.
    coord = engine.data.get(DOMAIN, {}).get("presence_coordinator")
    before = getattr(coord, "_heldout", None)
    try:
        res = await cal.async_add_room_walk(data["room"], pts, replace=data.get("replace", False))
    except ValueError as e:
        code = "exists" if "already has a walk" in str(e) else "save_failed"
        raise CommandError(code, str(e))
    # Kept for the report's up/same/down: the score from before, and (filled
    # in by the first held-out run with this walk in) the one after.
    _knn_pc = ((before or {}).get("knn") or {}).get("rooms_right_pc")
    cal.data["room_walk"] = {"before": {"knn": {"rooms_right_pc": _knn_pc}}, "walk_id": res["walk_id"]}
    await cal.store.async_save(cal.data)
    # The re-test with the walk in: now, or after a run already going (that
    # one read the points from before). Never waited for; the panel looks
    # for a result stamped with this seq or later.
    seq = None
    if coord is not None and hasattr(coord, "heldout_rerun"):
        seq = coord.heldout_rerun()
    _LOGGER.info("Room walk saved: room=%s points=%d replaced=%d",
                 data["room"] or "(none)", res["added"], res["replaced"])
    return {"ok": True, **res, "heldout_before": before, "heldout_seq": seq}


@command("padspan_ha/calibration_room_walk_remove")
async def calibration_room_walk_remove(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Remove one room's walk (its room_walk points only)."""
    cal = await _get_cal_store(engine)
    removed = await cal.async_remove_room_walk(field_of(data, "room"))
    return {"ok": True, "removed": removed}


@command("padspan_ha/calibration_delete_point")
async def calibration_delete_point(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Delete a single calibration point by ID."""
    cal = await _get_cal_store(engine)
    point_id = (data.get("point_id") or "").strip()
    if not point_id:
        raise CommandError("invalid_id", "Pick a calibration point first.")
    deleted = await cal.async_delete_point(point_id)
    return {"ok": deleted, "point_id": point_id}


async def _note_points_seen(engine: Engine, cal: Any) -> None:
    """A clear on purpose: the report's marker follows it, so the next report
    does not read the cleared points as lost (telemetry calibration_points_vanished)."""
    try:
        from .const import DATA_SETTINGS  # noqa: PLC0415
        st = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
        if st is not None:
            await st.async_set(calibration_points_seen=len(cal.data.get("points") or []))
    except Exception as err:  # noqa: BLE001
        _quiet_error("ws_calibration:note_points_seen")
        _LOGGER.debug("calibration_points_seen not updated: %s", err)


_CLEAR_BACKUP_FAILED = "The safety backup couldn't be made, so no calibration point was removed."


@command("padspan_ha/calibration_clear")
async def calibration_clear(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Delete all calibration points and reset the model.

    The automatic safety backup is taken first; if it can't be made, nothing
    is removed. Nothing to clear: no backup (an empty one would only take a
    place among the automatic backups).
    """
    cal = await _get_cal_store(engine)
    if (cal.data.get("points") or cal.data.get("model")) and not await _auto_backup(
            engine, "Before clearing all calibration points", [CALIBRATION_STORE_KEY]):
        raise CommandError("backup_failed", _CLEAR_BACKUP_FAILED)
    count = await cal.async_clear_all()
    _bump(engine, "calibration_cleared_all")
    await _note_points_seen(engine, cal)
    return {"ok": True, "deleted": count}


@command("padspan_ha/calibration_clear_map")
async def calibration_clear_map(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Delete all calibration points collected on a specific map."""
    map_id = str(data.get("map_id") or "").strip()
    if not map_id:
        raise CommandError("invalid_map_id", "Pick a floor plan first.")
    cal = await _get_cal_store(engine)
    # The automatic safety backup first, as ws_calibration_clear does; a map
    # with no points has nothing to back up.
    if any(p.get("map_id") == map_id for p in cal.data.get("points") or []) and not await _auto_backup(
            engine, "Before clearing a map's calibration points", [CALIBRATION_STORE_KEY]):
        raise CommandError("backup_failed", _CLEAR_BACKUP_FAILED)
    count = await cal.async_clear_map(map_id, delete=True)
    _bump(engine, "calibration_cleared_map")
    await _note_points_seen(engine, cal)
    return {"ok": True, "map_id": map_id, "deleted": count}


@command("padspan_ha/object_evict")
async def object_evict(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Evict a single object from the coordinator's smoothed state cache.

    WHY: After physically moving a beacon, the Kalman filter / EMA smoother
    still remembers the old position.  Evicting forces immediate k-NN
    recalculation on the next poll instead of slowly drifting to the new spot.
    """
    key = str(data.get("key") or "").strip()
    if not key:
        raise CommandError("invalid_key", "Pick a device first.")
    _coord = engine.data.get(DOMAIN, {}).get("presence_coordinator")   # clear_object_state lives there
    if _coord:
        _coord.clear_object_state(key)
    return {"ok": True, "key": key}


@command("padspan_ha/calibration_compute_model")
async def calibration_compute_model(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Trigger full calibration model recomputation.

    Computes: coverage grids (heatmaps), per-scanner path-loss regression
    fits (if scanner positions are placed on maps), and Leave-One-Out (LOO)
    cross-validation accuracy.  Results are persisted and returned to the UI.
    """
    cal = await _get_cal_store(engine)
    maps_store = engine.data.get(DOMAIN, {}).get(DATA_MAPS)
    maps_data = maps_store.list_maps() if maps_store else None
    try:
        # Asked for: with the Random Forest setting, its accuracy is reported
        # once the training under way has the latest points.
        await cal.async_rf_settled()
        await cal.async_prepare_model()      # its leave-one-out in the executor
        model = cal.compute_model(maps_data=maps_data)
        await cal.store.async_save(cal.data)
        return {"ok": True, "model": model}
    except Exception as e:
        _LOGGER.error("PadSpan HA calibration_compute_model failed: %s", e)
        raise CommandError("compute_failed", str(e))


@command("padspan_ha/calibration_retrain_rf")
async def calibration_retrain_rf(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Force retrain the Random Forest model (picks up metre-space data)."""
    cal = await _get_cal_store(engine)
    try:
        await cal._async_train_rf()
        rf_trained = cal.rf_trained
        rf_metres = getattr(cal._rf, "_use_metres", False) if rf_trained else False
        return {
            "ok": True,
            "rf_trained": rf_trained,
            "use_metres": rf_metres,
            "point_count": len(cal.data.get("points", [])),
        }
    except Exception as e:
        raise CommandError("retrain_failed", str(e))


@command("padspan_ha/calibration_swap_radio")
async def calibration_swap_radio(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Replace every occurrence of old_source with new_source in calibration data.

    Useful when a physical scanner is replaced — all fingerprint readings recorded
    under the old source ID are re-attributed to the new source ID.
    """
    old_source = str(field_of(data, "old_source") or "").strip()
    new_source = str(field_of(data, "new_source") or "").strip()

    if not old_source or not new_source:
        raise CommandError("invalid", "Pick the old receiver and the new one.")
    if old_source == new_source:
        raise CommandError("invalid", "The old receiver and the new one must be different.")

    cal = await _get_cal_store(engine)
    updated_readings = 0
    dropped = 0

    for pt in cal.data.get("points", []):
        readings = pt.get("scanner_readings", [])
        # A point the new scanner already heard keeps its own reading; the
        # old one's would be a second reading under the same id that nothing
        # could separate again.
        if any(sr.get("source") == new_source for sr in readings):
            kept = [sr for sr in readings if sr.get("source") != old_source]
            dropped += len(readings) - len(kept)
            pt["scanner_readings"] = kept
            continue
        for sr in readings:
            if sr.get("source") == old_source:
                sr["source"] = new_source
                updated_readings += 1

    # Re-key model sub-dicts that are keyed by source
    model = cal.data.get("model", {})
    for section in ("path_loss", "scanner_stats"):
        sec = model.get(section, {})
        if old_source in sec:
            sec[new_source] = sec.pop(old_source)
    rx = (cal.data.get("radio") or {}).get("rx")       # and the radio model's (made again from the points anyway)
    if isinstance(rx, dict) and old_source in rx:
        rx[new_source] = rx.pop(old_source)

    await cal.store.async_save(cal.data)
    # The forest's scanner columns are fixed at training time: out of date
    # now, and trained again in the background if the setting uses it.
    cal.rf_points_changed()
    return {
        "ok": True,
        "old_source": old_source,
        "new_source": new_source,
        "updated_readings": updated_readings,
        "dropped_readings": dropped,
    }


@command("padspan_ha/calibration_relearn_radio")
async def calibration_relearn_radio(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Shift stored RSSI readings for a scanner after an antenna upgrade/downgrade.

    When hardware changes (e.g. new antenna), the RSSI values in calibration
    data become invalid.  Instead of recollecting every point, the user provides
    the dB gain difference and we adjust all stored samples:
      new_rssi = old_rssi + gain_db   (positive = upgrade, negative = downgrade)
    Then recompute mean/std per reading and rebuild the model.
    """
    source = str(field_of(data, "source") or "").strip()
    gain_db = float(field_of(data, "gain_db", (int, float)))

    if not source:
        raise CommandError("invalid_source", "Pick a receiver first.")
    if gain_db == 0.0:
        raise CommandError("invalid_gain", "Enter how much the antenna change gained or lost, in dB (not 0).")
    if not -30.0 <= gain_db <= 30.0:
        raise CommandError("invalid_gain", "The change must be between -30 and +30 dB.")

    cal = await _get_cal_store(engine)
    updated_readings = 0
    updated_points = 0

    for pt in cal.data.get("points", []):
        point_touched = False
        for sr in pt.get("scanner_readings", []):
            if sr.get("source") != source:
                continue
            # Shift every raw RSSI sample
            samples = sr.get("rssi_samples", [])
            if samples:
                sr["rssi_samples"] = [round(s + gain_db, 1) for s in samples]
            # Recompute mean and std from shifted samples
            shifted = sr["rssi_samples"] if samples else []
            if shifted:
                sr["mean_rssi"] = round(sum(shifted) / len(shifted), 2)
                if len(shifted) >= 2:
                    m = sr["mean_rssi"]
                    sr["std_rssi"] = round(
                        (sum((v - m) ** 2 for v in shifted) / len(shifted)) ** 0.5, 2
                    )
            elif "mean_rssi" in sr:
                # No raw samples stored — shift the mean directly
                sr["mean_rssi"] = round(sr["mean_rssi"] + gain_db, 2)
            updated_readings += 1
            point_touched = True
        if point_touched:
            updated_points += 1

    if updated_readings == 0:
        raise CommandError(
            "no_data",
            f"No calibration readings found for scanner '{source}'"
        )

    # Persist shifted data
    await cal.store.async_save(cal.data)
    # The forest learnt the old readings (trained again in the background if
    # the setting uses it); marked before the model below reports accuracy.
    cal.rf_points_changed()

    # Rebuild the model with the adjusted readings
    try:
        maps_data = None
        ms = engine.data.get(DOMAIN, {}).get("maps")
        if ms:
            maps_data = ms.data if hasattr(ms, "data") else ms
        await cal.async_prepare_model()      # its leave-one-out in the executor
        cal.compute_model(maps_data=maps_data)
        await cal.store.async_save(cal.data)
    except Exception as e:
        _LOGGER.warning("PadSpan HA relearn model recompute failed: %s", e)

    return {
        "ok": True,
        "source": source,
        "gain_db": gain_db,
        "updated_points": updated_points,
        "updated_readings": updated_readings,
    }


@command("padspan_ha/calibration_beacon_profiles")
async def calibration_beacon_profiles(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Compute per-beacon signal profiles grouped by model.

    Cross-references calibration points with the live snapshot to derive model
    keys (iBeacon UUID prefix, company+device_type, BLE name prefix, etc.).
    Returns per-beacon stats and model-level defaults.
    """
    cal = await _get_cal_store(engine)
    try:
        snap = await _live_snapshot(engine)
        obj_list = (snap.get("objects") or {}).get("list") or []
        profiles = cal.compute_beacon_profiles(snapshot_objects=[_with_model_maker(o) for o in obj_list])
        return profiles
    except Exception as e:
        _LOGGER.error("PadSpan HA calibration_beacon_profiles failed: %s", e)
        raise CommandError("compute_failed", str(e))
