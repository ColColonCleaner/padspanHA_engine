# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Takes a record after each poll of the engine's solver, in the form of a reference set's `records.jsonl`.

The legacy harness `tests/golden_poll.py` takes a record after each poll of the
legacy solver: what the poll returned for each device, the state that the class
keeps between polls, and the events. `tools/write_sets.py` writes those records
as a reference set's oracle. This module takes the same record from the
engine's class, so the two lines of a poll hold the same text when the engine's
solver did what the legacy solver did.

The three lists of state names, the record's form and the conversion to JSON
are the legacy harness's. A name of STATE_LEFT_OUT that the legacy class did
not have says so in its reason.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import deque
from datetime import date, datetime
from typing import Any

# Kept for each object key: recorded with that object.
STATE_BY_KEY = (
    "_last_seen", "_away_miss", "_kalman_addr_key",
    "_room_votes", "_confirmed_room", "_room_confidence", "_rssi_margin_confidence",
    "_knn_position", "_smooth_xy", "_room_unsure", "_unsure_run", "_clear_run",
    "_spatial_position", "_spatial_smooth_xy", "_spatial_debug", "_tx_k",
    "_floor_evidence", "_outside_by_cov", "_coverage_hist", "_last_candidate",
    "_beacon_autocal_last", "_beacon_autocal_buf",
    "_last_room_change_mono", "_room_dwell_start", "_floor_dwell_start", "_device_floor",
    "_room_floor_state", "_solve_floor", "_still", "_floor_lead",
    "_adaptive_last_obs", "_adaptive_last_vec", "_adaptive_settled", "_adaptive_look",
    "_room_before_gap", "_room_gap_mono", "_room_alert_held", "_room_alert_reported",
)
# Kept for each address that the signal filter runs on, which is an object's own key for an iBeacon: recorded with
# the object that the filter belongs to.
STATE_BY_ADDR = ("_ema_rssi", "_kalman_p", "_silence_miss", "_advert_gap")
# One value for the whole house: recorded once for each poll.
STATE_SHARED = (
    "_adverts_used", "_espresense_dist", "_addr_tx_power", "_excluded_cache", "_floor_cache",
    "_scanner_agree", "_scanner_reliability", "_co_visible", "_adj_learn_polls",
    "_coverage_floor", "_coverage_floor_src", "_coverage_stamp",
    "_prev_present", "_prev_groups", "_prev_away_s", "_presence_primed", "_quiet_keys",
    "_object_failures", "last_object_counts", "_door_debounce", "_alert_last_sent",
    "_adaptive_save_counter", "_fusion_nudges", "_preferred_method", "_corr_cache",
    "_suspend_until", "_suspend_permanent", "_use_metres", "_cleanup_counter",
)
# Not recorded, with the reason.
STATE_LEFT_OUT = {
    "engine": "the engine's context, which the legacy class held as hass",
    "logger": "logging", "name": "a constant", "data": "set by the base class, not by the poll",
    "update_interval": "recorded as poll_s",
    "signal": "the signal map (signal_locator.py), off in each scenario",
    "radio_names": "receiver names read from each snapshot, for entity names only",
    "_compute_executor": "the worker thread", "_compute_executor_mode": "the worker thread",
    "_loop_off_event_loop": "the worker thread", "_cycle_running": "False between two polls",
    "_rx_placements_cleared": "a cleanup of the plans, once after each start, which changes no output of the poll",
    "_room_centroids": "geometry read at each poll", "_scanner_positions": "geometry read at each poll",
    "_scanner_abs_z": "geometry read at each poll", "_floor_bases": "geometry read at each poll",
    "_floor_stack_idx": "geometry read at each poll", "_max_range_m": "geometry read at each poll",
    "_floor_bounds": "geometry read at each poll", "_rf_barriers": "geometry read at each poll",
    "_floor_rooms": "geometry read at each poll", "_pl_fits": "calibration fits read at each poll",
    "_radio_kind": "the calibration's radio model kind, read at each poll",
    "_tx_1m": "the calibration's strengths at 1m, read at each poll",
    "_last_source_to_area": "scanner areas read at each poll",
    "_pin_rooms": "the pins read at each poll",
    "_floor_house": "floor choice, off", "_floor_house_of": "floor choice, off",
    "_stay_did": "the report's counts, replaced after each poll",
    "_heard_now": "stay put, off, and which receivers are on, made at each poll",
    "_pin_heights": "the pins read at each poll",
    "_known_objs": "recorded as result and stale",
    "_pending_room_changes": "recorded as events",
    "_heldout": "accuracy test, off", "_heldout_mono": "accuracy test, off",
    "_heldout_running": "accuracy test, off", "_heldout_want": "accuracy test, off",
    "_heldout_seq": "accuracy test, off", "_heldout_again": "accuracy test, off",
    "_knn_log_count": "how often a debug line is logged",
    "_steady_rooms": "the report, off", "_fabric_pruned": "a clean-up of the model, once",
    # The engine's class has five names that the legacy class did not have.
    "_listeners": "the engine's base class: who listens for a poll's result",
    "_last_listener_id": "the engine's base class: the number of the last listener",
    "last_update_success": "the engine's base class: whether the last refresh passed. The replay calls the poll itself",
    "last_exception": "the engine's base class: the error of the last refresh",
    "poll_end": "what the bridge's features at a poll's end take beside the result. The legacy class held it in local names",
}
# The two methods that the recorder wraps are attributes of the object after that.
WRAPPED = ("_process_room_alerts", "_run_automations")


