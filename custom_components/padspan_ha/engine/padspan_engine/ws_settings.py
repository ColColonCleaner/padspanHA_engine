# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The command that saves a setting: the engine's part of the legacy module `ws_settings.py`.

- settings_set: saves each engine key of a message, with the legacy rules. Each key's branch checks its value and
  adds to the payload. A step that does something waits until each key of the message is accepted, and a refused
  message changes nothing. The answer holds the saved payload and the value that each of its keys had before the save.

Each settings key has one owner (storage/importer.py, belongs_to_the_bridge). The bridge keeps the legacy schema, each
access rule, the bridge's own keys and each act on Home Assistant, and it sends the engine the engine's keys alone.
The functions below the handler keep a value to what a setting can hold. The legacy file imports each of them from
here.
"""
from __future__ import annotations

import copy
import inspect
import logging
import math
import re
import time
from typing import Any
from .ws_common import _LIGHT_SHAPE_KINDS
from .bluetooth_live import get_bluetooth_live
from .command_registry import CommandError, command
from .const import DATA_CALIBRATION, DATA_OBJECTS, DATA_SETTINGS, DOMAIN, LIGHT_TYPE_OVERRIDE_KINDS
from .context import Engine
from .quiet_errors import note as _quiet_error
from .storage.importer import belongs_to_the_bridge
from .ws_common import (SETTINGS_LIST_MAX, _OBJECT_HISTORY_DAY_CHOICES, _OBJECT_HISTORY_DAYS_DEFAULT,
                        _invalidate_snapshot_cache)

_LOGGER = logging.getLogger(__name__)

@command("padspan_ha/settings_set")
async def settings_set(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Persist one or more settings changes of the engine's keys.

    Each field is individually validated and clamped to safe ranges before being written to the SettingsStore. The
    answer holds the saved payload under `written`, and under `before` the stored value of each of its keys just
    before the save, or None for a key that the store did not hold.
    """
    st = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    # A key of the bridge, a licence key among them, never reaches the engine's store.
    for _bk in msg:
        if belongs_to_the_bridge(_bk):
            raise CommandError("invalid", f"{_bk} is a setting of the bridge")
    payload: dict[str, Any] = {}
    before: dict[str, Any] = {}
    if st:
        for _nk in _NUMBER_KEYS:
            if _nk in msg and _not_finite(msg[_nk]):
                raise CommandError("invalid", f"{_nk} must be a finite number")
        # The same inside any value (a list of rules, a saved look).
        for _vk, _vv in msg.items():
            if _vk != "id" and _unstorable_number(_vv):
                raise CommandError("invalid", f"{_vk} holds a number that cannot be stored")
        payload = {}
        # A refused message changes nothing. So until every key has been
        # accepted, a key's branch below only checks and adds to payload; what
        # it has to DO (count, label, start the report) it sets aside here, and
        # those steps run in this order just before the save.
        once_accepted: list[Any] = []
        # Only touch data_mode when the message actually carries it.  Callers
        # that omit it (e.g. the lights panel hiding a light) must not flip
        # the integration back to "sample" mode as a side effect.
        if "data_mode" in msg:
            # Only the two modes: an unknown word used to switch the house to
            # the sample house without a word.
            mode = str(msg.get("data_mode") or "").strip().lower()
            if mode not in ("sample", "live"):
                raise CommandError("invalid_format",
                                   'The data mode is "live" (your own house) or "sample" (the sample house)')
            payload["data_mode"] = mode
            # Someone chose: a new install's own switch to Live
            # (onboarding.py, live_first) never overrides that.
            _ob = st.data.get("onboarding") if st is not None else None
            if isinstance(_ob, dict) and _ob.get("live_first") == "pending":
                payload["onboarding"] = {**_ob, "live_first": "chosen"}
        if "cpu_mode" in msg:
            cm = (msg.get("cpu_mode") or "shared").strip().lower()
            if cm not in ("shared", "single", "dedicated"):
                cm = "shared"
            payload["cpu_mode"] = cm
        if "purpose" in msg or msg.get("purpose_ask") in ("skipped", "done"):
            # The first-run question (onboarding.PURPOSE_KEYS), on its card or in Settings: an administrator's answer.
            from .onboarding import purpose_keys  # noqa: PLC0415
            if "purpose" in msg:
                payload["purpose"] = purpose_keys(msg.get("purpose"))
            # Never asked again once answered ("done") or skipped ("skipped"; a later answer in Settings makes it
            # "done"). Only ever forward, and only for an install that was asked: one never asked stays "".
            _ask = st.data.get("purpose_ask") if st is not None else ""
            if _ask in ("due", "skipped"):
                if payload.get("purpose"):
                    payload["purpose_ask"] = "done"
                elif _ask == "due":
                    payload["purpose_ask"] = "skipped"
        if "telemetry_enabled" in msg:
            # Opting a whole install into sending reports is an admin's call,
            # like the send-now and reset-id commands beside it.
            payload["telemetry_enabled"] = bool(msg.get("telemetry_enabled"))
        if "enhanced_security" in msg:
            payload["enhanced_security"] = bool(msg.get("enhanced_security"))
        if "telemetry_asked" in msg:
            payload["telemetry_asked"] = bool(msg.get("telemetry_asked"))
        if "trial_nudge_done" in msg:
            payload["trial_nudge_done"] = bool(msg.get("trial_nudge_done"))
        if "tester_nudge_done" in msg:
            payload["tester_nudge_done"] = bool(msg.get("tester_nudge_done"))
        if "launch_card_done" in msg:
            payload["launch_card_done"] = bool(msg.get("launch_card_done"))
        if "lifetime_card_done" in msg:
            payload["lifetime_card_done"] = bool(msg.get("lifetime_card_done"))
        if "addon_sale_card_done" in msg:
            payload["addon_sale_card_done"] = bool(msg.get("addon_sale_card_done"))
        if "boxing_day_card_done" in msg:
            payload["boxing_day_card_done"] = bool(msg.get("boxing_day_card_done"))
        if "house3d_free_card_done" in msg:
            payload["house3d_free_card_done"] = bool(msg.get("house3d_free_card_done"))
        if "c4local_offer_done" in msg:
            payload["c4local_offer_done"] = bool(msg.get("c4local_offer_done"))
        if "whatsnew_seen_version" in msg:
            # A version string and nothing else. It is written by the panel from
            # its own build constant, so anything that is not shaped like one is
            # a bug or a probe; store an empty string rather than the input.
            _wn = str(msg.get("whatsnew_seen_version") or "").strip()
            payload["whatsnew_seen_version"] = _wn if re.fullmatch(r"\d+\.\d+\.\d+", _wn) else ""
        if "room_change_delay_s" in msg:
            payload["room_change_delay_s"] = max(0.0, min(300.0, float(msg["room_change_delay_s"])))
        if "away_timeout_m" in msg:
            payload["away_timeout_m"] = max(1.0, min(1440.0, float(msg["away_timeout_m"])))
        if "thing_away_timeout_h" in msg:
            payload["thing_away_timeout_h"] = _clamped(msg["thing_away_timeout_h"], 0.5, 48, 0.0, zero_ok=True)
        if "ref_power" in msg:
            payload["ref_power"] = max(-100.0, min(0.0, float(msg["ref_power"])))
        if "path_loss_exp" in msg:
            payload["path_loss_exp"] = max(1.0, min(4.0, float(msg["path_loss_exp"])))
        if "kalman_q" in msg:
            payload["kalman_q"] = max(0.01, min(10.0, float(msg["kalman_q"])))
        if "kalman_r" in msg:
            payload["kalman_r"] = max(0.5, min(50.0, float(msg["kalman_r"])))
        if "hold_last_room_s" in msg:
            payload["hold_last_room_s"] = _clamped(msg["hold_last_room_s"], 1, 600, 0.0, zero_ok=True)
        for _hk in ("positioning_pick_better", "positioning_unsure", "positioning_sensor_fusion"):
            if _hk in msg:
                payload[_hk] = bool(msg.get(_hk))
        if "positioning_room_floor" in msg:
            payload["positioning_room_floor"] = bool(msg.get("positioning_room_floor"))
        for _pk in ("positioning_stay_put", "positioning_floor_choice", "positioning_signal_map"):
            if _pk in msg:
                payload[_pk] = bool(msg.get(_pk))
        if "calibration_room_walk" in msg:
            payload["calibration_room_walk"] = bool(msg.get("calibration_room_walk"))
        if "assumed_device_height_m" in msg:
            payload["assumed_device_height_m"] = max(0.0, min(3.0, float(msg["assumed_device_height_m"])))
        if "hidden_map_ids" in msg:
            payload["hidden_map_ids"] = _texts(msg["hidden_map_ids"])
        if "locate_self_key" in msg:
            # Locate is PadSpan Pro's and the Presence insights add-on's; the
            # same kind of gate as forensics_enabled below — refusing the write
            # here (not just hiding the tab) means a free install can't get
            # room-graph wayfinding by editing the frontend, only by not
            # persisting who "you" are.
            _lsk = str(msg.get("locate_self_key") or "")
            payload["locate_self_key"] = _lsk if _addon_after(engine, msg, "insights") else ""
        _follow_merge = None
        if "followed_addrs" in msg or "follow_add" in msg or "follow_remove" in msg:
            _follow_add = [x.upper() for x in _texts(msg.get("follow_add"))]
            _follow_drop = {x.upper() for x in _texts(msg.get("follow_remove"))}

            def _merged_follows(held: Any) -> list[str]:
                """The list to save: the one sent, else the one held, with the added keys after it and the
                removed ones out; uppercase, each once, in order; never past SETTINGS_LIST_MAX, the most a whole
                list sent may hold (a full list keeps every key it has, and one added past it is not)."""
                base = msg["followed_addrs"] if "followed_addrs" in msg else held
                out: list[str] = []
                for _k in [str(x).strip().upper() for x in (base or []) if isinstance(x, str)] + _follow_add:
                    if _k and _k not in _follow_drop and _k not in out and len(out) < SETTINGS_LIST_MAX:
                        out.append(_k)
                return out

            _follow_merge = _merged_follows
            _new_followed = _follow_merge(st.data.get("followed_addrs") or [])
            payload["followed_addrs"] = _new_followed
            try:
                _old_followed = set(str(x).upper() for x in (st.data.get("followed_addrs") or []))
            except Exception:
                _quiet_error("ws_settings:set_followed_old")
                _old_followed = set()

            async def _follows_changed() -> None:
                # Clear coordinator state for unfollowed objects so they don't
                # linger on the overview 3D map as stale ghosts.
                try:
                    _removed_f = _old_followed - set(x.upper() for x in _new_followed)
                    if _removed_f:
                        _coord_f = engine.data.get(DOMAIN, {}).get("presence_coordinator")
                        if _coord_f:
                            for _rf in _removed_f:
                                _coord_f.clear_object_state(_rf)
                except Exception:
                    _quiet_error("ws_settings:set_followed_removed")
                    pass
                # Auto-label newly-followed objects that have no label yet.
                # Entity creation (device_tracker/sensor) requires user_label, so
                # following alone used to produce no entities and the device never
                # surfaced outside the panel.  Label = advertised BLE name when we
                # can see one, else a readable fallback derived from the key.
                try:
                    _added_f = set(_new_followed) - _old_followed
                    _obj_store_f = engine.data.get(DOMAIN, {}).get(DATA_OBJECTS)
                    if _added_f and _obj_store_f:
                        _name_by_mac: dict[str, str] = {}
                        try:
                            _bl_f = get_bluetooth_live(engine)
                            if _bl_f is not None:
                                for _adf in (_bl_f.get_snapshot(max_ads=5000, max_age_s=14400).get("advertisements") or []):
                                    _a_addr = str(_adf.get("address") or "").upper()
                                    _a_name = str(_adf.get("name") or "").strip()
                                    if _a_addr and _a_name and _a_addr not in _name_by_mac:
                                        _name_by_mac[_a_addr] = _a_name
                        except Exception:
                            _quiet_error("ws_settings:set_followed_ble")
                            pass
                        for _af in _added_f:
                            if _obj_store_f.get(_af):
                                continue  # already labelled by the user
                            _parts_f = _af.split(":")
                            _mac_f = None
                            if len(_parts_f) >= 6 and all(len(p) == 2 for p in _parts_f[-6:]):
                                _mac_f = ":".join(_parts_f[-6:])
                            _lbl_f = _name_by_mac.get(_mac_f or _af, "")
                            if not _lbl_f:
                                if _af.startswith("IBEACON:") and len(_parts_f) >= 4:
                                    _lbl_f = f"iBeacon {_parts_f[1][:8].lower()}"
                                    if _mac_f:
                                        _lbl_f += f" ({_mac_f[-8:]})"
                                elif _mac_f:
                                    _lbl_f = _mac_f
                                else:
                                    continue  # entity_id or unknown form — already tracked via HA
                            await _obj_store_f.async_set(_af, _lbl_f)
                            _LOGGER.info("Auto-labelled followed object %s as %r", _af, _lbl_f)
                except Exception as _fl_err:
                    _quiet_error("ws_settings:set_follow_auto_label")
                    _LOGGER.debug("Follow auto-label failed: %s", _fl_err)
            once_accepted.append(_follows_changed)
        if "health_reminder_enabled" in msg:
            payload["health_reminder_enabled"] = bool(msg["health_reminder_enabled"])
        if "health_reminder_last_ts" in msg:
            ts = msg["health_reminder_last_ts"]
            payload["health_reminder_last_ts"] = float(ts) if ts is not None else None
        if "maps_iso_floor_gap" in msg:
            payload["maps_iso_floor_gap"] = max(60, min(340, int(msg["maps_iso_floor_gap"])))
        if "maps_iso_horiz_gap" in msg:
            payload["maps_iso_horiz_gap"] = max(-120, min(120, int(msg["maps_iso_horiz_gap"])))
        if "maps_iso_focus" in msg:
            v = msg["maps_iso_focus"]
            payload["maps_iso_focus"] = int(v) if v is not None else None
        if "overview_iso_floor_gap" in msg:
            # The Overview's, Calibration's, the Atlas's, Pure Live's and Traceback's sliders, widened 2026-12-13 to the
            # Atlas's fit (atlas_fit.js SPACING 60-420, SIDEWAYS ±520): Fit to screen's answer is kept by Save.
            payload["overview_iso_floor_gap"] = max(60, min(420, int(msg["overview_iso_floor_gap"])))
        if "overview_iso_horiz_gap" in msg:
            payload["overview_iso_horiz_gap"] = max(-520, min(520, int(msg["overview_iso_horiz_gap"])))
        if "overview_iso_focus" in msg:
            v = msg["overview_iso_focus"]
            payload["overview_iso_focus"] = int(v) if v is not None else None
        if "atlas_3d_sun_angle" in msg:
            payload["atlas_3d_sun_angle"] = max(0.0, min(90.0, float(msg["atlas_3d_sun_angle"])))
        if "overview_iso_zoom" in msg:
            payload["overview_iso_zoom"] = max(0.4, min(2.5, float(msg["overview_iso_zoom"])))
        if "lights_hidden" in msg:
            payload["lights_hidden"] = _texts(msg["lights_hidden"])
        if "atlas_excluded_entities" in msg:
            payload["atlas_excluded_entities"] = _texts(msg["atlas_excluded_entities"])
        if "atlas_included_entities" in msg:
            payload["atlas_included_entities"] = _texts(msg["atlas_included_entities"])
        # Atlas outdoor weather: each entity setting holds an id of the one
        # domain(s) it can use, or "" (none / automatic). Anything else is
        # stored as "" — a bad value turns into the fallback, never an error.
        for _wkey, _wdoms in _WEATHER_ENTITY_DOMAINS.items():
            if _wkey in msg:
                payload[_wkey] = _weather_entity(msg[_wkey], _wdoms)
        if "atlas_weather_strength" in msg:
            payload["atlas_weather_strength"] = _weather_strength(msg["atlas_weather_strength"])
        # Wall screens (settings_store: wall_*): kept to what a real wall can be.
        if "wall_screen_in" in msg:
            payload["wall_screen_in"] = _clamped(msg["wall_screen_in"], 10, 120, 0.0, zero_ok=True)
        if "wall_distance_m" in msg:
            payload["wall_distance_m"] = _clamped(msg["wall_distance_m"], 0.3, 10, 2.5)
        if "wall_text_arcmin" in msg:
            payload["wall_text_arcmin"] = _clamped(msg["wall_text_arcmin"], 14, 36, 20.0)
        if "wall_night_dim" in msg:
            payload["wall_night_dim"] = _clamped(msg["wall_night_dim"], 0, 0.7, 0.0)
        if "wall_floor_cycle_s" in msg:
            payload["wall_floor_cycle_s"] = int(_clamped(msg["wall_floor_cycle_s"], 10, 600, 0, zero_ok=True))
        if "atlas_3d_quality" in msg:
            payload["atlas_3d_quality"] = _atlas_3d_quality(msg["atlas_3d_quality"])
        if "atlas_3d_look" in msg:
            payload["atlas_3d_look"] = _atlas_3d_look(msg["atlas_3d_look"])
        if "atlas_3d_ai_task_entity" in msg:
            payload["atlas_3d_ai_task_entity"] = _atlas_3d_ai_task(msg["atlas_3d_ai_task_entity"])
        if "atlas_3d_ai_task_entity" in msg or "atlas_3d_ai_task_backup_entity" in msg:
            # The backup AI Task: an ai_task.* that is not the main one. A main
            # changed to the backup's own entity leaves no backup.
            _have = (st.data if st is not None else {}) or {}
            _main = payload.get("atlas_3d_ai_task_entity", _have.get("atlas_3d_ai_task_entity"))
            _bk = _atlas_3d_ai_task_backup(
                msg.get("atlas_3d_ai_task_backup_entity", _have.get("atlas_3d_ai_task_backup_entity")), _main)
            if "atlas_3d_ai_task_backup_entity" in msg or _bk != (_have.get("atlas_3d_ai_task_backup_entity") or ""):
                payload["atlas_3d_ai_task_backup_entity"] = _bk
        if "atlas_3d_home_idle_s" in msg:
            payload["atlas_3d_home_idle_s"] = _atlas_3d_idle(msg["atlas_3d_home_idle_s"])
        if "ai_plan_build_enabled" in msg and bool(msg["ai_plan_build_enabled"]) != (((st.data if st is not None else {}) or {}).get("ai_plan_build_enabled") is True):
            # Build from plans (experimental): the switch changed (design 10).
            from .report import bump as _t_bump  # noqa: PLC0415
            _plan_event = f"plan_build_setting:{'on' if msg['ai_plan_build_enabled'] else 'off'}"
            once_accepted.append(lambda: _t_bump(engine, _plan_event))
        if "ai_map_wizard" in msg and isinstance(msg["ai_map_wizard"], dict):
            # Let Claude draw your rooms: only the keys the helper keeps (ai_wizard.clean_wizard).
            from .ai_wizard import clean_wizard  # noqa: PLC0415
            payload["ai_map_wizard"] = clean_wizard(msg["ai_map_wizard"])
        if "atlas_3d_carries" in msg and isinstance(msg["atlas_3d_carries"], dict):
            # A non-dict is ignored, never stored as empty (light_shapes' rule).
            payload["atlas_3d_carries"] = _atlas_3d_carries(msg["atlas_3d_carries"])
        if "atlas_3d_director" in msg and isinstance(msg["atlas_3d_director"], list):
            # A non-list is ignored, never stored as empty (carries' rule).
            payload["atlas_3d_director"] = _atlas_3d_director(msg["atlas_3d_director"])
        if "atlas_3d_director_people" in msg and isinstance(msg["atlas_3d_director_people"], list):
            payload["atlas_3d_director_people"] = _atlas_3d_director_people(msg["atlas_3d_director_people"])
        if "ble_max_age_s" in msg:
            payload["ble_max_age_s"] = max(30, min(14400, int(msg["ble_max_age_s"])))
        # ── Radio map / heatmap visualization controls (v0.15.x) ──────────
        if "heatmap_gain" in msg:
            payload["heatmap_gain"] = max(-20, min(20, int(msg["heatmap_gain"])))
        if "heatmap_contrast" in msg:
            payload["heatmap_contrast"] = max(-15, min(15, int(msg["heatmap_contrast"])))
        if "distortion_intensity" in msg:
            payload["distortion_intensity"] = max(0, min(100, int(msg["distortion_intensity"])))
        if "heatmap_source" in msg:
            payload["heatmap_source"] = max(0, min(100, int(msg["heatmap_source"])))
        if "scanner_offsets" in msg:
            raw = msg["scanner_offsets"]
            if isinstance(raw, dict):
                try:
                    _offsets = {str(k): float(v) for k, v in raw.items()}
                except (TypeError, ValueError, OverflowError):
                    _offsets = None
                if _offsets is None or not all(math.isfinite(v) for v in _offsets.values()):
                    raise CommandError("invalid", "Each receiver's signal adjustment must be a number of dB.")
                payload["scanner_offsets"] = _offsets
        if "excluded_objects" in msg:
            # Stable identity keys only. Sorted and de-duplicated so the stored
            # list stays readable — this is a setting people hand-edit and paste
            # between installs.
            raw = msg["excluded_objects"]
            payload["excluded_objects"] = (
                sorted({str(x).strip() for x in raw if isinstance(x, str) and x.strip()})
                if isinstance(raw, list) else []
            )
        if "ingest_rules" in msg:
            # Kept as given apart from the shape check — IngestPolicy is the one
            # thing that interprets a rule, and validating the meaning in two
            # places is how the two come to disagree. A rule that matches
            # nothing is dropped there, not silently stored as a live rule here.
            raw = msg["ingest_rules"]
            payload["ingest_rules"] = (
                [r for r in raw if isinstance(r, dict) and isinstance(r.get("match"), dict)]
                if isinstance(raw, list) else []
            )
        if "scanner_min_rssi" in msg:
            # Opt-in per-receiver minimum signal; anything not a source with a
            # whole dBm in range is dropped (an empty dict turns every floor off).
            from .presence_rules import clean_floors  # noqa: PLC0415
            payload["scanner_min_rssi"] = clean_floors(msg["scanner_min_rssi"])
        if "excluded_scanners" in msg:
            raw = msg["excluded_scanners"]
            payload["excluded_scanners"] = (
                sorted({str(x) for x in raw if isinstance(x, str) and x.strip()})
                if isinstance(raw, list) else []
            )
            from .settings_store import excluded_since_kept  # noqa: PLC0415
            payload["excluded_since"] = excluded_since_kept(
                st.data.get("excluded_since"), payload["excluded_scanners"], time.time())
        if "excluded_keep_off" in msg:
            # "Keep it off" on the reminder: that receiver's is silent until it is switched off again. One that is not
            # switched off has nothing to keep.
            _since = payload.get("excluded_since", st.data.get("excluded_since")) or {}
            _src = msg["excluded_keep_off"]
            if _src in _since:
                payload["excluded_since"] = {**_since, _src: {**_since[_src], "keep_off": True}}
        if "lights_showcase" in msg:
            payload["lights_showcase"] = bool(msg["lights_showcase"])
            was_on = bool(st.data.get("lights_showcase"))
            if payload["lights_showcase"] and not was_on:
                from .report import bump as _bump  # noqa: PLC0415
                once_accepted.append(lambda: _bump(engine, "showcase_on"))
                if (not st.data.get("lights_showcase_seen") and "lights_showcase_theme" not in msg
                        and st.data.get("lights_showcase_theme", "classic") == "classic" and _forested_home(engine.home)):
                    payload["lights_showcase_theme"] = "west_coast_forest"
                    once_accepted.append(lambda: _bump(engine, "showcase_forest_default"))
            if payload["lights_showcase"] or was_on:   # it has been used: from now on the look is theirs
                payload["lights_showcase_seen"] = True
        if "lights_hide_untouched" in msg:
            payload["lights_hide_untouched"] = bool(msg["lights_hide_untouched"])
        if "lights_hide_device_codes" in msg:
            payload["lights_hide_device_codes"] = bool(msg["lights_hide_device_codes"])
        if "lights_show_beacons" in msg:
            payload["lights_show_beacons"] = bool(msg["lights_show_beacons"])
        if "lights_fit_rooms" in msg:
            payload["lights_fit_rooms"] = bool(msg["lights_fit_rooms"])
        if "atlas_layout_v2" in msg:
            payload["atlas_layout_v2"] = bool(msg["atlas_layout_v2"])
        if "traceback_house_focus" in msg:
            payload["traceback_house_focus"] = max(0, min(64, int(msg["traceback_house_focus"])))
        # Guest tags (guest_tags.py): admin only — they track a person.
        if "guest_tags_enabled" in msg or "guest_retention_days" in msg:
            if "guest_tags_enabled" in msg:
                payload["guest_tags_enabled"] = bool(msg["guest_tags_enabled"])
            if "guest_retention_days" in msg:
                from .guest_tags import RETENTION_CHOICES as _GRC  # noqa: PLC0415
                _days = int(msg["guest_retention_days"])
                if _days not in _GRC:
                    raise CommandError("invalid_format", "Keep finished stays for 0, 7, 30 or 90 days")
                payload["guest_retention_days"] = _days
        # Room controls' matches (views/room_controls.js): an administrator's, as the frontend's Save is.
        if "room_audio_matches" in msg or "room_audio_ha_speakers" in msg or "room_audio_matched" in msg \
                or "room_audio_speakers" in msg or "room_audio_sources" in msg or "room_audio_limits" in msg:
            # The owner's tidy-up in the same card: each player's sources and its volume limit.
            if "room_audio_sources" in msg:
                payload["room_audio_sources"] = clean_room_audio_sources(msg["room_audio_sources"])
            if "room_audio_limits" in msg:
                payload["room_audio_limits"] = clean_room_audio_limits(msg["room_audio_limits"])
            if "room_audio_ha_speakers" in msg:
                payload["room_audio_ha_speakers"] = bool(msg["room_audio_ha_speakers"])
            if "room_audio_matched" in msg:
                payload["room_audio_matched"] = bool(msg["room_audio_matched"])
            if "room_audio_speakers" in msg:
                payload["room_audio_speakers"] = bool(msg["room_audio_speakers"])
        if "lights_isolux" in msg:
            payload["lights_isolux"] = bool(msg["lights_isolux"])
        if "lights_automorph_enabled" in msg:
            payload["lights_automorph_enabled"] = bool(msg["lights_automorph_enabled"])
        if "lights_automorph_room_pct" in msg:
            payload["lights_automorph_room_pct"] = max(0, min(100, int(msg["lights_automorph_room_pct"])))
        if "lights_automorph_hardness" in msg:
            payload["lights_automorph_hardness"] = max(-100, min(100, int(msg["lights_automorph_hardness"])))
        if "lights_automorph_style" in msg:
            payload["lights_automorph_style"] = _normalize_automorph_style(msg["lights_automorph_style"])
        if "lights_automorph_subtlety" in msg:
            payload["lights_automorph_subtlety"] = max(0, min(100, int(msg["lights_automorph_subtlety"])))
        if "lights_showcase_theme" in msg:
            payload["lights_showcase_theme"] = _normalize_showcase_theme(msg["lights_showcase_theme"])
        if "lights_showcase_presets" in msg:
            payload["lights_showcase_presets"] = _sanitize_showcase_presets(msg["lights_showcase_presets"])
        if "whole_house_presets" in msg:
            payload["whole_house_presets"] = _sanitize_whole_house_presets(msg["whole_house_presets"])
        if "light_shapes" in msg and isinstance(msg["light_shapes"], dict):
            # A non-dict is ignored, not stored as empty — same discipline
            # as every other dict-shaped setting here: a malformed payload
            # must never wipe out what's already saved.
            payload["light_shapes"] = _sanitize_light_shapes(msg["light_shapes"])
        if "light_type_overrides" in msg:
            # entity_id -> forced class (wled/partition/plain), same discipline
            # as light_shapes above: closed vocabulary, light.* keys only,
            # "auto" is expressed by omitting the entity. A Pro feature — the
            # frontend only offers the control at pro and ignores the stored
            # map below pro, but the storage itself is tier-blind like every
            # other setting (data survives a lapsed licence).
            raw = msg["light_type_overrides"]
            if isinstance(raw, dict):
                payload["light_type_overrides"] = {
                    str(k): str(v) for k, v in raw.items()
                    if str(v) in LIGHT_TYPE_OVERRIDE_KINDS and str(k).startswith("light.")
                }
        if "door_opener_ids" in msg:
            # A flat allowlist of DOMAINS only (cover., switch., button., script.): membership itself is the whole
            # signal, as the legacy handler's comment says.
            raw = msg["door_opener_ids"]
            if isinstance(raw, list):
                payload["door_opener_ids"] = sorted({
                    str(eid) for eid in raw
                    if isinstance(eid, str) and eid.startswith(("cover.", "switch.", "button.", "script."))
                })
        if "door_composites" in msg:
            # The receipt for Devices -> Door Openers' "build from relays"
            # wizard. The frontend owns the shape entirely; the backend only
            # keeps entries that are at minimum a dict with a string "id".
            raw = msg["door_composites"]
            if isinstance(raw, list):
                payload["door_composites"] = [
                    c for c in raw if isinstance(c, dict) and isinstance(c.get("id"), str)
                ]
        if "object_history_days" in msg:
            _days = int(msg["object_history_days"])
            payload["object_history_days"] = (
                _days if _days in _OBJECT_HISTORY_DAY_CHOICES else _OBJECT_HISTORY_DAYS_DEFAULT
            )
        if "adaptive_learning_enabled" in msg:
            payload["adaptive_learning_enabled"] = bool(msg["adaptive_learning_enabled"])
        if "adaptive_floor_detection" in msg:
            payload["adaptive_floor_detection"] = bool(msg["adaptive_floor_detection"])
        if "advanced_extra_tabs" in msg:
            valid = {"devices","bluetooth","presence","monitor","qa","sandbox"}
            if not all(isinstance(t, str) for t in msg["advanced_extra_tabs"]):
                raise CommandError("invalid_format", "The tabs to add must be a list of tab names.")
            payload["advanced_extra_tabs"] = [t for t in msg["advanced_extra_tabs"] if t in valid]
        if "ui_skin" in msg:
            # Anything unrecognised falls back to classic, so a bad value can
            # never leave someone stranded on a skin that failed to load.
            _skin = str(msg["ui_skin"] or "").strip().lower()
            payload["ui_skin"] = _skin if _skin in ("classic", "2025") else "classic"
        if "theme_palette" in msg:
            # day_theme.js PALETTES; anything else is Night.
            _pal = str(msg["theme_palette"] or "").strip().lower()
            payload["theme_palette"] = _pal if _pal in ("graphite", "ocean", "dusk", "contrast") else ""
        for key in ("ha_entity_tracker_enabled", "ha_entity_area_enabled",
                    "ha_entity_distance_enabled", "ha_entity_scanner_distance_enabled",
                    "mqtt_publish_enabled", "espresense_mqtt_enabled", "tasmota_ble_enabled", "aggressive_ble_reseed",
                    "ha_entity_occupancy_enabled", "subzones_enabled", "screens_remote_enabled",
                    "overview_atlas", "lights_panel_enabled", "panels_admin_only", "atlas_emergency_button", "atlas_live_colours", "bermuda_ignore", "bright_reveal_presence",
                    "atlas_weather_enabled", "atlas_alert_pulse", "emergency_notify", "atlas_heatmap_enabled", "atlas_audio_enabled", "atlas_shades_enabled", "atlas_thermostats_enabled",
                    "atlas_3d_enabled", "atlas_3d_people", "atlas_3d_tags", "atlas_3d_library",
                    "atlas_3d_weather", "atlas_3d_sun_follow", "atlas_3d_showcase", "atlas_3d_contrast", "ai_photos_enabled", "ai_stairs_enabled", "ai_plans_enabled", "ai_plan_build_enabled",
                    "tags_room_events_enabled", "tags_nfc_identify_enabled",
                    "tags_phone_autolink_enabled", "quiet_mode", "units_feet", "light_theme", "day_theme", "theme_follow_sun", "wall_pixel_shift", "wall_fully",
                    "beacon_auto_calibrate", "beacon_auto_told", "receiver_beacons", "overview_persistent_pins", "overview_show_walls",
                    "overview_show_outdoor", "overview_show_trails",
                    "overview_2d_mode", "beacon_profiling_enabled",
                    "walk_to_identify_enabled",
                    "radio_map_enabled", "distortion_map_enabled",
                    "roomplan_import_enabled", "vacuum_import_enabled",
                    "rssi_capture_enabled",
                    "phone_wizard_enabled", "iphone_irk_guide", "mac_rotation_bridging",
                    "apple_auto_classify", "low_memory_mode", "optimize_for_scale", "ripple_enabled",
                    "lights_follow_enabled"):
            if key in msg:
                payload[key] = bool(msg[key])
        if "beacon_auto_calibrate" in payload:
            # Pressed, on or off: somebody's choice from here on (settings_store.auto_points_stamp, the usage report).
            payload["beacon_auto_by"] = "chosen"
        if "atlas_3d_enabled" in payload:
            # Live Aboard switched, on or off: a choice, so the free basics' once never runs over it
            # (settings_store.free_basics_3d_once).
            payload["atlas_3d_default_v1_applied"] = True
        if "forensics_enabled" in msg:
            # Enabling requires an activated key with PadSpan Pro or the
            # Forensics add-on (set via padspan_ha/forensics_license_activate).
            # Disabling is always allowed.
            _want = bool(msg["forensics_enabled"])
            if _want and not _addon_after(engine, msg, "forensics"):
                _want = False      # same gate as everywhere else: expiry included
            payload["forensics_enabled"] = _want
        if "forensics_retention_days" in msg:
            from .forensics_store import RETENTION_CHOICES, DEFAULT_RETENTION_DAYS  # noqa: PLC0415
            _fd = int(msg["forensics_retention_days"])
            payload["forensics_retention_days"] = _fd if _fd in RETENTION_CHOICES else DEFAULT_RETENTION_DAYS
        if "rssi_capture_retention_days" in msg:
            from .capture_store import RETENTION_CHOICES as _CAP_RC, DEFAULT_RETENTION_DAYS as _CAP_RD  # noqa: PLC0415
            _cd = int(msg["rssi_capture_retention_days"])
            payload["rssi_capture_retention_days"] = _cd if _cd in _CAP_RC else _CAP_RD
        if "presence_poll_interval_s" in msg:
            payload["presence_poll_interval_s"] = max(1, min(60, int(msg["presence_poll_interval_s"])))
        if "ble_reseed_interval_s" in msg:
            payload["ble_reseed_interval_s"] = max(1, min(60, int(msg["ble_reseed_interval_s"])))
        if "positioning_algorithm" in msg:
            algo = str(msg["positioning_algorithm"]).strip().lower()
            if algo not in ("knn", "rf"):
                raise CommandError("invalid_format",
                                   'The positioning method is "knn" (matched to calibration points) '
                                   'or "rf" (the learned model)')
            payload["positioning_algorithm"] = algo
        if "beacon_tune_disabled" in msg:
            payload["beacon_tune_disabled"] = _texts(msg["beacon_tune_disabled"])
        if "beacon_group_overrides" in msg:
            payload["beacon_group_overrides"] = _text_map(msg["beacon_group_overrides"])
        if "distance_stationary_devices" in msg:
            payload["distance_stationary_devices"] = _texts(msg["distance_stationary_devices"])
        if "onboarding_completed" in msg:
            payload["onboarding_completed"] = bool(msg["onboarding_completed"])
        if "accuracy_tips_hidden" in msg:
            from .setup_checks import TIPS as _TIPS  # noqa: PLC0415
            raw = msg["accuracy_tips_hidden"]
            payload["accuracy_tips_hidden"] = sorted({str(x) for x in raw if str(x) in _TIPS or str(x) == "all"}) if isinstance(raw, list) else []
        if "setup_progress" in msg:
            from .setup_checks import clean_setup_progress  # noqa: PLC0415
            payload["setup_progress"] = clean_setup_progress(msg["setup_progress"])
        if "tips_enabled" in msg:
            # The whole house's tips: an administrator's call. Anyone else's "No more tips" is their own browser's
            # (views/tips.js localOff); their dismissals still go in tips_state, which only grows.
            payload["tips_enabled"] = bool(msg["tips_enabled"])
        if "tips_state" in msg:
            # Added to what is kept, never in place of it (tips.merge_state): a browser's stale copy, another
            # device's or an empty {} can't bring a seen tip back.
            from .tips import merge_state as _merge_tips  # noqa: PLC0415
            payload["tips_state"] = _merge_tips(st.data.get("tips_state"), msg["tips_state"])
        if "espresense_room_map" in msg:
            payload["espresense_room_map"] = _text_map(msg["espresense_room_map"])
        # ── Occupancy estimation controls ──────────────────────────────────
        if "occupancy_multiplier" in msg:
            payload["occupancy_multiplier"] = max(0.5, min(10.0, float(msg["occupancy_multiplier"])))
        if "occupancy_dwell_min" in msg:
            payload["occupancy_dwell_min"] = max(0.0, min(60.0, float(msg["occupancy_dwell_min"])))
        if "occupancy_cluster_threshold" in msg:
            payload["occupancy_cluster_threshold"] = max(2.0, min(30.0, float(msg["occupancy_cluster_threshold"])))
        if "occupancy_hybrid_enabled" in msg:
            payload["occupancy_hybrid_enabled"] = bool(msg["occupancy_hybrid_enabled"])
        if "padspan_automations" in msg:
            # Validate and sanitize each rule. Security-relevant, not just
            # tidy input: the solver executes these unattended on a BLE
            # arrive/depart trigger, so only turn_on/turn_off against light./
            # switch./scene./script. entities is kept, the same allowlist that
            # the UI offers, enforced here rather than trusted from the client.
            _clean_rules = []
            for r in (msg["padspan_automations"] or []):
                if not isinstance(r, dict):
                    continue
                _action = str(r.get("action", ""))[:20]
                _eid = str(r.get("entity_id", ""))[:120]
                _domain = _eid.split(".", 1)[0] if "." in _eid else ""
                if _action not in ("turn_on", "turn_off") or _domain not in (
                    "light", "switch", "scene", "script"
                ):
                    continue
                if _domain == "scene" and _action == "turn_off":
                    continue  # HA has no scene.turn_off: the rule could never run
                _clean_rules.append({
                    "id": str(r.get("id", "")),
                    "trigger": str(r.get("trigger", ""))[:10],
                    "device_key": str(r.get("device_key", "")),
                    "device_label": str(r.get("device_label", ""))[:80],
                    "action": _action,
                    "entity_id": _eid,
                    "enabled": bool(r.get("enabled", True)),
                })
            payload["padspan_automations"] = _clean_rules
        # Every key is accepted. The steps set aside run now, in the order
        # their keys were read, and before the save as they always have: each
        # reads the settings as they were before this message.
        for _step in once_accepted:
            _stepped = _step()
            if inspect.isawaitable(_stepped):
                await _stepped
        # A Follow or Unfollow is merged into the list as it is NOW, after the steps above waited: one
        # from another screen in between is kept.
        if _follow_merge is not None and "followed_addrs" not in msg:
            payload["followed_addrs"] = _follow_merge(st.data.get("followed_addrs") or [])
        # The bridge reads each value from before the save for its own acts, such as the licence check after a
        # change of telemetry_enabled.
        before = {key: copy.deepcopy(st.data[key]) if key in st.data else None for key in payload}
        await st.async_set(**payload)

        # ── Live Aboard turned on → its heights join the placement records
        # (house3d_heights.py: a no-op when there is nothing left to move).
        if msg.get("atlas_3d_enabled") is True:
            from .house3d_heights import async_move_heights  # noqa: PLC0415
            engine.async_create_task(async_move_heights(engine))

        # ── The ignored devices lose every place they hold: their pins, their
        # beacons on each plan, their calibration points (ignored_strip.py, T0389).
        if "excluded_objects" in payload:
            try:
                from .ignored_strip import async_strip_ignored  # noqa: PLC0415
                await async_strip_ignored(engine, payload["excluded_objects"])
            except Exception:
                _quiet_error("ws_settings:strip_ignored")

        # ── Guest tags turned on or off: the guest-home entity and the panel follow.
        if "guest_tags_enabled" in payload:
            from .guest_tags import refresh as _guest_refresh  # noqa: PLC0415
            _guest_refresh(engine)

        # ── Excluded scanners changed → retrain the forest (issue #59) ───────
        # k-NN masks per query, but the Random Forest bakes its feature columns
        # in at training time: without a retrain the masked scanner would keep
        # its column (and its influence on every split) until the next
        # calibration edit. Retraining reads the new exclusion set and rebuilds
        # from the untouched stored samples, so this is reversible either way.
        # It trains (in the background) only when the setting uses the forest;
        # otherwise it is marked out of date.
        if "excluded_scanners" in msg:
            try:
                _cal_ex = engine.data.get(DOMAIN, {}).get(DATA_CALIBRATION)
                if _cal_ex:
                    _cal_ex.rf_points_changed()
            except Exception as _ex_err:
                _quiet_error("ws_settings:set_excluded_scanners")
                _LOGGER.debug("Excluded-scanner retrain: %s", _ex_err)

        # ── Positioning switched to the Random Forest → it trains now, in the
        # background, after the save so it reads the new setting; positioning
        # matches calibration points (k-NN) until it is trained.
        if payload.get("positioning_algorithm") == "rf":
            try:
                _cal_rf = engine.data.get(DOMAIN, {}).get(DATA_CALIBRATION)
                if _cal_rf:
                    _cal_rf.rf_train_if_used()
            except Exception as _rf_err:
                _quiet_error("ws_settings:set_positioning_algorithm")
                _LOGGER.debug("Random Forest training on switch: %s", _rf_err)
    _invalidate_snapshot_cache(engine)
    return {"written": payload, "before": before}


