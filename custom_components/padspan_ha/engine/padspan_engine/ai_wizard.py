# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The record of the room drawing helper, the setting `ai_map_wizard` (CONVERSION_PLAN.md, section 4).

The legacy module `ai_wizard.py` offers the helper and talks to Home Assistant's areas, so it stays with the bridge.
The helper's record is a setting of the engine. An engine command writes it: the command that puts each receiver into
its room keeps what it placed there, for its Undo. So the rules of the record are here: what the record may hold
(`clean_wizard`), what one act of a person changes in it (`mark`), and the write (`async_mark`). The legacy file
imports each one from here, so both sides read one definition.
"""
from __future__ import annotations

import re
import time
from datetime import date
from typing import Any

from .const import DATA_SETTINGS, DOMAIN
from .context import Engine
from .report import AI_WIZARD_STEPS
from .quiet_errors import note as _quiet_error


# The pull surfaces' trigger (owner, 2026-11-12): no day count; Setup and the Mapping wizard offer the helper once the
# person has opened the Scale or Rooms step and left it unfinished (settings.ai_map_wizard.struggled, set by mark()),
# or has used the helper already. The push surfaces keep OFFER_AFTER_DAYS.
SETUP_STEPS_WATCHED: tuple[str, ...] = ("scale", "rooms")


WIZARD_STEPS: tuple[str, ...] = AI_WIZARD_STEPS       # one list: the report's words (telemetry.AI_WIZARD_EVENTS)


_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def clean_wizard(raw: dict) -> dict[str, Any]:
    """settings.ai_map_wizard as stored: the keys design A.3 names, nothing else."""
    out: dict[str, Any] = {}
    for k in ("dismissed", "undone", "offered", "struggled"):
        if raw.get(k) is True:
            out[k] = True
    ok = raw.get("scale_ok")                       # plans whose scale the person said is right (mark "scale_ok")
    if isinstance(ok, list):
        ok = [str(m)[:64] for m in ok if isinstance(m, str) and m][-20:]
        if ok:
            out["scale_ok"] = ok
    resc = raw.get("rescale")                      # plan -> its rooms session, while "Check the scale" waits for the new measurement
    if isinstance(resc, dict):
        resc = {str(k)[:64]: str(v)[:64] for k, v in list(resc.items())[-10:] if isinstance(k, str) and isinstance(v, str) and k and v}
        if resc:
            out["rescale"] = resc
    rp = raw.get("receivers_placed")              # "Put my receivers in their rooms": its LAST press that placed any (source -> [x_m, y_m, z_m, floor_id]), for its Undo; 1000: no house has that many receivers
    if isinstance(rp, dict):
        rp = {str(k)[:80]: [float(v[0]), float(v[1]), float(v[2]), str(v[3])[:64]] for k, v in list(rp.items())[:1000]
              if isinstance(k, str) and isinstance(v, list) and len(v) == 4 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v[:3])}
        if rp:
            out["receivers_placed"] = rp
    seen = raw.get("seen")                         # Setup step -> the page load that first showed it (mark "step_seen")
    if isinstance(seen, dict):
        seen = {k: str(v)[:64] for k, v in seen.items() if k in SETUP_STEPS_WATCHED and isinstance(v, str)}
        if seen:
            out["seen"] = seen
    for k in ("snooze_until", "snoozes"):
        v = raw.get(k)
        # A count or a time, finite and below 2**53: a number past 64 bits kept
        # in the settings would stop them ever being saved again.
        if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < 2 ** 53:
            out[k] = int(v) if k == "snoozes" else float(v)
    if isinstance(raw.get("finished_day"), str) and _DAY.fullmatch(raw["finished_day"]):
        out["finished_day"] = raw["finished_day"]
    st = raw.get("started")
    if isinstance(st, dict):
        out["started"] = {"at": st["at"] if st.get("at") in WIZARD_STEPS else "intro",
                          **{k: str(st[k])[:64] for k in ("map_id", "floor_id", "scale_session", "rooms_session") if isinstance(st.get(k), str)}}
    return out


# ── piece 2: Not now, Don't ask again, where it was left (design A.3) ────────
SNOOZE_DAYS: tuple[int, int] = (7, 30)          # the first Not now, then every one after


def mark(w: dict, what: str, now: float, today: date, step: str | None = None, **ids: Any) -> dict[str, Any]:
    """settings.ai_map_wizard after one thing the person did. Pure. step_seen (Setup's Scale or Rooms step shown, with
    the page load's id): seen again on another page load, the person left it unfinished and came back (struggled);
    step_left (Setup shown again after opening that step from it, in the same page load): struggled."""
    w = clean_wizard(w)
    if what == "step_seen" and step in SETUP_STEPS_WATCHED:
        seen, page = dict(w.get("seen") or {}), str(ids.get("page") or "")[:64]
        if step in seen and seen[step] != page:
            w["struggled"] = True
        seen.setdefault(step, page)
        w["seen"] = seen
    elif what == "step_left" and step in SETUP_STEPS_WATCHED:
        w["struggled"] = True
    elif what == "scale_ok" and isinstance(ids.get("map_id"), str) and ids["map_id"]:
        w["scale_ok"] = [m for m in w.get("scale_ok") or [] if m != ids["map_id"]] + [ids["map_id"]]
    elif what == "rescale" and ids.get("map_id") and ids.get("rooms_session"):
        w["rescale"] = {**{k: v for k, v in (w.get("rescale") or {}).items() if k != ids["map_id"]}, ids["map_id"]: ids["rooms_session"]}
    elif what == "rescale_done" and ids.get("map_id"):
        w["rescale"] = {k: v for k, v in (w.get("rescale") or {}).items() if k != ids["map_id"]}
    elif what == "receivers_placed":
        w["receivers_placed"] = dict(ids.get("placed") or {})
    elif what in ("offered", "opened"):
        w["offered"] = True
        if what == "opened" and "started" not in w:
            w["started"] = {"at": "intro"}
    elif what == "step":
        old = w.get("started") or {}
        if ids.get("map_id") and old.get("map_id") and ids["map_id"] != old["map_id"]:
            old = {}                                   # another plan: the last plan's readings aren't its own
        w["started"] = {**old, "at": step if step in WIZARD_STEPS else "intro",
                        **{k: v for k, v in ids.items() if isinstance(v, str) and v}}
    elif what == "snoozed":
        n = int(w.get("snoozes") or 0) + 1
        w.update(snoozes=n, snooze_until=now + SNOOZE_DAYS[min(n, 2) - 1] * 86400)
    elif what == "dismissed":
        w["dismissed"] = True
    elif what == "finished":
        w["finished_day"] = today.isoformat()
        w.pop("undone", None)
    elif what == "undone":
        w["undone"] = True
    return clean_wizard(w)


async def async_mark(engine: Engine, what: str, **kw: Any) -> dict[str, Any]:
    """mark() written to the settings store; the stored value."""
    st = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    if st is None:
        return {}
    now = time.time()
    w = mark(st.data.get("ai_map_wizard") or {}, what, now, date.fromtimestamp(now), **kw)
    await st.async_set(ai_map_wizard=w)
    return w


def ha_areas(engine: Engine) -> list[dict[str, Any]]:
    """Home Assistant's areas: [{id, name, floor_id}]; none when the registry can't be read."""
    try:
        from .ha_views import area_registry  # noqa: PLC0415
        areas = list(area_registry.async_get(engine).async_list_areas())
    except Exception:  # noqa: BLE001
        _quiet_error("ai_wizard:ha_areas")
        return []
    return [{"id": str(getattr(a, "id", "") or ""), "name": str(a.name), "floor_id": getattr(a, "floor_id", None)} for a in areas if getattr(a, "name", None)]
