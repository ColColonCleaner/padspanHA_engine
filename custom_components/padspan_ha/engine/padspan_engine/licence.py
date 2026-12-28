# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Which gated features are open: the engine's part of the legacy module `licence.py`.

The licence key and its state stay with the bridge, in the bridge's own store. The engine holds no key, and no
message carries one. The bridge works out what the key allows, with the rules that stay in the legacy file
(effective_tier, addon_allowed), and it sends the engine that answer alone, in the input `features`
(contract/messages.py, FEATURES_KEYS): the tier that this install runs at, each add-on that it may use, and whether the
install holds a licence key at all. That last value is true or false, and it is no part of a key.

This file holds the rules that need no key: the tier ladder, the list of the add-ons, the moments at which an add-on
goes on sale and the free basics start, and the gates that a command of the engine asks. Each gate has the name and
the answer of its legacy form, and it reads the bridge's last answer in place of the settings. Until the bridge's
first answer the engine runs at the tier `free` with no add-on, so no gated feature is open by default.
"""
from __future__ import annotations

import time
from typing import Any

from .const import DOMAIN, FREE_BASICS_FROM_TS


TIERS: tuple[str, ...] = ("free", "bright", "pro")


_RANK = {t: i for i, t in enumerate(TIERS)}


# The add-ons this PadSpan knows. Sent with every validate (licence_homes.home_params);
# views/editions.js ADDONS has their words and prices.
ADDONS: tuple[str, ...] = ("audio", "alarm", "wifi", "climate", "timetravel", "vacation", "looks", "forensics",
                           "insights", "maps", "lighting", "vacuum", "energy", "c4local")


# Add-ons that go on sale at a moment (the owner, 2026-11-25): "maps" (Advanced map creation) and "vacuum" (Robot
# vacuum) go on sale with the free basics, December 1 (const.FREE_BASICS_FROM_TS). PadSpan Pro includes them
# meanwhile; nothing offers them (views/editions.js ADDONS on_sale_from says the same), and a feature that is free
# today and moves into one stays everyone's until it is on sale (hass_addon_gate), so nobody loses one before it can
# be bought. Read on every call: an install running across the moment switches by itself.
ADDON_ON_SALE_FROM: dict[str, int] = {"maps": FREE_BASICS_FROM_TS, "vacuum": FREE_BASICS_FROM_TS}


# Add-ons not on sale, with no moment yet. Specialty (the owner, 2026-11-25): c4local, OS 2 Local for Control4, a
# separate integration PadSpan can install (c4local_install.py). One payment for life (no end date: the server's list
# of running add-ons decides), never in a sale, PadSpan Pro includes it; not on sale until the product is published
# (views/editions.js on_sale: false says the same). Nothing free moves into it, so its gate is Pro or the add-on
# (hass_addon_allowed) whether or not it is on sale.
# Energy (the owner, 2026-11-26): a regular add-on (energy.py), PadSpan Pro includes it; not sold until the owner
# publishes it (views/editions.js on_sale: false says the same), so nothing offers it. Pro installs and keys holding it
# use it meanwhile.
NOT_ON_SALE: tuple[str, ...] = ("c4local", "forensics", "energy")


# The clock the moments here are read by (the tests pin it: tests/engine/conftest.py).
_clock = time.time


def _now(now: float | None = None) -> float:
    """The time a moment is read at: `now` (a Unix time) when given, else the clock."""
    return _clock() if now is None else float(now)


def addon_on_sale(name: str, now: float | None = None) -> bool:
    """Whether add-on `name` is sold at `now` (a known add-on not in NOT_ON_SALE whose ADDON_ON_SALE_FROM moment, if
    any, has come)."""
    return name in ADDONS and name not in NOT_ON_SALE and _now(now) >= ADDON_ON_SALE_FROM.get(name, 0)


def addons_on_sale(now: float | None = None) -> list[str]:
    """Every add-on on sale at `now`, in ADDONS order: the settings payload's addons_on_sale, which the panel's
    gates read (views/editions.js addonGate), so the panel and this side switch on one clock."""
    return [a for a in ADDONS if addon_on_sale(a, now)]


def normalize_addons(value: Any) -> list[str]:
    """The add-ons a server answer (or the store) names: known ones only, in
    ADDONS order. Anything that is not a list of them is none."""
    if not isinstance(value, (list, tuple)):
        return []
    got = {v.strip().lower() for v in value if isinstance(v, str)}
    return [a for a in ADDONS if a in got]


def normalize_tier(value: Any, default: str = "free") -> str:
    """A tier string the ladder knows, or the default."""
    t = str(value or "").strip().lower()
    return t if t in _RANK else default


def tier_at_least(tier: str, want: str) -> bool:
    return _RANK.get(normalize_tier(tier), 0) >= _RANK.get(normalize_tier(want, "pro"), 0)


# ── Features that move down the ladder ──────────────────────────────────────
# One switch moves three features to the bottom rung at once: exact placement
# of lights and devices on the Atlas (from bright), the plain full-screen wall
# mode and the 3D house's basics (both from pro). Nothing else moves with
# them: fixture shapes, Showcase and the rest of the lighting tier stay at
# bright; the wall's night dimming, burn-in shift and floor cycling, and the
# 3D house's furniture, AI features, people figures and editor stay at pro.
#
# Still one ladder: each gate asks tier_at_least, only the rung it asks for
# moves. Off, every rung is where it always was, and the settings payload
# does not even say the switch exists (ws_common: free_basics only while on).
# The frontend's mirror is views/editions.js (placementTier, wallTier,
# house3dTier), which reads settings.free_basics. tests/test_free_basics.py.
#
# The switch is a moment (the owner, 2026-11-25): from const.FREE_BASICS_FROM_TS
# (December 1, 00:00 Pacific) it is on, read on every call, so an install
# running across the moment switches without a restart, and the panel with the
# next settings read. tests/test_free_basics_dec1.py.
def free_basics(now: float | None = None) -> bool:
    """Whether the free basics are on at `now` (from const.FREE_BASICS_FROM_TS)."""
    return _now(now) >= FREE_BASICS_FROM_TS


def placement_tier() -> str:
    """The rung exact placement of lights and devices needs."""
    return "free" if free_basics() else "bright"


def house3d_tier() -> str:
    """The rung the 3D house (Live Aboard) needs to show at all."""
    return "free" if free_basics() else "pro"


# ── The bridge's answer, and the gates that read it ─────────────────────────
# The object table's key of the bridge's last answer: the data of the last input `features`, in its checked form.
FEATURES = "_features"
# What the engine runs at until the bridge's first answer: the bottom rung with no add-on. Whether the install holds
# a licence key is not known then, which None says.
CLOSED: dict[str, Any] = {"tier": "free", "addons": (), "has_key": None}


def take_input(engine: Any, data: Any) -> None:
    """An input message of the kind `features`: what the bridge's licence rules allow this install. The engine keeps
    the tier when the ladder knows it, and each add-on that this PadSpan knows. Another tier counts as `free` and
    another add-on is left out, so a message opens nothing that this version does not know. It keeps `has_key` when
    the value is true or false, and None for each other value, so a message with no such value says nothing on a key."""
    values = data if isinstance(data, dict) else {}
    key = values.get("has_key")
    engine.data.setdefault(DOMAIN, {})[FEATURES] = {"tier": normalize_tier(values.get("tier")),
                                                    "addons": normalize_addons(values.get("addons")),
                                                    "has_key": key if isinstance(key, bool) else None}


def _answer(engine: Any) -> dict[str, Any]:
    return engine.data.get(DOMAIN, {}).get(FEATURES) or CLOSED


def has_key(engine: Any) -> bool | None:
    """Whether this install holds a licence key, by the bridge's last answer: True or False, and None while no answer
    said it. The engine holds no key. The one rule that reads this is the Live Aboard default of the settings store
    (settings_store.free_basics_3d_once), which the legacy build ran on the key's text."""
    return _answer(engine).get("has_key")


def hass_tier(engine: Any) -> str:
    """The effective tier, under the name that each legacy call site uses. The bridge works it out from the key
    (the legacy effective_tier), and this gives the bridge's last answer."""
    return _answer(engine)["tier"]


def hass_tier_at_least(engine: Any, want: str) -> bool:
    return tier_at_least(hass_tier(engine), want)


def hass_addon_allowed(engine: Any, name: str) -> bool:
    """Whether the features of the add-on `name` may be used, under the name that each legacy call site uses. For an
    add-on of ADDONS, the bridge's last answer names it or not (the legacy addons_allowed). The legacy rule gives a
    name outside ADDONS to the Pro tier alone, and so does this."""
    if name in ADDONS:
        return name in _answer(engine)["addons"]
    return hass_tier_at_least(engine, "pro")


def hass_addon_gate(engine: Any, name: str) -> bool:
    """The gate of a feature that was free and moves into add-on `name`: everyone's while the add-on is not on sale
    (addon_on_sale; nobody could buy it), then hass_addon_allowed. views/editions.js addonGate is its twin."""
    return not addon_on_sale(name) or hass_addon_allowed(engine, name)
