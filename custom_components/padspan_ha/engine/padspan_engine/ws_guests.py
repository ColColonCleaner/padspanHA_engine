# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The guest tags' commands of the engine's side (guest_tags.py): the engine's part of the legacy module
`ws_guests.py`.

- guest_tag_mark / guest_tag_unmark / guest_session_start / _update / _end /
  _forget: refused while settings.guest_tags_enabled is off.

Each handler is the body of the legacy websocket handler of the same command (commands.py). The legacy file keeps
what the bridge needs: each command's schema and access rule.

- guests_get / guests_here: the bodies of the two legacy reads that the topic `guests` replaces (topics.py). The
  legacy handlers call them until Phase 3 removes the reads.
"""
from __future__ import annotations

import time
from typing import Any

from .command_registry import CommandError, command, field_of
from .const import DATA_DEVICE_REGISTRY, DOMAIN
from .context import Engine
from .guest_tags import (async_get_store, enabled, fire, retention_days, session_out, store_if_loaded, tag_state,
                         valid_quiet)
from .quiet_errors import note as _quiet_error
from .ws_common import enhanced_security_on

OFF_CODE = "guest_tags_off"
OFF_MESSAGE = "Guest tags are off. Turn them on in Settings → Tracking → Guest tags."
_TAG_KINDS = ("ibeacon", "private_ble", "findmy", "ble", "entity")


def _bump(engine: Engine, name: str) -> None:
    try:
        from .report import bump  # noqa: PLC0415
        bump(engine, name)
    except Exception:  # noqa: BLE001
        _quiet_error("ws_guests:bump")
        pass


async def _objects(engine: Engine) -> list[dict]:
    try:
        from .snapshot_builder import _live_snapshot  # noqa: PLC0415
        snap = await _live_snapshot(engine)
        return [o for o in ((snap.get("objects") or {}).get("list") or []) if isinstance(o, dict)]
    except Exception:  # noqa: BLE001
        _quiet_error("ws_guests:objects")
        return []


def _kind_of(o: dict) -> str:
    if o.get("findmy") or str(o.get("key") or "").startswith("findmy:"):
        return "findmy"
    k = str(o.get("kind") or "ble")
    return k if k in _TAG_KINDS else "ble"


async def guests_get(engine: Engine) -> dict[str, Any]:
    """The guest tags, the stays (running and kept), and the labelled devices
    that could become a guest tag."""
    on = enabled(engine)
    out: dict[str, Any] = {"enabled": on, "retention_days": retention_days(engine), "tags": [], "sessions": [],
                           "candidates": []}
    if not on:
        return out
    st = await async_get_store(engine)
    now = time.time()
    objs = await _objects(engine)
    by_key = {str(o.get("key") or ""): o for o in objs}
    from .presence_rules import away_timeout_s, is_away  # noqa: PLC0415
    _away = away_timeout_s(engine)
    present = {k for k, o in by_key.items() if not is_away(o, _away)}
    for pid, tag in st.tags().items():
        is_here, room, _keys = tag_state(tag, by_key, present)
        act = st.active_for(pid)
        out["tags"].append({**tag, "present": is_here, "room": room, "session": act.get("id") if act else None,
                            "guest": act.get("name") if act else None})
    for s in sorted(st.sessions().values(), key=lambda s: -(s.get("start") or 0)):
        out["sessions"].append(session_out(s, st.tags().get(s.get("pid")), now))
    marked = {k for t in st.tags().values() for k in (t.get("keys") or [])}
    seen_labels = set()
    for o in objs:
        lbl = str(o.get("user_label") or "").strip()
        k = str(o.get("key") or "")
        if not lbl or k in marked or lbl.lower() in seen_labels or o.get("kind") == "entity":
            continue
        seen_labels.add(lbl.lower())
        out["candidates"].append({"key": k, "label": lbl, "kind": _kind_of(o), "room": o.get("room"),
                                  "age_s": o.get("age_s")})
    return out


def guests_here(engine: Engine, administrator: bool) -> dict[str, Any]:
    """The visitors in the house now, for the Atlas's corner list: {enabled, here: [{name, room}]}, each stay running
    now whose tag is here (its live present), by name, with
    the room it was last placed in (null: here, room not known yet). Guests off: enabled false, nobody. Reads only
    what the stays hold (guest_tags.async_poll keeps their live), so a screen may ask every few seconds; never creates
    the store. With Enhanced security on, names go only to an administrator (guests_get is gated for them); anyone
    else gets nobody, never a refusal, so a screen polling it shows no "admin only" message. `administrator` says
    whether the reader is one: the bridge knows the user, and a stream carries the role."""
    out: dict[str, Any] = {"enabled": enabled(engine), "here": []}
    st = store_if_loaded(engine) if out["enabled"] else None
    if st is None or (enhanced_security_on(engine) and administrator is not True):
        return out
    for s in st.active():
        live = s.get("live") or {}
        if live.get("present"):
            room = live.get("room")
            out["here"].append({"name": str(s.get("name") or ""), "room": room if isinstance(room, str) and room else None})
    out["here"].sort(key=lambda v: v["name"].lower())
    return out


async def _on_or_refuse(engine: Engine) -> Any:
    """The guests' store, or the refusal that the legacy handler sent while the guest tags are off."""
    if not enabled(engine):
        raise CommandError(OFF_CODE, OFF_MESSAGE)
    return await async_get_store(engine)


