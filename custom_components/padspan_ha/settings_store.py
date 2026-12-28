# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
from __future__ import annotations

"""
PadSpan HA — Settings Store
=============================
Persistent UI settings — toggling sample/live mode, tuning BLE parameters
(ref power, path-loss exponent, Kalman Q/R), controlling which
entity types are published, and storing per-scanner RSSI offsets.

All settings live in a single flat dict persisted to
``.storage/padspan_ha.settings``.  Unknown keys from future versions are
preserved on load (merged onto DEFAULT_SETTINGS).
"""


import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .build_info import EDITION
from .const import SETTINGS_STORE_KEY
from .quiet_errors import note as _quiet_error
from .safe_store import async_load_readable
# The engine's part of this module (the engine package's settings_store.py). Each name stays importable from here,
# for this file's own code and for the bridge's other files.
from .engine.padspan_engine.settings_store import (  # noqa: F401
    purpose_ask_kept,
)

_LOGGER = logging.getLogger(__name__)

# The bridge's part of the legacy defaults. The engine's part is DEFAULT_SETTINGS in the engine package's
# settings_store.py, by the owner that tools/conversion/tables/settings.json gives each key.
BRIDGE_DEFAULT_SETTINGS: dict[str, Any] = {
    # Yesterday at home (presence_coordinator.async_send_yesterday_home): one
    # morning message through Home Assistant notify about the day before, from
    # Traceback's frames. Off by default (approved 2026-11-23, free).
    "yesterday_home_enabled": False,
    "yesterday_home_time": "08:00",        # "HH:MM", Home Assistant's time
    "yesterday_home_target": "",           # a notify target (the Follow picker's); "" = a Home Assistant notification
    "yesterday_home_lines": ["comings", "guests", "empty_rooms", "lights", "energy"],   # YESTERDAY_LINES, in that order (energy: only while Energy is on)
    "yesterday_home_sent_day": "",         # backend-only: the day ("YYYY-MM-DD") last told, so a restart never tells it twice
    "telemetry_heard": "",         # where they heard about PadSpan (telemetry.HEARD_WORDS), their own answer; "" = not said
    "telemetry_heard_ask": "",     # that question, once per install: "" never due, "due", "done" (telemetry.heard_ask_due)
    # The trial's end card (views/trial_end.js): shown in the week before the trial key's date, shown on that date (or in
    # the grace days after it), and No thanks (which keeps the second away too). Each saved the moment it is so; never again.
    "trial_end_week_done": False,
    "trial_end_day_done": False,
    "trial_end_no_thanks": False,
    "server_tips_rank": [],        # the update check's ranking of the feature tips (update_check._keep_tips)
    "room_reason_attribute": False,   # OFF by default: a "why this room" attribute on each area sensor (sensor.py)
    # GPS bridge (gap #5, best-in-class roadmap): the fabric's own metre
    # plane has no inherent relationship to true north or a real-world
    # location — these three anchor it, so a tracked object's x_m/y_m can
    # become a real latitude/longitude for HA's map. None until a person
    # sets them; a device_tracker with no origin configured reports no GPS
    # rather than fabricating one at (0, 0).
    "fabric_origin_lat": None,   # latitude of the fabric's (x_m=0, y_m=0) point
    "fabric_origin_lon": None,   # longitude of the fabric's (x_m=0, y_m=0) point
    "fabric_bearing_deg": 0.0,   # compass bearing (clockwise from true north) the fabric's +Y axis points toward
    # MQTT (experimental, off by default)
    "mqtt_publish_enabled": False,
    # ESPresense Companion import (standalone .NET app / HA add-on)
    "espresense_companion_url": "",         # e.g. "http://espresense:8267" — empty = disabled
    "report_locked_key": "",       # sha256 of a FREE licence key granted from 0.38.181 (trial, tester, free year): the usage report stays on while that key is here and unexpired (report_locked_until)
    # Lights follow people (lights_follow.py): off until chosen in Settings; nothing runs while off.
    "lights_follow_enabled": False,
    "lights_follow_rooms": {},     # {room: {lights, off_delay_s, dark, lux_entity, lux_below, quiet, sensors}} — lights_follow.clean_rooms
    "lights_follow_people": {},    # {name (lower case): counts} — a name not here counts, unless a guest tag
    # Room controls on the Atlas (views/room_controls.js): which media players are in which room, in each room's
    # order ({area id: [media_player entity id, ...]}, ws_settings.clean_room_audio_matches), and whether Home
    # Assistant's own speakers are offered beside the whole-house systems. An administrator's; nothing runs from them.
    "room_audio_matches": {},
    # Tell a person (tell.py): off until chosen in Settings; nothing runs while off. An administrator's.
    "tell_enabled": False,
    "tell_tts_entity": "",         # the text-to-speech entity that speaks; "" = the first tts.* entity Home Assistant has
    "tell_quiet": "",              # "HH:MM-HH:MM": nothing is spoken then, the phone instead; "" = no quiet hours
    # Enhanced security (ws_common.require_admin_if_enhanced): off = every
    # command as before; on = only an admin changes the home's shared setup.
    # Only an admin turns it on or off.
    # PadSpan HA and the Atlas in the sidebar for administrators only (#114): panel.py hands it to Home Assistant, which
    # then neither lists them for anyone else nor opens them at their address. An administrator's choice, always.
    "panels_admin_only": False,
    "update_check_enabled": True,  # daily version ping to padspan.traks.ca (see README)
    # When this install first ran PadSpan (epoch seconds), stamped once by
    # async_load. The Overview's one-time trial milestone card waits 7 days
    # from it. An install from before the key existed is stamped on its first
    # load of this version, so its 7 days count from the update, not from
    # when it was really installed — nobody is told on update day.
    "first_seen_ts": 0,
    # Moisture sensors an admin said are not leak sensors (the Atlas's "Not a
    # leak sensor"; Settings lists them with "Count it again"): flood_latch.py
    # never makes a leak alarm of them (issue #112).
    "leak_not_sensors": [],
    # Moisture sensors an admin counts as leak sensors whatever the automatic
    # rules say (Settings: "Count it as a leak sensor"; flood_latch.py).
    "leak_count_anyway": [],
    # A leak, smoke, gas or CO alarm that latches sends one notification, and
    # one when it clears, where Follow alerts go (flood_latch.py). On by
    # default (2026-11-22, owner). Settings → Atlas → Atlas — Mapped Light Control.
    "emergency_notify": True,
    # What "Build furniture from its map" (the robot card) and Furnish's "Place all plain ones" lay out from a robot's
    # map: its rugs, its furniture (beds, sofas, tables, counters). Both on: as it always was. The owner, 2026-12-14:
    # "Add a switch to import rugs in the robovac card and furniture page".
    "robot_build_rugs": True,
    "robot_build_furniture": True,
    "vacation_mode_enabled": False,       # 2026-09-21: acts like an average day from real light history until disabled — see vacation_mode.py
    "vacation_mode_intensity": 100,       # 5-100 — scales every light's on-probability, doubling as an energy-saving mode at low settings
    "vacation_mode_pattern_built_at": 0,  # backend-only: epoch-s of the last pattern rebuild
    "vacation_mode_pattern_until": 0,     # backend-only: epoch-s the pattern's history window ends at (the vacation's start)
    "vacation_mode_enabled_at": 0,        # backend-only: epoch-s this vacation began; 0 while off — the pattern never learns past it
    "vacation_mode_periods": [],          # backend-only: [[start, end], ...] earlier vacations, left out of every pattern build
    "power_teams_colour": {},             # backend-only: {team id, or "team id/light": {"day", "hs" or "kelvin"}} a colour set by hand and kept for its day, so a restart keeps it too
    "power_teams_slept": {},              # backend-only: {team id: "YYYY-MM-DD"} each team's last bedtime, so a restart never runs it twice
    "power_teams_woke": {},               # backend-only: {team id: "YYYY-MM-DD"} each team's last wake-up, so a restart never wakes it twice
    # Energy, the add-on (energy.py; PadSpan Pro or an "energy" key), off by default: off, nothing reads Home
    # Assistant's Energy setup, nothing is sampled, and no Energy view, line, chip or card shows anywhere.
    "energy_enabled": False,              # Settings → Atlas → Energy: Energy on for this house (the Energy view, the ⋯ line's offer, away standby)
    "atlas_energy_enabled": False,        # Atlas, the classic layout: Energy on the map (a room's ⚡ watts, a device's watts) and in a room's card, as the ⋯ list's Energy line does per screen
    "energy_empty_after_min": 15,         # a room nobody has been in this long counts as empty (1-240)
    "energy_always_on": [],               # an administrator's: metered devices expected always on (a fridge, network gear), left out of the empty rooms' watts
    "energy_spikes_enabled": False,       # an administrator's: who was home at spikes (energy data shows routines)
    "atlas_weather_rain_entity": "",      # optional binary_sensor (on = wet) or numeric sensor (> 0 = wet); "" = none
    "atlas_weather_rain_wet_since": 0,    # backend-only: epoch s the rain sensor turned wet, 0 = dry or not known (rain_wet.py); a stuck one is ignored
    "ai_credit_month_usd": 0,             # Settings → AI: the monthly AI credit typed in (US$, ai_usage.py), 0 = none: the line then says no "of your credit"
    "ai_credit_warn_pct": 0,              # Settings → AI: 0 = off (the default), or 50 / 75 / 90: one notice a month past that share of the credit
    "emergency_entities": [],             # the Atlas emergency lighting test's lights, when set; [] = HA's "emergency" groups, else the default rule — see emergency_test.py
    "vacation_mode_tracked_since": 0,     # backend-only: epoch-s from which every vacation span is in vacation_mode_periods (stamped once on upgrade if Vacation Mode ran before spans were recorded; 0 = always) — vacation_mode.py learned_pattern
    "vacation_mode_pattern_attempt": [0, 0],  # backend-only: [enabled_at, epoch-s] of the last build that found nothing usable — retried hourly, not every tick
    "vacation_mode_pattern_for": 0,       # backend-only: the enabled_at a carried-over pattern serves — turned back on within 3 weeks of a trip, it resumes that trip's routine (vacation_mode.resumable)
    "vacation_mode_last_off": {},         # backend-only: {ts, by, via, how} — who last turned Vacation Mode off, for the panel and the turned-off notice
    # Trip options (0.38.172), each off until set — vacation_mode.OPTION_DEFAULTS
    "vacation_mode_dark_only": False,     # lights go on only after sunset (+ offset) and before sunrise
    "vacation_mode_dark_offset_min": 0,   # -60..120 minutes after sunset
    "vacation_mode_end_at": 0,            # epoch-s the trip ends (it turns itself off then); 0 = no end
    "vacation_mode_pause_home": False,    # anyone's person.* at home: nothing is switched until they leave
    "vacation_mode_bedtime": "",          # "HH:MM" (17:00-03:00): lights off from then (±20 min) until 05:00
    "vacation_mode_max_on_min": 0,        # 0 = no limit, else 15-720: a light it turned on goes off after this, and rests as long
    "vacation_mode_max_lights": 0,        # 0 = no limit, else 1-50: at most this many of the pattern's lights on at once
    "vacation_mode_anchors": [],          # up to 10 light entity ids held on over the evening they were really on (last week, or on average); bedtime still ends them
    # 2026-10-31: where each weekday's routine comes from — vacation_mode.build_routine
    "vacation_mode_source": "last_week",  # "last_week": the same day last week | "month": each weekday's average over the last month; fixed for a trip when it is turned on
    "vacation_mode_trip_source": "",      # backend-only: the source the running (or last) trip was turned on with; "" = before the choice existed (the monthly average)
    "vacation_mode_pattern_source": "",   # backend-only: the source vacation_mode_pattern was built from ("" = month)
    "vacation_mode_pattern_prev_source": "",  # backend-only: the same for vacation_mode_pattern_prev
    "vacation_mode_pattern_end": 0,       # backend-only: a resumed trip whose source was changed is learned again from history ending here; 0 = nothing to redo
    # HA entity publishing controls
    "ha_entity_tracker_enabled":          True,
    "ha_entity_area_enabled":             True,
    "ha_entity_distance_enabled":         True,
    "ha_entity_scanner_distance_enabled": True,
    # ESPresense MQTT ingestion (off by default — requires HA MQTT integration)
    "espresense_mqtt_enabled": False,
    "espresense_topic_prefix": "espresense",
    "tasmota_ble_enabled": False,
    # The Atlas sidebar panel (panel.py registers it at setup, so a change
    # takes a Home Assistant restart). On by default (2026-09-28): off, it
    # was the one place the lighting product lives and almost nobody found it.
    "lights_panel_enabled": True,
    "ha_entity_occupancy_enabled": False,  # expose occupancy estimate sensors to HA
    "screens_remote_enabled": False,       # open screens listed, reloaded and spoken to from HA (screens.py)
    "ripple_enabled": False,  # Ripple's Zigbee motion read as Ripple (ripple.py): its add-on (ripple.RIPPLE_ADDON) and on
    # HA Tags integration
    "tags_room_events_enabled": False,     # emit tag_scanned on room changes
    "tags_nfc_identify_enabled": False,    # NFC tap-to-identify BLE objects
    "tags_phone_autolink_enabled": False,  # auto-track phone on NFC scan
    # PadSpan Pro licence (validated against traks.ca/license, product=padspan).
    # Set only via the padspan_ha/forensics_license_activate command.
    "forensics_license_key": "",
    "forensics_license_expires": "",
    # True only for a key minted by padspan_ha/trial_start (the one-time 3-month
    # PadSpan Pro trial; Bright Pro before 2026-10-27). Display-only — licence.py's tier ladder does not read
    # it, a trial key gates identically to a purchased one.
    "license_is_trial": False,
    # This home among the key's homes (licence_homes.py): the token the
    # licence server rotates at each check, and the name the owner gave it.
    "license_home_token": "",
    "license_home_label": "",
    "license_home_status": "",   # the server's last word on this home, when it refused it
    "license_homes_used": 0,     # how many homes the key is on, as the server last said
    # How many of them are PadSpan's (not a home only OS 2 Local for Control4 uses): the reports rule's count, as the
    # server last said (homes_padspan, licence server step 11); None while a server never said (use homes_used).
    "license_homes_padspan": None,
    "license_homes_warning": {},  # past two homes with a report off somewhere: licence_homes.homes_warning
    # This install's own id for the licence server, made once, only where Home
    # Assistant's instance id can't be read (licence_homes.machine_id).
    "license_install_id": "",
    # When the update check and the licence recheck last ran (epoch seconds):
    # one within 20 hours makes the next wait, so a restart does not ask again.
    "server_checked_at": 0,
    # backend-only (addon_report.py): {"licence": the licence word in the last report sent, "moved": the features
    # that moved from free into an add-on which this house used, noted once} — the report's addons.was and .moved
    "addon_report_seen": {},
    "telemetry_install_id": "",
    "telemetry_last_day": "",       # UTC day of the last accepted report (one per day)
    # "Become a tester" (tester.py) — NOT part of the usage report. What the
    # person typed, so they can update it; backend-only (padspan_ha/tester_*),
    # never in settings_get (ws_common._get_settings takes it out). {} = none.
    "tester_signup": {},
    # A free year of Pro the developer invited this install to (pro_invite.py):
    # the token and its last day, or what was answered. Backend-only, like
    # tester_signup; the panel sees pro_invite_open / pro_invite_until.
    "pro_invite": {},
    # The free-Pro offers' on/off switches from the update check's answer
    # (update_check._keep_offers): {"tester": bool, "invite": bool}; {} = all on.
    "server_offers": {},
    "flood_latches": {},       # {binary_sensor entity_id: {triggered_at, expires_at[, notified, end_said, held, still_said]}} — flood_latch.py owns writes
    "zigbee_twins_told": [],   # backend-only: the Zigbee devices in two integrations the admin was told about, once each (zigbee_twins.py)
    "vacation_mode_pattern": {},          # backend-only: {entity_id: {"weekday:HHMM": on_probability}} built from HA's own recorder history
    "wled_teams": [],                     # backend-only (padspan_ha/wled_teams_set): WLED devices that act as one light — see ws_wled.py
    "power_teams": [],                    # backend-only (padspan_ha/power_teams_set): a wall dimmer or switch and the smart bulbs it feeds, as one light — see power_team.py
    "vacation_mode_pattern_prev": {},     # backend-only: the last pattern learned before a vacation — stands in while a new vacation's build finds nothing (vacation_mode.py learned_pattern)
}




