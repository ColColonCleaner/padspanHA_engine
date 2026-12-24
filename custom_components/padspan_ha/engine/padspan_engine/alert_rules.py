# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The rules of the Follow alerts, as the bridge sent them (CONVERSION_PLAN.md, section 4).

A Follow alert tells a person that a device moved, arrived or left. Its
settings hold an e-mail address and a notify target, so the bridge keeps them
(the store `padspan_ha.follow_alerts` and the topic `alerts`). The engine's
solver decides when an alert goes. So the bridge sends each alert's rule with
no address, as the input message of the kind `alert_rules`, and the engine asks
the bridge to send, with the rule's key (the request `follow_alert`).

The bridge sends the kind at its start, also when no alert is set, and after
each change to an alert. The engine holds no rule set before the first message:
no alert goes, and the carry of a shared beacon id waits (shared_beacons.py), as
it waited in the legacy build while the alert store loaded. A carry with an
empty rule set would leave the device's alert under its old key.

`AlertRules` holds the rules under the legacy names that the solver reads of
the legacy `AlertStore`: `get_config`, `all` and `data`. It has no method that
writes: a change to an alert is a request to the bridge.

Two functions here are for the bridge, which calls them with its own alert
settings: `rules_of` makes the rules of the input message, and `moved` holds
the legacy rule for an alert that goes with its device to another key. They
sit in this package so that both sides read one rule and the engine's tests
hold it. The engine's process calls neither.
"""
from __future__ import annotations

from typing import Any, Iterable

from .const import DATA_ALERTS, DOMAIN
from .contract import messages


class AlertRules:
    """Each Follow alert's rule by the key under which the alert is saved."""

    def __init__(self) -> None:
        self.data: dict[str, dict[str, Any]] = {}

    def replace(self, rules: Iterable[Any]) -> None:
        """The whole set of an input message. A rule keeps the keys of the contract and no other key, so an address
        that a faulty sender puts into a rule does not stay."""
        held: dict[str, dict[str, Any]] = {}
        for rule in rules:
            if not isinstance(rule, dict) or not str(rule.get("key") or ""):
                continue
            held[str(rule["key"])] = {name: rule.get(name) for name in messages.ALERT_RULE_KEYS}
        self.data = held

    def get_config(self, addr: str) -> dict[str, Any] | None:
        """The rule that is saved under this address or key, or None."""
        return self.data.get(addr)

    def all(self) -> dict[str, dict[str, Any]]:
        return dict(self.data)


def rules_of(settings: dict[str, Any]) -> list[dict[str, Any]]:
    """The rule of each alert in the bridge's alert settings, as the input message carries it. The bridge calls this
    with its settings: an alert's e-mail address and its notify target go in, and neither comes out."""
    found = []
    for key, config in settings.items():
        if not isinstance(config, dict):
            continue
        rule = {"key": str(key), "on_room_change": bool(config.get("on_room_change")), "on_arrive": bool(config.get("on_arrive")),
                "on_depart": bool(config.get("on_depart")), "watch_rooms": list(config.get("watch_rooms") or []),
                "padspan_id": config.get("padspan_id"),
                "has_target": bool(str(config.get("email") or "").strip() or config.get("notify_service"))}
        found.append({name: rule[name] for name in messages.ALERT_RULE_KEYS})
    return found


def moved(settings: dict[str, Any], old: str, new: str, own: str) -> dict[str, Any] | None:
    """The bridge's alert settings after a device's alert went with the device from `old` to `new`, or None when
    nothing moves. `own` is the new key's own address. The bridge calls this for the engine's request `alert_move`.

    The rule is the legacy rule of shared_beacons._move_alert: the new key takes the old key's alert when neither it
    nor its own address has one, and the old key's alert goes when the two are then equal. A new key with another
    alert of its own keeps it, and nothing moves.
    """
    was = next((key for key in (old, old.upper()) if settings.get(key)), None)
    if was is None:
        return None
    after = dict(settings)
    mine = settings.get(new) or settings.get(own)
    if mine is None:
        mine = after[new] = dict(settings[was])
    if mine != settings[was]:
        return None                                         # it has an alert of its own
    del after[was]
    return after


def take_input(engine: Any, data: Any) -> None:
    """An input message of the kind `alert_rules`: the engine's object table holds the rules under the legacy key of
    the alert store."""
    held = engine.data.setdefault(DOMAIN, {})
    rules = held.get(DATA_ALERTS)
    if not isinstance(rules, AlertRules):
        rules = held[DATA_ALERTS] = AlertRules()
    found = data.get("rules") if isinstance(data, dict) else None
    rules.replace(found if isinstance(found, list) else [])
