# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The engine's settings store: each setting that an engine module reads, as one flat dict.

The legacy build kept each setting in one file, `.storage/padspan_ha.settings`. The conversion gives each key an
owner (tools/conversion/tables/settings.json): a key that an engine module reads is the engine's, and each other
key is the bridge's. This file holds the engine's part: its defaults, the rules that the legacy load ran on those
keys, and the class. The store's data lives in two tables of the engine's database, one for a person's choices
and one for the product's own state (storage/importer.py, SettingsMapper). A key that no table knows stays in the
data, as in the legacy file.

The legacy file `settings_store.py` of the integration keeps the bridge's part: the bridge's defaults, the licence
helpers, and the rules of the load that write a bridge key.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import licence
from .const import DATA_SETTINGS, DOMAIN, SETTINGS_STORE_KEY
from .context import Engine
from .quiet_errors import note as _quiet_error
from .storage.stored import Store, async_load_readable
from .storage.tables_generated import ENGINE_STORES

_LOGGER = logging.getLogger(__name__)

# Settings that no longer do anything, dropped from the file at its next save.
# vendor_lookup_enabled: the online maker lookup's switch. Makers now come from
# built-in lists, and nothing is sent, so there is nothing to switch.
RETIRED_SETTINGS: tuple[str, ...] = ("vendor_lookup_enabled",)

