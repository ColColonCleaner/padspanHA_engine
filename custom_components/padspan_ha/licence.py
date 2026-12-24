# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The tier model — one owner of "what is this install allowed to do?".

Four programs, two dials. The EDITION is which build was downloaded (full or
bright); the TIER is what the key says. Everything else is the cross product:

    PadSpan HA          full    no key       free    the only keyless program
    PadSpan Pro         full    key: pro     everything, everywhere
    PadSpan Bright      bright  no key       free    lighting only, locked
    PadSpan Bright Pro  bright  key: bright  the whole lighting product

The key sets CAPABILITY, the edition sets VISIBILITY. A `pro` key typed into
a Bright install unlocks every lighting feature — it simply has nothing else
to show — so nobody ever has to answer "which key for which download".

The ladder `free < bright < pro` is strict — Pro is a superset — so every
gate is one comparison (tier_at_least), never a feature matrix.

    effective tier = max(SHIPPED FLOOR, what the key resolves to)

The floor is a build constant (build_info.TIER_FLOOR), never fetched: a
lighting map that needs the licence server before it draws is a map that
goes blank when the internet does. The server can only ever RAISE the tier.

THE ONE RULE THAT MUST NOT GO WRONG: a key with no `tier` field resolves to
`pro`. Every key issued before the field existed is a Pro key; getting this
backwards silently demotes every paying customer on the release that ships
it. tests/test_licence_tiers.py pins it.

The gate governs EDITING only, as it always has: data a user created stays
readable and exportable when a licence lapses.

