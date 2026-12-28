# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The message of one poll's result for the bridge (contract/messages.py, Poll).

In the legacy build the solver ran inside Home Assistant. Its entities read the
solver's result and its values `radio_names`, `last_object_counts` and
`last_update_success`, and they called its methods `room_reason` and
`held_room`. The features at a poll's end read `poll_end`. In the engine the
bridge holds those readers, so the engine sends each value in one message
after each poll (CONVERSION_PLAN.md, section 7).

`build` reads the solver's public values and its two methods, and it changes
nothing of the solver. It takes the feed's list `unfollowed` into the message
and empties the list in place, because the feed's subscription records hold
that list object. The process puts the addresses back when the message did not
go.
"""
from __future__ import annotations

from typing import Any

from .contract import messages
from .quiet_errors import note as _quiet_error

# The engine's setting of the display hold of a room through a short gap (settings_store.py).
HOLD_SETTING = "hold_last_room_s"


def _hold_s(settings: dict[str, Any] | None) -> float:
    """The hold in seconds, or 0 when the setting is off or holds no number, as the legacy entity read it."""
    try:
        return float((settings or {}).get(HOLD_SETTING) or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _candidates(entries: Any) -> dict[str, str]:
    """Each key's candidate room. A key whose entry holds no room, or a room that is no text, is left out."""
    rooms: dict[str, str] = {}
    for key, entry in (entries or {}).items():
        room = entry.get("candidate") if isinstance(entry, dict) else None
        if isinstance(room, str) and room:
            rooms[key] = room
    return rooms


def _reasons(solver: Any, result: dict[str, Any], hold_s: float) -> dict[str, dict[str, Any]]:
    """Why each object with a `user_label` is in its room, by the rule of the legacy entity's attribute.

    Only an object with a `user_label` has an entity. `room_held` is the solver's held room for an object with no
    room while the hold is on, and false in each other case. The bridge adds the top room scores from the result.
    A fault of `room_reason` or of `held_room` for one object is counted, and it costs that object's value alone, as
    each legacy entity caught the fault of its own object.
    """
    reasons: dict[str, dict[str, Any]] = {}
    for key, obj in result.items():
        if not isinstance(obj, dict) or not obj.get("user_label"):
            continue
        reason: dict[str, Any] = {}
        try:
            reason.update(solver.room_reason(key))
        except Exception:  # noqa: BLE001
            _quiet_error("poll_message:room_reason")
        held = False
        try:
            if hold_s > 0 and not obj.get("room"):
                held = bool(solver.held_room(key, hold_s))
        except Exception:  # noqa: BLE001
            _quiet_error("poll_message:room_held")
        reason["room_held"] = held
        reasons[key] = reason
    return reasons


def build(solver: Any, feed: Any, settings: dict[str, Any] | None, number: int) -> messages.Poll:
    """The Poll message of the solver's last poll. `feed` is the Bluetooth feed or None, `settings` the data of the
    engine's settings store, and `number` the count of the polls that the process ran, this one included."""
    ok = bool(solver.last_update_success)
    interval = solver.update_interval
    interval_s = interval.total_seconds() if interval else 5.0
    radio_names = dict(solver.radio_names or {})
    unfollowed = list(feed.unfollowed) if feed is not None else []
    if not ok:
        message = messages.Poll(number=number, ok=False, interval_s=interval_s, radio_names=radio_names, unfollowed=unfollowed)
    else:
        data = solver.data
        result = data if isinstance(data, dict) else None
        poll_end = getattr(solver, "poll_end", None) or {}
        message = messages.Poll(
            number=number, ok=True, interval_s=interval_s, result=result,
            present=list(poll_end.get("present") or []),
            candidates=_candidates(poll_end.get("candidates")),
            receiver_rooms=list(poll_end.get("receiver_rooms") or []),
            counts=dict(solver.last_object_counts or {}),
            radio_names=radio_names,
            reasons=_reasons(solver, result, _hold_s(settings)) if result is not None else {},
            unfollowed=unfollowed)
    # The list empties last, so a fault above leaves each address in it.
    if unfollowed:
        del feed.unfollowed[:len(unfollowed)]
    return message