# Every engine key the command reads as a number: each engine key of the legacy tuple, in its order. A value that
# reads as a number but is not a finite one (the text "nan" or "inf") is refused for all of them alike. The part
# number-keys of tools/conversion/static_checks.py holds this tuple to the legacy tuple without the bridge's keys.
_NUMBER_KEYS = (
    "room_change_delay_s", "away_timeout_m", "thing_away_timeout_h",
    "ref_power", "path_loss_exp", "kalman_q", "kalman_r",
    "hold_last_room_s", "assumed_device_height_m",
    "health_reminder_last_ts", "maps_iso_floor_gap", "maps_iso_horiz_gap", "maps_iso_focus",
    "overview_iso_floor_gap", "overview_iso_horiz_gap", "overview_iso_focus", "overview_iso_zoom",
    "atlas_weather_strength", "wall_screen_in", "wall_distance_m", "wall_text_arcmin", "wall_night_dim",
    "wall_floor_cycle_s", "atlas_3d_home_idle_s",
    "lights_automorph_room_pct", "lights_automorph_hardness", "lights_automorph_subtlety",
    "traceback_house_focus",
    "presence_poll_interval_s", "ble_reseed_interval_s", "object_history_days", "guest_retention_days",
    "forensics_retention_days", "rssi_capture_retention_days", "ble_max_age_s", "occupancy_cluster_threshold",
    "occupancy_multiplier", "occupancy_dwell_min",
    "heatmap_gain", "heatmap_contrast", "distortion_intensity", "heatmap_source",
)


