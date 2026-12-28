# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The helpers that the engine's rules share: the engine's part of the legacy module `ws_common.py`.

The limits of the address lists, the capped address history, the test for a
resolvable private address, the snapshot cache's names, the two geometry
helpers and the names of a receiver. Each one is as the legacy file had it,
and none reads Home Assistant. Two more read the engine's own objects: the
lifetime of an object with no name reads the settings, and the index of the
device registry for a receiver reads the engine's view of that registry
(ha_views.py).

The legacy file keeps what the bridge needs: the settings read for the panel,
the gates, the backup's key maps and the log handler. It also keeps the validators and the limits of a
command's input, until the engine's commands move: they raise the error of the
package voluptuous, which the engine does not import.
"""
from __future__ import annotations

import re
from typing import Any, NamedTuple

from . import low_memory as _low_memory
from .const import DATA_SETTINGS, DOMAIN, LIGHT_SHAPE_KINDS
from .context import Engine
from .quiet_errors import note as _quiet_error
from .util import ha_devices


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


def enhanced_security_on(engine: Engine) -> bool:
    """Whether the Enhanced security switch is on (True only, never a guess)."""
    st = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    data = getattr(st, "data", None)
    return isinstance(data, dict) and data.get("enhanced_security") is True


def _invalidate_snapshot_cache(engine: Engine) -> None:
    """Drop the cached live snapshot so the next fetch rebuilds.

    Called by mutating handlers whose effect the panel re-reads immediately
    (labels, radio areas, settings) — without this, a rename could appear to
    do nothing until the cache TTL expires.
    """
    engine.data.get(DOMAIN, {}).pop(_DATA_SNAPSHOT_CACHE, None)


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


def _object_history_ttl_s(engine) -> int:
    """Seconds an unidentified object is kept, from the object_history_days setting.

    Identified/tagged objects never expire, so this only bounds anonymous
    rotating-MAC churn.  Longer windows are paid for on every live_snapshot
    poll, which is why this is a small fixed set of choices rather than free
    input — see the retention note in _build_live_snapshot.
    """
    days = _OBJECT_HISTORY_DAYS_DEFAULT
    try:
        st = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
        if st:
            raw = st.get("object_history_days")
            if raw in _OBJECT_HISTORY_DAY_CHOICES:
                days = raw
    except Exception:
        _quiet_error("ws_common:object_history_ttl_s")
        pass
    if _low_memory.enabled(engine):
        days = min(days, _low_memory.LOW_MEM_HISTORY_DAYS)
    return days * 86400


class RadioDeviceIndex:
    """Device-registry lookup for BLE radios.

    Built once per pass and queried per radio: the old code walked the whole
    registry for every radio, and resolving one at a time would do the same.
    """

    def __init__(self, engine: Engine) -> None:
        self._by_slug: dict[str, list] = {}
        self._by_mac: dict[str, list] = {}
        self._by_shelly_bt: dict[str, list] = {}   # _shelly_bluetooth_mac
        # How often the two Shelly rules (0.38.175 and 0.38.176) decided a
        # radio, read by the snapshot for the opt-in report. Counts only.
        self.shelly_matched = 0
        self.area_from_via = 0
        self._by_id: dict[str, Any] = {}           # area_id_of's via device
        # Membership by id, beside each list: `dev not in bucket` compared
        # whole DeviceEntry objects, quadratic in devices sharing a name
        # (4,000 same-named devices took 1.5 s, on every snapshot build).
        seen_slug: dict[str, set[int]] = {}
        seen_mac: dict[str, set[int]] = {}
        seen_bt: dict[str, set[int]] = {}
        try:
            from .ha_views import device_registry  # noqa: PLC0415 - the engine's view of Home Assistant's registry
            devices = ha_devices(device_registry.async_get(engine))
        except Exception:
            _quiet_error("ws_common:init")
            devices = []
        # Sorted by id so a run is reproducible. Ties are refused rather than
        # broken, but determinism means the same install answers the same way.
        for dev in sorted(devices, key=lambda d: str(getattr(d, "id", ""))):
            if getattr(dev, "id", None):
                self._by_id[str(dev.id)] = dev
            for cand in (getattr(dev, "name_by_user", None), getattr(dev, "name", None)):
                slug = radio_slug(cand)
                if slug and id(dev) not in seen_slug.setdefault(slug, set()):
                    seen_slug[slug].add(id(dev))
                    self._by_slug.setdefault(slug, []).append(dev)
            shelly = _is_shelly(dev)
            for conn in (getattr(dev, "connections", None) or set()):
                try:
                    mac = _norm_mac(conn[1])
                except (IndexError, TypeError):
                    continue
                if mac and id(dev) not in seen_mac.setdefault(mac, set()):
                    seen_mac[mac].add(id(dev))
                    self._by_mac.setdefault(mac, []).append(dev)
                if shelly and mac and conn[0] == "mac":
                    bt = _shelly_bluetooth_mac(mac)
                    if bt and id(dev) not in seen_bt.setdefault(bt, set()):
                        seen_bt[bt].add(id(dev))
                        self._by_shelly_bt.setdefault(bt, []).append(dev)

    def parent_of(self, dev: Any) -> Any:
        """The device a scanner device belongs to, its "via" device, or None.
        Only a scanner device (see area_id_of): any other device's via device
        is something else, a hub for one."""
        if not any(isinstance(c, (tuple, list)) and c and c[0] == "bluetooth" for c in (getattr(dev, "connections", None) or ())):
            return None
        return self._by_id.get(str(getattr(dev, "via_device_id", None) or ""))

    def area_id_of(self, dev: Any) -> str | None:
        """A radio device's area, else the area of the device it belongs to.

        Since 2025.2 Home Assistant files each remote Bluetooth scanner as its
        own device under the Bluetooth integration, via the device that
        provides it, and copies that device's area to it only when the
        scanner's device is set up and has none. A Shelly given its area after
        its scanner appeared therefore had a scanner with no area, and so no
        room, until Home Assistant's next start. A scanner device with no area
        takes its via device's, as that next start would; one with an area of
        its own keeps it.
        """
        area = getattr(dev, "area_id", None)
        if area:
            return area
        # Only a scanner device Home Assistant's Bluetooth integration made
        # (connections {("bluetooth", <its MAC>)}, via the proxy's device) takes
        # its via device's area, as HA itself does at setup; any other device
        # with no area stays without one (the stable review, 2026-10-29: the
        # rule reached every device with a via device).
        if not any(isinstance(c, (tuple, list)) and c and c[0] == "bluetooth" for c in (getattr(dev, "connections", None) or ())):
            return None
        via = self._by_id.get(str(getattr(dev, "via_device_id", None) or ""))
        area = (getattr(via, "area_id", None) or None) if via is not None else None
        if area:
            self.area_from_via += 1           # for the opt-in report (0.38.176's field signal)
        return area

    @property
    def devices_n(self) -> int:
        return len({id(d) for b in self._by_slug.values() for d in b})

    @property
    def same_name_max(self) -> int:
        """The most devices sharing one name (for the opt-in report)."""
        return max((len(b) for b in self._by_slug.values()), default=0)

    def _result(self, hits: list, reason: str) -> RadioMatch | None:
        if len(hits) == 1:
            return RadioMatch(hits[0], reason, [])
        if len(hits) > 1:
            return RadioMatch(None, "ambiguous", [_device_label(d) for d in hits])
        return None

    def resolve(self, source: Any, name: Any = "") -> RadioMatch:
        """Identify the HA device behind one radio."""
        # 1. A MAC is the only identifier here that is unique by construction.
        mac = _norm_mac(source)
        if mac:
            found = self._result(self._by_mac.get(mac) or [], "mac")
            if found:
                return found
            # A Shelly's scanner: its Bluetooth MAC, which its device doesn't
            # list (_shelly_bluetooth_mac). Still a MAC, so still before names.
            found = self._result(self._by_shelly_bt.get(mac) or [], "mac")
            if found:
                self.shelly_matched += 1      # for the opt-in report (0.38.175's field signal)
                return found

        keys = {k for k in (radio_slug(source), radio_slug(name)) if k}
        if not keys:
            return RadioMatch(None, "none", [])

        # 2. The whole name, not part of one. "btproxy_livingroom" matches the
        #    device of that name and does not match "btproxy".
        exact: list = []
        seen: set[int] = set()
        for key in sorted(keys):
            for dev in self._by_slug.get(key, []):
                if id(dev) not in seen:
                    seen.add(id(dev))
                    exact.append(dev)
        found = self._result(exact, "name")
        if found:
            return found

        # 3. Last resort: containment, accepted ONLY when it names exactly one
        #    device. This is what keeps an install working where the device
        #    name and the scanner source are related but not equal ("Living
        #    Room Hub BLE Proxy" against "living_room_hub"). Demanding
        #    uniqueness is what stops a shared prefix claiming three scanners.
        partial: list = []
        seen = set()
        for slug, devs in self._by_slug.items():
            if len(slug) < _MIN_PARTIAL_LEN:
                continue
            if any(slug in k or (len(k) >= _MIN_PARTIAL_LEN and k in slug) for k in keys):
                for dev in devs:
                    if id(dev) not in seen:
                        seen.add(id(dev))
                        partial.append(dev)
        found = self._result(partial, "partial")
        if found:
            return found

        return RadioMatch(None, "none", [])


POSITION_MAX_M = 10_000.0   # metres from the house's origin


SETTINGS_LIST_MAX = 5000    # entries in a setting's list of ids, addresses or rules