ADD-ONS sit beside the ladder, not on it (the owner, 2026-11-25). One feature
each, sold to installs without Pro; Pro includes them all. A buyer's add-ons
share one key, which resolves to `free` and carries them: license_addons (the
ones the server says are running) and license_addons_until (each one's end,
with the same grace as a key). The licence server answers an add-on key only
to a PadSpan that says which add-ons it knows (licence_homes.home_params),
because an older one would read any valid key as Pro; and here a key that
carries an add-on but names no tier reads `free`, never `pro`.
addon_allowed(settings, key_active, name) is the one rule; a new add-on is a
name in ADDONS (and a line in the licence server's and the site's tables).
"""

from __future__ import annotations

from typing import Any

from .build_info import EDITION, TIER_FLOOR
from .const import DATA_SETTINGS, DOMAIN
# The engine's part of this module (the engine package's licence.py). Each name stays importable from here,
# for this file's own code and for the bridge's other files.
from .engine.padspan_engine.licence import (  # noqa: F401
    ADDONS,
    ADDON_ON_SALE_FROM,
    NOT_ON_SALE,
    TIERS,
    _RANK,
    _clock,
    _now,
    addon_on_sale,
    addons_on_sale,
    free_basics,
    house3d_tier,
    normalize_addons,
    normalize_tier,
    placement_tier,
    tier_at_least,
)

# The plan the licence server names an add-on key's answers with. Stored with the key (license_plan) at activation
# and on every check, so a key whose add-ons this PadSpan doesn't know yet still reads as an add-on key, never Pro.
ADDON_PLAN = "addons"
# The licence server's answer status for an add-on key whose add-ons are all newer than this PadSpan: kept as
# license_home_status, said on the licence card ("This add-on needs a newer PadSpan — update PadSpan."), never Pro.
NEEDS_UPDATE = "needs_update"
# Held back from a Pro trial while not on sale (the owner, 2026-11-26: "Hold it back from trials"): a trial key does not
# unlock it, a paid Pro key and a key holding it do. Taken out of NOT_ON_SALE, it follows the trial like any add-on.
HELD_FROM_TRIALS: tuple[str, ...] = ("energy",)
# An add-on sold as part of another (the owner, 2026-11-26: Forensics merged into Presence insights, "insights"): no
# longer sold on its own (NOT_ON_SALE), and a key holding either has both, so a Forensics bought before the merge
# keeps working and gets the rest. The licence server answers the same way (license/index.php ps_addons).
ADDON_PART_OF: dict[str, str] = {"forensics": "insights"}











def normalize_addons_until(value: Any) -> dict[str, str]:
    """Each add-on's end as the server gave it ({name: "YYYY-MM-DD HH:MM:SS"}):
    known add-ons with a string date only, in ADDONS order."""
    if not isinstance(value, dict):
        return {}
    return {a: value[a][:32] for a in ADDONS if isinstance(value.get(a), str) and value[a].strip()}




def tier_max(a: str, b: str) -> str:
    return a if _RANK.get(a, 0) >= _RANK.get(b, 0) else b


def tier_min(a: str, b: str) -> str:
    return a if _RANK.get(a, 0) <= _RANK.get(b, 0) else b


def key_tier(settings: dict[str, Any] | None) -> str:
    """What the stored key resolves to, ignoring expiry.

    No key → free. A key with a `license_tier` the server told us → that.
    A key with NO tier field → `pro`: every key issued before the field
    existed is a Pro key. This default is the demotion guard and must not
    change. A key that carries an add-on is never one of those: with no tier
    it reads `free`, so an add-on key can never become Pro here.
    """
    d = settings or {}
    if not str(d.get("forensics_license_key") or "").strip():
        return "free"
    if str(d.get("license_plan") or "") == ADDON_PLAN or str(d.get("license_home_status") or "") == NEEDS_UPDATE:
        return "free"                                  # an add-on key, whatever else is stored
    tier = normalize_tier(d.get("license_tier"), default="")
    if tier:
        return tier
    addon_key = normalize_addons(d.get("license_addons")) or normalize_addons_until(d.get("license_addons_until"))
    return "free" if addon_key else "pro"


def effective_tier(settings: dict[str, Any] | None, key_active: bool, *,
                   floor: str | None = None) -> str:
    """The tier this install runs at.

    max(floor, key tier) while the key is active (activated and inside the
    grace window), the floor otherwise. `license_tier_override` may only
    LOWER the result — it exists so a Pro developer can look at what a free
    or Bright user sees, and it can never be a way past the licence.
    """
    d = settings or {}
    fl = normalize_tier(floor if floor is not None else TIER_FLOOR, default="free")
    tier = tier_max(fl, key_tier(d)) if key_active else fl
    override = str(d.get("license_tier_override") or "").strip().lower()
    if override in _RANK:
        tier = tier_min(tier, override)
    return tier










def edition() -> str:
    """Which build this is: 'full' or 'bright' (build_info, stamped at release)."""
    return "bright" if str(EDITION).strip().lower() == "bright" else "full"


def hass_tier(hass: Any) -> str:
    """The effective tier from a running Home Assistant — the one call sites use."""
    # Local import: ws_common imports this module, and the expiry rule lives there.
    from .ws_common import _pro_expiry_state  # noqa: PLC0415
    st = hass.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    settings = (st.data if st else {}) or {}
    return effective_tier(settings, bool(_pro_expiry_state(hass)["active"]))


def hass_tier_at_least(hass: Any, want: str) -> bool:
    return tier_at_least(hass_tier(hass), want)


def answer_tier(data: Any) -> str:
    """The tier a licence-server answer gives its key, on every path that
    stores one (activation, the trial, the daily check, an invite claim). An
    add-on key's is always `free`: its plan says so whatever its tier says, and
    an answer that names add-ons but no known tier is never read as Pro. Any
    other answer: the tier it names, a missing or unknown one Pro (key_tier)."""
    d = data if isinstance(data, dict) else {}
    # needs_update: an add-on key whose add-ons are all newer than this PadSpan (the licence server's answer). Nothing
    # about it is Pro, whatever else the answer carries.
    if str(d.get("plan") or "") == ADDON_PLAN or str(d.get("status") or "") == NEEDS_UPDATE:
        return "free"
    tier = normalize_tier(d.get("tier"), default="")
    if tier:
        return tier
    return "free" if normalize_addons(d.get("addons")) or normalize_addons_until(d.get("addons_until")) else "pro"


def is_addon_key(settings: dict[str, Any] | None) -> bool:
    """Whether this install's key is an add-on key (not a Pro key), lapsed or
    not. The settings payload says it as addon_key, beside pro_has_key (which
    stays "a licence key is on this install"). Any stored key that resolves to
    tier free is one (key_tier: the plan "addons", needs_update, or a free tier
    with add-ons this PadSpan may not know, even none it can name): only add-on
    keys are free, so it is never read as Pro, whatever add-ons it lists."""
    d = settings or {}
    return bool(str(d.get("forensics_license_key") or "").strip()) and key_tier(d) == "free"


# An add-on key, as kept aside while a Pro trial runs on this install
# (license_addons_kept): the trial key takes its place, and it comes back when
# the trial ends (ws_forensics.ws_trial_start, update_check._revalidate_license).
ADDON_KEY_FIELDS: tuple[str, ...] = ("forensics_license_key", "forensics_license_expires", "license_tier", "license_addons",
                                     "license_addons_until", "license_plan", "license_home_token", "license_homes_used")


def addon_allowed(settings: dict[str, Any] | None, key_active: bool, name: str, *,
                  floor: str | None = None, now: Any = None) -> bool:
    """Whether add-on `name`'s features may be used: always on the Pro tier
    (Pro includes every add-on); else the key is active and carries it, until
    its own end plus the grace a key gets (ws_common.PRO_GRACE_DAYS). With no
    end known, the server's list of running add-ons decides. The panel reads
    the answer as settings.addons_licensed (ws_common._get_settings) through
    views/editions.js addonAllowed(settings, name)."""
    d = settings or {}
    if name in HELD_FROM_TRIALS and name in NOT_ON_SALE and d.get("license_is_trial") is True:
        return False                                   # not on sale yet: never a trial's (HELD_FROM_TRIALS)
    if tier_at_least(effective_tier(d, key_active, floor=floor), "pro"):
        return True
    if name not in ADDONS or not key_active or not str(d.get("forensics_license_key") or "").strip():
        return False
    # One add-on merged into another (ADDON_PART_OF): holding either is holding both.
    one = {name, ADDON_PART_OF.get(name, name)} | {a for a, whole in ADDON_PART_OF.items() if whole == name}
    return any(_held(d, n, now) for n in one)


def _held(d: dict[str, Any], name: str, now: Any, grace_days: int | None = None) -> bool:
    """Whether the key carries add-on `name` now: until its own end plus the grace a key gets (grace_days, the key's
    PRO_GRACE_DAYS when not given); with no end known, the server's list of running add-ons decides."""
    end = normalize_addons_until(d.get("license_addons_until")).get(name)
    if end:
        from datetime import datetime, timedelta, timezone  # noqa: PLC0415
        from .ws_common import PRO_GRACE_DAYS  # noqa: PLC0415
        try:
            when = datetime.fromisoformat(end.replace("Z", "+00:00"))
        except ValueError:
            when = None
        if when is not None:
            when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
            grace = PRO_GRACE_DAYS if grace_days is None else grace_days
            return (now or datetime.now(timezone.utc)) < when + timedelta(days=grace)
    return name in normalize_addons(d.get("license_addons"))


