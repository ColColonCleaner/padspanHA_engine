# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The radio model's remake itself: every kind judged by the one test (fabric_judge.py), and the chosen kind's
numbers made. fabric_refresh.py decides when; fabric_process.py runs this in a child process (fabric_worker.py).

Imports no part of Home Assistant, so that child loads only this and the modules it reads. In an executor thread the
remake held Python's interpreter lock for about 5 minutes on the house's NAS, Home Assistant stopped answering, and its
Supervisor's watchdog restarted it, which started the remake again (Projects T0389 A186).
"""

from __future__ import annotations

from typing import Any

from . import fabric_judge as fj
from . import pin_tune as pt
from . import radio_model as rm
from .heldout import SpatialSite

VISITS_KINDS = ("visits", "visits_robot")


def work(points: list[dict], site: Any, geometry: dict, readings: list[dict], excluded: frozenset[str], current: str,
         learn: bool = False, floors: bool = False) -> dict:
    """Judged and made, off the event loop, on copies only. learn: adaptive learning on, so "pins" is judged too; off,
    a house that used it goes back to the others as if it used the settings' numbers. floors: what to weigh a floor by
    as well (floor_choice.judge, on the kind chosen here)."""
    kinds = fj.KINDS if learn else fj.BASE_KINDS
    current = current if current in kinds else "default"
    res = fj.judge(points, site, fj.rooms(geometry), readings=readings, excluded=excluded, kinds=kinds)
    kind, why = fj.choose(res, current)
    out: dict[str, Any] = {"kind": kind, "why": why, "by": fj.deciding(res),
                           "scores": {s: v.get(kind) for s, v in res.items()}, "before": {s: v.get(current) for s, v in res.items()}}
    if kind in VISITS_KINDS and why != "too_few":
        vs = [v for v in rm.visits(points, excluded) if kind == "visits_robot" or not v["robot"]]
        tm = rm.terms(vs, site)
        model = rm.solve(rm.cells(vs, tm), site)
        out.update(visits=len(vs), rx={s: [*v, rm.r_squared(vs, tm, model, s)] for s, v in model["rx"].items()},
                   level=model["level"], house=model["house"])
    elif kind == "pins" and why != "too_few":
        pins = pt.pin_visits(rm.visits(points, excluded))
        tuned = pt.tune(site, pins)
        heard = {s: sum(1 for v in pins if s in v["rx"]) for s in site.positions}
        model = {"rx": {s: (*tuned.get(s, (0.0, site.n_exp)), heard[s]) for s in site.positions}, "level": {},
                 "house": site.ref}
        tm = rm.terms(pins, site)
        out.update(visits=len(pins), rx={s: [round(v[0], 1), v[1], v[2], rm.r_squared(pins, tm, model, s)]
                                         for s, v in model["rx"].items()}, level={}, house=site.ref)
    if floors:
        # Imported here: floor_choice reaches Home Assistant through calibration_store, and the worker stays free of it
        # while the floors step is off.
        from . import floor_choice as fc
        out["floors"] = fc.judge(points, site, geometry, kind=kind, readings=readings, excluded=excluded)
    return out


# ── The site as JSON, for the child process ─────────────────────────────────

_INIT = ("positions", "fit_sources", "ref", "n_exp", "stack_idx", "abs_z", "floor_bases", "dev_h", "barriers",
         "max_range_m", "kind")


def site_to_dict(site: SpatialSite) -> dict[str, Any]:
    """Every field of the site, as JSON takes it: sets as sorted lists, tuples as lists."""
    out: dict[str, Any] = {}
    for k, v in vars(site).items():
        out[k] = sorted(v) if isinstance(v, (set, frozenset)) else v
    return out


def site_from_dict(d: dict[str, Any]) -> SpatialSite:
    """The site site_to_dict wrote, with its places and its walls' points as tuples again."""
    site = SpatialSite(
        positions={s: tuple(p) if isinstance(p, list) else p for s, p in (d.get("positions") or {}).items()},
        fit_sources=set(d.get("fit_sources") or ()), ref=d["ref"], n_exp=d["n_exp"],
        stack_idx=d.get("stack_idx") or {}, abs_z=d.get("abs_z") or {}, floor_bases=d.get("floor_bases") or {},
        dev_h=d.get("dev_h", 1.0),
        barriers=[{**b, "points": [tuple(p) for p in b.get("points") or ()]} for b in d.get("barriers") or ()],
        max_range_m=d.get("max_range_m", 30.0), kind=d.get("kind", "lines"))
    for k, v in d.items():
        if k not in _INIT:
            setattr(site, k, v)
    return site
