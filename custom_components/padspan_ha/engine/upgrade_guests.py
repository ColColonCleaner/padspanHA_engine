# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the stays of guests are upgraded (docs/07_UPGRADE.md, 7.9). A note never has a guest's name, because the upgrade's
list can exist longer than the stay."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .upgrade_readers import as_dict, as_list, as_number, dict_of, minutes_between, seconds_ms
from .upgrade_rules import IN_HOME_ASSISTANT, recipient
from .upgrade_run import Run

STORE = "padspan_ha.guests"
END_REASONS = {"manual": "user", "scheduled": "planned_end", "stale": "not_heard"}
# A guest was this long in a room that is off limits before the old version sent its notification.
OFF_LIMITS_MS = 30_000


def create(run: Run) -> None:
    store = run.stores.data("guests")
    for key, stored in as_dict(store, "sessions").items():
        stay = dict_of(stored)
        start_ms, name = seconds_ms(stay.get("start")), str(stay.get("name") or "").strip()
        device_id = _tag(run, str(stay.get("pid") or ""), as_dict(store, "tags"))
        if start_ms is None or not name:
            run.notes.add(STORE, "guest_stay", "guest_stay_not_readable", key)
            continue
        end_ms, end_reason = _end(run, key, stay, start_ms, device_id)
        _add_stay(run, key, stay, device_id, name=name, start_ms=start_ms, end_ms=end_ms, end_reason=end_reason)


def _tag(run: Run, registry_id: str, tags: Mapping[str, Any]) -> int | None:
    """The device of a guest tag, by its id in the old device store or by one of its other keys."""
    tag = as_dict(tags, registry_id)
    keys = (registry_id, tag.get("key"), *as_list(tag, "keys"))
    return next((found for key in keys if (found := run.device(key)) is not None), None)


def _end(
    run: Run, key: str, stay: Mapping[str, Any], start_ms: int, device_id: int | None
) -> tuple[int | None, str | None]:
    """The end of a stay and its reason. A stay can run only with a guest tag, and with one that no other stay has."""
    end_ms = seconds_ms(stay.get("ended"))
    if end_ms is not None:
        return max(end_ms, start_ms), END_REASONS.get(str(stay.get("end_how")), "user")
    can_run = run.db.execute(
        "SELECT 1 FROM device WHERE id = ? AND guest_tag = 1"
        " AND NOT EXISTS (SELECT 1 FROM guest_stay WHERE device_id = device.id AND end_ms IS NULL)",
        (device_id,),
    ).fetchone()
    if can_run:
        return None, None
    run.notes.add(STORE, "guest_stay", "guest_stay_has_no_tag", key)
    return max(seconds_ms(as_dict(stay, "summary").get("last_seen")) or start_ms, start_ms), "not_heard"


def _add_stay(
    run: Run, key: str, stay: Mapping[str, Any], device_id: int | None, *, start_ms: int, **values: Any
) -> None:
    choices, summary = as_dict(stay, "opts"), as_dict(stay, "summary")
    planned_ms = seconds_ms(stay.get("end_planned"))
    quiet = minutes_between(choices.get("quiet"))
    if quiet is not None and quiet[0] == quiet[1]:
        quiet = None  # the old version had no quiet time then
    stay_id = run.add(
        "guest_stay",
        at_ms=start_ms,
        device_id=device_id,
        **values,
        counts_as_home=int(choices.get("counts_home") is True),
        start_ms=start_ms,
        planned_end_ms=planned_ms if planned_ms is not None and planned_ms > start_ms else None,
        notifies_on_arrival=int(choices.get("notify_arrive") is not False),
        notifies_on_departure=int(choices.get("notify_leave") is not False),
        quiet_hours_start_minute_of_day=quiet[0] if quiet else None,
        quiet_hours_end_minute_of_day=quiet[1] if quiet else None,
    )
    for room in dict.fromkeys(str(room) for room in as_list(choices, "off_limits") if room):
        room_id = run.house.room_of_the_past(run, room)
        run.add("guest_stay_off_limits_room", guest_stay_id=stay_id, room_id=room_id)
    # With no target, the old version showed the notifications in Home Assistant itself.
    target = str(choices.get("notify_target") or "") or IN_HOME_ASSISTANT
    recipient_id = recipient(run, target)
    if recipient_id is None:
        shown = None if "@" in target else target
        run.notes.add(STORE, "guest_stay", "target_not_readable", key, old_value=shown)
    else:
        run.add("guest_stay_recipient", guest_stay_id=stay_id, notification_recipient_id=recipient_id)
    _add_summary(run, stay_id, summary, _add_off_limits_visits(run, stay_id, summary))


def _add_off_limits_visits(run: Run, stay_id: int, summary: Mapping[str, Any]) -> int:
    """Each visit to a room that was off limits, with its notification. The old store has only the notification's time."""
    count = 0
    for visit in as_list(summary, "off_limits"):
        at_ms = seconds_ms(visit[0]) if isinstance(visit, list) and len(visit) == 2 and visit[1] else None
        if at_ms is None:
            continue
        span_id = run.add(
            "guest_stay_room_span",
            at_ms=at_ms,
            guest_stay_id=stay_id,
            room_id=run.house.room_of_the_past(run, str(visit[1])),
            start_ms=at_ms - OFF_LIMITS_MS,
            end_ms=at_ms,
            start_reason="end_known_alone",
        )
        run.add(
            "guest_stay_notification",
            at_ms=at_ms,
            guest_stay_room_span_id=span_id,
            notification_type="off_limits_room",
        )
        count += 1
    return count


def _add_summary(run: Run, stay_id: int, summary: Mapping[str, Any], visits: int) -> None:
    """The totals that the old version counted. `visits` is the count of notifications that have their own row."""
    returns, departures, notices = (
        max(round(as_number(summary.get(key)) or 0), 0) for key in ("arrivals", "departures", "notices")
    )
    run.add(
        "guest_stay_pre_engine_total",
        guest_stay_id=stay_id,
        first_arrival_ms=seconds_ms(summary.get("first_in")),
        last_departure_ms=seconds_ms(summary.get("last_out")),
        return_count=returns,
        departure_count=departures,
        notification_count=max(notices - visits, 0),
    )
    for room, seconds in as_dict(summary, "rooms").items():
        duration_ms = seconds_ms(seconds)
        if room and duration_ms:
            room_id = run.house.room_of_the_past(run, room)
            run.add("guest_stay_pre_engine_total_room", guest_stay_id=stay_id, room_id=room_id, duration_ms=duration_ms)