def free_basics_3d_due(data: dict[str, Any]) -> bool:
    """Whether free_basics_3d_once has its once still to run: the free basics are on and it never ran here."""
    from . import licence as _licence  # noqa: PLC0415
    return _licence.free_basics() and not data.get("atlas_3d_default_v1_applied")


def free_basics_3d_once(data: dict[str, Any], house3d_written: bool = False) -> bool:
    """Live Aboard on by default, once, while the 3D house's basics are on the
    bottom rung (licence.free_basics, from December 1; before it, this does
    nothing and the file is what it always was). A new install starts with it
    on. It turns on only where "off" was never a choice: no licence key (a key
    had the 3D house to choose), no choice ever stored (a settings_set of
    atlas_3d_enabled, or a settings restore, spends this once:
    ws_settings, ws_backup), and the 3D house's file never written
    (`house3d_written`: an install that had Live Aboard on and turned it off
    has one). Anything else keeps what it has. A screen still opens on the flat
    map until someone picks 3D there, and a screen too slow for it stays flat
    (lights_map.js). Whether it changed anything (atlas_3d_default_v1_applied,
    its once)."""
    if not free_basics_3d_due(data):
        return False
    if not str(data.get("forensics_license_key") or "").strip() and not house3d_written:
        data["atlas_3d_enabled"] = True
    data["atlas_3d_default_v1_applied"] = True
    return True


