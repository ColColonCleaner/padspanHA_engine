# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The path-loss solver's geometry, and the room a point falls in (pure: standard library only, no Home Assistant
object, no I/O, no clock).

The live solve (presence_coordinator.py) and the offline solve (heldout.SpatialSite.place, which the radio model's
remake runs in a child process, fabric_worker.py) both use these, so the child process imports no part of Home
Assistant. presence_coordinator.py and model_store.py import each under its old name. Projects T0389.
"""

from __future__ import annotations

import math


def _segments_intersect(
    ax: float, ay: float, bx: float, by: float,
    cx: float, cy: float, dx: float, dy: float,
) -> bool:
    """Return True if segment AB crosses segment CD.

    Standard orientation-test approach: a point P is "left of" or "right
    of" a directed line through two other points depending on the sign of
    the cross product of (line direction) x (direction to P). AB crosses
    CD exactly when A and B fall on OPPOSITE sides of line CD, AND C and D
    fall on opposite sides of line AB — checking one pair alone would also
    pass for two segments that merely come close without truly crossing
    (e.g. AB's line crosses CD's line, but outside CD's own extent).
    Feeds `_barrier_attenuation` below: an RF barrier (wall/door) attenuates
    a scanner-to-device signal only when the line between them actually
    crosses the barrier's drawn segment, not merely its infinite extension.
    """
    def _cross(o1x: float, o1y: float, o2x: float, o2y: float, o3x: float, o3y: float) -> float:
        return (o2x - o1x) * (o3y - o1y) - (o2y - o1y) * (o3x - o1x)
    d1 = _cross(cx, cy, dx, dy, ax, ay)
    d2 = _cross(cx, cy, dx, dy, bx, by)
    d3 = _cross(ax, ay, bx, by, cx, cy)
    d4 = _cross(ax, ay, bx, by, dx, dy)
    if ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and \
       ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)):
        return True
    return False


def _barrier_attenuation(
    sx: float, sy: float, s_floor: str,
    rx: float, ry: float, r_floor: str,
    barriers: list[dict],
) -> float:
    """Compute total RF attenuation (dBm) for barriers crossing the line from
    point (sx,sy) to point (rx,ry). Only considers barriers on the same floor."""
    total = 0.0
    for bar in barriers:
        _bar_floor = bar.get("floor_id") or bar.get("map_id", "")
        if _bar_floor != s_floor:
            continue
        pts = bar["points"]
        for i in range(len(pts) - 1):
            if _segments_intersect(sx, sy, rx, ry, pts[i][0], pts[i][1], pts[i+1][0], pts[i+1][1]):
                total += bar["attenuation_dbm"]
                break  # one crossing per barrier is enough
    return total


def walls_on(barriers: list[dict], floor_id: str) -> list[tuple[float, list[tuple[float, float, float, float]]]]:
    """The barriers that _barrier_attenuation counts for floor_id, in their order, each as (its attenuation, its
    segments as (cx, cy, dx, dy)): made once per solve, so each line tested against them skips the per-barrier
    lookups."""
    out = []
    for bar in barriers:
        if (bar.get("floor_id") or bar.get("map_id", "")) != floor_id:
            continue
        pts = bar["points"]
        out.append((bar["attenuation_dbm"],
                    [(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]) for i in range(len(pts) - 1)]))
    return out


def walls_attenuation(ax: float, ay: float, bx: float, by: float,
                      walls: list[tuple[float, list[tuple[float, float, float, float]]]]) -> float:
    """_barrier_attenuation over walls_on's barriers: the same crossing test as _segments_intersect, written inline,
    and the same sum in the same order, so the result is the same number. The remake's pin tuning (pin_tune.py) runs
    about a million of these, where the two nested calls per segment cost most of the solve. Projects T0389."""
    total = 0.0
    for att, segs in walls:
        for cx, cy, dx, dy in segs:
            d1 = (dx - cx) * (ay - cy) - (dy - cy) * (ax - cx)
            d2 = (dx - cx) * (by - cy) - (dy - cy) * (bx - cx)
            if not ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)):
                continue
            d3 = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
            d4 = (bx - ax) * (dy - ay) - (by - ay) * (dx - ax)
            if (d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0):
                total += att
                break  # one crossing per barrier is enough
    return total


def _slant_to_horizontal(d_slant: float, dz: float) -> float:
    """Project an RSSI slant range onto the horizontal plane (issue #54).

    d_h = sqrt(d² − dz²).  When the slant reading is shorter than the known
    vertical offset (measurement noise, or the device is directly under a
    ceiling scanner), the horizontal distance is ~0 — return a small floor
    rather than a complex number.  dz=0 is the exact 2D legacy behaviour.

    The projection is only half the story: a small d_h is also a *poorly
    determined* d_h.  See _range_weight, which carries that uncertainty into
    the solve so a near-vertical reading cannot outvote an honest one.
    """
    if not dz:
        return d_slant
    under = d_slant * d_slant - dz * dz
    return math.sqrt(under) if under > 0.09 else 0.3


def _range_weight(d_h: float, d_slant: float) -> float:
    """Least-squares weight (1/σ²) for one horizontal range estimate.

    RSSI ranging error is multiplicative — σ_d ∝ d — which is why near
    receivers are more reliable and the solve has always weighted by 1/d².
    Projecting to the horizontal plane amplifies that error by
    ∂d_h/∂d = d/d_h, so σ_h ∝ d²/d_h and the weight is d_h²/d⁴.

    For a same-floor scanner (d_h == d_slant) this reduces to exactly the
    legacy 1/d², so flat installs keep the behaviour they have today.  For a
    scanner nearly overhead or on another floor, d_h is a small difference of
    two large numbers: weighting by 1/d_h² handed those least-determined
    readings the *most* authority, and one hot cross-floor reading could
    outvote every honest scanner and snap the estimate onto its coordinates —
    routinely outside the building, and only on the polls where noise pushed
    that reading below its own vertical offset.
    """
    _d2 = max(d_slant * d_slant, 1e-6)
    # Written as d²·(d²+0.01) rather than d⁴ so that d_h == d_slant collapses
    # to the legacy 1/(d²+0.01) exactly, epsilon included.
    return (d_h * d_h) / (_d2 * (_d2 + 0.01))


# The largest positional uncertainty that still counts as a POSITION.
#
# Beyond this the solve has not located the device, it has merely failed to
# rule places out, and the honest output is the seed — a convex combination of
# receiver positions, i.e. "somewhere among these radios" — rather than a
# confident-looking point.
_POSITION_MAX_SIGMA_M = 5.0


# The standard error of a single range, in metres, below which we do not
# believe our own measurements.
#
# A least-squares fit reports the uncertainty implied by how well the data
# AGREE. With three ranges and two unknowns there is one degree of freedom, so
# ranges that are even roughly consistent produce a residual near zero — and
# since the geometric term is MULTIPLIED by that residual, a degenerate solve
# came out as exactly certain. Three receivers in a line, exact ranges, a point
# 200 m away that is determined only up to reflection across that line: sigma
# 0.0 m, published as fact.
#
# The residual may RAISE the uncertainty above what the radios can deliver. It
# must never lower it below. BLE ranging is a path-loss estimate off an RSSI
# that moves metres when a person turns around; 1.5 m is a conservative floor.
_RANGE_SIGMA_M = 1.5


def _position_sigma_m(x: float, y: float,
                      meas: list[tuple[float, float, float, float]]) -> float:
    """Standard error of a range-based fix, in metres. inf when undetermined.

    A least-squares solve returns a point whether or not the geometry
    determines one, which is the flaw that lets a refinement walk into a field:
    when every receiver lies in roughly the same direction the residual surface
    is FLAT along that direction, so moving the estimate further out costs
    almost nothing and nothing pulls it back.

    That flatness is not a mystery to be fenced off — it is measurable, and it
    is exactly what the covariance of the fit reports. Each range contributes a
    unit vector from the receiver to the estimate; those vectors are the rows of
    the Jacobian. Spread out, JᵀWJ is well conditioned and the fix is tight.
    All pointing one way, it is near-singular and sigma goes to infinity, which
    is the estimator saying "this is not determined" instead of guessing.

    sigma^2 = (weighted residual / dof) * trace((JᵀWJ)^-1), dof = n - 2.
    """
    n = len(meas)
    if n < 3:
        return math.inf
    a00 = a01 = a11 = 0.0
    wsum = 0.0
    for sx, sy, _d, w in meas:
        wsum += w
        dx, dy = x - sx, y - sy
        r = math.hypot(dx, dy)
        if r < 1e-6:
            continue
        jx, jy = dx / r, dy / r
        a00 += w * jx * jx
        a01 += w * jx * jy
        a11 += w * jy * jy
    det = a00 * a11 - a01 * a01
    if not math.isfinite(det) or det <= 1e-12:
        return math.inf                      # geometry does not determine a point
    trace_inv = (a00 + a11) / det            # trace of the 2x2 inverse
    dof = max(1, n - 2)
    resid = sum(w * (math.hypot(x - sx, y - sy) - d) ** 2 for sx, sy, d, w in meas)
    # Variance of unit weight, floored at the ranging noise we know we have.
    # Carrying the same weighting convention as `resid` keeps the two
    # comparable — the floor is what one _RANGE_SIGMA_M-sized error per range
    # would contribute. Without it a perfect fit reports perfect certainty and
    # the geometry term never gets to speak.
    var = max(resid / dof, (_RANGE_SIGMA_M ** 2) * (wsum / n))
    sigma_sq = var * trace_inv
    if not math.isfinite(sigma_sq) or sigma_sq < 0:
        return math.inf
    return math.sqrt(sigma_sq)


def _wls_refine(
    x0: float, y0: float, meas: list[tuple[float, float, float]], iters: int = 3
) -> tuple[float, float]:
    """Refine a position estimate via weighted-least-squares multilateration.

    meas: [(scanner_x, scanner_y, estimated_distance_m, weight)].  Runs
    Gauss-Newton iterations minimizing Σ wᵢ(‖x−pᵢ‖ − dᵢ)², with the weights
    supplied by _range_weight so a poorly-determined horizontal range cannot
    dominate.  Seeded at (x0, y0), typically the IDW centroid — unlike the
    centroid, the solution CAN sit between or outside the receivers.

    Damped (max 5 m movement per iteration) and conservative: on singular
    geometry (collinear receivers), non-finite results, or a refinement that
    fits the ranges WORSE than the seed did, returns the seed.
    """
    def _cost(px: float, py: float) -> float:
        return sum(
            w * (math.hypot(px - sx, py - sy) - d) ** 2 for sx, sy, d, w in meas
        )

    x, y = x0, y0
    for _ in range(iters):
        a11 = a12 = a22 = b1 = b2 = 0.0
        for sx, sy, d, w in meas:
            dx = x - sx
            dy = y - sy
            r = math.hypot(dx, dy)
            if r < 1e-6:
                continue
            ux = dx / r
            uy = dy / r
            resid = r - d
            a11 += w * ux * ux
            a12 += w * ux * uy
            a22 += w * uy * uy
            b1 += w * ux * resid
            b2 += w * uy * resid
        det = a11 * a22 - a12 * a12
        if abs(det) < 1e-9:
            break
        step_x = (a22 * b1 - a12 * b2) / det
        step_y = (a11 * b2 - a12 * b1) / det
        mag = math.hypot(step_x, step_y)
        if mag > 5.0:
            step_x *= 5.0 / mag
            step_y *= 5.0 / mag
        x -= step_x
        y -= step_y
        if mag < 0.05:
            break
    if not (math.isfinite(x) and math.isfinite(y)):
        return x0, y0
    # Gauss-Newton takes the full step regardless of whether it helps.  On
    # mutually inconsistent ranges — the normal state of BLE RSSI — that can
    # walk the estimate away from the seed while fitting the data no better.
    if _cost(x, y) > _cost(x0, y0):
        return x0, y0
    return x, y


def room_from_geometry(geometry: dict, x_m: float, y_m: float, floor_id: str) -> str:
    """The room a metre-space point falls in, from a room -> geometry mapping
    (ModelStore.room_geometry_m(), or a copy of it taken on the event loop
    for a run in the executor, as heldout does)."""
    for room, geo in (geometry or {}).items():
        if not isinstance(geo, dict):
            continue
        if geo.get("floor_id") != floor_id:
            continue
        gtype = geo.get("type", "")
        if gtype == "poly":
            pts = geo.get("points_m") or []
            if len(pts) < 3:
                continue
            # Ray-casting point-in-polygon
            inside = False
            n = len(pts)
            j = n - 1
            for i in range(n):
                xi, yi = float(pts[i][0]), float(pts[i][1])
                xj, yj = float(pts[j][0]), float(pts[j][1])
                if ((yi > y_m) != (yj > y_m)) and (x_m < (xj - xi) * (y_m - yi) / (yj - yi) + xi):
                    inside = not inside
                j = i
            if inside:
                return str(room)
        elif gtype == "circle":
            cx = float(geo.get("cx_m", 0))
            cy = float(geo.get("cy_m", 0))
            r = float(geo.get("r_m", 0))
            if (x_m - cx) ** 2 + (y_m - cy) ** 2 <= r ** 2:
                return str(room)
    return ""