def _end_at(data: dict[str, Any]) -> float | None:
    """The planned end of a stay as the bridge's schema gives it: a finite number, or null for no end."""
    if data.get("end_at") is None:
        return None
    return field_of(data, "end_at", (int, float))


@command("padspan_ha/guest_tag_mark")
async def guest_tag_mark(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Make a labelled device a guest tag. Its label stays the tag's."""
    st = await _on_or_refuse(engine)
    key = str(field_of(data, "key")).strip()
    obj = next((o for o in await _objects(engine) if str(o.get("key") or "") == key), None)
    if not obj or not str(obj.get("user_label") or "").strip():
        raise CommandError("not_labelled", "Give the tag a name first (Devices → Rename), then use it as a guest tag.")
    reg = engine.data.get(DOMAIN, {}).get(DATA_DEVICE_REGISTRY)
    pid = obj.get("padspan_id") or ""
    if reg is not None:
        try:
            pid = reg.resolve_or_create(key, kind="ibeacon" if key.startswith("ibeacon:") else "mac", persist=True) or pid
        except Exception:  # noqa: BLE001
            _quiet_error("ws_guests:guest_tag_mark")
            pass
    if not pid:
        raise CommandError("no_identity", "PadSpan has no steady identity for this device yet.")
    keys = [key, obj.get("address"), obj.get("canonical_id"), *(obj.get("all_addresses") or [])[:8]]
    tag = st.mark(pid, str(obj["user_label"]).strip(), [k for k in keys if k], _kind_of(obj), time.time())
    _bump(engine, "guest_tag_marked")
    return {"tag": tag}


@command("padspan_ha/guest_tag_unmark")
async def guest_tag_unmark(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    st = await _on_or_refuse(engine)
    try:
        found = st.unmark(field_of(data, "pid"))
    except ValueError as err:
        raise CommandError("busy", str(err)) from err
    return {"removed": found}


def _opts_of(msg: dict) -> dict:
    return {k: msg[k] for k in ("off_limits", "notify_arrive", "notify_leave", "notify_target", "quiet", "counts_home") if k in msg}


@command("padspan_ha/guest_session_start")
async def guest_session_start(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Lend a guest tag: who, until when, and how the stay is watched."""
    st = await _on_or_refuse(engine)
    if "quiet" in data and not valid_quiet(data["quiet"]):
        raise CommandError("invalid_format", "Quiet hours are HH:MM-HH:MM.")
    now = time.time()
    end_at = _end_at(data)
    if end_at and not (now < end_at <= now + 366 * 86400):
        raise CommandError("invalid_format", "The end must be in the next year.")
    try:
        s = st.start(field_of(data, "pid"), field_of(data, "name"), now, end_at, _opts_of(data))
    except ValueError as err:
        raise CommandError("refused", str(err)) from err
    await st.async_save_now()
    _bump(engine, "guest_session_started")
    fire(engine, "started", s, st.tags().get(s["pid"]))
    return {"session": session_out(s, st.tags().get(s["pid"]), now)}


@command("padspan_ha/guest_session_update")
async def guest_session_update(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    st = await _on_or_refuse(engine)
    if "quiet" in data and not valid_quiet(data["quiet"]):
        raise CommandError("invalid_format", "Quiet hours are HH:MM-HH:MM.")
    fields: dict[str, Any] = {}
    if "name" in data:
        fields["name"] = data["name"]
    now = time.time()
    if "end_at" in data:
        # No further ahead than a stay can be started with (an end already
        # past ends the stay, as it always has).
        end_at = _end_at(data)
        if end_at and end_at > now + 366 * 86400:
            raise CommandError("invalid_format", "The end must be in the next year.")
        fields["end_planned"] = end_at
    opts = _opts_of(data)
    if opts:
        fields["opts"] = opts
    try:
        s = st.update(field_of(data, "session"), now, **fields)
    except ValueError as err:
        raise CommandError("refused", str(err)) from err
    return {"session": session_out(s, st.tags().get(s["pid"]), now)}


@command("padspan_ha/guest_session_end")
async def guest_session_end(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """The tag is back: the stay ends, its report is kept."""
    st = await _on_or_refuse(engine)
    now = time.time()
    try:
        s = st.end(field_of(data, "session"), now, "manual")
    except ValueError as err:
        raise CommandError("refused", str(err)) from err
    await st.async_save_now()
    _bump(engine, "guest_session_ended")
    fire(engine, "ended", s, st.tags().get(s["pid"]), {"how": "manual"})
    return {"session": session_out(s, st.tags().get(s["pid"]), now)}


@command("padspan_ha/guest_session_forget")
async def guest_session_forget(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Delete a finished stay now, name and report."""
    st = store_if_loaded(engine) or await _on_or_refuse(engine)
    try:
        found = st.forget(field_of(data, "session"))
    except ValueError as err:
        raise CommandError("refused", str(err)) from err
    await st.async_save_now()
    return {"forgotten": found}
