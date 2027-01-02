# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the notification rules, their recipients and the presence automations are upgraded (docs/07_UPGRADE.md, 7.7).

In the pre-engine version, each rule had its own target. Here a target is a recipient, which several rules can share. A
target that nobody chose was one that the pre-engine version picked by itself, and the bridge says which one that is.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from .upgrade_readers import as_list, as_word, dict_of
from .upgrade_run import Run

SETTINGS = "padspan_ha.settings"
ALERTS = "padspan_ha.follow_alerts"
IN_HOME_ASSISTANT = "notify.persistent_notification"
EMAIL_ADDRESS = re.compile(r"[^\s@<>()\[\],;:\"]+@[^\s@<>()\[\],;:\"']+")
# The pre-engine version sent a notification about the house to this number of targets at most.
MOST_HOUSE_RECIPIENTS = 5
SWITCHES = {
    "on_room_change": "notifies_on_room_change",
    "on_arrive": "notifies_on_arrival",
    "on_depart": "notifies_on_departure",
}
EVENTS = {"arrive": "arrival", "depart": "departure"}


# -- the recipients --------------------------------------------------------------------------------------------------------


def recipient(run: Run, target: str, *marks: str) -> int | None:
    """The recipient's `id` for a target: a notify entity, an action or an e-mail address. The first call for a target
    creates it, and each call adds its marks. None: there is no target, or the pre-engine version sent nothing to such a target.
    """
    target = target.strip()
    domain, _, name = target.rpartition(".") if "@" not in target else ("", "", "")
    if "@" in target:
        is_readable = EMAIL_ADDRESS.fullmatch(target) is not None and len(target) <= 254
        way = {"email_address": target}
    else:
        domain = domain or "notify"
        is_readable = bool(name) and (name == "send_message") == (domain != "notify") and domain != "script"
        way = {"home_assistant_notify_action": f"{domain}.{name}"}
    if not is_readable:
        return None
    key = next(iter(way.values())).lower()
    if key not in run.recipients:
        values: dict[str, Any] = way
        if key in run.facts.notify_entities:
            values = {"notify_entity_id": run.entity(key), "notify_entity_domain": "notify"}
        run.recipients[key] = run.add(
            "notification_recipient", **values, receives_alarms=0, receives_house_notifications=0
        )
    for mark in marks:
        run.db.execute(f"UPDATE notification_recipient SET {mark} = 1 WHERE id = ?", (run.recipients[key],))
    return run.recipients[key]


def house_marks(run: Run) -> tuple[str, ...]:
    """The marks of a recipient that receives the notifications about the house."""
    sends_alarms = run.stores.data("settings").get("emergency_notify", True) is True
    return ("receives_house_notifications", *(("receives_alarms",) if sends_alarms else ()))


def create(run: Run) -> None:
    """Creates the recipients, the notification rules and the presence automations."""
    for key, rule in run.stores.data("follow_alerts").items():
        if is_kept(rule):
            _add_rule(run, key, rule)
    settings = run.stores.data("settings")
    if settings.get("yesterday_home_enabled") is True or settings.get("yesterday_home_target"):
        target = str(settings.get("yesterday_home_target") or "") or IN_HOME_ASSISTANT
        marks = ("receives_morning_message",) if settings.get("yesterday_home_enabled") is True else ()
        if recipient(run, target, *marks) is None:
            run.notes.add(SETTINGS, "yesterday_home_target", "target_not_readable", target)
    _add_automations(run)


def add_automatic_recipient(run: Run) -> None:
    """When no rule had a target, the pre-engine version picked one for the notifications about the house. The engine does
    that only while a home has no recipient. So a home with another recipient gets that one too."""
    found = run.db.execute(
        "SELECT count(*), coalesce(max(receives_house_notifications), 0) FROM notification_recipient"
    ).fetchone()
    if found[0] and not found[1]:
        recipient(run, run.facts.automatic_notify_target, *house_marks(run))


# -- the notification rules ------------------------------------------------------------------------------------------------


def is_kept(rule: Any) -> bool:
    """Whether a person set something in the rule."""
    return any(dict_of(rule).get(part) for part in (*SWITCHES, "notify_service", "email", "watch_rooms"))