def _addon_after(engine: Engine, msg: dict[str, Any], name: str) -> bool:
    """Add-on `name` at the tier that this message leaves. The bridge adds the field `addon_after` only when the
    message that it got holds license_tier_override: then the bridge's answer for `name` decides, so the same message
    gives the same result each time. Otherwise the engine's last answer of the input `features` decides."""
    from .licence import hass_addon_allowed  # noqa: PLC0415
    after = msg.get("addon_after")
    if isinstance(after, dict) and name in after:
        return bool(after[name])
    return hass_addon_allowed(engine, name)


def _forested_home(home: Any) -> bool:
    """Germany and other heavily forested countries, or the Pacific Northwest's coast (coastal BC, Washington, Oregon,
    far northern California). Read from Home Assistant's own settings in the input `home`: nothing leaves the house."""
    cfg = home if isinstance(home, dict) else {}
    country = cfg.get("country")
    if isinstance(country, str) and country.strip().upper() in _FOREST_COUNTRIES:
        return True
    try:
        lat, lon = float(cfg["latitude"]), float(cfg["longitude"])
    except (KeyError, TypeError, ValueError):
        return False
    return 40.0 <= lat <= 60.0 and -135.0 <= lon <= -120.5


_MEDIA_PLAYER_RE = re.compile(r"^media_player\.[a-z0-9_]{1,200}$")


