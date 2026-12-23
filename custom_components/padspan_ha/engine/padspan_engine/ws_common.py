# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The helpers that the engine's rules share: the engine's part of the legacy module `ws_common.py`.

The limits of the address lists, the capped address history, the test for a
resolvable private address, the snapshot cache's names, the two geometry
helpers and the names of a receiver. Each one is as the legacy file had it,
and none reads Home Assistant.

The legacy file keeps what the bridge needs: the settings read for the panel,
the gates, the index of the device registry for a receiver, the backup's key
maps and the log handler. It also keeps the validators and the limits of a
command's input, until the engine's commands move: they raise the error of the
package voluptuous, which the engine does not import.
"""
from __future__ import annotations

import re
from typing import Any, NamedTuple
from .const import LIGHT_SHAPE_KINDS
from .quiet_errors import note as _quiet_error


# Max rotating-MAC addresses retained per tracked object.  Bounds the persisted
# cache and the live-snapshot payload (an unbounded list reached 42k addresses /
# ~900KB on a single phone, ballooning the snapshot past the websocket limit).
_ALL_ADDR_CAP = 96


# Max addresses copied onto a single advertisement's _xref.  The frontend keys
# off canonical_id; only a cosmetic detail row ever reads these, so a sample is
# enough.  Shipping the full list on 1000+ ads grew the snapshot to ~300MB.
_XREF_ADDR_SAMPLE = 8


# Retention windows offered for object history, in days.  Anything else the
# user or a hand-edited settings file supplies falls back to the default.
_OBJECT_HISTORY_DAY_CHOICES = (1, 2, 7, 14)


# Marker shapes a light can be pinned to: const.LIGHT_SHAPE_KINDS ("auto" is
# absent as an override by design: it means "no override", which is stored
# as the entity simply not being present).
_LIGHT_SHAPE_KINDS = LIGHT_SHAPE_KINDS


_OBJECT_HISTORY_DAYS_DEFAULT = 1


def _capped_mac_history(addrs: list) -> list:
    """De-duplicate, MAC-filter, and cap a rotating-MAC address history.

    Order is preserved and callers pass the freshest addresses first, so the
    retained head is the most recent rotations.  Stale MACs are no longer
    broadcast, making the dropped tail unreachable anyway.

    The MAC-shape filter also scrubs historic cache entries poisoned with key
    strings ("ibeacon:...") appended by older merge code.
    """
    return [
        a for a in dict.fromkeys(addrs)
        if isinstance(a, str) and len(a) == 17 and a.count(":") == 5
    ][:_ALL_ADDR_CAP]


def _is_rpa_addr(address: str) -> bool:
    """Return True if a BLE address is a Resolvable Private Address (rotating MAC).

    CAUTION: this MSB heuristic is only meaningful for addresses that are
    actually of the *random* type.  HA's snapshot does not expose the HCI
    address-type bit, so any PUBLIC IEEE-assigned MAC whose OUI starts with
    0x40-0x7F (~25% of vendor space, e.g. 48:87:2D = Shen Zhen Da Xia "DX"
    beacons) false-positives here.  Callers must not treat a True result as
    proof of rotation on its own — see the named-device exemption in the
    objects build and the same-OUI guard in the iBeacon split.
    """
    try:
        msb = int(address.upper().split(":")[0], 16)
        return (msb & 0xC0) == 0x40
    except Exception:
        _quiet_error("ws_common:is_rpa_addr")
        return False


# iBeacon UUIDs that ship as factory defaults on cheap beacon hardware.
# Beacons sold in multi-packs all broadcast the same uuid:major:minor out of
# the box, so these UUIDs must never be trusted as a unique device identity —
# the simultaneous-MAC split below always separates them per MAC.
_DEFAULT_IBEACON_UUIDS = frozenset({
    "e2c56db5-dffb-48d2-b060-d0f5a71096e0",  # AprilBrother / textbook demo UUID (DX CP27 and many clones)
    "fda50693-a4e2-4fb1-afcf-c6eb07647825",  # common Chinese default (HM-10 clones, iTag)
    "b9407f30-f5f8-466e-aff9-25556b57fe6d",  # Estimote factory default
    "f7826da6-4fa2-4e98-8024-bc5b71e0893e",  # Kontakt.io factory default
    "74278bda-b644-4520-8f0c-720eaf059935",  # Glimworm / generic example UUID
})


_SNAPSHOT_CACHE_TTL_S = 2.0


_DATA_SNAPSHOT_CACHE = "snapshot_cache"


_DATA_SNAPSHOT_CACHE_LOCK = "snapshot_cache_lock"


def _room_from_bounds(room_bounds: dict, x: float, y: float) -> str:
    """Determine which room a point (x,y) falls in using room boundary shapes.

    Supports two shape types:
      - "circle": center (cx,cy) + radius r — simple distance check
      - "poly": list of [x,y] vertices — ray-casting point-in-polygon test
    Returns the room name or '' if the point is outside all boundaries.
    """
    for room_name, b in room_bounds.items():
        if not isinstance(b, dict):
            continue
        btype = b.get("type", "poly")
        if btype == "circle":
            cx = float(b.get("cx", 0.5))
            cy = float(b.get("cy", 0.5))
            r = float(b.get("r", 0.12))
            if (x - cx) ** 2 + (y - cy) ** 2 <= r ** 2:
                return str(room_name)
        elif btype == "poly":
            pts = b.get("points") or []
            if len(pts) < 3:
                continue
            # Ray-casting point-in-polygon test
            inside = False
            n = len(pts)
            j = n - 1
            for i in range(n):
                xi, yi = float(pts[i][0]), float(pts[i][1])
                xj, yj = float(pts[j][0]), float(pts[j][1])
                if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi) + xi):
                    inside = not inside
                j = i
            if inside:
                return str(room_name)
    return ""


def _point_in_polygon(x: float, y: float, polygon: list) -> bool:
    """Ray-casting point-in-polygon test for [x,y] coordinate lists."""
    n = len(polygon)
    if n < 3:
        return False
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = float(polygon[i][0]), float(polygon[i][1])
        xj, yj = float(polygon[j][0]), float(polygon[j][1])
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi) + xi):
            inside = not inside
        j = i
    return inside


_SLUG_RE = re.compile(r"[^a-z0-9]+")


_MAC_RE = re.compile(r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$")


# Shorter than this is not a name, it is a coincidence. Same floor the entity
# slug lookup in snapshot_builder already uses.
_MIN_PARTIAL_LEN = 3


def radio_slug(value: Any) -> str:
    """Lowercase, with every run of non-alphanumerics collapsed to one '_'."""
    return _SLUG_RE.sub("_", str(value or "").lower()).strip("_")


def _norm_mac(value: Any) -> str:
    mac = str(value or "").upper().replace("-", ":")
    return mac if _MAC_RE.match(mac) else ""


def _device_label(dev: Any) -> str:
    return str(getattr(dev, "name_by_user", None) or getattr(dev, "name", None)
               or getattr(dev, "id", "") or "")


def _is_shelly(dev: Any) -> bool:
    for ident in (getattr(dev, "identifiers", None) or set()):
        try:
            if ident[0] == "shelly":
                return True
        except (IndexError, TypeError):
            continue
    return False


def _shelly_bluetooth_mac(network_mac: str) -> str:
    """The MAC a Shelly's Bluetooth scanner goes by, from its network MAC.

    Home Assistant's Shelly integration registers the scanner under the
    device's Bluetooth MAC, its network MAC + 2 (aioshelly's
    bluetooth_mac_from_primary_mac), but its device lists the network MAC
    alone. So the scanner matched no device by MAC: its room was left to a
    name match, and "set this scanner's room", which looks up the source
    only, found no device at all. ESPHome lists its Bluetooth MAC among the
    device's connections itself, so only Shelly needs this.
    """
    n = int(network_mac.replace(":", ""), 16) + 2
    if n > 0xFFFFFFFFFFFF:
        return ""
    h = f"{n:012X}"
    return ":".join(h[i:i + 2] for i in range(0, 12, 2))


_NAME_MAC_TAIL_RE = re.compile(r"\s*\((?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\)\s*$")


NAME_FROM: tuple[str, ...] = ("ha_user", "ha", "scanner", "area", "source")


def radio_display(radio: dict, device: Any = None, parent: Any = None) -> tuple[str, str]:
    """The one name a receiver goes by everywhere in the panel, and where it
    came from (one of NAME_FROM, for the opt-in report).

    Home Assistant files a remote scanner as its own device, named "X (AA:BB:..)",
    via the ESPHome or Shelly device that provides it (`parent`). A name set on
    that device wins: the one the user gave it in Home Assistant, then the
    scanner device's, then the device's own name (what's set in ESPHome), then
    the scanner device's. No "(AA:BB:..)" tail on any of them. Then the scanner's
    name, then "<area> receiver", then the raw source.
    """
    src = str(radio.get("source") or "")
    for dev, attr, origin in ((parent, "name_by_user", "ha_user"), (device, "name_by_user", "ha_user"),
                              (parent, "name", "ha"), (device, "name", "ha")):
        v = _NAME_MAC_TAIL_RE.sub("", str(getattr(dev, attr, None) or "")).strip()
        if v:
            return v, origin
    raw = str(radio.get("name") or "").strip()
    if raw and raw != src:
        cleaned = _NAME_MAC_TAIL_RE.sub("", raw).strip()
        if cleaned and _norm_mac(cleaned) == "":
            return cleaned, "scanner"
    area = str(radio.get("area_name") or "").strip()
    if area:
        return f"{area} receiver", "area"
    return src, "source"


def radio_display_name(radio: dict, device: Any = None) -> str:
    return radio_display(radio, device)[0]


def radio_names_by_source(radios: Any) -> dict[str, str]:
    """Each receiver's display name (radio_display) by its source, for the
    per-receiver distance sensors. A name that is only the source, or only an
    address, stays out, so the sensor keeps its source."""
    names: dict[str, str] = {}
    for radio in radios or ():
        if not isinstance(radio, dict):
            continue
        src = str(radio.get("source") or "")
        name = str(radio.get("display_name") or "").strip()
        if src and name and name != src and not _norm_mac(name):
            names[src] = name
    return names


class RadioMatch(NamedTuple):
    """device is None unless exactly one device was identified.

    reason is one of: "mac", "name", "partial", "ambiguous", "none".
    candidates carries the colliding device labels when reason is "ambiguous",
    so a caller can tell the user which names to change. It is for the user's
    own screen — never put it in anything that leaves the install.
    """

    device: Any | None
    reason: str
    candidates: list