DEFAULT_SETTINGS: dict[str, Any] = {
    "data_mode": "sample",  # "sample" | "live"
    "cpu_mode": "shared",  # "shared" | "single" | "dedicated" — see PresenceCoordinator
    "low_memory_mode": False,  # caps for a 2 GB machine — see low_memory.py
    "guest_tags_enabled": False,   # guest tags (guest_tags.py): off until chosen in Settings; nothing runs while off
    "guest_retention_days": 30,    # a finished guest stay's report is kept this long: 0, 7, 30 or 90
    "room_audio_ha_speakers": False,
    "room_audio_matched": False,   # the matching card kept its picks once: no more guesses (rooms cleared on purpose stay so)
    "room_audio_speakers": False,  # the matching card was saved since the common speakers are offered without the tick: a house set up before offers what it did until then
    # The owner's tidy-up in the same card: each player's sources renamed, hidden and ordered ({player: {names, hidden,
    # order}}, ws_settings.clean_room_audio_sources) and its volume limit ({player: 0.1..1}, clean_room_audio_limits).
    "room_audio_sources": {},
    "room_audio_limits": {},
    "optimize_for_scale": False,  # several wall screens: a slim snapshot for Overview and the 3D people, a longer shared cache, no polls while a page is hidden — snapshot_builder.slim_snapshot
    "enhanced_security": False,    # ON for a brand-new install (async_load); an existing home keeps what it has
    # Opt-in usage report (telemetry.py). OFF until a person turns it on;
    # the id is minted on first enable and can be replaced from Settings.
    "telemetry_enabled": False,
    "telemetry_asked": False,      # the panel asked once, and got an answer either way
    # The first-run question, "What do you want PadSpan for?" (onboarding.PURPOSE_KEYS): the keys ticked, first ticked
    # first; and whether it is asked: "" never (an install from before), "due" (a new install, async_load), then
    # "done" (answered) or "skipped".
    "purpose": [],
    "purpose_ask": "",
    # The version the what's-new card last reported. Seeded silently the first
    # time the panel sees it, so a FRESH install is never told it "updated".
    "whatsnew_seen_version": "",
    "calibration_points_seen": 0,  # backend-only: calibration points in the last report sent, or after the last clear (telemetry health.calibration_points_vanished)
    "maps_seen": 0,                # backend-only: floor plans in the last report sent, or after the last delete (telemetry health.maps_vanished)
    # The Overview's one-time trial milestone card was answered: "No thanks",
    # its ✕, or a trial started from it. Per install; it never shows again.
    "trial_nudge_done": False,
    "tester_nudge_done": False,     # the Overview "test it, get Pro free" card was shown; never again (views/pro_invite.js)
    "launch_card_done": False,      # the Overview "launch price ends November 30" card was shown (the card is gone; kept so old backups still read)
    "lifetime_card_done": False,    # the Overview "Pro for life ends Dec 15" card was shown; never again (panel.js _launchPriceCard)
    "addon_sale_card_done": False,  # the Overview "Half off every add-on through January 1" card was shown; never again (panel.js _addonSaleCard)
    "boxing_day_card_done": False,  # the Overview's one-day Pro offer card was shown on its day; never again (panel.js _launchPriceCard)
    "house3d_free_card_done": False,  # the Overview "The 3D house is now free" card was shown; never again (panel.js _freeHouseCard)
    "c4local_offer_done": False,      # No thanks on the Overview's OS 2 Local for Control4 card: this install's (views/c4local.js)
    # Feature tips (views/tips.js, tips.py): on unless "No more tips" or Settings → Appearance → Tips turns them off;
    # what was shown, dismissed or is in use (tips.clean_state).
    "tips_enabled": True,
    "tips_state": {},
    "ref_power":      -59.0,   # dBm RSSI at 1 m (distance formula)
    "path_loss_exp":   2.5,    # path-loss exponent n (distance formula)
    "hidden_map_ids":  [],     # map IDs hidden from 3D stack view
    "locate_self_key": "",     # which tracked object's position is "you", for the Locate tab's wayfinding
    "scanner_offsets": {},     # {source_name: offset_dBm} — manual per-scanner RSSI trim
    # Sources masked out of positioning (issue #59). A MASK, never a delete:
    # stored calibration samples, positions and registry entries are untouched,
    # so removing a source from this list restores its influence exactly.
    "scanner_min_rssi": {},    # {source: dBm} — opt-in per-receiver minimum signal (presence_rules.scanner_floors)
    "excluded_scanners": [],   # [source_name, ...] — ignored by every matcher
    # When each of them was switched off (excluded_since_kept below), for the reminder that one still works
    # (views/switched_off.js): {source: {"since": epoch s, "at_least": True (off already when this was first noted),
    # "keep_off": True ("Keep it off": no reminder)}}. Written only beside excluded_scanners.
    "excluded_since": {},
    # Devices masked at INGEST — they never become objects, so they cost no CPU,
    # no cache, no history. A MASK, never a delete: clear the list and the
    # device is back on the next poll with its history intact.
    #
    # excluded_objects is the simple form: stable identity keys, e.g.
    # "ibeacon:<uuid>:<major>:<minor>" — never a MAC, because the devices worth
    # masking are the ones whose MAC changes every second.
    "excluded_objects": [],
    # ingest_rules is the general form, for sites that cannot enumerate devices
    # by hand: [{action: mask|allow, reason: str,
    #            match: {keys: [], uuids: [], ouis: [], addrs: [], names: []}}]
    # First match wins, so an allow rule carves an exception out of a broad mask.
    "ingest_rules": [],
    "positioning_algorithm": "knn",    # "knn" | "rf" (Random Forest)
    # Kalman process noise (RSSI responsiveness), per 10 s of time; the poll
    # scales it. 0.125 until November 2026: ESPresense's figure, which its nodes
    # apply to every advert, many a second; at one step per 5 s poll it made a
    # room change take a minute. 3 follows about a third of a change per poll.
    "kalman_q": 3.0,
    "kalman_r": 8.0,               # Kalman measurement noise (smoothing strength)
    # OFF by default. hold_last_room_s: the snapshot keeps showing the
    # room a device had through a signal gap this short (display only; the
    # room vote is unchanged).
    "hold_last_room_s": 0.0,       # 0 = off, else 1-600
    # An option, off by default. Set to 0.5-48, a labelled device no Home
    # Assistant person carries (keys, a tag) keeps its last room this many
    # hours before its entities read not_home; carried devices use
    # away_timeout_m. 0 = off: every device uses away_timeout_m
    # (presence_rules.thing_away_timeout_s).
    "thing_away_timeout_h": 0.0,
    # Honest accuracy (0.38.165), all OFF by default; off, rooms and positions
    # are exactly what they were. pick_better: prefer whichever of k-NN and
    # the spatial solve wins the held-out test (heldout.py). unsure: hold and
    # flag a room heard by under 3 scanners or matching no fingerprint well.
    # sensor_fusion: motion/occupancy sensors and usual room-to-room moves
    # break near-ties between rooms the radios already hear.
    "positioning_pick_better": False,
    "positioning_unsure": False,
    "positioning_sensor_fusion": False,
    # The room's floor decided on its own (robot_beacon_tighten.room_floor_step, 2026-11-29): the solve keeps its
    # floor and receivers; the room, and so the floor shown, is named on each floor's loudest receiver, a floor
    # taken only on a clear lead held for two polls. Fixes a stairwell's floor above taking the room below.
    "positioning_room_floor": False,
    # 2026-12-14, two choices of their own. stay_put: while a device's signal has not changed beyond each receiver's own
    # noise, one swing does not move it, and its floor is judged on everything heard since (still_watch.py).
    # floor_choice: a floor is weighed by the calibration and the distances too, only where this house's own held-out
    # test finds that clearly better (floor_choice.py).
    "positioning_stay_put": False,
    "positioning_floor_choice": False,
    # 2026-12-16, off by default: devices followed on a map of what each receiver hears where, where enough was measured
    # (signal_locator.py); elsewhere, and off, everything is what it was.
    "positioning_signal_map": False,
    # Walk a room (0.38.167): a "Walk a room" tab on Calibration
    # (room_walk.py), and Setup's calibration step offers the walk first.
    # On by default from 2026-11-22 (owner). Off, Calibration is exactly what
    # it was before the walk.
    "calibration_room_walk": True,
    # One-time (2026-11-22): the settings file stores every key, so an install
    # from before has calibration_room_walk False whether anyone chose it or
    # not. room_walk_default_stamp turns it on once, unless a walk is saved
    # (it was on here and someone turned it off), records that here, and
    # never touches it again.
    "room_walk_default_v1_applied": False,
    "assumed_device_height_m": 1.0,  # carry height above the floor for 3D distance (pocketed phone)
    "light_theme": False,   # invert the panel colours (accessibility — dark theme unusable for some)
    "day_theme": False,     # the designed light palette (www/padspan-ha/day_theme.js); wins over light_theme
    "theme_palette": "",    # "" (Night) | "graphite" | "ocean" | "dusk" | "contrast" — day_theme and light_theme win over it
    "theme_follow_sun": False,   # Day (Light without Pro) while sun.sun is up, the Theme picked after sunset
    # Panel chrome skin. "2025" loads the styles-2025.css overlay and the
    # grouped icon nav; "classic" is v0.35.0 chrome byte-for-byte, kept as a
    # first-class option rather than dead code. Anyone who has already chosen a
    # skin keeps it — settings load as {**DEFAULT_SETTINGS, **saved} — so this
    # default only reaches installs that never touched the setting.
    # Reverting is this key (Settings → Appearance), not a redeploy.
    "ui_skin": "2025",   # "2025" | "classic"
    "light_shapes": {},     # entity_id -> marker shape; overrides the shape derived from the entity
    "light_type_overrides": {},  # entity_id -> forced class (wled/partition/plain); Pro-only control, tier-blind storage
    "door_opener_ids": [],  # cover./switch./button. entity_ids marked "this is a door/window opener" (Devices -> Door Openers); Bright+ control, tier-blind storage
    "door_composites": [],  # receipt for Devices -> Door Openers' "build from relays" wizard: [{id, kind, name, entity_id, relays, generated:{scripts,automations,helper_id,template_entry_id}}] — every HA object the wizard created for one composite, so Remove can delete exactly those and nothing else; Bright+ control, tier-blind storage
    "lights_showcase": False,  # Mapping -> Lights: presentation rendering of the same map
    "lights_showcase_seen": False,  # Showcase has been on here: a forested home's first look (ws_settings._forested_home) is only ever the first
    "lights_fit_rooms": False,  # Mapping -> Lights Showcase: never draw a fixture larger than its room
    "lights_isolux": False,  # Mapping -> Lights Showcase: relative-illuminance contours on the metre grid
    "lights_hide_untouched": False,  # Mapping -> Lights: draw only fixtures that have been sized/rotated/coloured/shaped
    "lights_hide_device_codes": False,  # Mapping -> Lights: hide every marker's A01/M08-style code label, everywhere the map renders
    "lights_show_beacons": False,  # Mapping -> Lights: overlay working, identified beacons (read-only, no placement); off by default
    "lights_automorph_enabled": False,  # Mapping -> Lights: room-alignment aura, off = today's rendering exactly
    "lights_automorph_room_pct": 0,     # 0-100: how far each fixture's aura has grown toward its room's own shape
    "lights_automorph_hardness": 0,     # -100..100, centered: negative sharpens/spikes the aura's edges, positive smooths them into a closed spline; 0 = today's straight edge
    "lights_automorph_style": "glow",   # which visual treatment/shape the fixture's aura takes — see AUTOMORPH_STYLE_LABELS in iso_lights.js for the full, single-source-of-truth list
    "lights_automorph_subtlety": 0,     # 0-100: 0 = full opacity/line-weight (today's look), 100 = thinned lines + faded near-invisible
    "lights_showcase_theme": "classic",  # which palette Showcase paints with — "classic" reproduces today's look byte-for-byte; see SHOWCASE_THEMES in iso_lights.js for the full list
    "lights_showcase_presets": [],  # named snapshots of the whole Showcase "look" bundle (theme + automorph + fit/isolux/beacons/codes, plus the optional overview_iso_* layout trio); see the Presets picker in Mapping -> Lights and its sanitizer in ws_settings.py
    "whole_house_presets": [],  # named snapshots of real light/fan DEVICE state, stored in scene.apply shape; see _sanitize_whole_house_presets in ws_settings.py
    "atlas_layout_v2": True,  # 2026-09-21: shipped as the default Atlas layout after the trial (still a toggle — "▦ Classic layout" reverts it) — see layoutTierFor in views/lights_map.js
    "traceback_house_focus": 0,          # Traceback's Full house activity: the Atlas floor index it opens on (its own key — overview_iso_focus indexes photo floors)
    "overview_atlas": False,              # Pro: Overview shows the Atlas; Pure Live gets a switch to the classic Overview (Settings → Atlas → Overview — the Atlas as your main map)
    "atlas_live_colours": False,          # the working Atlas draws a lit light in the colour it reports (Settings → Atlas → Atlas — Mapped Light Control); off: amber, as ever
    "atlas_emergency_button": True,       # show the Atlas "Test emergency lighting" button (Settings → Atlas → Atlas — Mapped Light Control)
    "atlas_heatmap_enabled": False,       # Atlas: offer the ♨ Heatmap chip (temperature / humidity / CO2); off: no chip, the Atlas as ever (Settings → Atlas → Atlas — Mapped Light Control)
    "atlas_audio_enabled": False,         # Atlas, the classic layout: Audio (views/room_controls.js) house-wide, as the ⋯ list's Audio line does per screen on Pro's display layout: a speaker beside a playing room's name, the room sheet's Audio; off: none (Settings → Atlas → Atlas — Mapped Light Control)
    "atlas_shades_enabled": False,        # Atlas, the classic layout: Shades in a room's card (room_controls.js), as the ⋯ list's Shades line does
    "atlas_thermostats_enabled": False,   # Atlas, the classic layout: Thermostats in a room's card (the Climate map add-on's), as its ⋯ line does
    "atlas_alert_pulse": False,           # Atlas: ring a room's flagged opening (a door, window, gate or cover left open over 6 h, a window or cover open in the rain or snow); a wall names the worst alert (Settings → Atlas → Atlas — Mapped Light Control)
    # Atlas outdoor weather (docs/IDEA_ATLAS_WEATHER.md, views/atlas_weather.js) — rain or snow outside the floor
    # plates while it is actually raining or snowing. On by default in both editions (Pro animates, free is still).
    "atlas_weather_enabled": True,        # master on/off; off = nothing drawn at all
    "atlas_weather_condition_entity": "", # weather.* for the fallback trigger and rain vs snow; "" = the first weather.*
    "atlas_weather_warning_entity": "",   # a weather-warning sensor; "" = detect (env_canada, meteoalarm, dwd, nina, meteo_france, weatheralerts, nws_alerts)
    "atlas_weather_strength": 1.0,        # 0.5-1.5 x opacity
    # Wall screens (the sidebar Atlas on ?kiosk=1, lights_panel.js _wallOn): how
    # big to draw for the room. wall_screen_in 0 = size from the screen's
    # resolution; otherwise its diagonal (inches) and how far people stand
    # (m) set the size, text at wall_text_arcmin of visual angle (control-room
    # practice: 16 minimum, 20-22 preferred). A screen's own link can override
    # all three (?wall_in=&wall_m=&wall_text=).
    "wall_screen_in": 0.0,                # 0 or 10-120
    "wall_distance_m": 2.5,               # 0.3-10
    "wall_text_arcmin": 20.0,             # 14-36
    "wall_night_dim": 0.0,                # 0-0.7: how much darker after sunset
    "wall_pixel_shift": False,            # move the picture a few px every few minutes (OLED burn-in)
    "wall_floor_cycle_s": 0,              # 0 or 10-600: show the next floor every N s while nobody touches the wall
    "wall_fully": False,                  # inside Fully Kiosk: night dim by its screen brightness, motion turns the screen on
    # Live Aboard, the 3D house (docs/IDEA_ATLAS_3D_HOUSE.md on the live-aboard branch). NORMALLY OFF:
    # off = no 3D switch, no Furnish tab, no store writes, no AI or library calls, no telemetry.
    "atlas_3d_enabled": False,            # the master switch
    "atlas_3d_quality": "auto",           # auto | low | high
    "atlas_3d_people": False,             # the people layer
    "atlas_3d_tags": False,               # tags and scanners: every placed tag with its name, every scanner at its height
    "atlas_3d_ai_task_entity": "",        # ai_task.* that reads photos; "" = none (the photo button explains)
    "atlas_3d_ai_task_backup_entity": "", # ai_task.* used when the main one can't be reached (ws_house3d_photo.ask_ai); "" = no backup
    "ai_plans_enabled": False,            # Settings → AI: AI map-building research (experimental, 2026-11): hides the stair finder and the Plans tool while off; a home that used the stair finder comes up on (ai_plans_stamp)
    "ai_stairs_enabled": False,           # Settings → AI: stairs read off the floor plans by the AI Task (0.38.188), off until chosen
    "ai_plan_build_enabled": False,       # Settings → AI: Build from plans, advanced plan alignment (Claude, experimental, 2026-11): off for every home, needs ai_plans_enabled and Claude Opus 5.5+
    "ai_map_wizard": {},                  # Let Claude draw your rooms (ai_wizard.py): {dismissed, undone, snooze_until, snoozes, started: {at, ...}, finished_day}; {} = never used; administrators only
    "ai_photos_enabled": True,            # Settings → AI: furniture (tags, receivers, people's figures) from a photo; on as it always was
    "atlas_3d_library": False,            # the shared furniture library
    "atlas_3d_weather": True,             # rain and snow in Live Aboard: follows Outdoor weather (atlas_weather_*), which must be on too
    "atlas_3d_sun_follow": True,          # Live Aboard's light follows the real sun; off: a fixed sun at atlas_3d_sun_angle
    "atlas_3d_sun_angle": 90,             # 0-90: the fixed sun's height above the horizon in degrees, 90 the zenith
    "atlas_3d_showcase": False,           # older switch (old backups, Bright): kept valid, decides nothing once atlas_3d_look is there
    "atlas_3d_look": "atlas",             # Live Aboard's look: "atlas" = the same as the Atlas (its Showcase theme, or the plain Atlas) | "own" | "studio" (its own colours, soft light and sky)
    "atlas_3d_contrast": False,           # stronger contrast in the 3D house's plain colours (views/view_tone.js CLASSIC_ROLLOFF); off = as it always was
    "atlas_3d_home_idle_s": 60,           # the sidebar's Live Aboard goes back to its home view after this long untouched: 0 (never) | 30 | 60 | 300
    "atlas_3d_director": [],              # the sidebar's Live Aboard flies to these when they go off: [{"entity": event.*|binary_sensor.*|alarm_control_panel.*, "camera": camera.* or ""}]; [] = off
    "atlas_3d_director_people": [],       # ...and to these people and tags when they go into a room: [{"key": person.x | "beacon:<tracked key>", "rooms": [room names; [] = any room, or a person arriving home]}]; [] = off; personal, kept here only, never sent
    "atlas_3d_carries": {},               # who carries what: {"person.x": [tracked keys]}; personal, kept here only, never sent
    "overview_show_walls": False,   # Overview: draw RF barrier walls over the map
    "overview_show_outdoor": False, # Overview: draw outdoor areas (sheds, driveways) as an overlay
    "overview_show_trails": False,  # Overview/Pure Live: fading movement trail behind each tracked object
    "health_reminder_enabled": False,  # monthly calibration accuracy reminder (off by default)
    "health_reminder_last_ts":  None,  # epoch seconds when reminder was last shown
    "adaptive_learning_enabled": False,  # experimental: passive room fingerprint learning
    "adaptive_floor_detection": False,   # experimental: cross-floor attenuation learning
    # Calibration points PadSpan takes by itself from pinned beacons ("[auto]", every ten minutes; Beacon Tune's
    # Auto-Cal). Off: PadSpan is moving away from them (the owner, 2026-12-12: "ease your way out of this"), so a new
    # house never starts. It was on for every house until then, and a house that has such points keeps it as it was
    # (auto_points_stamp): some have almost no others.
    "beacon_auto_calibrate": False,
    # Who said so: "start" nobody, a house with none of them | "kept" nobody, on as it always was, and it has them |
    # "chosen" somebody pressed the switch | "" settings from before this, not looked at yet.
    "beacon_auto_by": "start",
    "beacon_auto_told": False,           # Calibration's one card about those points was answered: it never comes back
    "receiver_beacons": False,           # each placed receiver's own iBeacon as a pin (receiver_beacons.py)
    "overview_persistent_pins": False,   # show away beacons at last known position on overview map
    # 3D isometric view layout (Maps tab)
    "maps_iso_floor_gap":    200,   # px spacing between floors
    "maps_iso_horiz_gap":    0,     # px L/R horizontal offset
    "maps_iso_focus":        None,  # z_level to highlight, or null = all
    # 3D isometric view layout (Overview tab) — also the Atlas builder's own
    # camera (Mapping -> Atlas builder seeds host.view from these same keys).
    "overview_iso_floor_gap": 150,
    "overview_iso_horiz_gap": 0,
    "overview_iso_focus":     None,
    # Atlas's own zoom (2026-09-22: "stabilize the zoom in, so when
    # that is locked well, it can stay that way for months if needed" — the
    # sidebar Atlas panel is set up once and left running unattended; an
    # in-memory-only zoom reset to 1.0 on every reboot/reload, which is
    # exactly the kind of drift that made "the map keeps getting smaller"
    # look like a recurring bug rather than a one-time setting never saved).
    "overview_iso_zoom":      1.0,
    # Advanced-mode extra tabs (user picks from Settings → UI Structure)
    "advanced_extra_tabs": [],
    "espresense_room_map": {},              # {"espresense_room": "HA Area Name"}
    # Aggressive BLE reseed for Shelly/passive proxies (off by default)
    # When enabled, reseeds from HA discovered-service-info every 5s instead of 30s.
    # Helps with HA 2026.4+ where habluetooth dedup suppresses repeat callbacks.
    "aggressive_ble_reseed": False,
    # Presence poll interval (seconds).  How often the smoothing pipeline runs.
    # Lower = faster room transitions but higher CPU.  Default 5 s (installs
    # from before 0.21 may still hold the old 10 s).
    "presence_poll_interval_s": 5,
    # BLE reseed interval (seconds).  How often bluetooth_live re-reads every
    # scanner's list (HA's callbacks carry only one scanner's view of a
    # device).  5 s = every poll, so no scanner's reading is older than one
    # poll; adverts already read are skipped, which keeps it cheap. Was 30 s.
    "ble_reseed_interval_s": 5,
    # One-time (November 2026): an install still on the old kalman_q 0.125 or
    # ble_reseed_interval_s 30 — never changed, as almost nobody had — is
    # moved to the new defaults once; a value someone set stays.
    "room_speed_v1_applied": False,
    # How long an object that was never identified is kept in object history.
    # Tagged/identified objects never expire regardless of this.  The whole
    # cache ships in every live_snapshot (polled every 5s), so longer windows
    # cost payload size and poll time: 7 days measured 16.4k objects / 19.5MB
    # / 2-7s per poll, 1 day 2.8k / 3.8MB / sub-second.  Allowed: 1, 2, 7, 14.
    "object_history_days": 1,
    "subzones_enabled": False,             # sub-zones (subzones.py): bed/couch/desk areas with their own sensors
    "bermuda_ignore": False,  # experimental: ignore all Bermuda integration data
    # Quiet mode — hide unidentified objects everywhere
    "quiet_mode": False,
    # Show lengths in feet and inches (Mapping's measuring and the rooms helper; stored in metres either way)
    "units_feet": False,
    # Experimental: 2D flat map mode (replaces 3D isometric view)
    "overview_2d_mode": False,
    # Followed BLE addresses (uppercase MAC/key strings)
    "followed_addrs": [],
    # Beacon profiling / characteristics
    "beacon_profiling_enabled": True,     # master toggle for beacon profiling feature
    "beacon_tune_disabled": [],           # device_ids excluded from calibration tuning
    "beacon_group_overrides": {},         # device_id → model_key override (ungroup/regroup)
    # Private BLE IRK devices (managed in PadSpan — no separate integration needed)
    "irk_devices": [],                    # [{name: str, irk_hex: str, via?: "irk_capture"}]
    # Curated room → object map (room name → list of object keys).  Set via the
    # padspan_ha.set_room_tag_map service / Manage UI.  Persisted here so it
    # survives restarts and integration reloads — previously the coordinator's
    # room_tag_map was in-memory only and reset to {} on every restart.
    "room_tag_map": {},                   # {room_name: [object_key, ...]}
    # ── Forensics (off by default — records presence sessions of ALL nearby
    # BLE devices, including neighbours/passers-by, for time-window queries.
    # Privacy-sensitive: user must opt in via Settings → Features.) ──────────
    "forensics_enabled": False,
    "forensics_retention_days": 14,       # allowed: 7, 14, 30, 60, 90
    # ── Enterprise preview features (off by default) ─────────────────────────
    "walk_to_identify_enabled": False,      # spatial correlation device discovery ("who just walked in?")
    "radio_map_enabled": False,             # RSSI heatmap overlay on floor plan maps
    "distortion_map_enabled": False,        # calibration disagreement visualization
    "roomplan_import_enabled": False,       # Rooms tab: also import Apple RoomPlan .json scans
    "vacuum_import_enabled": False,         # Rooms tab: "Import from a robot vacuum" (vacuum_import.py)
    "iphone_irk_guide": False,              # phone setup: iPhones get the IRK steps, not BLE Transmitter (#69)
    # A NEW install's first steps (onboarding.py): when its settings were
    # first made, then how long it took to the first room and the first
    # calibration point, as buckets. {} on every install from before 0.38.165,
    # which is never measured. A brand-new install also starts with
    # iphone_irk_guide on (SettingsStore.async_load).
    "onboarding": {},
    # ── RSSI vector capture (off by default) ─────────────────────────────────
    # Records the full per-scanner RSSI vector for tracked objects, plus the
    # room the pipeline chose, so a trace can be replayed offline against
    # changed code.  Session-scoped: nothing is written until an operator
    # starts a recording, and a session is capped at 60 minutes and 25 MB.
    "rssi_capture_enabled": False,
    "rssi_capture_retention_days": 14,      # allowed: 1, 3, 7, 14, 30
}


