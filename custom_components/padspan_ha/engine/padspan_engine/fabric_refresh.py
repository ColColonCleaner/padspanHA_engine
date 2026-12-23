# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Keeping the location fabric in step with itself: the one place that makes the radio model again.

The owner, 2026-12-11: "Make sure we are not patching everywhere, and that we have a cohesive strategy around enhancing
the location fabric". Live positions are solved with the receivers' places and the radio model made from them and the
calibration points. The model was only made when somebody pressed Recalculate or opened Health, so the robot's points,
Apply to earlier runs, Cleanup's changes and a moved receiver changed the points and not the positions: on the owner's
house it was 18 days old.

Nothing that changes calibration, a receiver or a wall calls anything here. watch() looks, once per LOOK_S from the
coordinator's poll, at what the model is made from (signature: every point's place and weight, the receivers' places,
the walls, the receivers left out), and when that has changed and then stood still for SETTLE_S it makes the model
again: every kind judged by the one test (fabric_judge.py, in the executor), the best kept only if it is clearly
better than the kind in use, else the same kind made again. So any new way to change the fabric is covered without
being told. A pinned beacon's own points every ten minutes are copies of one spot: only their number passing COPY_STEPS
makes the model again. With adaptive learning on, the pinned beacons also teach it (kind "pins", pin_tune.py): then
their readings are part of what it is made from, each to PIN_STEP_DB, and a change in them alone makes it again at most
once in PIN_REMAKE_S, so the model keeps following the radio while the pins stay where they are (Projects T0389).

With positioning_floor_choice on the same run also asks what this house should weigh a floor by
(floor_choice.judge): "floors", beside the rest. Off, that is neither worked out nor kept.

What is in use is kept in the calibration store beside the points it came from, "radio": {"kind", "sig", "made",
"since", "visits", "scores", "before"} and, for the visits kinds, "rx", "level" and "house". It is worked out from the
points and never instead of them: no point is changed here. "since" is when the guesses last changed for good (another
kind, a receiver or a wall moved, or an offset or slope by SHIFT_DB or SHIFT_N): the robot's room corrections
(robot_tighten.py) are learnt only from readings after it, as one learnt before would push the same way twice.

Houses with too few spots to test (fabric_judge.deciding) keep exactly what they had.
"""

from __future__ import annotations

import hashlib
import logging
import time
from typing import Any

from . import fabric_judge as fj
from . import radio_model as rm
from .const import DATA_CALIBRATION, DATA_MODEL, DATA_SETTINGS, DOMAIN
from .fabric_process import work_in_process
from .fabric_work import VISITS_KINDS, work  # noqa: F401 - work: the remake itself, which _in_executor runs
from .point_labels import is_beacon_auto_point
from .quiet_errors import note as _quiet_error

_LOGGER = logging.getLogger(__name__)

DATA_STATE = "fabric_refresh"     # engine.data[DOMAIN]: {"looked", "points": (changes, hash), "sig", "sig_at", "busy"}
LOOK_S = 30.0
SETTLE_S = 60.0
FIRST_S = 180.0                   # after a start, the house settles first
RETRY_S = 3600.0                  # a try that failed is not made again before this
COPY_STEPS = (3, 20)              # a pinned beacon's points at one spot: few, some, plenty
SHIFT_DB = 3.0
SHIFT_N = 0.3
MODEL_KINDS = (*VISITS_KINDS, "pins")   # kinds with numbers of their own per receiver, kept in "rx"
PIN_STEP_DB = 3.0                 # a pin's reading counts as changed when it crosses a step this wide
PIN_REMAKE_S = 3600.0             # the pins' readings alone make the model again at most this often


def learning(engine) -> bool:
    """Adaptive learning on (Settings → Adaptive Learning)."""
    st = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    return bool((getattr(st, "data", None) or {}).get("adaptive_learning_enabled", False))


def pins_hash(points: list[dict], excluded: frozenset[str] | set[str] = frozenset()) -> str:
    """The pinned beacons' readings as the model learns them: each pin's visit, each receiver's median to PIN_STEP_DB."""
    rows = sorted(repr((v["sender"], v["floor_id"], round(v["x_m"], 1), round(v["y_m"], 1),
                        sorted((s, round(r / PIN_STEP_DB)) for s, r in v["rx"].items())))
                  for v in rm.visits([p for p in points if is_beacon_auto_point(p.get("label"))], excluded)
                  if v["auto"] and not v["robot"])
    return hashlib.sha1(repr(rows).encode()).hexdigest()[:8]


