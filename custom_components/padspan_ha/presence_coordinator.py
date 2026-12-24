# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""
PadSpan HA — Presence Coordinator
===================================
A DataUpdateCoordinator that polls the live snapshot and provides
{key: object_dict} data to sensor and device_tracker entities.

SMOOTHING PIPELINE (BLE objects only)
──────────────────────────────────────
Raw BLE RSSI is extremely noisy — a device standing still can swing ±10 dBm
between consecutive advertisements.  Without smoothing, the "current room" flickers
between adjacent rooms every few seconds.

Three-stage pipeline applied each poll cycle:

  Stage 1 — Kalman-filtered RSSI per source
    Replaces the fixed-alpha EMA with an adaptive Kalman filter that adjusts
    its gain based on estimated uncertainty.  This makes the filter more
    responsive to genuine movement while still rejecting momentary RF spikes.

    Kalman update per (device, scanner) pair:
        K = P / (P + R)                  # Kalman gain
        x = x + K * (rssi_raw - x)       # filtered estimate
        P = (1 - K) * P + Q              # error covariance

    Q (process noise) — how much the true RSSI is expected to vary per poll.
      Default 0.125.  Increase for faster response; decrease for more smoothing.
    R (measurement noise) — how noisy the raw measurement is.
      Default 8.0.  Increase for more smoothing; decrease for faster response.

    Sources that stop reporting are decayed toward -100 dBm and pruned when they
    fall below -95 dBm (~4–5 polls after last seen).

  Stage 1.5 — Room candidate
    Path A, spatial: with scanner positions and room geometry in the fabric,
    the device's (x, y) is solved from the on-floor scanners' distances
    (path-loss from ref_power / path_loss_exp) and the room whose polygon
    contains that point is the candidate. Path B, fallback: the room whose
    assigned scanner hears the device strongest (effective RSSI, with any
    learned cross-floor attenuation applied). A Gaussian distance scorer with
    a configurable width was described here for a long time; it was never
    what ran, and the knob has been removed.

    Optional k-NN override: if calibration fingerprint data (≥5 points) exists,
    at least two live scanners are in the query, and the k-NN confidence
    exceeds 0.30, the fingerprint result replaces the candidate.

  Stage 2 — Majority-vote window
    At each poll, the candidate room (from Stage 1.5 or k-NN) is added to a
    rolling window sized from Room Change Delay (room_change_delay_s, default
    40 s) over the poll interval (presence_poll_interval_s, default 5 s): 40 s
    at 5 s is a window of 8, and a room needs a simple majority (5) to win.
    A delay of 0 is a window of 1 — the first poll that agrees switches.
    _VOTE_WINDOW (5) / _VOTE_THRESHOLD (3) are only the fallback if that
    sizing fails. Stricter gates (indoor↔outdoor, distant rooms, a short
    dwell) can still ask for every vote in the window.

    The vote window is cleared when a device re-appears after being away, preventing
    stale votes from the previous location from influencing re-entry assignment.

HOME/AWAY PERSISTENCE
─────────────────────
Devices that disappear from the live snapshot are kept in the result dict for a
fixed grace of _AWAY_GRACE_S (120 s, converted to polls) so a momentary signal
gap does not end their presence; after it they are evicted.  Their age_s goes
on from the age they were last listed with, so one that was already away stays
away, and one evicted while still present is reported as departed.  (The old
signal_loss_linger_s setting that tuned this was retired in 0.20.16 and is not
read.)  Labelled devices also stay in the list through the object history, with
an age_s that keeps growing.  Entities read age_s and return "not_home" when
it exceeds the configured away timeout (Settings → Presence → Away timeout;
default 300 s / 5 min).  Entities never go "unavailable" — "not_home" is a
permanently valid HA state.

When ALL scanners go silent simultaneously (total signal dropout), the Kalman
filter decays toward -95 dBm instead of -100 dBm, preserving state ~3× longer
(~200-250 s vs ~70-80 s).  When some scanners are still active (genuine movement),
losing scanners still decay rapidly at -100 dBm for fast room switching.  The vote
window also skips None candidates during total silence, preserving the last
confirmed room assignment.

CONFIDENCE SCORE
─────────────────
Each poll computes room_confidence ∈ [0, 1] based on how decisive the vote window is:
    confidence = top_room_vote_count / vote_window_size