def live_first_kept(live: dict[str, Any] | None, other: dict[str, Any] | None,
                    from_bright: bool = False) -> dict[str, Any]:
    """onboarding["live_first"] through a settings restore or a Bright import
    (`other` is the settings coming in). This install's own answer
    ("switched", "chosen") always stays. Otherwise:

    - a restore never leaves "pending": restoring is choosing settings, the
      mode among them, so a new install's switch to Live must not run over it;
    - a Bright import keeps this install's "pending" unless Bright itself was
      Live or had answered: PadSpan Bright never asked (it is never marked),
      so its default "sample" is no one's choice, and a move from Bright
      would otherwise end on the demo house for good.

    Returns {"onboarding": ...} to apply, or {} when there is nothing to change."""
    a, b = live or {}, other or {}
    mine = a.get("onboarding").get("live_first") if isinstance(a.get("onboarding"), dict) else None
    ob = dict(b["onboarding"]) if isinstance(b.get("onboarding"), dict) else None
    if mine in ("switched", "chosen"):
        return {"onboarding": {**(ob or {}), "live_first": mine}}
    if from_bright and mine == "pending" and (ob or {}).get("live_first") not in ("switched", "chosen") \
            and b.get("data_mode") != "live":
        return {"onboarding": {**(ob or {}), "live_first": "pending"}}
    if ob is None:
        return {}
    if ob.get("live_first") == "pending":
        del ob["live_first"]
    return {"onboarding": ob}