def radio(engine) -> dict[str, Any]:
    cal = engine.data.get(DOMAIN, {}).get(DATA_CALIBRATION)
    r = (getattr(cal, "data", None) or {}).get("radio")
    return r if isinstance(r, dict) else {}


def floors_on(engine) -> bool:
    st = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    return (getattr(st, "data", None) or {}).get("positioning_floor_choice") is True


def since(engine) -> float:
    """When PadSpan's guesses last changed for good, as a time; 0.0 when never known."""
    v = radio(engine).get("since")
    return float(v) if isinstance(v, (int, float)) else 0.0


def points_hash(points: list[dict]) -> str:
    """Every point's place and weight; a pinned beacon's points by spot and how many (COPY_STEPS)."""
    h = hashlib.sha1()
    auto: dict[tuple, int] = {}
    for p in points:
        if is_beacon_auto_point(p.get("label")):
            k = (p.get("device_id"), p.get("x_m"), p.get("y_m"), p.get("floor_id"), p.get("weight"))
            auto[k] = auto.get(k, 0) + 1
            continue
        h.update(repr((p.get("id"), p.get("x_m"), p.get("y_m"), p.get("floor_id"), p.get("weight"),
                       [(r.get("source"), r.get("mean_rssi")) for r in p.get("scanner_readings") or () if isinstance(r, dict)])).encode())
    for k in sorted(auto, key=repr):
        h.update(repr((k, sum(1 for s in COPY_STEPS if auto[k] >= s))).encode())
    return h.hexdigest()[:12]


def _geo_hash(mdl: Any, excluded: frozenset[str]) -> str:
    pos = {s: (v.get("x_m"), v.get("y_m"), v.get("z_m"), v.get("floor_id"))
           for s, v in (mdl.scanner_positions_m() or {}).items() if isinstance(v, dict)}
    walls = sorted(repr((b.get("id"), b.get("points_m"), b.get("attenuation_dbm"), b.get("floor_id")))
                   for b in (mdl.rf_barriers_m() or []) if isinstance(b, dict))
    return hashlib.sha1(repr((sorted(pos.items()), walls, sorted(excluded))).encode()).hexdigest()[:12]


def signature(st: dict, cal: Any, mdl: Any, learn: bool = False) -> str:
    """What the model is made from, as "<points>.<geometry>", and with learning on "<points>+<pins>.<geometry>". The
    points are read again only when the store says they changed."""
    changes = getattr(cal, "_rf_changes", 0)
    kept = st.get("points")
    points = cal.data.get("points") or []
    if not kept or kept[0] != (changes, len(points)):
        kept = st["points"] = ((changes, len(points)), points_hash(points), None)
    pins = ""
    if learn:
        if kept[2] is None:
            kept = st["points"] = (kept[0], kept[1], pins_hash(points, cal.excluded_sources()))
        pins = f"+{kept[2]}"
    return f"{kept[1]}{pins}.{_geo_hash(mdl, cal.excluded_sources())}"


def _without_pins(sig: str) -> str:
    head, _dot, geo = str(sig).partition(".")
    return f"{head.split('+')[0]}.{geo}"