def _source_names(raw: Any) -> list[str]:
    """A list of source names as kept: strings, each once, at most 100 of them, none longer than 100."""
    out: list[str] = []
    for s in raw[:100] if isinstance(raw, list) else []:
        if isinstance(s, str) and s and len(s) <= 100 and s not in out:
            out.append(s)
    return out


def clean_room_audio_sources(raw: Any) -> dict[str, dict[str, Any]]:
    """The owner's tidy-up of each player's sources (views/room_controls.js cleanSources): {media_player entity id:
    {names: {source: label}, hidden: [source], order: [source]}}; a label is trimmed and at most 60 long, one equal to
    its source is dropped; a player with nothing left is left out. Anything else is dropped."""
    out: dict[str, dict[str, Any]] = {}
    if not isinstance(raw, dict):
        return out
    for eid, conf in list(raw.items())[:200]:
        if not isinstance(eid, str) or not _MEDIA_PLAYER_RE.match(eid) or not isinstance(conf, dict):
            continue
        names: dict[str, str] = {}
        if isinstance(conf.get("names"), dict):
            for src, label in list(conf["names"].items())[:100]:
                if isinstance(src, str) and src and len(src) <= 100 and isinstance(label, str) and label.strip() \
                        and label.strip() != src:
                    names[src] = label.strip()[:60]
        hidden, order = _source_names(conf.get("hidden")), _source_names(conf.get("order"))
        if names or hidden or order:
            out[eid] = {"names": names, "hidden": hidden, "order": order}
    return out


