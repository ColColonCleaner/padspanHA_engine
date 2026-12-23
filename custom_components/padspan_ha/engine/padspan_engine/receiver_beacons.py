# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Receivers as pinned beacons (setting `receiver_beacons`).

A receiver that also transmits gives every other receiver a fixed anchor. Each
such receiver sends one iBeacon: RECEIVER_BEACON_UUID, a major equal to
RECEIVER_BEACON_MAJOR_BASE plus the third octet from the end of its own
Bluetooth address, and a minor equal to that address's last two octets. A
fixed major of 1 gave two kiosks one beacon, because their addresses end in
the same two octets (90:AA:5A:5A:5A:0F and 90:A9:5A:5A:5A:0C, Projects T0389). The advertisement's own address cannot name the receiver:
a non-connectable advertisement goes out from a non-resolvable random address
(BlueZ doc/mgmt-api.txt, Add Advertising). PadSpan keys an iBeacon as
`ibeacon:<uuid>:<major>:<minor>`, so the major and the minor find the receiver.

Each placed receiver's beacon is a stored pin at the receiver's position, of
kind RECEIVER_PIN_KIND, in the same store as a pin set in Beacon Tune
(model_store.async_sync_receiver_beacon_pins, at each poll). So it feeds every
path that an owner's pin feeds: the room a pinned beacon holds, the `[auto]`
calibration points (presence_coordinator.py), and the Model tab's check. It
follows its receiver alone: the pin handlers refuse it (ws_fabric.py), and no
view gets it (websocket.py ws_model_get). A pin the owner set for the same key
wins. Two receivers that share a key, the last three
octets of their addresses, give no pin, because the beacon could be either one.

Pure: no Home Assistant dependency.
"""

from __future__ import annotations

import re
import struct
from collections.abc import Callable
from typing import Any

RECEIVER_BEACON_UUID = "fde3b150-2f64-43ba-aee9-867f75ee4a6f"
RECEIVER_BEACON_MAJOR_BASE = 0x0100
RECEIVER_BEACON_TX_POWER = -59      # dBm at 1 m, the usual iBeacon calibration byte

_MAC = re.compile(r"^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")


def receiver_minor(source: Any) -> int | None:
    """The iBeacon minor for a receiver: its address's last two octets, or None for a source that is no address."""
    s = str(source or "")
    if not _MAC.match(s):
        return None
    octets = re.split(r"[:-]", s)
    return int(octets[4] + octets[5], 16)


def receiver_major(source: Any) -> int | None:
    """The iBeacon major for a receiver: RECEIVER_BEACON_MAJOR_BASE plus its address's third octet from the end,
    or None for a source that is no address."""
    s = str(source or "")
    if not _MAC.match(s):
        return None
    return RECEIVER_BEACON_MAJOR_BASE + int(re.split(r"[:-]", s)[3], 16)


def receiver_beacon_key(source: Any) -> str | None:
    """PadSpan's object key for the iBeacon that this receiver sends."""
    minor = receiver_minor(source)
    if minor is None:
        return None
    return f"ibeacon:{RECEIVER_BEACON_UUID}:{receiver_major(source)}:{minor}"


def receiver_beacon_adv_data(source: Any) -> bytes:
    """The advertising data that a receiver sends: one manufacturer AD structure in Apple's iBeacon form."""
    minor = receiver_minor(source)
    if minor is None:
        raise ValueError(f"not a Bluetooth address: {source!r}")
    body = (bytes([0x4C, 0x00, 0x02, 0x15]) + bytes.fromhex(RECEIVER_BEACON_UUID.replace("-", ""))
            + struct.pack(">HHb", receiver_major(source), minor, RECEIVER_BEACON_TX_POWER))
    return bytes([len(body) + 1, 0xFF]) + body