def watch(coord: Any) -> None:
    """From the coordinator after each poll. Cheap, and never raises into it."""
    try:
        engine = coord.engine
        dom = engine.data.setdefault(DOMAIN, {})
        now = time.monotonic()
        st = dom.setdefault(DATA_STATE, {"from": now})
        if st.get("busy") or now - st.get("looked", -LOOK_S) < LOOK_S or now - st["from"] < FIRST_S:
            return
        st["looked"] = now
        cal, mdl = dom.get(DATA_CALIBRATION), dom.get(DATA_MODEL)
        if cal is None or mdl is None or not (cal.data.get("points") or []):
            return
        sig = signature(st, cal, mdl, learning(engine))
        made = radio(engine)
        if sig == made.get("sig") and ("floors" in made or not floors_on(engine)):
            st["sig"] = sig
            return
        # The pins' readings alone changed (learning on both times): at most once in PIN_REMAKE_S.
        if sig != made.get("sig") and "+" in str(made.get("sig") or "") and "+" in sig and _without_pins(sig) == _without_pins(made["sig"]) \
                and time.time() - float(made.get("made") or 0.0) < PIN_REMAKE_S:
            return
        if sig != st.get("sig"):
            st["sig"], st["sig_at"] = sig, now
            return
        if now - st.setdefault("sig_at", now) < SETTLE_S or now - st.get("failed", -RETRY_S) < RETRY_S:
            return
        st["busy"] = True
        engine.async_create_background_task(_run(coord, st, sig), "padspan_ha radio model")
    except Exception:  # noqa: BLE001 - positions go on with the model they have
        _quiet_error("fabric_refresh:watch")


async def _run(coord: Any, st: dict, sig: str) -> None:
    try:
        await async_make(coord, sig)
        st.pop("failed", None)
    except Exception as err:  # noqa: BLE001 - as watch()
        st["failed"] = time.monotonic()
        _quiet_error("fabric_refresh:make")
        _LOGGER.debug("Radio model: %s", err)
    finally:
        st["busy"] = False


async def _readings(engine) -> list[dict]:
    """The Beacon program's exact spots that are not calibration points, tested only (fabric_judge); none without it."""
    try:
        from . import robot_beacon_store as BS  # noqa: PLC0415
        from . import vacuum_findings as vf  # noqa: PLC0415
        cal = engine.data.get(DOMAIN, {}).get(DATA_CALIBRATION)
        points = list(cal.data.get("points") or []) if cal is not None else []
        records = await (await BS.store_for(engine)).async_records()
        return await engine.async_add_executor_job(lambda: vf.readings_beside(points, vf.beacon_points(records)))
    except Exception:  # noqa: BLE001 - the owner's spots alone
        _quiet_error("fabric_refresh:readings")
        return []


def in_use(cal: Any) -> str:
    """The kind positions use now."""
    k = (cal.data.get("radio") or {}).get("kind")
    return k if k in fj.KINDS else ("lines" if cal.path_loss_by_source() else "default")


async def _in_executor(engine, *args) -> dict:
    """fabric_work.work in Home Assistant's executor. Only tests make the model this way (_make), so that each making
    runs at once and can be counted: in an executor thread the remake stopped Home Assistant for minutes (T0389 A186)."""
    return await engine.async_add_executor_job(lambda: work(*args))


# How the model is made: in a child process (fabric_process.py), so that it holds no lock in Home Assistant. A child
# that cannot start, fails or runs out of time is a failed making (_run): the model in use stays, and it is tried again
# after RETRY_S. It never falls back to Home Assistant's own process.
_make = work_in_process


def moved_on(old: dict, new: dict, geo_changed: bool) -> bool:
    """Whether guesses change for good: another kind, the map under the receivers, what a floor is weighed by, or an
    offset or slope by much."""
    if geo_changed or old.get("kind") != new.get("kind"):
        return True
    if bool((old.get("floors") or {}).get("use")) != bool((new.get("floors") or {}).get("use")):
        return True
    a, b = old.get("rx") or {}, new.get("rx") or {}
    for s in set(a) & set(b):
        if max(a[s][2], b[s][2]) >= rm.MIN_SENDER and (
                abs(a[s][0] + old["house"] - b[s][0] - new["house"]) >= SHIFT_DB or abs(a[s][1] - b[s][1]) >= SHIFT_N):
            return True
    return False