def addons_allowed(settings: dict[str, Any] | None, key_active: bool) -> list[str]:
    """Every add-on addon_allowed() lets this install use, in ADDONS order."""
    return [a for a in ADDONS if addon_allowed(settings, key_active, a)]


def addons_running(settings: dict[str, Any] | None, now: Any = None) -> list[str]:
    """The add-ons the stored key holds and that have not ended, without the grace a key gets after its end, in ADDONS
    order: what the licence server counts as running. The pair price (views/editions.js addonPriceFor) is offered only
    for these, as the server charges it only while the other add-on runs. The settings payload's addons_running."""
    d = settings or {}
    if not str(d.get("forensics_license_key") or "").strip():
        return []
    return [a for a in ADDONS if _held(d, a, now, grace_days=0)]


def pay_ref(key: Any) -> str:
    """The key's reference for the licence server's Buy link (`r`): the first 20 hex characters of
    sha256("padspan-pay|" + the key in capitals), "" for no key. It names the key to pay onto and can't be turned back
    into it; the settings payload carries it as license_pay_ref, never the key (views/editions.js buyLink)."""
    k = str(key or "").strip().upper()
    if not k:
        return ""
    import hashlib  # noqa: PLC0415
    return hashlib.sha256(("padspan-pay|" + k).encode()).hexdigest()[:20]


# The licence server's answers that refuse this home or its key (valid: false): the daily check records each as the
# key's end now, so Pro stops after the grace any key gets (update_check._keep_answer). needs_report and
# activation_rate are a home the key doesn't count, such as a copy of a home (the owner, 2026-12-04: "treat it as a
# refusal"). A status not here and not in NOT_A_REFUSAL is one this PadSpan doesn't know: it changes nothing.
REFUSALS: tuple[str, ...] = ("expired", "invalid", "removed", "homes_frozen", "activation_limit", "needs_all_reports",
                             "needs_report", "activation_rate")
# Of them, the ones about the key itself rather than this home: a restore never brings such a key back
# (ws_backup, license_refused_keys).
KEY_REFUSALS: tuple[str, ...] = ("expired", "invalid")
# A home the key doesn't count (a copy of a home): the licence card says so in place of "expired" (settings.js).
COPY_REFUSALS: tuple[str, ...] = ("needs_report", "activation_rate")
# Not a refusal: an add-on key whose add-ons are all newer than this PadSpan. The key stays as it is, never Pro.
NOT_A_REFUSAL: tuple[str, ...] = (NEEDS_UPDATE,)


def hass_addon_allowed(hass: Any, name: str) -> bool:
    """addon_allowed from a running Home Assistant — the one call sites use."""
    from .ws_common import _pro_expiry_state  # noqa: PLC0415
    st = hass.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    settings = (st.data if st else {}) or {}
    return addon_allowed(settings, bool(_pro_expiry_state(hass)["active"]), name)


def hass_addon_or_bright(hass: Any, name: str) -> bool:
    """Add-on `name` (PadSpan Pro has it), or a Bright key, which had it before the add-ons: a feature that was
    Bright's or Pro's never leaves a Bright key (Alarm & security, Advanced smart lighting). views/lights_map.js
    designUnlocked and lights_panel.js _alarmControls say the same in the panel."""
    return hass_tier_at_least(hass, "bright") or hass_addon_allowed(hass, name)


def hass_addon_gate(hass: Any, name: str) -> bool:
    """The gate of a feature that was free and moves into add-on `name`: everyone's while the add-on is not on sale
    (addon_on_sale; nobody could buy it), then hass_addon_allowed. views/editions.js addonGate is its twin."""
    return not addon_on_sale(name) or hass_addon_allowed(hass, name)
