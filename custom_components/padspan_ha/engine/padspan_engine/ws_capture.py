# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The signal capture's commands of the engine's side: the engine's part of the legacy module `ws_capture.py`.

Each handler is the body of the legacy websocket handler of the same command (commands.py). The legacy file keeps
what the bridge needs: each command's schema and access rule, the two reads that the topic `capture` replaces
(`capture_status` and `capture_list`), and the actions `padspan_ha.capture_start`, `capture_stop` and
`capture_mark`, which call `async_start_capture` here.
"""

from __future__ import annotations

import logging
from typing import Any

from .command_registry import CommandError, command, field_of
from .const import DATA_CAPTURE, DATA_MODEL, DATA_SETTINGS, DOMAIN, NOT_LOADED_MESSAGE
from .context import Engine

_LOGGER = logging.getLogger(__name__)


def _capture_store(engine: Engine):
    return engine.data.get(DOMAIN, {}).get(DATA_CAPTURE)


def _settings(engine: Engine) -> dict[str, Any]:
    """The settings that the capture reads: `rssi_capture_enabled`, `followed_addrs` and `room_change_delay_s`, each
    a key of the engine's settings store. The legacy read `ws_common._get_settings` gave each of these keys as the
    store held it. With no store, it gave no value for any of them, and so does this read."""
    st = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    data = getattr(st, "data", None) if st is not None else None
    return dict(data) if isinstance(data, dict) else {}


class CaptureError(Exception):
    """A capture request refused: `code` for the websocket's error, the message for a person."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


async def async_start_capture(engine: Engine, *, minutes: int = 5, label: str = "",
                              keys: list[str] | None = None, ground_truth: str = "",
                              include_calibration: bool = False) -> dict[str, Any]:
    """Open a recording session against the live coordinator state: the panel's Record (ws_capture_start) and the
    padspan_ha.capture_start action both start a session here (T0389). Raises CaptureError when it cannot."""
    from .capture_store import build_header

    cap = _capture_store(engine)
    if not cap:
        raise CaptureError("no_capture", NOT_LOADED_MESSAGE)
    if _settings(engine).get("rssi_capture_enabled") is not True:
        raise CaptureError("not_enabled", "Enable RSSI Vector Capture in Settings → Features")
    # "presence_coordinator", NOT DATA_COORDINATOR — those are two different
    # objects. DATA_COORDINATOR is the PadSpanCoordinator that drives the
    # snapshot; the positioning state a capture records (Kalman filters, votes,
    # scanner geometry) lives on the PresenceCoordinator, which is stored under
    # its own literal key. Everything else that needs it reads it this way too.
    coord = engine.data.get(DOMAIN, {}).get("presence_coordinator")
    if not coord:
        raise CaptureError("no_coordinator", NOT_LOADED_MESSAGE)
    if cap.recording:
        raise CaptureError("already_recording", "A capture session is already running")
    # The coordinator's poll IS the recorder's clock, so a session started
    # before the first poll records a header, an end line, and nothing else —
    # while reporting a healthy scanner count, because that comes from the
    # fabric rather than from anything having run. Measured after a restart:
    # a full minute of "recording" with zero frames and no error anywhere.
    # Refusing is the only answer that tells the truth.
    if getattr(coord, "data", None) is None:
        raise CaptureError(
            "not_polling",
            "Positioning has not completed its first poll yet — wait a few "
            "seconds after a restart and try again")

    # Scanner attribution comes from the fabric, which is where the coordinator
    # reads it from every poll — not from a fresh scan.  A session must be
    # pinned to what the pipeline is actually running on.  Any radio the fabric
    # does not know about yet is appended by the first frame's env line.
    model = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    s2a, s2f = model.get_scanner_mappings() if model else ({}, {})
    s2a, s2f = dict(s2a), dict(s2f)
    srcs = sorted(set(getattr(coord, "_scanner_positions", None) or {}) | set(s2a))
    rooms = set(model.room_geometry_m()) if model else set()

    # The vote window is derived, not stored — the coordinator recomputes it
    # every poll from room_change_delay_s against the live poll interval.  The
    # same derivation here keeps the header honest on frame zero; a mid-session
    # change to either input still surfaces as a per-frame vw/vt override.
    poll_s = coord.update_interval.total_seconds() if coord.update_interval else 5.0
    from .presence_rules import room_change_delay_s  # noqa: PLC0415
    delay_s = room_change_delay_s(_settings(engine))
    vote_window = max(1, round(delay_s / max(1.0, poll_s)))

    minutes = int(minutes or 5)
    hdr = build_header(
        engine, coord,
        label=label or "",
        poll_s=poll_s,
        vote_window=vote_window,
        vote_threshold=vote_window // 2 + 1,
        fabric_rooms=rooms,
        include_calibration=bool(include_calibration),
    )
    sid = cap.start_session(
        hdr,
        minutes=minutes,
        label=label or "",
        keys=[str(k) for k in (keys or [])],
        followed=set(_settings(engine).get("followed_addrs") or []),
        sources=srcs, source_to_area=s2a, source_to_floor=s2f,
    )
    if ground_truth:
        cap.mark_ground_truth(str(ground_truth))
    await cap.async_flush()   # the header hits disk before the first frame
    _LOGGER.info("Capture session %s started (%d min, %d sources)", sid, minutes, len(srcs))
    engine.bump("capture_started")
    return {"ok": True, "session_id": sid, "ends_ts": cap.status().get("ends_ts"),
            "minutes": minutes, "sources": len(srcs)}