# The keys that seen_state_kept gives after its eight card flags, in its order: the tips, then the version of "what's
# new". The legacy trial_state_kept puts the bridge's keys between these groups, and it names them by these names.
SEEN_TIPS_KEYS: tuple[str, ...] = ("tips_state", "tips_enabled")
SEEN_VERSION_KEY = "whatsnew_seen_version"


def seen_state_kept(live: dict[str, Any] | None, other: dict[str, Any] | None = None) -> dict[str, Any]:
    """The engine's part of `trial_state_kept` in the legacy settings_store.py: the engine's keys that a settings
    restore, a factory reset and a Bright import keep (`other` is the settings coming in. None for a reset).

    The eight card flags: an answer given on either side stays given. The tips: what was shown, dismissed or used is
    merged from both sides, and the live switch "No more tips" wins. The later version of "what's new" stands, so the
    update banner does not show again. Each key reads only the same key of each side. The legacy trial_state_kept
    takes these keys from here, and it adds the bridge's keys."""
    a, b = live or {}, other or {}
    out: dict[str, Any] = {"trial_nudge_done": bool(a.get("trial_nudge_done") or b.get("trial_nudge_done")),
                           "tester_nudge_done": bool(a.get("tester_nudge_done") or b.get("tester_nudge_done")),
                           "launch_card_done": bool(a.get("launch_card_done") or b.get("launch_card_done")),
                           "lifetime_card_done": bool(a.get("lifetime_card_done") or b.get("lifetime_card_done")),
                           "addon_sale_card_done": bool(a.get("addon_sale_card_done") or b.get("addon_sale_card_done")),
                           "boxing_day_card_done": bool(a.get("boxing_day_card_done") or b.get("boxing_day_card_done")),
                           "house3d_free_card_done": bool(a.get("house3d_free_card_done") or b.get("house3d_free_card_done")),
                           "c4local_offer_done": bool(a.get("c4local_offer_done") or b.get("c4local_offer_done"))}
    # Feature tips (tips.py): what was shown, dismissed or used is this install's history, merged from both sides
    # (merge_state), so a restore or a reset never brings a seen tip back; and "No more tips" stays: the live switch
    # (this install's choice now) wins, the other side's only where the live settings never had one.
    if a.get("tips_state") or b.get("tips_state"):
        from .tips import merge_state as _merge_tips  # noqa: PLC0415
        out["tips_state"] = _merge_tips(a.get("tips_state"), b.get("tips_state"))
    _tips_on = a.get("tips_enabled") if isinstance(a.get("tips_enabled"), bool) else b.get("tips_enabled")
    if isinstance(_tips_on, bool):
        out["tips_enabled"] = _tips_on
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


