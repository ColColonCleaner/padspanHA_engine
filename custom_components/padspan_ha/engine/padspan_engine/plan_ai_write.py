# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The reading of a hand measurement of a plan: the engine's part of the legacy module `plan_ai_write.py`.

The legacy module holds the writes of the rooms helper, and that work stays in the integration's file until its phase.
The command maps_scale_measure (ws_maps.py) reads the part here: the size of a plan's picture, the typed lengths, the
scale that they give, the first-scale stops, and the refusal words of a scale. The legacy file imports each name from
here, so both sides read one definition.
"""
from __future__ import annotations

import math
from typing import Any
from . import plan_geom as G
from .const import DATA_MODEL, DOMAIN
from .const import DATA_CALIBRATION, DATA_MAPS
from .const import DATA_SETTINGS
from .context import Engine


class Refused(Exception):
    """Nothing was written. `extra`: the answer carries a list (an ok: false
    result); without it, a plain websocket error."""

    def __init__(self, code: str, message: str, extra: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code, self.message, self.extra = code, message, extra


def _house_stores(engine: Engine) -> tuple[Any, Any, Any]:
    dom = engine.data.get(DOMAIN, {})
    return dom.get(DATA_MODEL), dom.get(DATA_MAPS), dom.get(DATA_CALIBRATION)


SCALE_ODD_M: tuple[float, float] = (2.0, 100.0)                  # a plan this many metres across or down is odd: said, never refused


MIN_PX = 8.0                                                     # two clicks closer than this on the picture aren't a measurement


# The legacy plan_ai.py imports this from here, and so does scan_correct.py.
SCALE_AXES_AGREE = 0.03      # across and down within this: no stretch said (either way the average is used, as Mapping's Measure does);
                             # both read and within it: the reading is double-checked (`checked`), the only one offered with Yes picked


SCALE_WORDS: dict[str, str] = {
    "already_placed": "This plan already has a scale, so nothing was changed. To change it, use Mapping → Edit → Measure.",
    "points_on_plan": "Calibration spots are already saved on this plan, so its scale is left as it is. "
                      "To set it, use Mapping → Edit → Measure.",
    "plan_changed": "The plan picture changed since this screen opened. Nothing was saved: measure again.",
    "no_picture_size": "This plan's picture has no size on record, so its scale can't be worked out here. "
                       "Use Mapping → Edit → Measure.",
    "floor_unknown": "Pick which floor this plan shows.",
    "outdoor": "This plan is of the outdoors, so its scale isn't set here. To set it, use Mapping → Edit → Measure.",
    "backup_failed": "The safety backup couldn't be made, so nothing was saved. Check Home Assistant's storage and try again.",
    "changed_since": "Something in metres changed since the scale was saved (a room, a wall, a receiver, a zone, something in 3D, "
                     "another plan's scale, or calibration points were recorded since, some of them automatically), so the scale "
                     "stays. To change it, use Mapping → Edit → Measure.",
    "nothing_to_undo": "There's no scale saved by this helper to take back.",
    "save_failed": "The record of this save couldn't be written, so nothing was changed. Try again.",
}


def _picture_size(m: dict | None) -> tuple[int, int] | None:
    img = (m or {}).get("image") or {}
    try:
        w, h = int(img.get("width") or 0), int(img.get("height") or 0)
    except (TypeError, ValueError):
        return None
    return (w, h) if w > 0 and h > 0 else None


def _frac_pt(p: Any) -> list[float] | None:
    if not isinstance(p, (list, tuple)) or len(p) != 2:
        return None
    try:
        x, y = float(p[0]), float(p[1])
    except (TypeError, ValueError):
        return None
    if isinstance(p[0], bool) or isinstance(p[1], bool) or not (math.isfinite(x) and math.isfinite(y)):
        return None
    return [round(x, 4), round(y, 4)] if -0.001 <= x <= 1.001 and -0.001 <= y <= 1.001 else None


def feet_on(engine: Engine) -> bool:
    """Settings → "Show lengths in feet and inches": a length typed with no unit is feet (plan_geom.length_read)."""
    st = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    return bool(((st.data if st else {}) or {}).get("units_feet"))


def type_length(feet: bool) -> str:
    """The refusal of a length that isn't one, its examples in the person's units first."""
    return "Type a length such as 13' 9\", 13.5 or 4.2 m." if feet else "Type a length such as 4.2 m, 420 cm or 13' 9\"."


PER_AXIS_MIN_DEG = 30.0      # two lengths must run at least this far apart in direction to give each way its own scale


def _per_axis(spans: list[tuple[float, float, float]]) -> tuple[float, float] | None:
    """Pure. A picture not to scale (a sketch, a stretched scan): the pixels per metre across and down that make BOTH
    lengths right, from their spans [(dx_px, dy_px, metres)]. (dx/px)^2 + (dy/py)^2 = m^2 for each, linear in 1/px^2
    and 1/py^2. None when the two run too nearly the same way (PER_AXIS_MIN_DEG), or no such pair of scales exists."""
    (ax, ay, am), (bx, by, bm) = spans
    a1, a2 = math.degrees(math.atan2(abs(ay), abs(ax))), math.degrees(math.atan2(abs(by), abs(bx)))
    if abs(a1 - a2) < PER_AXIS_MIN_DEG:
        return None
    det = ax * ax * by * by - bx * bx * ay * ay
    if abs(det) < 1e-9:
        return None
    u = (am * am * by * by - bm * bm * ay * ay) / det          # 1 / px^2
    v = (ax * ax * bm * bm - bx * bx * am * am) / det          # 1 / py^2
    if not (u > 0 and v > 0 and math.isfinite(u) and math.isfinite(v)):
        return None
    return 1 / math.sqrt(u), 1 / math.sqrt(v)


def scale_from_measures(size: tuple[int, int], measures: Any, source: str | None, today: str, feet: bool = False,
                        per_axis: bool = False) -> dict[str, Any]:
    """Pure. The typed lengths parsed (plan_geom.parse_length: feet and inches,
    mm, cm, m) and the scale worked out HERE from the two points and the
    stored picture size, as Measure works it out (maps.js: px/m per
    measurement, their average, the plan's size from it, both rounded as
    Measure rounds them; `feet`: a bare number is feet, feet_on). A px/m the panel sends is never read. Refused
    ("invalid") when a length isn't one or the points aren't two on the plan.
    Returns {transform: exactly Measure's payload, ppm, across_m, down_m, odd}.

    `per_axis`: the person said the picture is not to scale (their own sketch). Two lengths running different ways
    then give each direction its own scale (_per_axis) in place of their average; `per_axis` in the answer says it was
    done. One length, or two the same way, is the average as ever. Never for a proper plan: there two lengths that
    disagree mean a slipped end far more often than a stretched picture, and the average is the safer reading."""
    w, h = size
    if not isinstance(measures, list) or not 1 <= len(measures) <= 2:
        raise Refused("invalid", "Click both ends of something on the plan, then type its length.")
    refs, ppms, spans = [], [], []
    for ms_ in measures:
        ms_ = ms_ if isinstance(ms_, dict) else {}
        p1, p2 = _frac_pt(ms_.get("p1")), _frac_pt(ms_.get("p2"))
        metres = G.parse_length(ms_.get("text"), feet=feet)
        if p1 is None or p2 is None:
            raise Refused("invalid", "Click both ends of something on the plan, then type its length.")
        if metres is None or not 0.05 <= metres <= 1000:
            raise Refused("invalid", type_length(feet))
        dx, dy = (p2[0] - p1[0]) * w, (p2[1] - p1[1]) * h
        dist_px = math.hypot(dx, dy)
        if dist_px < MIN_PX:
            raise Refused("invalid", "The two ends are too close together: click both ends of something longer.")
        ppm = dist_px / metres
        ppms.append(ppm)
        spans.append((dx, dy, metres))
        refs.append({"p1": p1, "p2": p2, "distance_m": round(metres, 4), "px_per_meter": round(ppm * 100) / 100,
                     "angle_deg": round(math.degrees(math.atan2(abs(dy), abs(dx)))), "date": today, **({"source": source} if source else {})})
    ppm = round(sum(ppms) / len(ppms) * 100) / 100
    sx, sy = round(w / ppm * 10000) / 10000, round(h / ppm * 10000) / 10000
    each = _per_axis(spans) if per_axis and len(spans) == 2 else None
    if each:
        sx, sy = round(w / each[0] * 10000) / 10000, round(h / each[1] * 10000) / 10000
    lo, hi = SCALE_ODD_M
    return {"transform": {"scale_x_m": sx, "scale_y_m": sy, "reference_measurements": refs}, "ppm": ppm, "across_m": sx, "down_m": sy,
            "per_axis": bool(each),
            "metres": [r["distance_m"] for r in refs], "odd": not (lo <= sx <= hi and lo <= sy <= hi),
            "differ_pct": round(abs(ppms[0] - ppms[1]) / ((ppms[0] + ppms[1]) / 2) * 100, 1) if len(ppms) == 2 else None}


def _points_on(engine: Engine, map_id: str) -> bool:
    """A calibration point with stored metres on this plan."""
    _mdl, _ms, cal = _house_stores(engine)
    return any(isinstance(p, dict) and p.get("map_id") == map_id and p.get("x_m") is not None
               for p in ((getattr(cal, "data", None) or {}).get("points") or []))


def scale_stops(engine: Engine, map_id: str, replacing: bool = False) -> None:
    """The stops every first scale shares (the helper's save, the upload's hand measurement, ws_maps): a plan that
    has a scale already (`replacing`: the helper's own, scale_replace's own check) or calibration points on it."""
    mdl, _ms, _cal = _house_stores(engine)
    if mdl.map_transform(map_id) is not None and not replacing:
        raise Refused("already_placed", SCALE_WORDS["already_placed"])
    if _points_on(engine, map_id):
        raise Refused("points_on_plan", SCALE_WORDS["points_on_plan"])


def measures_preview(size: tuple[int, int] | None, measures: Any, feet: bool = False, per_axis: bool = False) -> dict[str, Any]:
    """Pure. What the measuring screen says of the typed lengths as they are typed (the metres, the unit a bare number
    was read in) and, once every length has its two ends, the plan's size from them (scale_from_measures, as the save
    works it out) and how far two lengths disagree. The rooms helper's preview and the upload's hand measurement
    (ws_maps.ws_maps_scale_measure) both say this."""
    out: dict[str, Any] = {}
    measures = [x for x in measures if isinstance(x, dict)] if isinstance(measures, list) else []
    if measures:
        read = [G.length_read(x.get("text"), feet=feet) for x in measures]   # said as the person types, before both ends are clicked
        out["metres"], out["assumed"] = [r[0] for r in read], [r[1] for r in read]
        if None in out["metres"]:
            out["invalid"] = type_length(feet)
        elif size and all(x.get("p1") is not None and x.get("p2") is not None for x in measures):
            try:
                got = scale_from_measures(size, measures, "guided", "", feet, per_axis)
                out.update(metres=got["metres"], across_m=got["across_m"], down_m=got["down_m"], odd=got["odd"])
                if got["per_axis"]:
                    out["per_axis"] = True
                if got["differ_pct"] is not None:
                    out["differ_pct"] = got["differ_pct"]
            except Refused as err:
                out["invalid"] = err.message
    return out