async def async_make(coord: Any, sig: str | None = None) -> dict:
    """The model made again from what is there now, kept, and everything after it in the fabric told."""
    engine = coord.engine
    dom = engine.data[DOMAIN]
    cal, mdl = dom[DATA_CALIBRATION], dom[DATA_MODEL]
    learn = learning(engine)
    sig = sig or signature(dom.setdefault(DATA_STATE, {"from": time.monotonic()}), cal, mdl, learn)
    old, current = dict(cal.data.get("radio") or {}), in_use(cal)
    excluded = cal.excluded_sources()
    site = coord.spatial_site(list(mdl.scanner_positions_m() or {}), walls=mdl.rf_barriers_m() or [])
    points = list(cal.data.get("points") or [])
    geometry = dict(mdl.room_geometry_m() or {})
    readings = await _readings(engine)
    # With positioning_floor_choice on, the same making judges what to weigh a floor by (floor_choice.judge, in the child).
    got = await _make(engine, points, site, geometry, readings, excluded, current, learn, floors_on(engine))
    if cal.data.get("points") is None or dom.get(DATA_CALIBRATION) is not cal:
        return {}
    geo_changed = bool(old.get("sig")) and str(old["sig"]).split(".")[-1] != sig.split(".")[-1]
    now = time.time()
    new = {**got, "sig": sig, "made": now}
    if got["why"] == "too_few":         # as it was: its numbers too
        new.update({k: old[k] for k in ("rx", "level", "house", "visits") if k in old})
    new["since"] = now if moved_on({"kind": current, **old}, new, geo_changed) else old.get("since")
    points_changed = bool(old.get("sig")) and str(old["sig"]).split(".")[0] != sig.split(".")[0]
    if got["kind"] == "lines" and (got["why"] != "too_few" or points_changed):
        # The same lines Recalculate draws, brought up to date: also in a house with too few spots to test, once its
        # points have changed (some removed, say): lines of points no longer there are nobody's.
        new_lines = await engine.async_add_executor_job(cal.path_loss_lines)
        cal.data.setdefault("model", {})["path_loss"] = new_lines
    cal.data["radio"] = new
    if got["kind"] in MODEL_KINDS and got["why"] != "too_few":
        cal.data.setdefault("model", {})["path_loss"] = cal.path_loss_shown(cal.data["model"].get("path_loss") or {})
    await cal.store.async_save(cal.data)
    _count(engine, got)
    if new["since"] == now:
        from . import robot_tighten  # noqa: PLC0415
        await robot_tighten.async_fabric_changed(engine)
    return new


def _count(engine, got: dict) -> None:
    """The opt-in report: which kind the test chose, once a day each; never a score, a place or a receiver."""
    from . import vacuum_import as vi  # noqa: PLC0415
    if got["why"] == "too_few":
        vi.count_event_daily(engine, "radio_model:too_few")
    elif got["kind"] == "visits":
        vi.count_event_daily(engine, "radio_model:visits")
    elif got["kind"] == "visits_robot":
        vi.count_event_daily(engine, "radio_model:visits_robot")
    elif got["kind"] == "lines":
        vi.count_event_daily(engine, "radio_model:lines")
    elif got["kind"] == "pins":
        vi.count_event_daily(engine, "radio_model:pins")
    elif got["kind"] == "scale":
        vi.count_event_daily(engine, "radio_model:scale")
    else:
        vi.count_event_daily(engine, "radio_model:default")
    why = (got.get("floors") or {}).get("why")
    if why == "better":
        vi.count_event_daily(engine, "floor_choice:better")
    elif why == "kept":
        vi.count_event_daily(engine, "floor_choice:kept")
    elif why == "too_few":
        vi.count_event_daily(engine, "floor_choice:too_few")


def summary(engine) -> dict[str, Any] | None:
    """For the Calibration page: what is in use, what it was made from, and the test's answer before and after."""
    r = radio(engine)
    if not r.get("made"):
        return None
    out = {k: r.get(k) for k in ("kind", "why", "by", "made", "visits", "scores", "before")}
    if floors_on(engine) and isinstance(r.get("floors"), dict):
        out["floors"] = {k: r["floors"].get(k) for k in ("use", "why", "spots", "today", "house")}
    return out
