# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the notices and the device for the Locate screen are upgraded (docs/07_UPGRADE.md, 7.6 and 7.7.1)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from .storage.configuration_changes import Author, author_id
from .upgrade_device_keys import shown
from .upgrade_readers import as_dict, as_list, as_number, seconds_ms
from .upgrade_run import Run

SETTINGS = "padspan_ha.settings"
# Each card that a person answered, with the id of its notice.
CARDS = {
    "trial_nudge_done": "trial_nudge",
    "tester_nudge_done": "tester_nudge",
    "lifetime_card_done": "lifetime_card",
    "addon_sale_card_done": "addon_sale_card",
    "boxing_day_card_done": "boxing_day_card",
    "house3d_free_card_done": "house3d_free_card",
    "c4local_offer_done": "c4local_offer",
    "trial_end_week_done": "trial_end_week",
    "trial_end_day_done": "trial_end_day",
    "trial_end_no_thanks": "trial_end",
    "beacon_auto_told": "beacon_auto",
}


def create(run: Run) -> None:
    settings = run.stores.data("settings")
    notices: dict[str, dict[str, Any]] = {}
    _read_tips(notices, settings)
    for old_key, notice_id in CARDS.items():
        if settings.get(old_key) is True:
            notices.setdefault(notice_id, {})["dismissed"] = 1
    if settings.get("purpose_ask") in ("done", "skipped"):
        notices["purpose"] = {"dismissed": 1, "feature_used": int(settings["purpose_ask"] == "done")}
    _read_helper(notices, as_dict(settings, "ai_map_wizard"))
    for notice_id, facts in notices.items():
        if not re.fullmatch(r"[a-z][a-z0-9_]*", notice_id):
            run.notes.add(SETTINGS, "tips_state", "notice_not_readable", notice_id)
        elif any(facts.values()):
            run.add("client_notice", notice_id=notice_id, **facts)
    _add_carried_device(run, settings)


def _read_tips(notices: dict[str, dict[str, Any]], settings: Mapping[str, Any]) -> None:
    """What happened with each tip about a feature, and the tips about the accuracy that a person dismissed."""
    tips = as_dict(settings, "tips_state")
    for tip, seconds in as_dict(tips, "seen").items():
        notices.setdefault(tip, {})["shown_ms"] = seconds_ms(seconds)
    for tip in as_list(tips, "used"):
        notices.setdefault(str(tip), {})["feature_used"] = 1
    hidden = [tip for tip in as_list(settings, "accuracy_tips_hidden") if tip != "all"]
    for tip in (*as_list(tips, "dismissed"), *hidden):
        notices.setdefault(str(tip), {})["dismissed"] = 1


def _read_helper(notices: dict[str, dict[str, Any]], helper: Mapping[str, Any]) -> None:
    """The offer to let an AI read a floorplan."""
    until_ms = seconds_ms(helper.get("snooze_until"))
    notices["ai_map_wizard"] = {
        "dismissed": int(helper.get("dismissed") is True),
        "feature_used": int(bool(helper.get("started") or helper.get("finished_day"))),
        "snooze_count": max(int(as_number(helper.get("snoozes")) or 0), 1) if until_ms else 0,
        "snoozed_until_ms": until_ms,
    }


def _add_carried_device(run: Run, settings: Mapping[str, Any]) -> None:
    """The device that Locate took as the walker's own. It goes to the user whose person carries it."""
    key = settings.get("locate_self_key")
    if not key:
        return
    device_id = run.device(key)
    found = run.db.execute(
        "SELECT home_assistant_entity_id FROM device d JOIN person p ON p.id = d.person_id JOIN entity e ON e.id = p.entity_id"
        " WHERE d.id = ?",
        (device_id,),
    ).fetchone()
    user = run.facts.users.get(found[0]) if found else None
    if user is None:
        run.notes.add(SETTINGS, "locate_self_key", "nobody_carries_the_device", shown(key), name=run.name_of(device_id))
        return
    run.add("client_locate_carried_device", used_by=author_id(run.db, Author("user", user)), device_id=device_id)
