# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""What the key of a device in an old store names.

Each store and each list from the pre-engine version named a device by a text, and some of them wrote it in upper case. So a
key is compared here in one form.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

ADDRESS = re.compile(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}")
IBEACON = re.compile(r"([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}):(\d{1,5}):(\d{1,5})(?::(.+))?")
# This word stands where the address would, for the senders of a shared identity whose address changes.
CHANGING = "changing"


@dataclass(frozen=True, slots=True)
class DeviceKey:
    """One key. `kind` says what `value` is: an 'address', an 'espresense' id, an 'ibeacon' identity, 'changing' for all
    senders of an identity whose address changes, an 'irk', an 'entity', or the 'registry' id from the old device store.
    """

    kind: str
    value: str


def parse(text: object) -> DeviceKey | None:
    """The key in its one form, or None where the text is none."""
    key = str(text or "").strip()
    first, _, rest = key.partition(":")
    first = first.lower()
    if ADDRESS.fullmatch(key.upper()):
        return DeviceKey("address", key.upper())
    if re.fullmatch(r"ps_[0-9a-f]{12}", key.lower()):
        return DeviceKey("registry", key.lower())
    if first == "ble" and rest:
        return DeviceKey("address", rest.upper()) if ADDRESS.fullmatch(rest.upper()) else DeviceKey("espresense", rest)
    if first == "irk" and re.fullmatch(r"[0-9a-f]{32}", rest.lower()):
        return DeviceKey("irk", resolving_key(rest))
    if first == "entity" and re.fullmatch(r"[a-z0-9_]+\.[a-z0-9_]+", rest.lower()):
        return DeviceKey("entity", rest.lower())
    if first == "ibeacon":
        return _ibeacon_key(rest.lower())
    if re.fullmatch(r"[a-z0-9_]+\.[a-z0-9_]+", key.lower()):
        return DeviceKey("entity", key.lower())
    return None


def shown(text: object) -> str:
    """A key as a report can show it. The key of a phone is a secret, so it is left out."""
    key = str(text)
    return "irk" if key.strip().lower().startswith("irk:") else key


def names_scanner(key: str) -> bool:
    """Whether the key of a look in the old 3D house is a scanner's. The key of a beacon or a phone says its kind first."""
    return "." not in key and key.partition(":")[0].lower() not in ("ble", "ibeacon", "irk", "entity")


def identity_of(text: object) -> str | None:
    """The iBeacon identity in a key, also where the key names one of several senders."""
    first, _, rest = str(text or "").strip().lower().partition(":")
    found = IBEACON.fullmatch(rest) if first == "ibeacon" else None
    return f"{found[1]}:{int(found[2])}:{int(found[3])}" if found and _fits(found) else None


def resolving_key(digits: str) -> str:
    """An Identity Resolving Key. The two byte orders are one key, and the one whose text compares lower is stored."""
    key = digits.lower()
    return min(key, bytes.fromhex(key)[::-1].hex())


def _ibeacon_key(text: str) -> DeviceKey | None:
    found = IBEACON.fullmatch(text)
    if found is None or not _fits(found):
        return None
    identity, sender = f"{found[1]}:{int(found[2])}:{int(found[3])}", found[4]
    if sender is None:
        return DeviceKey("ibeacon", identity)
    if sender == CHANGING:
        return DeviceKey("changing", identity)
    return DeviceKey("address", sender.upper()) if ADDRESS.fullmatch(sender.upper()) else None


def _fits(found: re.Match[str]) -> bool:
    return int(found[2]) <= 65535 and int(found[3]) <= 65535