def room_walk_default_stamp(data: dict, points: Any) -> bool:
    """Walk a room on by default, once (see room_walk_default_v1_applied).
    `points` are the calibration store's points: a saved walk among them
    means the walk was on here and someone turned it off, so that off stays.
    Changes `data`; True when it did."""
    if data.get("room_walk_default_v1_applied"):
        return False
    if data.get("calibration_room_walk") is not True:
        from .room_walk import SOURCE  # noqa: PLC0415
        if not any(isinstance(p, dict) and p.get("source") == SOURCE for p in (points or [])):
            data["calibration_room_walk"] = True
    data["room_walk_default_v1_applied"] = True
    return True


def excluded_since_kept(since: Any, excluded: Any, now: float, *, at_least: bool = False) -> dict[str, dict[str, Any]]:
    """excluded_since for the receivers switched off now: one that was off keeps its entry, a new one is off since
    `now` (at_least: it was off before anyone noted when), and one that is back on loses its entry, so switching it
    off again starts afresh, with the reminder."""
    had = since if isinstance(since, dict) else {}
    out: dict[str, dict[str, Any]] = {}
    for src in excluded if isinstance(excluded, list) else []:
        if not isinstance(src, str):
            continue
        e = had.get(src)
        if isinstance(e, dict) and isinstance(e.get("since"), (int, float)):
            out[src] = e
        else:
            out[src] = {"since": int(now), **({"at_least": True} if at_least else {})}
    return out