@command("padspan_ha/capture_start")
async def capture_start(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Open a recording session against the live coordinator state."""
    try:
        res = await async_start_capture(
            engine, minutes=data.get("minutes") or 5, label=data.get("label") or "",
            keys=[str(k) for k in (data.get("keys") or [])], ground_truth=data.get("ground_truth") or "",
            include_calibration=bool(data.get("include_calibration")))
    except CaptureError as err:
        raise CommandError(err.code, str(err)) from err
    return res


@command("padspan_ha/capture_stop")
async def capture_stop(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Close the running session.  Idle is an answer, not an error."""
    cap = _capture_store(engine)
    if not cap or not cap.recording:
        return {"ok": False, "error": "Not recording"}
    sess = await cap.async_stop("manual")
    return {
        "ok": True, "session_id": sess.get("id"), "frames": sess.get("frames"),
        "bytes": sess.get("bytes"), "stop_reason": sess.get("stop_reason"),
    }


@command("padspan_ha/capture_mark")
async def capture_mark(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Stamp ground truth: the operator asserting where a device really is.

    x_m/y_m are optional (gap #13, best-in-class roadmap) — a precise
    position alongside the room, so a later replay can score metre error and
    not just room accuracy.
    """
    cap = _capture_store(engine)
    if not cap or not cap.recording:
        return {"ok": False, "error": "Not recording"}
    room = field_of(data, "room")
    cap.mark_ground_truth(str(room), [str(k) for k in (data.get("keys") or [])],
                          x_m=data.get("x_m"), y_m=data.get("y_m"))
    return {"ok": True, "room": str(room)}


@command("padspan_ha/capture_get")
async def capture_get(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """One page of a session file — the export transport.

    Byte-capped as well as line-capped, so one response stays ~1.5 MB whatever
    `limit` asks for.  The 19.5 MB live_snapshot that took a browser down is
    why every bulk read in this file carries a hard response cap.
    """
    cap = _capture_store(engine)
    page = await cap.async_read_lines(
        str(field_of(data, "session_id")), int(data.get("offset") or 0),
        int(data.get("limit") or 2000)) if cap else None
    if page is None:
        raise CommandError("not_found", "No such capture session")
    return page


@command("padspan_ha/capture_delete")
async def capture_delete(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Remove one recorded session file by id. Silently reports removed=False
    for an unknown id rather than erroring — the UI list can go stale by one
    entry (another tab deleted it first) without that being a real failure."""
    cap = _capture_store(engine)
    removed = await cap.async_delete(str(field_of(data, "session_id"))) if cap else False
    return {"ok": True, "removed": removed}


@command("padspan_ha/capture_replay")
async def capture_replay(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Replay a finished capture through the room-smoothing pipeline and
    score it (gap #13, best-in-class roadmap: "ground-truth capture walks
    with accuracy scoring and settings A/B replay").

    Runs against an ISOLATED PresenceCoordinator built fresh from the
    capture's own recorded header (capture_replay.build_coordinator) —
    never the live coordinator — so triggering this from the UI can never
    disturb a running install's own filter/vote state.

    An optional `settings` dict overlays the recorded header's own settings
    for a SECOND replay pass ("variant"), returned alongside the untouched
    "baseline" — the A/B. Only settings _smooth_room itself reads (kalman_q/
    r, room_change_delay_s, ...) move the variant's room accuracy; metre
    accuracy is unaffected by either pass — see capture_replay's module
    docstring for why position is not re-solved here.
    """
    from .capture_replay import load_capture, replay, score_replay

    cap = _capture_store(engine)
    session_id = str(field_of(data, "session_id"))
    meta = cap._meta(session_id) if cap else None
    if not cap or not meta:
        raise CommandError("not_found", "No such capture session")
    if meta.get("open"):
        raise CommandError("still_recording",
                           "Stop the session before replaying it")

    try:
        header, frames = await engine.async_add_executor_job(
            load_capture, cap._path(session_id))
    except (OSError, ValueError) as err:
        raise CommandError("load_failed", str(err)) from err
    if not frames:
        raise CommandError("empty", "This session recorded no frames")

    result: dict[str, Any] = {"ok": True, "baseline": score_replay(replay(header, frames))}

    overrides = data.get("settings")
    if overrides:
        ab_header = dict(header)
        ab_header["set"] = {**dict(header.get("set") or {}), **dict(overrides)}
        result["variant"] = score_replay(replay(ab_header, frames))
        result["variant_settings"] = ab_header["set"]

    return result