def receiver_beacon_pins(
    scanner_positions: dict[str, Any] | None,
    owner_pins: dict[str, Any] | None,
    room_of: Callable[[float, float, str], str] | None = None,
) -> dict[str, dict[str, Any]]:
    """{key: pin} for each placed receiver, in the form of model.beacon_positions_m().

    scanner_positions is model.scanner_positions_m(): {source: {x_m, y_m, z_m?, floor_id}}.
    owner_pins is model.beacon_positions_m(): a key already there keeps the owner's pin.
    room_of(x_m, y_m, floor_id) names the room at a point, or "" for none."""
    by_key: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for source, pos in (scanner_positions or {}).items():
        if not isinstance(pos, dict) or not isinstance(pos.get("x_m"), (int, float)) or not isinstance(pos.get("y_m"), (int, float)):
            continue
        key = receiver_beacon_key(source)
        if key is None:
            continue
        by_key.setdefault(key, []).append((str(source), pos))
    taken = owner_pins or {}
    out: dict[str, dict[str, Any]] = {}
    for key, found in by_key.items():
        if len(found) != 1 or key in taken:
            continue
        source, pos = found[0]
        floor_id = str(pos.get("floor_id") or "")
        room = ""
        if room_of is not None:
            try:
                room = room_of(float(pos["x_m"]), float(pos["y_m"]), floor_id) or ""
            except (ValueError, TypeError, KeyError, AttributeError):
                room = ""   # a room lookup that fails leaves the pin without a room
        pin: dict[str, Any] = {"x_m": round(float(pos["x_m"]), 3), "y_m": round(float(pos["y_m"]), 3),
                               "floor_id": floor_id, "room": room, "kind": RECEIVER_PIN_KIND,
                               "label": f"Receiver {source}", "receiver": source}
        if isinstance(pos.get("z_m"), (int, float)):
            pin["z_m"] = round(float(pos["z_m"]), 3)
        out[key] = pin
    return out


RECEIVER_PIN_KIND = "receiver_beacon"
# The fields of a stored receiver pin that follow its receiver. A difference in any of them rewrites the pin.
_FOLLOWS = ("x_m", "y_m", "z_m", "floor_id", "room", "label", "receiver")


def is_receiver_beacon_key(key: Any) -> bool:
    """True for the object key of a receiver's own beacon: an iBeacon of RECEIVER_BEACON_UUID. Each such key is one
    receiver's beacon, so no label joins two of them into one device (device_registry, Projects T0389 A228)."""
    return isinstance(key, str) and key.strip().lower().startswith(f"ibeacon:{RECEIVER_BEACON_UUID}:")


def own_receivers(keys: Any, sources: Any) -> list[str | None]:
    """For each key, the receiver among `sources` whose own beacon it is, else None: a key that is no receiver
    beacon, one whose receiver is not among them, or one that two receivers share. No receiver hears its own beacon,
    so a fingerprint of a receiver's beacon never holds its own receiver, and the match must not count that receiver
    missing on it (calibration_store.fp_distances, Projects T0389 A228)."""
    by_key: dict[str, list[str]] = {}
    for s in sources or ():
        k = receiver_beacon_key(s)
        if k:
            by_key.setdefault(k.lower(), []).append(str(s))
    out: list[str | None] = []
    for key in keys or ():
        hits = by_key.get(str(key or "").strip().lower(), []) if is_receiver_beacon_key(str(key or "")) else []
        out.append(hits[0] if len(hits) == 1 else None)
    return out


def is_receiver_pin(pin: Any) -> bool:
    """True for a stored pin that PadSpan keeps at a receiver: locked there, never one the owner edits."""
    return isinstance(pin, dict) and pin.get("kind") == RECEIVER_PIN_KIND


def is_receiver_placement(bk: Any) -> bool:
    """True for a beacon placed on a plan that stands for a receiver's own beacon (its kind is the receiver pin's).
    Such a placement belongs on no plan: the receiver is the place, and Calibration's list would offer it as a beacon
    to move or unplace."""
    return isinstance(bk, dict) and bk.get("kind") == RECEIVER_PIN_KIND


def receiver_pin_changes(
    scanner_positions: dict[str, Any] | None,
    stored_pins: dict[str, Any] | None,
    enabled: bool,
    room_of: Callable[[float, float, str], str] | None = None,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """(set, remove) that bring the stored receiver pins in step with the placed receivers.

    stored_pins is model.beacon_positions_m(). Each placed receiver's own beacon is a stored pin of kind
    RECEIVER_PIN_KIND at the receiver's position, so every reader of the pins sees it as a pinned beacon. set holds
    each pin that is new or whose receiver moved, and remove each stored receiver pin with no placed receiver now,
    or every one of them while the setting is off. A pin of another kind for the same key is the owner's: it
    stays, and no receiver pin takes its place."""
    stored = stored_pins or {}
    mine = {str(k): v for k, v in stored.items() if is_receiver_pin(v)}
    owners = {str(k): v for k, v in stored.items() if str(k) not in mine}
    want = receiver_beacon_pins(scanner_positions, owners, room_of) if enabled else {}
    changed = {k: p for k, p in want.items() if any(mine.get(k, {}).get(f) != p.get(f) for f in _FOLLOWS)}
    gone = sorted(k for k in mine if k not in want)
    return changed, gone