def excluded_since_stamp(data: dict) -> bool:
    """Receivers switched off before excluded_since was kept: since at least today. Called from async_load and from a
    restore (ws_backup). Returns whether it changed anything."""
    kept = excluded_since_kept(data.get("excluded_since"), data.get("excluded_scanners"), time.time(), at_least=True)
    if kept == (data.get("excluded_since") or {}):
        return False
    data["excluded_since"] = kept
    return True


def room_parts_stamp(data: dict, loaded: Any) -> bool:
    """Shades and Thermostats were Audio's parts of a room's card until 2026-11-26; now each has its own switch, off by
    default. A house that had Audio on keeps them (the owner's rule: don't take from current users): set only while the
    loaded settings have no such key. Called from async_load and from a restore (ws_backup). Returns whether it set
    anything."""
    if not isinstance(loaded, dict) or loaded.get("atlas_audio_enabled") is not True:
        return False
    keys = [k for k in ("atlas_shades_enabled", "atlas_thermostats_enabled") if k not in loaded]
    for k in keys:
        data[k] = True
    return bool(keys)


def auto_points_before(data: dict, loaded: Any) -> None:
    """Settings from before beacon_auto_by (`loaded`, or none that could be read): the switch for points from pinned
    beacons stands as that version had it, on unless somebody turned it off, and is not looked at yet
    (auto_points_stamp does, once the points are there to see). Changes `data`."""
    was = loaded if isinstance(loaded, dict) else {}
    if "beacon_auto_by" not in was:
        data["beacon_auto_calibrate"] = was.get("beacon_auto_calibrate") is not False
        data["beacon_auto_by"] = ""


def auto_points_stamp(data: dict, points: Any) -> bool:
    """Whose the switch for points from pinned beacons is, once (beacon_auto_by). `points` are the calibration store's.
    Off: somebody's press, as every house had it on. On with such points here: kept, so the house goes on exactly as
    it was. On with none: nobody ever had anything from it, so it goes off and the house never starts. No point is
    ever touched. Changes `data`; True when it did."""
    if data.get("beacon_auto_by"):
        return False
    from .calibration_store import is_beacon_auto_point  # noqa: PLC0415
    if data.get("beacon_auto_calibrate") is not True:
        data["beacon_auto_by"] = "chosen"
    elif any(isinstance(p, dict) and is_beacon_auto_point(p.get("label")) for p in points or ()):
        data["beacon_auto_by"] = "kept"
    else:
        data["beacon_auto_by"], data["beacon_auto_calibrate"] = "start", False
    return True


def auto_points_restored(live: dict, data: dict) -> dict:
    """Settings being restored (`data`) over this install's (`live`): a press of the switch made here stays, so an
    older backup never starts those points again, and neither does the card about them come back once answered. A
    backup from before the switch said whose it was is looked at again with the points restored. Changes and returns
    `data`."""
    if live.get("beacon_auto_by") == "chosen":
        data["beacon_auto_calibrate"], data["beacon_auto_by"] = live.get("beacon_auto_calibrate") is True, "chosen"
    else:
        auto_points_before(data, dict(data))
    data["beacon_auto_told"] = live.get("beacon_auto_told") is True or data.get("beacon_auto_told") is True
    return data


def excluded_entities_stamp(data: dict) -> bool:
    """The Atlas's list of entities that it leaves out was stored as atlas_ignored_entities until 2026-12-18 (T0389
    A253); the screen calls it Excluded, so the key is atlas_excluded_entities now. A saved list moves to the new key
    (never over one that is already there), and the old key goes. Called from async_load and from a restore (ws_backup).
    Returns whether it changed anything."""
    if "atlas_ignored_entities" not in data:
        return False
    old = data.pop("atlas_ignored_entities")
    if not data.get("atlas_excluded_entities") and isinstance(old, list):
        data["atlas_excluded_entities"] = old
    return True