def _key(key: Any) -> str:
    """A dict key as text, because JSON has text keys alone."""
    if isinstance(key, str):
        return key
    if isinstance(key, (frozenset, set)):
        return "|".join(sorted(_key(part) for part in key))
    if isinstance(key, tuple):
        return "|".join(_key(part) for part in key)
    if isinstance(key, (bool, int, float)) or key is None:
        return repr(key)
    raise TypeError(f"a dict key of the type {type(key).__name__} has no stored form: {key!r}")


def plain(value: Any) -> Any:
    """A value as JSON data, with each digit. A type with no stored form raises, so a live object in a record is
    found here."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else {"__float__": repr(value)}
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            text = _key(key)
            if text in out:
                raise TypeError(f"two keys are written the same: {text!r}")
            out[text] = plain(item)
        return out
    if isinstance(value, deque):
        return {"__deque__": [plain(item) for item in value], "maxlen": value.maxlen}
    if isinstance(value, (list, tuple)):
        return [plain(item) for item in value]
    if isinstance(value, (set, frozenset)):
        items = [plain(item) for item in value]
        return {"__set__": sorted(items, key=lambda item: json.dumps(item, sort_keys=True))}
    if isinstance(value, (bytes, bytearray)):
        return {"__bytes__": bytes(value).hex()}
    if isinstance(value, (datetime, date)):
        return {"__time__": value.isoformat()}
    raise TypeError(f"a value of the type {type(value).__name__} has no stored form: {value!r:.200}")


def line(record: Any) -> str:
    """One record as one line of JSON, with the key order kept."""
    return json.dumps(plain(record), ensure_ascii=True, separators=(",", ":"), allow_nan=False)


def short(value: Any) -> str:
    """A short digest of one value."""
    return hashlib.sha256(line(value).encode("ascii")).hexdigest()[:10]


class Recorder:
    """Watches one solver, and takes a record after each of its polls."""

    def __init__(self, coordinator: Any, clock: Any) -> None:
        self.polls: list[dict[str, Any]] = []
        self.coordinator = coordinator
        self.clock = clock
        self._events: dict[str, Any] = {}
        self._watch()

    def _watch(self) -> None:
        """Notes the room changes, the arrivals and the departures that a poll hands on. The class holds none of
        them when the poll returns."""
        coordinator, events = self.coordinator, self._events
        alerts, automations = coordinator._process_room_alerts, coordinator._run_automations

        async def _room_alerts(now, result, *more, **named):
            events["room_changes"] = [list(change) for change in coordinator._pending_room_changes]
            return await alerts(now, result, *more, **named)

        async def _automations(arrived, departed, result, now, members, *more, **named):
            events["arrived"], events["departed"] = sorted(arrived), sorted(departed)
            events["members"] = {key: sorted(value) for key, value in sorted(members.items())}
            return await automations(arrived, departed, result, now, members, *more, **named)

        coordinator._process_room_alerts = _room_alerts
        coordinator._run_automations = _automations

    def take(self, result: dict[str, Any]) -> dict[str, Any]:
        """The record of the poll that gave `result`."""
        coordinator = self.coordinator
        by_key: dict[str, dict[str, Any]] = {}
        seen_addresses: set[str] = set()
        keys = [key for key in result if key != "__scanner_health__"]
        extra: set[str] = set()
        for name in STATE_BY_KEY:
            extra.update(key for key in getattr(coordinator, name) if key not in result)
        extra.update(key for key in coordinator._known_objs if key not in result)
        for key in keys + sorted(extra):
            state: dict[str, Any] = {}
            for name in STATE_BY_KEY:
                held = getattr(coordinator, name)
                if key in held:
                    state[name] = held[key]
            address = coordinator._kalman_addr_key.get(key, key)
            seen_addresses.add(address)
            for name in STATE_BY_ADDR:
                held = getattr(coordinator, name)
                if address in held:
                    state[name] = held[address]
            if key in coordinator._known_objs:
                state["stale"] = bool(coordinator._known_objs[key].get("_stale"))
            by_key[key] = {"result": result.get(key), "state": state}
        orphans = {name: {address: value for address, value in getattr(coordinator, name).items() if address not in seen_addresses}
                   for name in STATE_BY_ADDR}
        shared = {name: getattr(coordinator, name) for name in STATE_SHARED if hasattr(coordinator, name)}
        # plain() copies each value now, because the class changes these same dicts and deques at its next poll.
        record = plain({
            "t": self.clock.monotonic(),
            "poll_s": coordinator.update_interval.total_seconds(),
            "objects": by_key,
            "scanner_health": result.get("__scanner_health__"),
            "events": dict(self._events),
            "shared": shared,
            "filter_state_with_no_object": {name: value for name, value in orphans.items() if value},
        })
        self.polls.append(record)
        self._events.clear()
        return record