def trial_state_kept(live: dict[str, Any] | None, other: dict[str, Any] | None = None) -> dict[str, Any]:
    """The trial milestone's two per-install facts, kept through a settings
    restore, a factory reset and a Bright import (`other` is the settings
    coming in; none for a reset). Like the licence, neither is house
    configuration: an answer given anywhere stays given (trial_nudge_done),
    and the install is as old as its earliest real sighting (first_seen_ts,
    the smaller positive value) — so an older backup can neither bring the
    card back nor restart its week."""
    a, b = live or {}, other or {}
    out: dict[str, Any] = {"trial_nudge_done": bool(a.get("trial_nudge_done") or b.get("trial_nudge_done")),
                           "tester_nudge_done": bool(a.get("tester_nudge_done") or b.get("tester_nudge_done")),
                           "launch_card_done": bool(a.get("launch_card_done") or b.get("launch_card_done")),
                           "lifetime_card_done": bool(a.get("lifetime_card_done") or b.get("lifetime_card_done")),
                           "addon_sale_card_done": bool(a.get("addon_sale_card_done") or b.get("addon_sale_card_done")),
                           "boxing_day_card_done": bool(a.get("boxing_day_card_done") or b.get("boxing_day_card_done")),
                           "house3d_free_card_done": bool(a.get("house3d_free_card_done") or b.get("house3d_free_card_done")),
                           "c4local_offer_done": bool(a.get("c4local_offer_done") or b.get("c4local_offer_done")),
                           "trial_end_week_done": bool(a.get("trial_end_week_done") or b.get("trial_end_week_done")),
                           "trial_end_day_done": bool(a.get("trial_end_day_done") or b.get("trial_end_day_done")),
                           "trial_end_no_thanks": bool(a.get("trial_end_no_thanks") or b.get("trial_end_no_thanks"))}
    # A trial that ran here, and the keys the licence server refused: this install's history, so neither a second trial
    # nor a refused key comes back with a restore or a reset. Said only when either side has one.
    if trial_had(a) or trial_had(b):
        out["license_trial_had"] = True
    _refused = refused_keys_merged(a.get("license_refused_keys"), b.get("license_refused_keys"))
    if _refused:
        out["license_refused_keys"] = _refused
    # Feature tips (tips.py): what was shown, dismissed or used is this install's history, merged from both sides
    # (merge_state), so a restore or a reset never brings a seen tip back; and "No more tips" stays: the live switch
    # (this install's choice now) wins, the other side's only where the live settings never had one.
    if a.get("tips_state") or b.get("tips_state"):
        from .tips import merge_state as _merge_tips  # noqa: PLC0415
        out["tips_state"] = _merge_tips(a.get("tips_state"), b.get("tips_state"))
    _tips_on = a.get("tips_enabled") if isinstance(a.get("tips_enabled"), bool) else b.get("tips_enabled")
    if isinstance(_tips_on, bool):
        out["tips_enabled"] = _tips_on
    # The usage report's add-on facts (addon_report.py) are this install's, like its first sighting: kept.
    _ars = next((v for v in (a.get("addon_report_seen"), b.get("addon_report_seen")) if isinstance(v, dict) and v), None)
    if _ars is not None:
        out["addon_report_seen"] = dict(_ars)
    seen = [v for v in (a.get("first_seen_ts"), b.get("first_seen_ts"))
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0]
    if seen:
        out["first_seen_ts"] = min(seen)
    # The code running here did not change with a restore, so there is no new
    # update to announce: the later "what's new" version stands, or the update
    # banner (and its one-time trial line) would show again.
    def _ver(v: Any) -> tuple[int, ...] | None:
        try:
            parts = tuple(int(p) for p in str(v).split("."))
        except (TypeError, ValueError):
            return None
        return parts if len(parts) == 3 else None
    versions = [v for v in (a.get("whatsnew_seen_version"), b.get("whatsnew_seen_version")) if _ver(v)]
    if versions:
        out["whatsnew_seen_version"] = max(versions, key=_ver)
    return out