def _add_rule(run: Run, key: str, rule: Mapping[str, Any]) -> None:
    device_id = run.device(key)
    found = []
    targets = [target for target in (rule.get("notify_service"), rule.get("email")) if target]
    for target in targets:
        marks = house_marks(run) if len(run.recipients) < MOST_HOUSE_RECIPIENTS else ()
        recipient_id = recipient(run, str(target), *marks)
        if recipient_id is None:
            # An address that nothing can read is no key for the list, because it can still be the address of a person.
            shown = None if "@" in str(target) else str(target)
            run.notes.add(ALERTS, "notification_rule", "target_not_readable", shown, name=run.name_of(device_id))
        else:
            found.append(recipient_id)
    if device_id is None:
        return
    if run.db.execute("SELECT 1 FROM notification_rule WHERE device_id = ?", (device_id,)).fetchone():
        run.notes.add(ALERTS, "notification_rule", "device_has_another_rule", key, name=run.name_of(device_id))
        return
    rooms = dict.fromkeys(str(room) for room in as_list(rule, "watch_rooms") if room)
    run.add(
        "notification_rule",
        device_id=device_id,
        watches_every_room=int(not rooms),
        **{column: int(bool(rule.get(switch))) for switch, column in SWITCHES.items()},
    )
    for room in rooms:
        run.add("notification_rule_room", device_id=device_id, room_id=run.house.room_of_the_past(run, room))
    for recipient_id in found:
        run.add("notification_rule_recipient", device_id=device_id, notification_recipient_id=recipient_id)
    if not targets:
        recipient(run, run.facts.automatic_notify_target, "receives_by_default")


# -- the presence automations ----------------------------------------------------------------------------------------------


def can_run(rule: Any) -> bool:
    """Whether the pre-engine version ran the automation. It refused each other action and each other type of entity."""
    rule = dict_of(rule)
    domain = str(rule.get("entity_id")).partition(".")[0]
    return (
        as_word(rule.get("trigger")) in EVENTS
        and rule.get("action") in ("turn_on", "turn_off")
        and domain in ("light", "switch", "scene", "script")
        and (domain, rule.get("action")) != ("scene", "turn_off")
    )


def _add_automations(run: Run) -> None:
    """One row for each device that an automation fits: the one with its key, and each one with its name. Where two
    automations have one device, one event and one entity, an automation that is on counts before one that is off, and the
    later one counts before the earlier one."""
    chosen: dict[tuple[int, str, str], dict[str, Any]] = {}
    for rule in as_list(run.stores.data("settings"), "padspan_automations"):
        label = str(dict_of(rule).get("device_label") or "")
        names = run.db.execute("SELECT id, name FROM device WHERE name IS NOT NULL ORDER BY id").fetchall()
        devices = {device_id for device_id, name in names if name.upper() == label.upper()}
        if can_run(rule):
            devices |= {found for found in [run.device(rule.get("device_key"))] if found is not None}
        if not can_run(rule) or not devices or run.entity(rule["entity_id"]) is None:
            _note_automation(run, "automation_can_never_run", dict_of(rule))
            continue
        for device_id in sorted(devices):
            place = (device_id, EVENTS[rule["trigger"]], rule["entity_id"])
            old = chosen.get(place)
            if old is not None:
                is_newer = _is_on(rule) or not _is_on(old)
                _note_automation(run, "second_automation", old if is_newer else rule)
                if not is_newer:
                    continue
            chosen[place] = rule
    for (device_id, event, entity_id), rule in chosen.items():
        run.add(
            "presence_automation",
            device_id=device_id,
            enabled=int(_is_on(rule)),
            trigger_event=event,
            entity_action=rule["action"],
            entity_id=run.entity(entity_id),
            entity_domain=entity_id.partition(".")[0],
        )


def _is_on(rule: Mapping[str, Any]) -> bool:
    return bool(rule.get("enabled", True))


def _note_automation(run: Run, reason: str, rule: Mapping[str, Any]) -> None:
    run.notes.add(
        SETTINGS,
        "padspan_automations",
        reason,
        str(rule.get("id") or "") or None,
        name=str(rule.get("device_label") or "") or None,
        old_value=rule.get("entity_id"),
    )