def clean_room_audio_limits(raw: Any) -> dict[str, float]:
    """Each player's volume limit (views/room_controls.js cleanLimits): {media_player entity id: 0.1..1}, to two
    places. Anything else is dropped (no limit)."""
    out: dict[str, float] = {}
    if not isinstance(raw, dict):
        return out
    for eid, v in list(raw.items())[:200]:
        if isinstance(eid, str) and _MEDIA_PLAYER_RE.match(eid) and isinstance(v, (int, float)) \
                and not isinstance(v, bool) and 0.1 <= v <= 1:
            out[eid] = round(float(v), 2)
    return out


# Shared whitelists — referenced both by the individual lights_automorph_style
# / lights_showcase_theme setters below AND by the Showcase preset sanitizer
# (a preset's saved "values" blob must never let a removed/renamed style or
# theme key persist forever in someone's saved presets), so a new style or
# theme only ever needs adding in ONE Python-side place.
_AUTOMORPH_STYLES = (
    # 2026-09-17: circuit, contour, facet, sumie, stainedglass,
    # constellation, pulse, orbitring, puzzle and shatter removed as
    # near-duplicates of each other and of glow — see AUTOMORPH_STYLE_LABELS
    # in iso_lights.js for why. A saved preset or live setting still naming
    # one falls back to "glow" through _normalize_automorph_style below,
    # exactly as the sanitizer was built for.
    "glow", "blueprint", "nebula", "halo", "spikecrown", "scallop",
    "bloomflower", "geode", "honeycomb", "extrude",
    "shardburst", "origami", "inkbleed", "rosette", "lensflare", "mycelium",
)