def licence_key_hash(key: str) -> str:
    import hashlib  # noqa: PLC0415
    return hashlib.sha256(str(key or "").strip().upper().encode()).hexdigest() if str(key or "").strip() else ""


def trial_had(data: dict | None) -> bool:
    """Whether a PadSpan Pro trial ran on this install: noted when one starts or a trial key is seen
    (license_trial_had, True once, backend-only and with no default, as license_plan), or a trial key is here now, or
    the trial's end card was shown or answered No thanks (views/trial_end.js shows it only to a trial key: the record
    of a trial that ended before license_trial_had was noted). The trial is one per home, so none is offered or started
    again (ws_forensics.ws_trial_start; the settings payload's trial_had, views/trial_offer.js trialOfferable). Kept
    through a reset and a restore (trial_state_kept)."""
    d = data or {}
    return (d.get("license_trial_had") is True or d.get("license_is_trial") is True
            or str(d.get("license_plan") or "") == "trial"
            or any(d.get(k) is True for k in ("trial_end_week_done", "trial_end_day_done", "trial_end_no_thanks")))


_REFUSED_KEYS_MAX = 8


def refused_keys_merged(*lists: Any) -> list[str]:
    """license_refused_keys from each side, in order, each hash once, the newest _REFUSED_KEYS_MAX. The list (backend-only,
    no default, as license_plan) holds the licence_key_hash of each key the licence server refused as a key
    (licence.KEY_REFUSALS: ended or unknown), so a restore never brings one back (ws_backup)."""
    out: list[str] = []
    for lst in lists:
        for h in lst if isinstance(lst, list) else []:
            if isinstance(h, str) and len(h) == 64 and h not in out:
                out.append(h)
    return out[-_REFUSED_KEYS_MAX:]