At 1.0 the device has been in the same room for every poll in the window.
At 0.33 (with window=3) only one poll agreed.  Surface in automations via the
extra_state_attributes of sensor.{device}_area.
"""
from __future__ import annotations

import logging
import math
import os
import re
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

import voluptuous as vol
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    DOMAIN, DATA_SETTINGS, DATA_CALIBRATION, DATA_ADAPTIVE, DATA_MODEL,
    DATA_OBJECTS, DATA_CAPTURE, DATA_TRACEBACK, DATA_LOCATION_TRUTH, DATA_MAPS, OUTSIDE_FLOOR_ID,
    DEFAULT_KALMAN_Q, DEFAULT_KALMAN_R,
    DEFAULT_REF_POWER, DEFAULT_PATH_LOSS_EXP,
)
from . import fabric_truth as _fabric_truth, still_watch as _still_watch
from . import tx_scale as _tx_scale
from . import tx_strength as _tx_strength
from .beacon_drift import compute_drift_m, drift_severity
from .perf_sampler import record_duration
from .presence_rules import below_floor as _below_floor
from .ripple import KEPT_OUT as _RIPPLE_KEPT_OUT, kinds as _ripple_kinds
from .telemetry import enabled as _telemetry_on
from .presence_rules import (
    indoor_coverage_floor, is_outdoor_floor, modelled_coverage_floor, room_change_delay_s,
    coverage_evidence, coverage_window_polls, loud_indoors, loudest_two, outdoor_attribution,
    outside_by_coverage, away_timeout_s, is_away, required_votes as _required_votes,
)
from .quiet_errors import COUNTS as _QUIET_COUNTS, note as _quiet_error
from .receiver_beacons import is_receiver_beacon_key as _is_receiver_beacon_key
from .object_store import is_generic_beacon_label as _is_generic_beacon_label
from .solve_geometry import (  # noqa: F401 - the solver's geometry, also read by heldout.py in the child process
    _POSITION_MAX_SIGMA_M, _barrier_attenuation, _position_sigma_m, _range_weight, _slant_to_horizontal,
    _wls_refine,
)
# The solver is in the engine package's presence_coordinator.py. This file keeps the bridge's part: the Follow
# notify helpers, the daily message and the MQTT helpers. It takes each name of the solver that its own code
# reads from the engine's file.
from .engine.padspan_engine.presence_coordinator import (  # noqa: F401
    FollowNotifyNotSent,
)

_LOGGER = logging.getLogger(__name__)


















def mqtt_ready(hass: Any) -> bool:
    """Whether Home Assistant's MQTT can take a publish now. Its async_publish raises while MQTT is not set
    up or its setup is being retried (a broker it can't reach): every labelled device then failed on every
    update (the opt-in reports, 2026-11-27: up to 116,291 a day on one install). A publish while it is merely
    disconnected is dropped anyway (QoS 0), and the retained state goes out again on the next update. An HA
    without mqtt.is_connected publishes as before."""
    try:
        from homeassistant.components.mqtt import is_connected  # noqa: PLC0415
    except ImportError:
        return True
    try:
        return bool(is_connected(hass))
    except (KeyError, AttributeError):  # hass.data[DATA_MQTT] or its client missing: MQTT not set up
        return False


def mqtt_fail_kind(err: BaseException) -> str:
    """Why one publish failed, as a report word: "ha" (Home Assistant refused it: MQTT not set up, a bad
    option), "value" (a topic or payload the broker library won't take), else "other". By class name, so no
    Home Assistant import is needed here."""
    names = {c.__name__ for c in type(err).__mro__}
    if "HomeAssistantError" in names:
        return "ha"
    return "value" if isinstance(err, (ValueError, TypeError)) else "other"


def mqtt_topic_slug(label: str) -> str:
    """A label as one MQTT topic level: lowercase, spaces as "_" — exactly
    the topic it always had, so nothing subscribed to it moves — with only
    the characters a publish topic cannot carry replaced: "#" and "+" are
    wildcards (the publish raised), "/" split the label into levels, and
    NUL is not allowed."""
    slug = str(label or "").lower().replace(" ", "_")
    for ch in ("#", "+", "/", "\x00"):
        slug = slug.replace(ch, "_")
    return slug










# _room_centroids_from_maps and _room_from_bounds removed.
# Fabric is the sole authority: model.room_centroids_m() and model.beacon_room_from_geometry().


















def follow_target_allowed(target: str) -> bool:
    """Whether a Follow target is one of the kinds the picker
    (padspan_ha/notify_services_list) offers: a notify service or entity
    ("notify.<name>", or the bare legacy name), or another integration's
    "<domain>.send_message" (telegram_bot). Nothing else is called: a target
    is a free string anyone can save, and a script takes whatever it is sent.
    Empty means auto-pick, which only ever uses notify."""
    t = (target or "").strip()
    if "." not in t:
        return True
    dom, svc = t.split(".", 1)
    return dom == "notify" or (svc == "send_message" and dom != "script")


async def _async_notify(hass: HomeAssistant, svc: str, target: str, payload: dict[str, Any], link: str, **call: Any) -> None:
    """One call to a notify service, with `link` where its target can carry
    one (alert_link.carry). target: the service's name, or the entity's id."""
    from .alert_link import _bump, carry  # noqa: PLC0415
    linked = await carry(hass, svc, target, payload, link)
    if linked and linked[0] != svc:
        # A phone picked as its entity, sent to through its own service. That
        # one is waited for, beside everything else, and the entity used as
        # ever if it fails.
        hass.async_create_task(_async_phone_or_entity(hass, linked, svc, payload, call), "padspan_ha alert to a phone")
        return
    if linked:
        try:
            await hass.services.async_call("notify", *linked, **call)
            _bump(hass, "alert_link_sent")
            return
        except Exception:  # noqa: BLE001
            # Not blocking, so a call raises only before it runs: nothing
            # went out, and it goes now as it did before there were links.
            _quiet_error("presence:alert_link_refused")
            _bump(hass, "alert_link_refused")
    await hass.services.async_call("notify", svc, payload, **call)


async def _async_phone_or_entity(
    hass: HomeAssistant, linked: tuple[str, dict[str, Any]], svc: str, payload: dict[str, Any], call: dict[str, Any],
) -> None:
    from .alert_link import _bump  # noqa: PLC0415
    try:
        await hass.services.async_call("notify", *linked, **{**call, "blocking": True})
        _bump(hass, "alert_link_sent")
        return
    except Exception:  # noqa: BLE001 — the Companion App raises only for a phone it did not send to
        _quiet_error("presence:alert_link_phone")
        _bump(hass, "alert_link_refused")
    try:
        await hass.services.async_call("notify", svc, payload, **call)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Alert not sent via %s: %s", payload.get("entity_id"), err)


def _auto_targets(hass: HomeAssistant) -> list[tuple[str, str, dict[str, Any]]]:
    """What an alert with no target chosen tries, in order, mail/smtp first:
    (notify service, its name or the entity's id, the data that names it)."""
    from .alert_link import is_mail  # noqa: PLC0415
    services = hass.services.async_services().get("notify", {})
    out: list[tuple[str, str, dict[str, Any]]] = []
    if "send_message" in services:
        out += [("send_message", s.entity_id, {"entity_id": s.entity_id}) for s in hass.states.async_all("notify")]
    out += [(svc, svc, {}) for svc in services if svc != "send_message"]
    out.sort(key=lambda t: 0 if is_mail(t[1]) else 1)
    return out


# ── An address typed for a Follow alert, with no target chosen ──────────────
# Auto-detect took the first mail target there is and never looked at the
# address. It is handed only to SMTP's and Google Mail's own services, which
# mail the recipient they are told (alert_link.notify_owners, never a name with
# "mail" in it: a group, a script and SendGrid take one and mail whom they
# like). A notify entity can't be told one, so it is used only when it is the
# mailbox at that address. An address nobody here knows may be a typo: the alert
# goes to it, and to the old pick as well.
# Nobody else ever gets one: an alert has people's names in it, and what stands
# in for a pick that is away may be a public channel. If the old pick is away,
# nobody gets it, as ever, and the form and the Test say so.

_ADDRESS_RE = re.compile(r"[^\s@<>()\[\],;:\"]+@[^\s@<>()\[\],;:\"']+")


def _typed_address(email: str) -> str:
    """The one address typed, in lower case; "" when it is none."""
    address = email.strip().lower()
    return address if len(address) <= 254 and _ADDRESS_RE.fullmatch(address) else ""


def _members(hass: HomeAssistant, label: str) -> set[str]:
    """A notify service, and every service in it when it is a group; not a
    member with data of its own, which can be another recipient."""
    from .alert_link import notify_owners  # noqa: PLC0415
    groups, out, todo = notify_owners(hass, "group"), set(), [label]
    while todo:
        svc = todo.pop()
        if svc not in out:
            out.add(svc)
            todo += [str(m.get("action") or m.get("service") or "") for m in getattr(groups.get(svc), "entities", None) or ()
                     if not m.get("data")]
    return out


def _mailboxes(hass: HomeAssistant, label: str) -> set[str]:
    """The addresses a notify target mails when it is told none, as far as
    Home Assistant says: an SMTP entity's is in its unique id ("<entry>_<address>";
    its name has the sender's), an SMTP service has its list, and a group has its
    services'. Empty: not known."""
    from .alert_link import notify_entry, is_up, notify_owners  # noqa: PLC0415
    if label.startswith("notify."):
        entry = notify_entry(hass, label)
        if getattr(entry, "platform", None) != "smtp" or not is_up(hass, label):
            return set()
        uid, own = str(entry.unique_id), f"{getattr(entry, 'config_entry_id', None)}_"
        found = {uid[len(own):] if uid.startswith(own) else uid.partition("_")[2]}
    else:
        smtp = notify_owners(hass, "smtp")
        found = {a for svc in _members(hass, label) for a in getattr(smtp.get(svc), "recipients", None) or ()}
    return {str(a).strip().lower() for a in found} - {""}


def address_targets(hass: HomeAssistant, email: str) -> tuple[list[tuple[str, str, dict[str, Any]]], bool]:
    """(the ones of _auto_targets that can send to this address, its own
    mailbox first; whether Home Assistant knows the address: one of them is
    set up for it). None when nothing here can send to it."""
    from .alert_link import notify_owners  # noqa: PLC0415
    address = _typed_address(email)
    if not address:
        return [], False
    told, gmail = notify_owners(hass, "smtp", "google_mail"), notify_owners(hass, "google_mail")
    slug = re.sub(r"[^a-z0-9]+", "_", address).strip("_")        # a Gmail service is named after its account
    own, able = [], []
    for svc, label, data in _auto_targets(hass):
        mine = address in _mailboxes(hass, label)
        if not data and label in told:
            mine = mine or (svc == slug and svc in gmail)
            (own if mine else able).append((svc, label, {"target": email.strip()}))
        elif data and mine:
            own.append((svc, label, data))
    return own + able, bool(own)


def _address_targets(hass: HomeAssistant, email: str) -> tuple[list[tuple[str, str, dict[str, Any]]], bool]:
    """address_targets; nothing when it can't be worked out: an alert is never
    lost over it."""
    try:
        return address_targets(hass, email)
    except Exception:  # noqa: BLE001
        _quiet_error("presence:address_targets")
        return [], False


async def _async_to_address(
    hass: HomeAssistant, reach: list[tuple[str, str, dict[str, Any]]], title: str, message: str, link: str, context: Any = None,
) -> str:
    """Send through the first of `reach` that takes it: its label, "" when none did."""
    for svc, label, data in reach:
        try:
            await _async_notify(hass, svc, label, {"title": title, "message": message, **data}, link, context=context)
            return label
        except Exception:  # noqa: BLE001 — the next one
            _quiet_error("presence:address_send")
    return ""


def address_route(hass: HomeAssistant, email: str) -> dict[str, Any]:
    """Where a Follow alert with this address and no target chosen goes, for
    the alert's form: {service: "" when nothing can send, to_address, also: the
    old pick, when it gets it too, nobody: the old pick is all there is and it
    is unavailable}."""
    from .alert_link import is_up  # noqa: PLC0415
    reach, known = address_targets(hass, email)
    pick = next((t[1] for t in _auto_targets(hass)), "")
    up = bool(pick) and is_up(hass, pick)
    return {"service": reach[0][1] if reach else pick, "to_address": bool(reach), "also": pick if reach and not known and up else "",
            "nobody": bool(pick) and not reach and not up}


async def async_send_follow_alert(
    hass: HomeAssistant, preferred: str, email: str, title: str, message: str,
    context: Any = None, *, link: str = "",
) -> tuple[str, bool, str]:
    """A Follow alert, and Follow's Test: (what it was sent through, whether
    that was to the address typed for it with no target chosen, what it went
    through as well). An address nothing here can send to, or that refuses it,
    leaves the alert to the old pick (async_send_follow_notify), and one Home
    Assistant doesn't know gets the old pick too (a typo). The form says which
    (address_route)."""
    from .alert_link import is_up  # noqa: PLC0415
    reach, known = _address_targets(hass, email) if email and not preferred else ([], False)
    there = await _async_to_address(hass, reach, title, message, link, context)
    if there and known:
        return there, True, ""
    try:
        picked = await async_send_follow_notify(hass, preferred, email, title, message, context, link=link)
    except Exception:
        if not there:
            raise
        _quiet_error("presence:address_also")
        picked = ""
    return (there, True, picked if is_up(hass, picked) else "") if there else (picked, False, "")


def _told_by(hass: HomeAssistant, label: str, email: str) -> set[str]:
    """Who has a notice for certain once this target has taken it: the target
    itself, and the addresses it mails. email: the one it was told, if any."""
    from .alert_link import is_up, notify_owners, phone_services  # noqa: PLC0415
    try:
        if not is_up(hass, label):
            return set()
        boxes = _mailboxes(hass, label)
        if email and not label.startswith("notify.") and label not in phone_services(hass):
            # Told an address: that one has it, and the service's own list only when that is all it is.
            mailed = _members(hass, label) & set(notify_owners(hass, "smtp", "google_mail"))
            address = _typed_address(email) if mailed else ""
            return {address, *([label] if label in mailed and boxes == {address} else [])} - {""}
        return {label, *boxes}
    except Exception:  # noqa: BLE001 — nobody is taken as told
        _quiet_error("presence:notice_told")
        return set()


async def async_send_follow_notice(
    hass: HomeAssistant, targets: list[tuple[str, str]], title: str, message: str, what: str, link: str = "",
) -> bool:
    """A notice that isn't about one device (an alarm, the robovac's beacon,
    Vacation Mode) to Follow's saved targets; True if one went. `what`: what it
    is, for the log. Everybody who got it when the address was never looked at
    still gets it: a target with an address and none chosen goes to the old
    pick, and to the address AS WELL, and to nobody else. After the others, at
    the same moment; the pick only when it hasn't had this very notice, the
    address only when it isn't known to have it. With no such target nothing is
    asked or reordered."""
    def typed(target: tuple[str, str]) -> bool:
        return bool(target[1] and not target[0])
    some = any(map(typed, targets))
    told: set[str] = set()          # who has it for certain (_told_by)
    plain: set[str] = set()         # the targets that took it as the old pick is sent it
    sent = False
    for preferred, email in sorted(targets, key=typed):
        try:
            pick = _old_pick(hass) if typed((preferred, email)) else ""
            if not pick or pick not in told | plain:
                label = await async_send_follow_notify(hass, preferred, email, title, message, link=link)
                sent = True
                if some:
                    told |= _told_by(hass, label, email if preferred else "")
                    plain |= set() if preferred and email else {label}
        except Exception as err:  # noqa: BLE001 — FollowNotifyNotSent or the call's own
            _LOGGER.warning("%s not sent via %s: %s", what, preferred or email or "auto-detect", err)
        if typed((preferred, email)) and _typed_address(email) not in told:
            label = await _async_to_address(hass, _address_targets(hass, email)[0], title, message, link)
            if label:
                sent = True
                told |= {_typed_address(email), *(_told_by(hass, label, "") if label.startswith("notify.") else ())}
    return sent


def _old_pick(hass: HomeAssistant) -> str:
    """What Auto-detect tries first; "" when there is none."""
    try:
        return next((t[1] for t in _auto_targets(hass)), "")
    except Exception:  # noqa: BLE001 — said by the send
        _quiet_error("presence:notice_picked")
        return ""


async def async_send_follow_notify(
    hass: HomeAssistant, preferred: str, email: str, title: str, message: str,
    context: Any = None, *, blocking: bool = False, link: str = "",
) -> str:
    """Send one alert: the one dispatch Follow's alerts and its Test button
    (both through async_send_follow_alert) share with every other notice, so a
    Test that passes is an alert that arrives. A chosen target is tried as a
    notify entity (send_message), a legacy notify service, then another
    integration's send service — and only it.
    With none chosen, the notify targets are auto-picked, mail/smtp first.
    `context` is the person's who asked (the Test button), so Home Assistant
    checks the call against them; alerts have none, as automations do.
    `blocking`: wait for each call's answer, so one that fails raises here
    and Home Assistant does not write the failed call, message and all, to
    its log (Tell a person, tell.py); alerts are sent as they always were.
    `link`: the page the alert is about, a path in Home Assistant, carried as
    the target can (alert_link.carry). Not with `blocking`: see _async_notify.
    Returns what it was sent through; raises FollowNotifyNotSent."""
    services = hass.services.async_services().get("notify", {})
    has_send_message = "send_message" in services
    entity_ids = [s.entity_id for s in hass.states.async_all("notify")]
    alert_data: dict[str, Any] = {"title": title, "message": message}
    wait: dict[str, Any] = {"blocking": True} if blocking else {}
    if preferred and not follow_target_allowed(preferred):
        raise FollowNotifyNotSent("not_allowed", f"{preferred} is not a notification target")
    if preferred:
        # The picker saves "notify.<name>" for both kinds of target. Only one
        # that exists as a notify ENTITY goes through send_message: a phone
        # (mobile_app) is a legacy SERVICE, and send_message aimed at an
        # entity that does not exist logs and returns, no error — so an alert
        # to a chosen phone counted as sent and went nowhere. A legacy one is
        # called by its own name, with or without the prefix.
        slug = preferred.split(".", 1)[1] if preferred.startswith("notify.") else preferred
        last_err: Exception | None = None
        if preferred in entity_ids and has_send_message:
            try:
                # Message, title and the entity only: send_message refuses any
                # other key ("extra keys not allowed @ data['target']"), so an
                # email filled in as well failed every alert to the entity.
                await _async_notify(hass, "send_message", preferred, {**alert_data, "entity_id": preferred}, link, context=context, **wait)
                return preferred
            except Exception as err:  # noqa: BLE001 — reported below
                last_err = err
        if slug and slug != "send_message" and slug in services:
            try:
                await _async_notify(hass, slug, slug, {**alert_data, "target": email} if email else alert_data, link,
                                    context=context, **wait)
                return slug
            except Exception:  # noqa: BLE001
                _quiet_error("presence:follow_notify_service")
                try:
                    await hass.services.async_call("notify", slug, alert_data, context=context, **wait)
                    return slug
                except Exception as err:  # noqa: BLE001 — reported below
                    last_err = err
        if "." in preferred and not preferred.startswith("notify."):
            # Another integration's send service the picker offers
            # (telegram_bot.send_message): called as itself.
            _dom, _svc = preferred.split(".", 1)
            if hass.services.has_service(_dom, _svc):
                try:
                    await hass.services.async_call(_dom, _svc, alert_data, context=context, **wait)
                    return preferred
                except Exception as err:  # noqa: BLE001 — reported below
                    last_err = err
        # The chosen target is gone (phone renamed or removed) or its call
        # failed: counted as failed, never sent to some other phone or
        # mailbox instead.
        if last_err is not None:
            raise FollowNotifyNotSent("send_failed", f"{preferred}: {last_err}")
        raise FollowNotifyNotSent("not_found", f"{preferred} is not in Home Assistant")
    auto_targets = _auto_targets(hass)
    if not auto_targets:
        raise FollowNotifyNotSent("no_notify", "no notify services available in HA")
    last_auto_err: Exception | None = None
    for svc_name, label, data in auto_targets:
        try:
            await _async_notify(hass, svc_name, label, {**alert_data, **data}, link, context=context, **wait)
            return label
        except Exception as err:  # noqa: BLE001 — the next one is tried
            last_auto_err = err
    raise FollowNotifyNotSent("send_failed", f"auto-detect: {last_auto_err}")


# ── Yesterday at home (approved 2026-11-23, free, off by default) ───────────
# One short morning message about the day before, through Home Assistant
# notify: who came and went and when, guest tags that arrived or left, the
# rooms empty longest, and lights left on in rooms where nobody was. The
# figures are Traceback's for that day (traceback_store.day_summary), and the
# message links to Traceback on that day. Settings → Tracking → Phones and
# guest tags. The poll asks yesterday_due each time; it answers at once while
# off. The day told is saved before the message goes (yesterday_home_sent_day),
# so a restart never sends it twice. In English, as every PadSpan notification is.

YESTERDAY_LINES: tuple[str, ...] = ("comings", "guests", "empty_rooms", "lights", "energy")   # energy: only while Energy is on
LIGHT_LEFT_MIN_S = 1800.0     # on this long with nobody in the room: "left on"
EMPTY_ROOMS_SHOWN = 3
PEOPLE_SHOWN = 8
EVENTS_SHOWN = 6              # per person or guest
LIGHTS_SHOWN = 4


def yesterday_clock(spec: Any) -> int | None:
    """Minutes after midnight for "HH:MM", else None."""
    s = str(spec or "").strip()
    if len(s) != 5 or s[2] != ":" or not (s[:2] + s[3:]).isdigit():
        return None
    h, m = int(s[:2]), int(s[3:])
    return h * 60 + m if h < 24 and m < 60 else None


def _house_tz(hass: Any) -> Any:
    from zoneinfo import ZoneInfo  # noqa: PLC0415
    try:
        return ZoneInfo(getattr(hass.config, "time_zone", None) or "UTC")
    except Exception:  # noqa: BLE001 — an unknown zone name: the house's day as UTC's
        _quiet_error("presence:yesterday_tz")
        return ZoneInfo("UTC")


def yesterday_window(hass: Any, now_ts: float) -> tuple[str, float, float]:
    """("YYYY-MM-DD", start, end) of the day before now, midnight to
    midnight in Home Assistant's time zone (23 or 25 hours across a clock change)."""
    from datetime import datetime, time as dtime  # noqa: PLC0415
    tz = _house_tz(hass)
    today = datetime.fromtimestamp(now_ts, tz).date()
    day = today - timedelta(days=1)
    start = datetime.combine(day, dtime(0), tzinfo=tz).timestamp()
    end = datetime.combine(today, dtime(0), tzinfo=tz).timestamp()
    return day.isoformat(), start, end


def _past_time(hass: Any, data: dict[str, Any], now_ts: float) -> bool:
    from datetime import datetime  # noqa: PLC0415
    at = yesterday_clock(data.get("yesterday_home_time"))
    if at is None:
        at = 8 * 60
    local = datetime.fromtimestamp(now_ts, _house_tz(hass))
    return local.hour * 60 + local.minute >= at


def yesterday_due(hass: Any, data: dict[str, Any], now_ts: float) -> str | None:
    """The day to tell now, or None: on, today's time reached, and that day
    not told yet. A Home Assistant that was off at the time tells it when it
    is back, the same day."""
    if data.get("yesterday_home_enabled") is not True or not _past_time(hass, data, now_ts):
        return None
    day = yesterday_window(hass, now_ts)[0]
    return None if data.get("yesterday_home_sent_day") == day else day


def yesterday_stamp_on(hass: Any, data: dict[str, Any], now_ts: float | None = None) -> str | None:
    """Turned on after today's time: the day to mark as told, so the first
    message comes at the time tomorrow instead of at once."""
    now_ts = time.time() if now_ts is None else now_ts
    return yesterday_window(hass, now_ts)[0] if _past_time(hass, data, now_ts) else None


def yesterday_page(start: float, end: float) -> str:
    """Traceback on that day (panel.js ?view=traceback&from=&to=, epoch seconds)."""
    return f"/padspan-ha?view=traceback&from={int(start)}&to={int(end)}"


def yesterday_link(hass: Any, start: float, end: float) -> str:
    """yesterday_page's full address, for the message's text."""
    path = yesterday_page(start, end)
    try:
        from homeassistant.helpers.network import get_url  # noqa: PLC0415
        return get_url(hass, prefer_external=True).rstrip("/") + path
    except Exception:  # noqa: BLE001 — no URL set up in Home Assistant: the path alone
        _quiet_error("presence:yesterday_link")
        return path


def lights_left_on(history: dict[str, list[tuple[float, str]]], light_rooms: dict[str, tuple[str, str]],
                   empty: dict[str, list[tuple[float, float]]], start: float, end: float) -> list[tuple[str, str, float]]:
    """[(room, light name, seconds)]: how long each light was on in its
    room's empty stretches that day, LIGHT_LEFT_MIN_S or more, longest first.
    history: {entity: [(ts, state)]} from the recorder; light_rooms: {entity:
    (room, name)}; empty: {room: [(from, to)]}."""
    from .engine.padspan_engine.traceback_store import _merge  # noqa: PLC0415
    out = []
    for eid, (room, name) in light_rooms.items():
        rows = sorted(history.get(eid) or [])
        on: list[tuple[float, float]] = []
        for i, (ts, state) in enumerate(rows):
            if state == "on":
                nxt = rows[i + 1][0] if i + 1 < len(rows) else end
                s, e = max(ts, start), min(nxt, end)
                if e > s:
                    on.append((s, e))
        total = 0.0
        for s, e in _merge(on):
            for es, ee in empty.get(room) or []:
                total += max(0.0, min(e, ee) - max(s, es))
        if total >= LIGHT_LEFT_MIN_S:
            out.append((room, name, total))
    out.sort(key=lambda r: (-r[2], r[0], r[1]))
    return out


def _span_words(seconds: float) -> str:
    m = int(round(seconds / 60.0))
    h, m = divmod(m, 60)
    return f"{h} h {m} min" if h and m else f"{h} h" if h else f"{m} min"


def yesterday_message(day_label: str, summary: dict[str, Any], rooms: list[str], lights: list[tuple[str, str, float]],
                      lines: list[str], start: float, end: float, clock: Any, link: str,
                      covered: bool = True, energy: str | None = None) -> tuple[str, str, list[str]]:
    """(title, message, the lines that had something). clock(ts) -> "HH:MM".
    rooms: the rooms PadSpan can see someone in; covered: Traceback was
    recording before the day began, so a room with no one in it was empty
    (without that, the empty rooms and lights lines say nothing). energy:
    the kWh and cost used in empty rooms (energy.yesterday_words), said only
    while Energy is on."""
    from .engine.padspan_engine.traceback_store import empty_spans  # noqa: PLC0415
    parts: list[str] = []
    said: list[str] = []

    def _events(evs: list[tuple[str, float]]) -> str:
        shown = ", ".join(f"{kind} {clock(ts)}" for kind, ts in evs[:EVENTS_SHOWN])
        return shown + (f" and {len(evs) - EVENTS_SHOWN} more" if len(evs) > EVENTS_SHOWN else "")

    if "comings" in lines and summary.get("people"):
        ppl = summary["people"]
        txt = "; ".join(f"{p['name']} {_events(p['events'])}" for p in ppl[:PEOPLE_SHOWN])
        if len(ppl) > PEOPLE_SHOWN:
            txt += f"; {len(ppl) - PEOPLE_SHOWN} more"
        parts.append(f"Came and went: {txt}.")
        said.append("comings")
    if "guests" in lines and summary.get("guests"):
        txt = "; ".join((f"{g['name']} ({g['tag']}) " if g.get("tag") else f"{g['name']} ") + _events(g["events"])
                        for g in summary["guests"])
        parts.append(f"Guests: {txt}.")
        said.append("guests")
    if "empty_rooms" in lines and covered and rooms:
        longest = []
        for room in rooms:
            spans = empty_spans((summary.get("occupied") or {}).get(room) or [], start, end)
            if spans:
                s, e = max(spans, key=lambda sp: (sp[1] - sp[0], -sp[0]))
                longest.append((e - s, room, s, e))
        longest.sort(key=lambda r: (-r[0], r[1]))
        if longest:
            def _when(s: float, e: float) -> str:
                if s <= start and e >= end:
                    return "all day"
                at = f"until {clock(e)}" if s <= start else f"from {clock(s)}" if e >= end else f"{clock(s)}-{clock(e)}"
                return f"{at} ({_span_words(e - s)})"
            bits = [f"{room} {_when(s, e)}" for _len, room, s, e in longest[:EMPTY_ROOMS_SHOWN]]
            parts.append("Empty longest: " + "; ".join(bits) + ".")
            said.append("empty_rooms")
    if "lights" in lines and covered and lights:
        bits = [f"{name} ({room}) {_span_words(secs)}" for room, name, secs in lights[:LIGHTS_SHOWN]]
        if len(lights) > LIGHTS_SHOWN:
            bits.append(f"{len(lights) - LIGHTS_SHOWN} more")
        parts.append("Lights on with nobody there: " + "; ".join(bits) + ".")
        said.append("lights")
    if energy and covered:
        parts.append(energy)
        said.append("energy")
    if not parts:
        parts.append("Nothing to report.")
    parts.append(f"Traceback for the day: {link}")
    return f"PadSpan: yesterday at home ({day_label})", "\n".join(parts), said


async def async_send_yesterday_home(hass: HomeAssistant, day: str, rooms: list[str],
                                    now_ts: float | None = None) -> str:
    """Tell `day` (yesterday_due's): "sent", "nothing" (sent, nothing to
    report) or "failed". The day is saved as told first, so a restart, or a
    send that fails, never sends it again."""
    from datetime import datetime  # noqa: PLC0415
    from .presence_rules import place_name  # noqa: PLC0415
    from .telemetry import bump  # noqa: PLC0415
    now_ts = time.time() if now_ts is None else now_ts
    st = hass.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    _day, start, end = yesterday_window(hass, now_ts)
    if st is None or _day != day:
        return "failed"
    await st.async_set(yesterday_home_sent_day=day)
    data = st.data or {}
    lines = [w for w in YESTERDAY_LINES if w in (data.get("yesterday_home_lines") or [])]
    tb = hass.data.get(DOMAIN, {}).get(DATA_TRACEBACK)
    guests: list[dict[str, Any]] = []
    if "guests" in lines:
        try:
            from .guest_tags import async_get_store, enabled as _guests_on  # noqa: PLC0415
            if _guests_on(hass):
                gs = await async_get_store(hass)
                for s in gs.sessions().values():
                    if (s.get("start") or 0) < end and (s.get("ended") or float("inf")) > start:
                        tag = gs.tags().get(s.get("pid")) or {}
                        guests.append({"pid": s.get("pid"), "keys": tag.get("keys") or [], "label": tag.get("label"),
                                       "name": s.get("name"), "start": s.get("start"), "end": s.get("ended")})
        except Exception:  # noqa: BLE001 — the guests line is left out
            _quiet_error("presence:yesterday_guests")
    summary: dict[str, Any] = {"people": [], "guests": [], "occupied": {}, "frames": 0}
    covered = False
    if tb is not None:
        summary = await tb.async_day_summary(start, end, guests)
        covered = await tb.async_recorded_before(start)
    # The rooms PadSpan can see someone in: each receiver's room, and every
    # room Traceback had someone in that day, one spelling each.
    by_name: dict[str, str] = {}
    for r in [*rooms, *(summary.get("occupied") or {})]:
        if r and place_name(r) not in by_name:
            by_name[place_name(r)] = r
    occ: dict[str, list[tuple[float, float]]] = {}
    for r, spans in (summary.get("occupied") or {}).items():
        occ.setdefault(by_name[place_name(r)], []).extend(spans)
    summary["occupied"] = occ
    room_list = sorted(by_name.values())
    lights: list[tuple[str, str, float]] = []
    if "lights" in lines and covered and room_list:
        try:
            from .engine.padspan_engine.traceback_store import empty_spans  # noqa: PLC0415
            from .vacation_mode import _async_fetch_history, _eligible_entity_ids  # noqa: PLC0415
            from .ws_occupancy import _entity_area_name  # noqa: PLC0415
            light_rooms: dict[str, tuple[str, str]] = {}
            for eid in _eligible_entity_ids(hass):
                if not eid.startswith("light."):
                    continue
                room = by_name.get(place_name(_entity_area_name(hass, eid)))
                if room:
                    state = hass.states.get(eid)
                    name = str((getattr(state, "attributes", None) or {}).get("friendly_name") or eid)
                    light_rooms[eid] = (room, name)
            if light_rooms:
                # Two days back from midnight: a 25-hour day is held whole.
                hist = await _async_fetch_history(hass, sorted(light_rooms), 2,
                                                  end=datetime.fromtimestamp(end, _house_tz(hass)))
                empty = {r: empty_spans(occ.get(r) or [], start, end) for r in room_list}
                lights = lights_left_on(hist or {}, light_rooms, empty, start, end)
        except Exception:  # noqa: BLE001 — the lights line is left out
            _quiet_error("presence:yesterday_lights")
    # Energy (the add-on, while it is on): the kWh and cost used in rooms nobody had been in for its empty time.
    energy_line = None
    if "energy" in lines and covered and room_list:
        try:
            from .energy import async_yesterday, yesterday_words  # noqa: PLC0415
            energy_line = yesterday_words(await async_yesterday(hass, start, end, {r: occ.get(r) or [] for r in room_list}))
        except Exception:  # noqa: BLE001 — the energy line is left out
            _quiet_error("presence:yesterday_energy")
    tz = _house_tz(hass)

    def clock(ts: float) -> str:
        return datetime.fromtimestamp(ts, tz).strftime("%H:%M")
    label = datetime.fromtimestamp(start, tz).strftime("%a %d %b")
    target = str(data.get("yesterday_home_target") or "").strip()
    page = yesterday_page(start, end)
    # Home Assistant's own notification is read in Home Assistant, and takes Markdown.
    link = yesterday_link(hass, start, end) if target else f"[Open in PadSpan]({page})"
    title, message, said = yesterday_message(label, summary, room_list, lights, lines, start, end, clock,
                                             link, covered, energy_line)
    try:
        if target:
            await async_send_follow_notify(hass, target, "", title, message, link=page)
        else:
            from homeassistant.components.persistent_notification import async_create  # noqa: PLC0415
            async_create(hass, message, title=title, notification_id="padspan_ha_yesterday_home")
    except Exception as err:  # noqa: BLE001 — FollowNotifyNotSent or the call's own
        _LOGGER.warning("Yesterday at home not sent via %s: %s", target or "a Home Assistant notification", err)
        bump(hass, "yesterday_home:failed")
        return "failed"
    bump(hass, "yesterday_home:sent" if said else "yesterday_home:nothing")
    for w in said:
        bump(hass, f"yesterday_home:line_{w}")
    return "sent" if said else "nothing"


class PollEndFeatures:
    """Two methods of the solver's class that act on Home Assistant alone, each as it was.

    The solver is in the engine package. Its poll ran four features at its end: the daily message, lights follow,
    Tell a person and the MQTT publish. The bridge runs them at each poll's result. Each method here still reads
    the solver's state through `self`: its `hass`, `_last_source_to_area` and `_mqtt_down`. The engine sends the
    values that the features took beside the result as the poll's `poll_end`.
    """

    def _maybe_yesterday_home(self) -> None:
        """Start the morning message when it is due (yesterday_due), in its
        own task so the poll never waits on Traceback's files."""
        try:
            st = self.hass.data.get(DOMAIN, {}).get(DATA_SETTINGS)
            data = (st.data if st else None) or {}
            if data.get("yesterday_home_enabled") is not True:
                return
            task = getattr(self, "_yesterday_task", None)
            if task is not None and not task.done():
                return
            day = yesterday_due(self.hass, data, time.time())
            if day:
                rooms = sorted({str(r) for r in self._last_source_to_area.values() if r})
                self._yesterday_task = self.hass.async_create_task(
                    async_send_yesterday_home(self.hass, day, rooms))
        except Exception:  # noqa: BLE001 — never stops the poll
            _quiet_error("presence:yesterday_home")

    async def _async_mqtt_publish(self, result: dict[str, Any]) -> None:
        """Publish device state to MQTT topics if enabled in settings.

        Publishes to padspan/devices/{slug}/state (JSON), /area, and /distance
        with retain=True so MQTT consumers get the last known state on connect.
        Only devices with a user_label are published (unlabeled devices are
        typically not interesting for external automation).
        Errors are silently logged — MQTT is optional and must never break the
        presence pipeline.
        """
        try:
            st = self.hass.data.get(DOMAIN, {}).get(DATA_SETTINGS)
            if not st or not (st.data or {}).get("mqtt_publish_enabled", False):
                return
            from homeassistant.components.mqtt import async_publish  # noqa: PLC0415
            # MQTT not set up or not connected: this round is skipped and counted once, not once per device.
            from .telemetry import bump  # noqa: PLC0415
            # Nothing labelled, nothing to publish: no round, so no count either way (the report's skipped share).
            if not any(obj.get("user_label") for obj in result.values()):
                return
            if not mqtt_ready(self.hass):
                self._mqtt_down = True
                bump(self.hass, "mqtt_publish_skipped")
                return
            import json as _json  # noqa: PLC0415
            from .presence_rules import calc_distance  # noqa: PLC0415
            # The same away rule as the HA Area/Distance sensors: "home" used a
            # fixed 300 s, /area kept the last room while the sensor said
            # not_home, and /distance was never sent (nothing set "distance").
            _away_s = away_timeout_s(self.hass)
            sent = 0
            for key, obj in result.items():
                label = obj.get("user_label")
                if not label:
                    continue
                slug = mqtt_topic_slug(label)
                if not slug:
                    continue
                topic_base = f"padspan/devices/{slug}"
                # State JSON
                _away = is_away(obj, _away_s)
                payload = {
                    "room": obj.get("room"),
                    "rssi": obj.get("rssi"),
                    "age_s": obj.get("age_s"),
                    "home": not _away,
                    "room_confidence": obj.get("room_confidence"),
                }
                # One device's failure is that device's: the try once wrapped
                # the whole loop, so one bad publish stopped every device after it.
                try:
                    await async_publish(self.hass, f"{topic_base}/state", _json.dumps(payload), retain=True)
                    await async_publish(self.hass, f"{topic_base}/area",
                                        "not_home" if _away else (obj.get("room") or "unknown"), retain=True)
                    rssi = obj.get("rssi")
                    if not _away and isinstance(rssi, (int, float)):
                        await async_publish(self.hass, f"{topic_base}/distance",
                                            str(calc_distance(float(rssi), obj, self.hass)), retain=True)
                    sent += 1
                except Exception as err:  # noqa: BLE001
                    _QUIET_COUNTS["presence:mqtt_publish_one"] += 1
                    _LOGGER.debug("MQTT publish for %s failed", slug, exc_info=True)
                    bump(self.hass, "mqtt_publish_failed")
                    kind = mqtt_fail_kind(err)          # each name written out: the vocabulary test finds its call
                    if kind == "ha":
                        bump(self.hass, "mqtt_publish_failed_kind:ha")
                    elif kind == "value":
                        bump(self.hass, "mqtt_publish_failed_kind:value")
                    else:
                        bump(self.hass, "mqtt_publish_failed_kind:other")
            # The opt-in report's MQTT pieces: a round that reached the broker, and the first one after MQTT was down.
            if sent:
                bump(self.hass, "mqtt_publish_ok")
                if getattr(self, "_mqtt_down", False):
                    self._mqtt_down = False
                    bump(self.hass, "mqtt_publish_recovered")
        except ImportError:
            _LOGGER.debug("MQTT component not available — skipping MQTT publish")
        except Exception:
            _QUIET_COUNTS["presence:mqtt_publish"] += 1
            _LOGGER.debug("MQTT publish error", exc_info=True)