_SHOWCASE_THEMES = (
    # 2026-09-16: editorial_minimalist, elevated_blueprint and nightscape
    # were removed as near-duplicates (a similarity pass over all 22 put
    # each within 0.5 of a theme it added nothing to). A saved preset or a
    # live setting still naming one falls back to "classic" through
    # _normalize_showcase_theme, exactly as the sanitizer was built for.
    # tests/test_showcase_registry_parity.py holds this tuple equal to the
    # frontend's SHOWCASE_THEMES so the two can never drift silently again.
    "classic", "cinematic_glass", "neo_hud",
    "ambient_premium", "dataviz_precision", "organic_bioluminescent",
    "material_you", "neon_precision", "luxury_realestate",
    "wabi_sabi", "hygge", "aurora", "automotive_hud", "art_deco",
    "swiss_style", "bauhaus", "holographic", "retro_futurism",
    "obsidian_noir", "west_coast_forest",
)


def _normalize_automorph_style(value: Any) -> str:
    """Lowercase/whitelist an Automorph style key, defaulting to "glow" for
    anything unrecognized (a stale key from a removed style, a hand-edited
    settings file, or garbage input). Shared by the live setter AND the
    Showcase preset sanitizer below, so both fall back the same way — this
    exact bug class (a whitelist check skipped in one of the two places)
    already shipped once, for a sibling setting, before this was extracted."""
    v = str(value or "").strip().lower()
    return v if v in _AUTOMORPH_STYLES else "glow"


def _sanitize_light_shapes(raw: Any) -> dict[str, str]:
    """entity_id -> shape kind. Only known kinds are stored; an unknown
    value would just fall back to the default marker in the frontend, but
    there is no reason to persist junk. "auto" is expressed by omitting the
    entity, so it is never stored.

    CORRECTED 2026-09-19 (Phase 2a registry audit): this used to keep only
    "light."-prefixed keys, unlike light_type_overrides (which is correctly
    light.*-only — a type override only ever makes sense for a light). But
    the Atlas inspector offers this same Shape chooser for EVERY placed
    class, and resolveLightShape (light_codes.js) already applies an
    override generically regardless of class — so picking a shape for a
    fan, a door, or any other non-light entity silently saved nothing
    server-side, with no error shown. No domain check at all now, matching
    what the frontend already does with the value; a fixed-glyph class
    (motion/flood/temp/humidity/air/lock) has nothing to gain from an
    override, but that's a UI decision (the inspector hides the control for
    those — hasFixedGlyph), not something this schema needs to police.
    """
    if not isinstance(raw, dict):
        return {}
    return {
        str(k): str(v) for k, v in raw.items()
        if str(v) in _LIGHT_SHAPE_KINDS and str(k)
    }