def ai_plans_stamp(data: dict, loaded: Any) -> bool:
    """The AI map-building switch (ai_plans_enabled, 2026-11) on an upgrade:
    a home that had turned the stair finder on comes up with the master
    switch on too, so nobody loses the stair finder (2026-11-02:
    "Anyone using the stair find has the switch on by default"); every
    other home, and a fresh install, gets False. Decided once: only while
    the loaded settings have no ai_plans_enabled at all. Called from
    async_load and from a restore (ws_backup), which hot-patches the data
    without a load. Returns whether it set anything."""
    if not isinstance(loaded, dict) or "ai_plans_enabled" in loaded:
        return False
    data["ai_plans_enabled"] = loaded.get("ai_stairs_enabled") is True
    return True


def free_basics_3d_due(data: dict[str, Any]) -> bool:
    """Whether free_basics_3d_once has its once still to run: the free basics are on and it never ran here."""
    return licence.free_basics() and not data.get("atlas_3d_default_v1_applied")


def free_basics_3d_once(data: dict[str, Any], has_key: bool, house3d_written: bool = False) -> bool:
    """Live Aboard on by default, once, while the 3D house's basics are on the
    bottom rung (licence.free_basics, from December 1; before it, this does
    nothing and the store is what it always was). A new install starts with it
    on. It turns on only where "off" was never a choice: no licence key (a key
    had the 3D house to choose), no choice ever stored (a settings_set of
    atlas_3d_enabled, or a settings restore, spends this once:
    ws_settings, ws_backup), and the 3D house's store never written
    (`house3d_written`: an install that had Live Aboard on and turned it off
    has one). Anything else keeps what it has. A screen still opens on the flat
    map until someone picks 3D there, and a screen too slow for it stays flat
    (lights_map.js). Whether it changed anything (atlas_3d_default_v1_applied,
    its once).

    The legacy rule read the licence key's text. The key stays with the bridge, so `has_key` is the bridge's answer
    to the one question that the rule asks: whether the install holds a key (licence.has_key)."""
    if not free_basics_3d_due(data):
        return False
    if not has_key and not house3d_written:
        data["atlas_3d_enabled"] = True
    data["atlas_3d_default_v1_applied"] = True
    return True


def free_basics_3d_start(engine: Engine) -> bool:
    """Starts the Live Aboard default for the engine's settings store, from a caller that cannot wait
    (SettingsStore.free_basics_3d_start). False when the object table holds no settings store."""
    store = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    return store.free_basics_3d_start() if isinstance(store, SettingsStore) else False