def report_locked_until(data: dict) -> str:
    """The free licence's end ("" when nothing holds the usage report on).
    Every new free licence (the 90-day trial, a tester's two years, a free
    year of Pro) needs the report on, and it stays on until that licence ends
    (2026-10-27). The lock is the key it was given with
    (report_locked_key, a hash): a bought key in its place, or the licence's
    end, lets it go; a free licence from before the rule never had one. The
    same key bought in place (a trial or a free year turned into a paid one)
    lets it go only when the licence server says the key's term is paid for
    (validate's report_free: true; update_check._keep_answer)."""
    from datetime import datetime, timezone  # noqa: PLC0415
    locked = str(data.get("report_locked_key") or "")
    if not locked or locked != licence_key_hash(data.get("forensics_license_key") or ""):
        return ""
    end = str(data.get("forensics_license_expires") or "").strip()
    try:
        exp = datetime.fromisoformat(end.replace("Z", "+00:00"))
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
    except ValueError:
        return end or "the end of the free licence"
    return end if exp > datetime.now(timezone.utc) else ""


class BridgeSettingsLoad:
    """The rules of the legacy settings load that write a bridge key, each as it was in SettingsStore.async_load.

    The class SettingsStore is in the engine package's settings_store.py, with each rule that writes engine keys
    alone. These four stay for the bridge's own settings store: they write a bridge key, or they read the licence
    key, which the engine never holds. `data` is the store's data and `loaded` is what the file held, as in the
    legacy load.
    """

    hass: HomeAssistant
    store: Store
    data: dict[str, Any]

    async def rules_of_the_load(self, loaded: Any) -> bool:
        """Runs the four rules. True when a rule changed the data, so the load saves it."""
        _normalized = False
        # Vacation Mode spans are recorded from this code on. An install
        # that ran Vacation Mode before has unrecorded ones in the recorder
        # until now (vacation_mode.py learned_pattern, round 6).
        if isinstance(loaded, dict) and "vacation_mode_tracked_since" not in loaded:
            # Recorded spans count too: a 0.38.74-75 reset cleared the other
            # three but kept them (round 7).
            ran = bool(loaded.get("vacation_mode_enabled") or loaded.get("vacation_mode_pattern")
                       or loaded.get("vacation_mode_pattern_built_at") or loaded.get("vacation_mode_periods"))
            self.data["vacation_mode_tracked_since"] = time.time() if ran else 0
        # First sight of this install, once (see first_seen_ts above).
        _fs = self.data.get("first_seen_ts")
        if isinstance(_fs, bool) or not isinstance(_fs, (int, float)) or _fs <= 0:
            self.data["first_seen_ts"] = time.time()
            _normalized = True
        # Atlas on by default, once. Runs before panel.py reads the
        # setting — settings are a critical store, loaded before the panel is
        # registered — so the sidebar entry appears on the restart the update
        # itself needs. A fresh install lands here too and just records it.
        if not self.data.get("atlas_default_v1_applied"):
            self.data["lights_panel_enabled"] = True
            self.data["atlas_default_v1_applied"] = True
            _normalized = True
        # Live Aboard on by default, once, from the free basics (free_basics_3d_once).
        if free_basics_3d_due(self.data) and free_basics_3d_once(self.data, await self._house3d_written()):
            _normalized = True
        return _normalized

    async def _house3d_written(self) -> bool:
        """Whether the 3D house's file (padspan_ha.house3d) was ever written here: only Live Aboard on writes it, so
        an install that has one had it on (house3d_store.async_file_exists; an unanswerable check counts as yes).
        Without a Home Assistant to ask there is no file."""
        hass = getattr(self, "hass", None)
        if hass is None:
            return False
        from .const import HOUSE3D_STORE_KEY  # noqa: PLC0415
        from .ws_common import _store_file_written  # noqa: PLC0415
        return await _store_file_written(hass, HOUSE3D_STORE_KEY)

    async def async_free_basics_3d_once(self) -> None:
        """free_basics_3d_once on a running install (ws_settings_get, every settings read): an install running across
        the moment turns Live Aboard on with the panel's next read, no restart. Saved only when it changed; the 3D
        file is looked for only while the once is still due."""
        if free_basics_3d_due(self.data) and free_basics_3d_once(self.data, await self._house3d_written()):
            await self.store.async_save(self.data)