# West Coast Forest as the first look where a home stands among forests (the owner,
# 2026-11-03): only the first time Showcase goes on, never over a look someone has.
_FOREST_COUNTRIES = frozenset({"DE", "AT", "CH", "SE", "FI", "NO", "EE", "LV", "SI"})


def _normalize_showcase_theme(value: Any) -> str:
    """The Showcase-theme equivalent of _normalize_automorph_style above —
    same reasoning, same shared use by the live setter and the preset
    sanitizer, defaulting to "classic"."""
    v = str(value or "").strip().lower()
    return v if v in _SHOWCASE_THEMES else "classic"


# Atlas outdoor weather (views/atlas_weather.js): which domains each entity
# setting can hold. "" means none (the rain sensor) or automatic (the first
# weather.*, the detected warning sensors).
_WEATHER_ENTITY_DOMAINS: dict[str, tuple[str, ...]] = {
    "atlas_weather_rain_entity": ("binary_sensor.", "sensor."),
    "atlas_weather_condition_entity": ("weather.",),
    "atlas_weather_warning_entity": ("binary_sensor.", "sensor."),
}


_WEATHER_ENTITY_ID = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")


def _weather_entity(value: Any, domains: tuple[str, ...]) -> str:
    v = str(value or "").strip()
    return v if _WEATHER_ENTITY_ID.match(v) and v.startswith(domains) else ""


# Live Aboard (house3d_store.py): the photo step's AI Task and the quality profile.
_ATLAS_3D_QUALITY = ("auto", "low", "high")


def _atlas_3d_quality(value: Any) -> str:
    v = str(value or "").strip().lower()
    return v if v in _ATLAS_3D_QUALITY else "auto"


# Live Aboard's look: the same as the Atlas (the default), its own, or Studio
# (its own colours under soft light, a sky and a stage).
_ATLAS_3D_LOOK = ("atlas", "own", "studio")


def _atlas_3d_look(value: Any) -> str:
    v = str(value or "").strip().lower()
    return v if v in _ATLAS_3D_LOOK else "atlas"


def _atlas_3d_ai_task(value: Any) -> str:
    """An ai_task.* entity id, or "" (none chosen)."""
    return _weather_entity(value, ("ai_task.",))


def _atlas_3d_ai_task_backup(value: Any, main: Any) -> str:
    """The backup AI Task: an ai_task.* entity id that is not the main one, or "" (no backup)."""
    v = _atlas_3d_ai_task(value)
    return "" if v and v == _atlas_3d_ai_task(main) else v


# The sidebar's Live Aboard goes back to its home view after this long
# untouched (views/live_aboard_panel.js): never, 30 s, 1 min or 5 min.
ATLAS_3D_IDLE_CHOICES = (0, 30, 60, 300)


def _atlas_3d_idle(value: Any) -> int:
    """One of the choices; anything else is the default, 1 min."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 60
    # Infinite or not a number ("inf", "1e400", "nan") is no time: int() of it
    # raised, and the whole save failed with it.
    if not math.isfinite(v):
        return 60
    return int(v) if int(v) == v and int(v) in ATLAS_3D_IDLE_CHOICES else 60


# Who carries what (People & devices, views/live_aboard_people.js): for each
# Home Assistant person, the phones and tags PadSpan tracks that are theirs,
# by the key the live snapshot gives them. Personal: it is kept in this
# install's settings and its backups only, and nothing sends it anywhere.
CARRIES_MAX_PEOPLE, CARRIES_MAX_EACH = 50, 8


_CARRIES_PERSON = re.compile(r"^person\.(?!_)[a-z0-9_]{1,250}(?<!_)$")


_CARRIES_KEY = re.compile(r"^[^\s\x00-\x1f\x7f]{1,160}$")


def _atlas_3d_carries(raw: Any) -> dict[str, list[str]]:
    """{person id: [tracked keys]}: people by their entity id, at most
    CARRIES_MAX_PEOPLE of them and CARRIES_MAX_EACH things each, every key
    plain text with no spaces, in the order picked, once. Anything else is
    dropped; a person with nothing left is left out."""
    out: dict[str, list[str]] = {}
    if not isinstance(raw, dict):
        return out
    for eid, keys in raw.items():
        if len(out) >= CARRIES_MAX_PEOPLE:
            break
        if not isinstance(eid, str) or not _CARRIES_PERSON.match(eid) or not isinstance(keys, list):
            continue
        clean: list[str] = []
        for k in keys:
            if isinstance(k, str) and _CARRIES_KEY.match(k) and k not in clean:
                clean.append(k)
            if len(clean) >= CARRIES_MAX_EACH:
                break
        if clean:
            out[eid] = clean
    return out


# The director (views/live_aboard_director.js): the doorbells, doors, alarms
# and sensors the sidebar's Live Aboard flies to when they go off, each with
# the camera whose snapshot its card shows ("" for none).
DIRECTOR_MAX = 12


DIRECTOR_DOMAINS = ("event", "binary_sensor", "alarm_control_panel")


_DIRECTOR_EID = re.compile(r"^([a-z_]+)\.(?!_)[a-z0-9_]{1,250}(?<!_)$")


def _atlas_3d_director(raw: Any) -> list[dict[str, str]]:
    """[{entity, camera}]: each trigger once, of the three kinds, at most
    DIRECTOR_MAX; a camera that is not camera.* is none. Anything else is
    dropped."""
    out: list[dict[str, str]] = []
    if not isinstance(raw, list):
        return out
    for item in raw:
        if len(out) >= DIRECTOR_MAX:
            break
        if not isinstance(item, dict):
            continue
        eid, cam = item.get("entity"), item.get("camera")
        m = _DIRECTOR_EID.match(eid) if isinstance(eid, str) else None
        if not m or m.group(1) not in DIRECTOR_DOMAINS or any(o["entity"] == eid for o in out):
            continue
        c = cam if isinstance(cam, str) and (cm := _DIRECTOR_EID.match(cam)) and cm.group(1) == "camera" else ""
        out.append({"entity": eid, "camera": c})
    return out


# The director's people (the same Settings row): the people and tags it flies
# to when they go into a room, by the key Live Aboard draws them with (a
# person's entity id, or "beacon:" and the tag's tracked key), each with the
# rooms that count ([] = any room, or a person arriving home). Personal, like
# carries: kept in this install's settings and its backups only.
DIRECTOR_PEOPLE_MAX, DIRECTOR_ROOMS_MAX = 12, 12


_DIRECTOR_ROOM = re.compile(r"^[^\x00-\x1f\x7f]{1,120}$")


def _atlas_3d_director_people(raw: Any) -> list[dict[str, Any]]:
    """[{key, rooms}]: each person or tag once, at most DIRECTOR_PEOPLE_MAX,
    each with at most DIRECTOR_ROOMS_MAX room names, once each. Anything else
    is dropped."""
    out: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        return out
    for item in raw:
        if len(out) >= DIRECTOR_PEOPLE_MAX:
            break
        if not isinstance(item, dict):
            continue
        key, rooms = item.get("key"), item.get("rooms")
        ok = isinstance(key, str) and (bool(_CARRIES_PERSON.match(key)) or (
            key.startswith("beacon:") and bool(_CARRIES_KEY.match(key[len("beacon:"):]))))
        if not ok or any(o["key"] == key for o in out):
            continue
        clean: list[str] = []
        for r in rooms if isinstance(rooms, list) else []:
            if isinstance(r, str) and _DIRECTOR_ROOM.match(r) and r.strip() and r not in clean:
                clean.append(r)
            if len(clean) >= DIRECTOR_ROOMS_MAX:
                break
        out.append({"key": key, "rooms": clean})
    return out


def _clamped(value: Any, lo: float, hi: float, default: float, *, zero_ok: bool = False) -> float:
    """A number kept lo..hi (0 kept too when zero_ok); unreadable is the default."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    if v != v:
        return default
    if zero_ok and v <= 0:
        return 0.0
    return round(max(lo, min(hi, v)), 2)