@dataclass
class SettingsStore:
    # The three field annotations below do NOT get their usual @dataclass
    # treatment: this class defines its own __init__ immediately after them,
    # and @dataclass never generates/overrides __init__ when the class
    # already has one. They still document the instance's shape (and drive
    # __repr__/__eq__, which the dataclass machinery does still generate),
    # but SettingsStore(engine=..., store=..., data=...) — the signature these
    # annotations imply — is not how this class is actually constructed;
    # only SettingsStore(engine) is.
    engine: Engine
    store: Store
    data: dict[str, Any]

    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        # The legacy wrapper checked that a save reached the disk. The engine's Store writes in one transaction of
        # the database, so the store stands for itself.
        self.store = Store(engine.database, SETTINGS_STORE_KEY)
        self.data = dict(DEFAULT_SETTINGS)

    async def async_load(self) -> dict[str, Any]:
        """Load and merge persisted settings onto defaults.

        Merging ensures new keys added in future versions get their defaults
        while preserving the user's existing overrides.
        """
        # Looked at BEFORE the load: the other stores load beside this one
        # and a brand-new install's would be written by the time it returned.
        first_run = await self._first_run()
        loaded = await async_load_readable(self.store, lambda d: isinstance(d, dict))
        if isinstance(loaded, dict):
            self.data = {**DEFAULT_SETTINGS, **loaded}
            # A stored False stays: it does nothing here, and an older version
            # read back with no key would turn the online lookup on again.
            for key in RETIRED_SETTINGS:
                if self.data.get(key) is not False:
                    self.data.pop(key, None)
        else:
            self.data = dict(DEFAULT_SETTINGS)
        # A brand-new install — no settings file and no other PadSpan file in
        # .storage — starts with the iPhone setup steps on and its first steps
        # measured, and opens on its own house as soon as Home Assistant
        # reports a Bluetooth scanner (onboarding.py, "live_first"). Every
        # install from before keeps what it has (the guide off unless someone
        # turned it on, and the mode it is in). Decided once: the file saved
        # below makes every later load an existing install, and a factory
        # reset or a restore writes one too.
        if loaded is None and first_run:
            self.data["iphone_irk_guide"] = True
            # Enhanced security starts ON for a new install (owner, 2026-11-19):
            # changes to the home's shared setup need an administrator from the
            # first day. A home set up before keeps the switch as it has it.
            self.data["enhanced_security"] = True
            self.data["onboarding"] = {"setup_ts": time.time()}
            # The legacy build left the next two out for the edition PadSpan Bright. The engine has the full
            # edition alone (CONVERSION_PLAN.md, section 10, PadSpan Bright).
            self.data["onboarding"]["live_first"] = "pending"
            # The first-run question (onboarding.PURPOSE_KEYS), once, here only: an install from before is
            # never asked out of the blue.
            self.data["purpose_ask"] = "due"
        # Normalize followed_addrs: uppercase + dedup (order preserved).
        # Every comparison in the system (frontend followedHas, backend
        # settings_set, tag_integration) is uppercase; historic entries were
        # saved in mixed formats and silently failed to match.
        _normalized = False
        try:
            _fa = self.data.get("followed_addrs") or []
            _seen: set[str] = set()
            _norm: list[str] = []
            for _x in _fa:
                if not isinstance(_x, str):
                    continue
                _u = _x.strip().upper()
                if _u and _u not in _seen:
                    _seen.add(_u)
                    _norm.append(_u)
            if _norm != _fa:
                self.data["followed_addrs"] = _norm
                _normalized = True
        except Exception:
            _quiet_error("settings_store:load")
            pass
        room_parts_stamp(self.data, loaded)
        if excluded_since_stamp(self.data):
            _normalized = True
        # Points from pinned beacons: a house from before keeps its switch until its points are seen; a new one is off.
        if not (loaded is None and first_run):
            auto_points_before(self.data, loaded)
        excluded_entities_stamp(self.data)
        # The AI map-building switch, once: on where the stair finder was.
        if ai_plans_stamp(self.data, loaded):
            _normalized = True
        # Faster room changes, once (see room_speed_v1_applied above).
        if not self.data.get("room_speed_v1_applied"):
            if self.data.get("kalman_q") == 0.125:
                self.data["kalman_q"] = DEFAULT_SETTINGS["kalman_q"]
            if self.data.get("ble_reseed_interval_s") == 30:
                self.data["ble_reseed_interval_s"] = DEFAULT_SETTINGS["ble_reseed_interval_s"]
            self.data["room_speed_v1_applied"] = True
            _normalized = True
        # Only re-save if new defaults were added (loaded was missing keys)
        if _normalized or not isinstance(loaded, dict) or set(self.data.keys()) != set(loaded.keys()):
            await self.store.async_save(self.data)
        return self.data

    async def _first_run(self) -> bool:
        """No file of an engine-owned store in Home Assistant's .storage (not even a corrupt settings file that Home
        Assistant moved aside). Anything unsure is not a first run.

        The legacy rule counted each PadSpan file. The bridge keeps stores of its own in .storage, and it can write
        one before the engine starts, so a bridge file says nothing about a first run. An install of the legacy
        build always holds its settings file there, which the importer never moves."""
        engine = getattr(self, "engine", None)
        if engine is None or engine.config_dir is None:
            return False
        names = (*ENGINE_STORES, SETTINGS_STORE_KEY)

        def _scan() -> bool:
            d = Path(engine.config_dir) / ".storage"
            if not d.exists():
                return True
            return not any(p.name == name or p.name.startswith(name + ".") for p in d.iterdir() for name in names)
        try:
            return (await engine.async_add_executor_job(_scan)) is True
        except Exception:  # noqa: BLE001 - unsure: an existing install
            _quiet_error("settings_store:first_run")
            return False

    async def async_room_walk_default_once(self, points: Any) -> None:
        """Run room_walk_default_stamp once the calibration store has loaded
        (it loads after this one), and save when it changed anything."""
        if room_walk_default_stamp(self.data, points):
            await self.store.async_save(self.data)

    async def async_auto_points_once(self, points: Any) -> None:
        """Run auto_points_stamp once the calibration store has loaded, or a restore is done, and save when it changed
        anything. "None of them here" is believed only where no calibration file was moved aside as unreadable: its
        points would be missing, and the house could be one that has them."""
        if self.data.get("beacon_auto_by"):
            return
        before = self.data.get("beacon_auto_calibrate")
        trial = {"beacon_auto_by": "", "beacon_auto_calibrate": before}
        auto_points_stamp(trial, points)
        if trial["beacon_auto_by"] == "start" and await self._calibration_set_aside():
            return
        self.data.update(trial)
        await self.store.async_save(self.data)

    async def async_free_basics_3d_once(self) -> bool:
        """free_basics_3d_once on the engine's store, saved only when it changed. True when it ran its once.

        The legacy build ran the rule at the settings load and at each settings read. The engine runs it at its
        start, after each input `features`, and when the topic `settings` makes its state, so an install that runs
        across the moment turns Live Aboard on with no restart. Until the bridge's first answer on the key the rule
        waits, because an install with a key keeps its choice. The 3D store is looked for only while the once is
        still due."""
        if not free_basics_3d_due(self.data):
            return False
        has_key = licence.has_key(self.engine)
        if has_key is None:
            return False
        from .house3d_store import async_file_exists  # noqa: PLC0415 - the 3D store's module loads when the rule is due
        written = await async_file_exists(self.engine)
        if not free_basics_3d_once(self.data, has_key, written):
            return False
        await self.store.async_save(self.data)
        return True

    async def async_free_basics_3d_quiet(self) -> bool:
        """async_free_basics_3d_once for a caller that must not fail with it: an error is counted. After a save that
        failed, the change stays in the store's memory, and the next save of the store writes it."""
        try:
            return await self.async_free_basics_3d_once()
        except Exception:  # noqa: BLE001 - the caller goes on
            _quiet_error("settings_store:free_basics_3d_once")
            return False

    def free_basics_3d_start(self) -> bool:
        """Starts async_free_basics_3d_quiet as a task of the loop, for a caller that cannot wait: the take of an
        input, and a topic's state function. It starts no task while the once is not due, while the bridge gave no
        answer on the key, and while an earlier such task runs. True when it started one."""
        task = getattr(self, "_free_basics_3d_task", None)
        if task is not None and not task.done():
            return False
        if not free_basics_3d_due(self.data) or licence.has_key(self.engine) is None:
            return False
        self._free_basics_3d_task = self.engine.async_create_background_task(
            self.async_free_basics_3d_quiet(), "padspan-engine-live-aboard-default")
        return True

    async def _calibration_set_aside(self) -> bool:
        """Whether a calibration file that could not be read was moved aside here (Home Assistant's ".corrupt.",
        safe_store's ".unreadable."). A check that fails counts as yes."""
        engine = getattr(self, "engine", None)
        if engine is None or engine.config_dir is None:
            return False
        from .const import CALIBRATION_STORE_KEY  # noqa: PLC0415

        def _scan() -> bool:
            d = Path(engine.config_dir) / ".storage"
            return d.exists() and any(p.name.startswith((f"{CALIBRATION_STORE_KEY}.corrupt", f"{CALIBRATION_STORE_KEY}.unreadable"))
                                      for p in d.iterdir())
        try:
            return (await engine.async_add_executor_job(_scan)) is not False
        except Exception:  # noqa: BLE001 - unsure: the house stays as it was
            _quiet_error("settings_store:calibration_set_aside")
            return True

    async def async_set(self, **kwargs: Any) -> dict[str, Any]:
        self.data = {**self.data, **kwargs}
        await self.store.async_save(self.data)
        return self.data

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)


def purpose_ask_kept(live: dict[str, Any] | None, other: dict[str, Any] | None) -> str:
    """settings["purpose_ask"] through a settings restore (`other` is the settings coming in): this install's own,
    never the backup's, so a backup from a new install's first day never asks an older one. A new install still
    asking ("due", or "skipped") whose restored settings already hold an answer is done: it was answered there."""
    from .onboarding import purpose_keys  # noqa: PLC0415
    mine = str((live or {}).get("purpose_ask") or "")
    return "done" if mine in ("due", "skipped") and purpose_keys((other or {}).get("purpose")) else mine