def _weather_strength(value: Any) -> float:
    """0.5x-1.5x opacity; anything unreadable is the default 1x."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 1.0
    return round(max(0.5, min(1.5, v)), 2) if v == v else 1.0


def _sanitize_showcase_presets(presets_in: Any) -> list[dict[str, Any]]:
    """Named snapshots of the whole Showcase "look" bundle — the owner: "we now
    have thousands of combinations in the mapping, lights setup, we need to
    build a preset system." Each entry's `values` uses the SAME real
    setting keys the live setters above already validate individually, so
    applying a preset is one plain settingsSet(values) call on the frontend
    with no translation layer — and so this is the one place a saved preset
    is defended against a stale/removed style or theme key, a future
    settings-schema change, or hand-edited storage. A standalone function
    (not inlined in the websocket handler) so it can be unit-tested
    directly, without constructing a fake connection/message just to
    exercise a few lines of validation.
    """
    presets_out: list[dict[str, Any]] = []
    if not isinstance(presets_in, list):
        return presets_out
    # The frontend always appends a newly-saved preset LAST — cap from the
    # END (keep the 50 most recent), not the front, or the 51st save
    # silently vanishes while the UI still reports "Saved" (found in
    # review: the old `[:50]` kept exactly the 50 OLD entries and dropped
    # the just-added one every time).
    for p in presets_in[-50:]:
        if not isinstance(p, dict):
            continue
        name = str(p.get("name") or "").strip()[:60]
        vals = p.get("values")
        if not name or not isinstance(vals, dict):
            continue
        try:
            values: dict[str, Any] = {
                "lights_showcase": bool(vals.get("lights_showcase")),
                "lights_showcase_theme": _normalize_showcase_theme(vals.get("lights_showcase_theme")),
                "lights_fit_rooms": bool(vals.get("lights_fit_rooms")),
                "lights_isolux": bool(vals.get("lights_isolux")),
                "lights_show_beacons": bool(vals.get("lights_show_beacons")),
                "lights_hide_device_codes": bool(vals.get("lights_hide_device_codes")),
                "lights_hide_untouched": bool(vals.get("lights_hide_untouched")),
                "lights_automorph_enabled": bool(vals.get("lights_automorph_enabled")),
                "lights_automorph_room_pct": max(0, min(100, int(vals.get("lights_automorph_room_pct") or 0))),
                "lights_automorph_hardness": max(-100, min(100, int(vals.get("lights_automorph_hardness") or 0))),
                "lights_automorph_style": _normalize_automorph_style(vals.get("lights_automorph_style")),
                "lights_automorph_subtlety": max(0, min(100, int(vals.get("lights_automorph_subtlety") or 0))),
            }
            # Layout & view — Floor focus / Spacing / L-R (2026-09-12:
            # "include more elements into this feature"). OPTIONAL, kept only
            # when the preset carries them: a look saved before these existed
            # must keep applying as a pure look, never snap the camera to a
            # default it never asked for. Same clamps as the live setters.
            if vals.get("overview_iso_floor_gap") is not None:
                values["overview_iso_floor_gap"] = max(60, min(420, int(vals["overview_iso_floor_gap"])))
            if vals.get("overview_iso_horiz_gap") is not None:
                values["overview_iso_horiz_gap"] = max(-520, min(520, int(vals["overview_iso_horiz_gap"])))
            if "overview_iso_focus" in vals:
                f = vals["overview_iso_focus"]
                values["overview_iso_focus"] = int(f) if f is not None else None
            if vals.get("overview_iso_zoom") is not None:
                if _not_finite(vals["overview_iso_zoom"]):
                    raise ValueError("a zoom that is not a finite number")
                values["overview_iso_zoom"] = max(0.4, min(2.5, float(vals["overview_iso_zoom"])))
            presets_out.append({"name": name, "values": values})
        except (TypeError, ValueError, OverflowError):
            continue  # one malformed preset must not reject the whole save
    return presets_out


_WHP_MAX_PRESETS = 20


_WHP_MAX_ENTITIES = 300


_WHP_ENTITY_ID = re.compile(r"^(?:light|fan)\.[a-z0-9_]+$")


_WHP_COLOR_ATTRS = {"hs_color": 2, "xy_color": 2, "rgb_color": 3, "rgbw_color": 4, "rgbww_color": 5}


_WHP_COLOR_MODES = frozenset({"onoff", "brightness", "color_temp", "hs", "xy", "rgb", "rgbw", "rgbww", "white"})


def _whp_number(v: Any) -> float | None:
    """A real finite number, or None. bool is an int subclass — refused."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    f = float(v)
    return f if math.isfinite(f) else None


def _sanitize_whole_house_entity(eid: Any, raw: Any) -> dict[str, Any] | None:
    """One entity's saved state in scene.apply shape, or None to drop it.
    Only "on"/"off" are storable — an unavailable/unknown device at capture
    time has no state worth restoring."""
    if not isinstance(eid, str) or not _WHP_ENTITY_ID.match(eid) or not isinstance(raw, dict):
        return None
    state = raw.get("state")
    if state not in ("on", "off"):
        return None
    if state == "off":
        return {"state": "off"}
    out: dict[str, Any] = {"state": "on"}
    if eid.startswith("light."):
        b = _whp_number(raw.get("brightness"))
        if b is not None:
            out["brightness"] = max(1, min(255, int(round(b))))
        mode = raw.get("color_mode")
        if isinstance(mode, str) and mode in _WHP_COLOR_MODES:
            out["color_mode"] = mode
        k = _whp_number(raw.get("color_temp_kelvin"))
        if k is not None:
            out["color_temp_kelvin"] = max(1000, min(12000, int(round(k))))
        for attr, n in _WHP_COLOR_ATTRS.items():
            v = raw.get(attr)
            if isinstance(v, (list, tuple)) and len(v) == n:
                nums = [_whp_number(x) for x in v]
                if all(x is not None for x in nums):
                    out[attr] = [round(x, 4) for x in nums]
        eff = raw.get("effect")
        if isinstance(eff, str) and eff.strip():
            out["effect"] = eff.strip()[:100]
    else:  # fan.
        pct = _whp_number(raw.get("percentage"))
        if pct is not None:
            out["percentage"] = max(0, min(100, int(round(pct))))
        pm = raw.get("preset_mode")
        if isinstance(pm, str) and pm.strip():
            out["preset_mode"] = pm.strip()[:60]
        if isinstance(raw.get("oscillating"), bool):
            out["oscillating"] = raw["oscillating"]
        if raw.get("direction") in ("forward", "reverse"):
            out["direction"] = raw["direction"]
    return out


def _sanitize_whole_house_presets(presets_in: Any) -> list[dict[str, Any]]:
    """Same discipline as _sanitize_showcase_presets: malformed entries are
    dropped without rejecting the rest, names are capped at 60, and the cap
    keeps the NEWEST (the frontend appends a new preset last). A preset left
    with no storable entity at all is dropped — it could restore nothing."""
    out: list[dict[str, Any]] = []
    if not isinstance(presets_in, list):
        return out
    for p in presets_in[-_WHP_MAX_PRESETS:]:
        if not isinstance(p, dict):
            continue
        name = str(p.get("name") or "").strip()[:60]
        ents_in = p.get("entities")
        if not name or not isinstance(ents_in, dict):
            continue
        entities: dict[str, Any] = {}
        for eid, raw in ents_in.items():
            if len(entities) >= _WHP_MAX_ENTITIES:
                break
            clean = _sanitize_whole_house_entity(eid, raw)
            if clean is not None:
                entities[eid] = clean
        if not entities:
            continue
        created = _whp_number(p.get("created_at"))
        out.append({"name": name, "created_at": created if created and created > 0 else 0, "entities": entities})
    return out


def _not_finite(value: Any) -> bool:
    """Whether value reads as a number that is not a finite one ("nan", "inf").
    Nothing (None) and text that is no number at all are not: what a key does
    with those is its own."""
    if value is None:
        return False
    try:
        return not math.isfinite(float(value))
    except (TypeError, ValueError, OverflowError):
        return False


def _unstorable_number(value: Any, depth: int = 0) -> bool:
    """Whether value holds, at any depth, a number no setting can keep: a
    float that is not finite, or a whole number past 64 bits. Nested deeper
    than any setting goes counts as one too (the walk would not end well)."""
    if depth > 40:
        return True
    if isinstance(value, bool):
        return False
    if isinstance(value, float):
        return not math.isfinite(value)
    if isinstance(value, int):
        return not -(2 ** 63) <= value < 2 ** 64
    if isinstance(value, dict):
        return any(_unstorable_number(k) or _unstorable_number(v, depth + 1) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return any(_unstorable_number(v, depth + 1) for v in value)
    return False


def _texts(raw: Any) -> list[str]:
    """The pieces of text in a list, each without the spaces around it, in the
    order given. Anything that is not text, or is empty, is left out."""
    if not isinstance(raw, list):
        return []
    return [x.strip() for x in raw if isinstance(x, str) and x.strip()]


def _text_map(raw: Any) -> dict[str, str]:
    """{text: text} out of a dict, each without the spaces around it. An entry
    whose value is not text, or is empty, is left out."""
    if not isinstance(raw, dict):
        return {}
    return {k.strip(): v.strip() for k, v in raw.items()
            if isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip()}
