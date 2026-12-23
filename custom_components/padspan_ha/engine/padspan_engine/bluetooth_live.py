# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Live Bluetooth snapshot for PadSpan.

Goal: expose the same kind of scanner + advertisement feed you can see in
Home Assistant Settings → Devices & services → Bluetooth → Visualization.

We keep a light in-memory cache via bluetooth async callbacks, and we also
fall back to querying Home Assistant's discovered service-info list when
available.

The engine's form (CONVERSION_PLAN.md, section 7). The bridge holds the
callbacks and reads each receiver's list, and it sends each reading in a batch.
ingest.py gives this class each reading as an object with the attributes that
Home Assistant's own objects have, so the rules below read as they did. The
clocks of this module, `time` and `_now`, give the bridge's clocks of the batch
or the tick in work, so each age is the same in a replay. The reseed reads the
engine's copy of each receiver's list, and the receiver list comes from the
input message of the kind `receivers`.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from collections import deque
from dataclasses import dataclass
from functools import partial
from typing import Any, Callable, Dict, List, Optional

from .context import Engine
from .device_detail import scrub_apple_block
from .proxy_health import AdvertRateHealth
from .quiet_errors import COUNTS as _QUIET_COUNTS, note as _quiet_error
from .receiver_lists import ReceiverLists

_LOGGER = logging.getLogger(__name__)

# habluetooth's reading for an advertisement that carries no RSSI.
NO_RSSI_VALUE = -127


class BridgeClock:
    """The bridge's two clocks at the batch or the tick in work, with the two functions of the `time` module that
    this module calls. ingest.py sets it before it hands a reading over."""

    def __init__(self) -> None:
        self.now = 0.0
        self.wall = 0.0

    def set(self, now: float, wall: float) -> None:
        self.now, self.wall = float(now), float(wall)

    def monotonic(self) -> float:
        return self.now

    def time(self) -> float:
        return self.wall


time = BridgeClock()


def _now() -> dt.datetime:
    return dt.datetime.fromtimestamp(time.time(), tz=dt.timezone.utc)


def _adv_stamp(service_info: Any) -> "tuple[dt.datetime, float]":
    """When an advertisement was received, and how old it is: (seen, age_s).

    The time is service_info.time (monotonic — the same clock the reseed's
    scanner stamps use). Registering a callback makes HA replay its cached
    history into it; stamped "now", a minutes-old address looked live again
    and a Find My tag's correct link was undone on every restart (review
    round 11). A stamp from before this boot is NEGATIVE (habluetooth restores
    its stored history as unix - (time() - monotonic())), and those replay
    too — so any non-zero stamp counts (round 12).
    """
    seen = _now()
    _t = getattr(service_info, "time", None)
    _age = 0.0
    if isinstance(_t, (int, float)) and _t != 0:
        _age = (time.time() if float(_t) > 1e9 else time.monotonic()) - float(_t)
        if _age > 0:
            seen = seen - dt.timedelta(seconds=_age)
    return seen, _age


def _bytes_to_hex_list(b: bytes) -> str:
    # Match HA UI-ish style: "0x4A 0x17 ..."
    return " ".join(f"0x{v:02X}" for v in b)


def _manuf_hex(company: Any, payload: bytes) -> str:
    """A manufacturer block as stored, the hashes of a person's identifiers in
    Apple's taken out first (device_detail.scrub_apple_block)."""
    return _bytes_to_hex_list(scrub_apple_block(payload) if company == 76 else payload)


def _scanning_mode(obj: Any, attr: str) -> Optional[str]:
    """habluetooth's BluetoothScanningMode off a scanner, as a plain string.

    ACTIVE means the radio TRANSMITS — it sends SCAN_REQ and reads the SCAN_RSP
    that comes back, which is where a device puts its complete local name when
    it will not fit in the 31-byte advertisement. PASSIVE only listens. AUTO
    starts passive and is promoted to active on demand, so `current_mode`
    genuinely changes over time.

    Returns "active" / "passive" / "auto", or None when the attribute is absent
    (older habluetooth) or the scanner did not say. None means UNKNOWN and must
    never be presented as passive: not transmitting and not telling us are
    different facts.
    """
    m = getattr(obj, attr, None)
    if m is None:
        return None
    v = getattr(m, "value", None)          # Enum -> its value
    if isinstance(v, str) and v:
        return v.lower()
    try:
        return str(m).rsplit(".", 1)[-1].lower() or None
    except Exception:
        _quiet_error("ble:scanning_mode")
        return None


def reseed_interval_s(settings: Optional[Dict[str, Any]]) -> int:
    """How often to reseed from HA's discovered-service-info, in seconds.

    ble_reseed_interval_s (Settings → Presence, 1–60, default 5: every poll;
    30 until November 2026) is always in the settings, since DEFAULT_SETTINGS is
    merged into every load. So "Enable aggressive BLE reseed (5s)" (Manage →
    HA Entities → BLE Proxy Compatibility, aggressive_ble_reseed) never ran:
    its branch only ran when the interval was missing, and the panel said 5 s
    while it stayed at 30. Now the checkbox caps the interval at 5 s, and a
    shorter interval stays.
    """
    s = settings or {}
    try:
        n = max(1, min(60, int(s.get("ble_reseed_interval_s", 5))))
    except (TypeError, ValueError):
        n = 5
    if s.get("aggressive_ble_reseed"):
        n = min(n, 5)
    return n


def median_window_s(settings: Optional[Dict[str, Any]]) -> float:
    """How far back the median of a scanner's live samples looks: one poll
    (presence_poll_interval_s, 5 s by default), at most 15 s.

    It was 15 s at any poll rate, so each advert counted in three polls'
    readings and the strongest scanner — the one whose adverts reach the
    callbacks — lagged a move by about 7 s. At one poll each advert counts
    once, and the Kalman stage does the smoothing across polls."""
    try:
        p = float((settings or {}).get("presence_poll_interval_s") or 5)
    except (TypeError, ValueError):
        p = 5.0
    return max(1.0, min(15.0, p))


def _coerce_source(src: Any) -> str:
    # src may be a string, list/tuple/set of strings, or None.
    if src is None:
        return ""
    if isinstance(src, str):
        return src
    try:
        # iterable
        for s in src:
            if isinstance(s, str):
                return s
        return ""
    except Exception:
        _QUIET_COUNTS["ble:coerce_source"] += 1
        return str(src)


def address_type_of(device: Any, esphome_ok: Optional[Callable[[str], bool]] = None) -> Optional[str]:
    """"public" or "random" when the radio says which, else None.

    ESPHome proxies put it in BLEDevice.details["address_type"] (bleak-esphome
    passes ESP-IDF's value on: 0 public, 1 random, 2 and 3 a resolvable private
    address, random on the air), and BlueZ in the D-Bus props ("AddressType").
    ESPHome's 0 is also protobuf's empty value: firmware before 2022.12 sends no
    type, so every address it hears, random ones too, arrives as 0. A 0 counts
    as public only when esphome_ok(details["source"]) says that proxy's firmware
    sends the type (BluetoothLive._esphome_public_ok); otherwise it says nothing.
    HA's mgmt channel and Shelly scanners don't report it.
    """
    details = getattr(device, "details", None)
    if not isinstance(details, dict):
        return None
    at = details.get("address_type")
    if at in (1, 2, 3) and not isinstance(at, bool):
        return "random"
    if at == 0 and not isinstance(at, bool):
        try:
            return "public" if esphome_ok is not None and esphome_ok(str(details.get("source") or "")) else None
        except Exception:
            _QUIET_COUNTS["ble:address_type_of"] += 1
            return None
    props = details.get("props")
    if isinstance(props, dict):
        t = props.get("AddressType")
        if t in ("public", "random"):
            return t
    return None


def _tx_power_value(value: Any) -> Optional[int]:
    """A declared TX power in dBm, or None. habluetooth reports -127 for "none"."""
    if value is None:
        return None
    power = int(value)
    return None if power == -127 else power


def receiver_type(scanner: Any) -> str:
    """What kind of receiver a Home Assistant scanner is, by its class:
    bleak_esphome's ESPHomeScanner, aioshelly's ShellyBLEScanner, habluetooth's
    HaScanner and HaScannerMgmt (this machine's own adapter), HA's
    RuuviGatewayScanner. Fixed words for the opt-in report. In the engine, a
    receiver of the input message carries its class's name as `class_name`."""
    name = str(getattr(scanner, "class_name", None) or type(scanner).__name__).lower()
    for word, kind in (("esphome", "esphome"), ("shelly", "shelly"), ("hascanner", "ha_adapter"), ("ruuvi", "ruuvi")):
        if word in name:
            return kind
    return "other"


def _service_info_to_record(si: Any, seen: Optional[dt.datetime] = None,
                            esphome_ok: Optional[Callable[[str], bool]] = None) -> Dict[str, Any]:
    """Flatten a BluetoothServiceInfo(Bleak)-like object into a plain dict.

    Everything below is `getattr(..., None)` rather than direct attribute
    access because the shape of this object has genuinely varied across HA
    core / bleak versions (RSSI and manufacturer/service data sometimes sit
    directly on `si`, sometimes nested under `si.advertisement` instead) —
    the fallbacks exist to survive whichever shape the running HA actually
    hands us, not defensive padding against inputs that can't occur.
    """
    seen_dt = seen or getattr(si, "time", None) or getattr(si, "seen", None) or _now()
    if isinstance(seen_dt, (int, float)):
        # Some implementations may use unix seconds.
        seen_dt = dt.datetime.fromtimestamp(float(seen_dt), tz=dt.timezone.utc)
    if isinstance(seen_dt, dt.datetime) and seen_dt.tzinfo is None:
        seen_dt = seen_dt.replace(tzinfo=dt.timezone.utc)

    address = getattr(si, "address", "") or ""
    name = getattr(si, "name", None) or getattr(si, "local_name", None) or ""
    source = _coerce_source(getattr(si, "source", None))

    rssi = getattr(si, "rssi", None)
    if rssi is None:
        adv = getattr(si, "advertisement", None)
        rssi = getattr(adv, "rssi", None) if adv is not None else None

    service_uuids = getattr(si, "service_uuids", None) or getattr(si, "service_uuids", None) or []

    manuf = getattr(si, "manufacturer_data", None)
    if manuf is None:
        adv = getattr(si, "advertisement", None)
        manuf = getattr(adv, "manufacturer_data", None) if adv is not None else None
    if manuf is None:
        manuf = {}

    svcdata = getattr(si, "service_data", None)
    if svcdata is None:
        adv = getattr(si, "advertisement", None)
        svcdata = getattr(adv, "service_data", None) if adv is not None else None
    if svcdata is None:
        svcdata = {}

    manuf_out: Dict[str, str] = {}
    try:
        for k, v in dict(manuf).items():
            if isinstance(v, (bytes, bytearray)):
                manuf_out[str(k)] = _manuf_hex(k, bytes(v))
            else:
                manuf_out[str(k)] = str(v)
    except Exception:
        _QUIET_COUNTS["ble:record_manufacturer"] += 1
        manuf_out = {}

    svc_out: Dict[str, str] = {}
    try:
        for k, v in dict(svcdata).items():
            if isinstance(v, (bytes, bytearray)):
                svc_out[str(k)] = _bytes_to_hex_list(bytes(v))
            else:
                svc_out[str(k)] = str(v)
    except Exception:
        _QUIET_COUNTS["ble:record_service_data"] += 1
        svc_out = {}

    # TX Power Level AD type (0x0A) — device's declared transmit power at 1 m.
    # When present, use this instead of the static ref_power config to improve distance accuracy.
    # ESPresense uses the same approach for automatic per-device calibration.
    tx_power = getattr(si, "tx_power", None)
    if tx_power is None:
        adv = getattr(si, "advertisement", None)
        tx_power = getattr(adv, "tx_power", None) if adv is not None else None

    # Connectable flag — can this device accept BLE connections?
    connectable = getattr(si, "connectable", None)

    return {
        "address": address,
        "name": name or address,
        "source": source,
        "rssi": rssi,
        "tx_power": _tx_power_value(tx_power),
        "connectable": bool(connectable) if connectable is not None else None,
        "address_type": address_type_of(getattr(si, "device", None), esphome_ok),
        "last_seen": seen_dt.isoformat(),
        # age_s is filled in get_snapshot so it's relative to snapshot time
        "manufacturer_data": manuf_out,
        "service_data": svc_out,
        "service_uuids": list(service_uuids) if isinstance(service_uuids, (list, tuple, set)) else [],
    }


def _service_info_to_record_from_adv(
    addr: str, source: str, rssi: Any,
    ble_device: Any, adv_data: Any, seen: dt.datetime,
    esphome_ok: Optional[Callable[[str], bool]] = None,
) -> Dict[str, Any]:
    """Build a record dict from raw BLEDevice + AdvertisementData (per-scanner)."""
    name = getattr(ble_device, "name", None) or getattr(adv_data, "local_name", None) or ""

    manuf = getattr(adv_data, "manufacturer_data", None) or {}
    manuf_out: Dict[str, str] = {}
    try:
        for k, v in dict(manuf).items():
            if isinstance(v, (bytes, bytearray)):
                manuf_out[str(k)] = _manuf_hex(k, bytes(v))
            else:
                manuf_out[str(k)] = str(v)
    except Exception:
        _QUIET_COUNTS["ble:adv_record_manufacturer"] += 1
        pass

    svcdata = getattr(adv_data, "service_data", None) or {}
    svc_out: Dict[str, str] = {}
    try:
        for k, v in dict(svcdata).items():
            if isinstance(v, (bytes, bytearray)):
                svc_out[str(k)] = _bytes_to_hex_list(bytes(v))
            else:
                svc_out[str(k)] = str(v)
    except Exception:
        _QUIET_COUNTS["ble:adv_record_service_data"] += 1
        pass

    service_uuids = getattr(adv_data, "service_uuids", None) or []
    tx_power = getattr(adv_data, "tx_power", None)

    return {
        "address": str(addr),
        "name": str(name or addr),
        "source": _coerce_source(source),
        "rssi": int(rssi) if rssi is not None else None,
        "tx_power": _tx_power_value(tx_power),
        "connectable": None,
        "address_type": address_type_of(ble_device, esphome_ok),
        "last_seen": seen.isoformat(),
        "manufacturer_data": manuf_out,
        "service_data": svc_out,
        "service_uuids": list(service_uuids) if isinstance(service_uuids, (list, tuple, set)) else [],
    }


@dataclass
class _Adv:
    record: Dict[str, Any]
    seen: dt.datetime
    # What the scanner reseed built the record from (_raw_adv), so the next
    # advert saying the same thing reuses the record; None from a callback.
    raw: Any = None


# Two reads of one advert's time can differ by a few microseconds (it is
# worked out from the wall clock and the monotonic clock each time).
_SAME_ADVERT = dt.timedelta(milliseconds=50)


def _raw_adv(ble_device: Any, adv_data: Any) -> tuple:
    """Everything _service_info_to_record_from_adv reads except the signal
    and the address type: equal tuples make equal records but for rssi,
    last_seen and address_type."""
    return (
        getattr(ble_device, "name", None), getattr(adv_data, "local_name", None),
        getattr(adv_data, "manufacturer_data", None), getattr(adv_data, "service_data", None),
        getattr(adv_data, "service_uuids", None), getattr(adv_data, "tx_power", None),
    )


class BluetoothLive:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        # The engine's copy of each receiver's own list, which the reseed reads (receiver_lists.py). ingest.py fills
        # it, and it sets the next three from the bridge's messages: the receivers of the input message `receivers`,
        # whether the bridge holds Home Assistant's general callback, and whether the bridge read each receiver's
        # list to its end since the last reseed.
        self.lists = ReceiverLists()
        self.receivers: List[Any] = []
        self.callbacks_held = False
        self._reseed_due = False
        # Keyed as {address: {source: _Adv}} so every radio's reading is kept independently.
        # Previously keyed only by address, which caused the second scanner callback to
        # overwrite the first — meaning only one radio's RSSI ever appeared per device.
        self._seen_by_source: Dict[str, Dict[str, _Adv]] = {}
        # {addr: {source: deque[(seen_dt, rssi)]}} — recent raw samples from
        # REAL callbacks (never the reseed path) for median-of-N filtering.
        self._rssi_samples: Dict[str, Dict[str, Any]] = {}
        # {addr: unsubscribe}: one per-address subscription with Home Assistant
        # (bluetooth.async_register_advertisement_callback) for each cached
        # address. Home Assistant's general callback gives a tag's advertisement
        # to the one scanner that owns the address and skips a repeat of the
        # same data, so a second receiver's samples never reached the median.
        # The per-address callback fires for every advertisement of every
        # scanner (T0389 A258). Off until async_setup_bluetooth_live turns it on.
        # In the engine the bridge holds each subscription, and it follows each address from its first reading of
        # the general callback (CONVERSION_PLAN.md, section 7). This table keeps the legacy record of the followed
        # addresses, because the rule for a sample reads it. The input message `receivers` turns the rule on.
        # `unfollowed` holds each address whose record ended, until the engine tells the bridge to end its
        # subscription for it.
        self._adv_unsubs: Dict[str, Callable[[], None]] = {}
        self.unfollowed: List[str] = []
        self._adv_per_address: bool = False
        # {ADDRESS: [callback]}: the listeners for each packet of one address (listen). A legacy module that
        # registered a callback of its own for an address with Home Assistant listens here in the engine
        # (vacuum_sampler.py). ingest.py tells them of each record of the path for one address.
        self._listeners: Dict[str, List[Callable[[Any], None]]] = {}
        # {addr: "random" | "public"}: what any radio reported for the address,
        # kept per address while it is cached (the maker list reads it,
        # known_type). Not per report: HA's own adapter reports no type
        # on its live adverts (habluetooth's mgmt side channel) while the reseed
        # reads BlueZ's for the same address, so in 0.38.207 each live advert
        # wiped the reseed's "random" until the next reseed. A report with no
        # type keeps the earlier one, "random" is never downgraded, and the entry
        # goes only when the address leaves the cache.
        self._address_types: Dict[str, str] = {}
        # {addr: unix time}: addresses a radio confirmed as public (ESPHome
        # address_type 0, BlueZ AddressType "public"), kept in .storage
        # (PUBLIC_ADDRESSES_STORE_KEY) through prunes and restarts: a public
        # address never changes type. The built-in maker list counts as fact for
        # these only (known_type). A "random" report removes one.
        self._public: Dict[str, int] = {}
        self._public_store: Any = None
        # {ESPHome scanner source: (its firmware sends the address type, until)}
        self._esphome_ok_cache: Dict[str, Any] = {}
        # How long the cache keeps an address, and how many it keeps at most
        # (0: no cap). Set by snapshot_builder from Settings → Presence: the
        # BLE Advertisement Timeout, and the low-memory switch's cap. Until
        # 0.38.106 the age was a fixed 4 h whatever the setting said, so
        # lowering the timeout saved no memory at all.
        self.cache_age_s: float = 14400.0
        self.cache_max_addrs: int = 0
        self._unsubs: List[Any] = []
        # Per-radio "last heard" timestamp — updated on every callback, independent of filtering.
        # Used by the frontend to show a radio as "listening" even when its ads are old/filtered.
        self._radio_last_heard: Dict[str, dt.datetime] = {}  # source → datetime
        self._last_reseed: Optional[dt.datetime] = None  # periodic reseed for proxy scanners
        # source → last observed scan mode, for counting transitions. Memory
        # only: it exists to answer "does the reported mode actually move?",
        # which cannot be answered from one reading.
        self._last_scan_mode: Dict[str, str] = {}
        # Diagnostics: last seed result
        self.seed_method: str = "none"  # "per_scanner", "deduplicated", "failed"
        self.seed_scanner_count: int = 0
        self.seed_device_readings: int = 0
        self.seed_error: str = ""
        # Addresses added to the cache since it was made (never decremented).
        # The opt-in report reads its rate per hour (perf_sampler.py): how
        # crowded the radio environment is, which sets how big the cache and
        # the object history grow.
        self.new_addresses: int = 0
        # Each scanner's advertisement rate against its own usual
        # (proxy_health.py): memory only, shown only while a drop is on.
        self.rate_health = AdvertRateHealth()

    def _note_scan_mode_flips(self, radios: List[Dict[str, Any]]) -> None:
        """Count radios whose live scan mode CHANGED since the last snapshot.

        One reading cannot tell a field that tracks the radio from one that
        echoes a stored setting. Movement can — and the two counters mean
        opposite things:

          auto    a scanner on AUTO is promoted to active in short windows, so
                  flips are expected. Seeing them proves the value is live.
          pinned  HA leaves an explicitly ACTIVE or PASSIVE scanner alone, so
                  flips should be ~0. A fleet where pinned radios keep changing
                  would mean the mode is not under the owner's control there,
                  which is the one result that makes the map indicator
                  dishonest — and it cannot be seen from a single install.

        Counts only, and only when the owner opted in. `bump` is a dict
        increment when on and one lookup when off, so this is safe on the
        snapshot path.
        """
        try:
            from .report import bump  # noqa: PLC0415 - avoids an import cycle
        except Exception:
            _quiet_error("ble:scan_mode_flips")
            return
        for r in radios:
            src = r.get("source") or ""
            mode = r.get("scan_mode")
            if not src or not mode:
                continue          # unknown is not a transition, and never a flip
            prev = self._last_scan_mode.get(src)
            self._last_scan_mode[src] = mode
            if prev is None or prev == mode:
                continue
            req = str(r.get("requested_scan_mode") or "").lower()
            if req == "auto":
                bump(self.engine, "scan_mode_flip_auto")
            else:
                bump(self.engine, "scan_mode_flip_pinned")

    def _rate_health_tick(self) -> set:
        """Close the advertisement-rate minute if one has passed; the
        scanners whose drop is on. Counts each drop that starts (opt-in
        report only)."""
        try:
            started = self.rate_health.tick(time.monotonic())
            if started:
                from .report import bump  # noqa: PLC0415 - avoids an import cycle
                bump(self.engine, "proxy_rate_drop", len(started))
            return self.rate_health.low_sources()
        except Exception as e:  # noqa: BLE001 - never costs the snapshot
            _quiet_error("ble:rate_health_tick")
            _LOGGER.debug("Advert rate health skipped: %s", e)
            return set()

    def gives_every_packet(self) -> bool:
        """Whether the bridge follows each address with a callback of its own, so a listener hears each packet that
        each receiver hears. The input message `receivers` says it."""
        return self._adv_per_address

    def listen(self, address: str, callback: Callable[[Any], None]) -> Callable[[], None]:
        """Each packet of one address from now on, as Home Assistant's callback for one address gave it. Returns
        the function that ends it.

        The bridge follows each address from its first reading of the general callback, and it ends when the
        address leaves this feed's cache (CONVERSION_PLAN.md, section 7). A listener hears the address in between.
        """
        key = str(address or "").strip().upper()
        self._listeners.setdefault(key, []).append(callback)

        def end() -> None:
            callbacks = self._listeners.get(key)
            if callbacks and callback in callbacks:
                callbacks.remove(callback)
                if not callbacks:
                    del self._listeners[key]

        return end

    def tell_listeners(self, service_info: Any) -> None:
        """One packet of the path for one address, for each listener of its address. A listener that raises is
        counted, and the others still hear the packet."""
        callbacks = self._listeners.get(str(getattr(service_info, "address", "") or "").upper())
        for callback in list(callbacks or ()):
            try:
                callback(service_info)
            except Exception:  # noqa: BLE001
                _QUIET_COUNTS["ble:listener"] += 1

    def unload(self) -> None:
        self._adv_per_address = False
        self._listeners.clear()
        for addr in list(self._adv_unsubs):
            self._unsubscribe(addr)
        for u in self._unsubs:
            try:
                u()
            except Exception:
                _quiet_error("ble:unload")
                pass
        self._unsubs.clear()
        self._seen_by_source.clear()
        self._rssi_samples.clear()
        self._address_types.clear()

    def _note_address_type(self, addr: str, address_type: Optional[str]) -> None:
        """Keep what a report says about the address's type (_address_types,
        and _public for a confirmed public one)."""
        if address_type == "random":
            self._address_types[addr] = "random"
            if self._public.pop(addr, None) is not None:
                self._save_public(at_once=True)
        elif address_type == "public":
            self._address_types.setdefault(addr, "public")
            if self._address_types[addr] == "public":
                now = int(time.time())
                prev = self._public.get(addr)
                # Saved when new, and its time refreshed once a day: the oldest
                # go first when there are more than PUBLIC_MAX.
                if prev is None or now - prev > 86400:
                    self._public[addr] = now
                    self._save_public()

    def _save_public(self, at_once: bool = False) -> None:
        if len(self._public) > PUBLIC_MAX:
            keep = sorted(self._public, key=self._public.__getitem__, reverse=True)[:int(PUBLIC_MAX * 0.9)]
            self._public = {a: self._public[a] for a in keep}
        if self._public_store is None:
            return
        def _data() -> Dict[str, Any]:
            return {"rule": PUBLIC_STORE_RULE, "addresses": dict(self._public)}
        try:
            if at_once:
                # A removal is written now, not up to 60 s later: a power cut
                # must not bring back an address a radio has said is random.
                self.engine.create_task(self._public_store.async_save(_data()))
            else:
                self._public_store.async_delay_save(_data, 60)
        except Exception:
            _quiet_error("ble:save_public")
            try:
                self._public_store.async_delay_save(_data, 0 if at_once else 60)
            except Exception as e:  # noqa: BLE001
                _quiet_error("ble:save_public_fallback")
                _LOGGER.debug("public address save failed: %s", e)

    def _esphome_public_ok(self, source: str) -> bool:
        """Does this ESPHome proxy's firmware send the address type (2022.12 or
        newer)? An unknown version counts as no. Asked again after 60 s (no)
        or 10 min (yes), so a proxy that just connected, or was updated, is
        read again soon."""
        now = time.monotonic()
        hit = self._esphome_ok_cache.get(source)
        if hit is not None and now < hit[1]:
            return hit[0]
        ok = esphome_sends_address_type(self.esphome_version(source))
        self._esphome_ok_cache[source] = (ok, now + (600.0 if ok else 60.0))
        return ok

    def known_type(self, address: str) -> Optional[str]:
        """"random" or "public" if a radio has said which (the second kept in
        .storage, so it lasts), else None. Dict lookups only: read per object,
        per build."""
        return self._address_types.get(address) or ("public" if address in self._public else None)

    async def async_load_public(self, store: Any) -> None:
        """Read the confirmed public addresses kept from earlier runs."""
        self._public_store = store
        try:
            data = await store.async_load()
        except Exception as e:  # noqa: BLE001
            _quiet_error("ble:load_public")
            _LOGGER.debug("public address load failed: %s", e)
            data = None
        # Only a file written under this rule: 0.38.211 also kept ESPHome's 0
        # from proxies too old to send a type.
        ok_rule = isinstance(data, dict) and data.get("rule") == PUBLIC_STORE_RULE
        addrs = data.get("addresses") if ok_rule else None
        if isinstance(addrs, dict):
            for a, t in addrs.items():
                if (isinstance(a, str) and len(a) == 17 and isinstance(t, (int, float))
                        and self._address_types.get(a.upper()) != "random"):
                    self._public.setdefault(a.upper(), int(t))

    def esphome_version(self, source: str) -> Optional[str]:
        """The firmware version of the ESPHome proxy with this source, from the input message `receivers`."""
        src = str(source or "").upper()
        if not src:
            return None
        for receiver in self.receivers:
            if str(getattr(receiver, "source", "") or "").upper() == src:
                version = getattr(receiver, "esphome_version", None)
                return str(version) if version else None
        return None

    def _run_on_loop(self, func: Callable[..., None], *args: Any) -> None:
        """Run func now. The engine's feed runs on the engine's own loop."""
        func(*args)

    def _track(self, addr: str) -> None:
        """Follow an address with a per-address subscription (once it is on)."""
        if self._adv_per_address and addr not in self._adv_unsubs:
            self._run_on_loop(self._subscribe, addr)

    def _subscribe(self, addr: str) -> None:
        if not self._adv_per_address or addr in self._adv_unsubs or addr not in self._seen_by_source:
            return
        try:
            # The bridge holds the subscription with Home Assistant. The end of the engine's record puts the
            # address into `unfollowed`, and the bridge ends its subscription for each address of that list.
            self._adv_unsubs[addr] = partial(self.unfollowed.append, addr)
        except Exception as e:  # noqa: BLE001 - the median falls back to the single reading
            _quiet_error("ble:subscribe_address")
            _LOGGER.debug("Per-address subscription for %s failed: %s", addr, e)

    def _unsubscribe(self, addr: str) -> None:
        unsub = self._adv_unsubs.pop(addr, None)
        if unsub is None:
            return
        try:
            unsub()
        except Exception:  # noqa: BLE001
            _quiet_error("ble:unsubscribe_address")

    def _sync_tracking(self) -> None:
        """Follow each cached address and drop the ones that left the cache.

        Called at each snapshot after the prune, so a new address that no
        advertisement made before (the reseed adds some) is followed within
        one poll, and a pruned address does not keep its subscription.
        """
        if not self._adv_per_address:
            return
        cached = set(self._seen_by_source)
        for addr in cached.difference(self._adv_unsubs):
            self._run_on_loop(self._subscribe, addr)
        for addr in set(self._adv_unsubs).difference(cached):
            self._run_on_loop(self._unsubscribe, addr)

    def _on_adv_sample(self, service_info: Any) -> None:
        """One advertisement of a followed address, from any scanner: a sample.

        Only the sample for the median over the last poll (get_snapshot). The
        cache record and the radio's last-heard time come from _on_adv and the
        reseed, as before. Like _on_adv, it never raises into Home Assistant.
        """
        try:
            addr = getattr(service_info, "address", None)
            rssi = getattr(service_info, "rssi", None)
            src = _coerce_source(getattr(service_info, "source", None))
            if not addr or not src or addr not in self._seen_by_source or not isinstance(rssi, (int, float)):
                return
            if not rssi or rssi <= NO_RSSI_VALUE:
                return              # a proxy that dropped the RSSI reports 0 or -127
            seen, age = _adv_stamp(service_info)
            if age > 2.0:
                return              # a replay of history, not a live advertisement
            self._rssi_samples.setdefault(addr, {}).setdefault(
                src, deque(maxlen=32)
            ).append((seen, float(rssi)))
        except Exception:  # noqa: BLE001
            _QUIET_COUNTS["ble:on_adv_sample"] += 1

    def _on_adv(self, service_info: Any, change: Any = None) -> None:
        # The live habluetooth callback registered in async_setup_bluetooth_live
        # (both ACTIVE and PASSIVE registrations point here) — HA calls this
        # synchronously on its event loop for every advertisement any scanner
        # hears, so the whole body is one try/except: raising here would
        # propagate into HA's bluetooth dispatch and could take scanning down
        # for every integration, not just ours, over a single malformed ad.
        # Store latest reading per {address, source} — preserves all radios' views of a device
        try:
            addr = getattr(service_info, "address", None) or ""
            if not addr:
                return
            seen, _age = _adv_stamp(service_info)
            rec = _service_info_to_record(service_info, seen=seen, esphome_ok=self._esphome_public_ok)
            src = rec.get("source") or "_unknown"
            if addr not in self._seen_by_source:
                self._seen_by_source[addr] = {}
                self.new_addresses += 1
                self._track(addr)
            # Before the replay check: an old report's type is still true.
            self._note_address_type(addr, rec.get("address_type"))
            # A REPLAYED (old) report never replaces a newer one. A live advert
            # (age ~0) always lands: comparing wall-clock stamps alone froze
            # live readings for as long as a backward clock step (round 12).
            _prev_adv = self._seen_by_source[addr].get(src)
            if _age > 2.0 and _prev_adv is not None and _prev_adv.seen > seen:
                return
            self._seen_by_source[addr][src] = _Adv(record=rec, seen=seen)
            if _age <= 2.0 and src != "_unknown":
                self.rate_health.note(src, addr, time.monotonic())
            # Sample history for median-of-N (real callbacks only — the
            # reseed path replays cached readings and must not multiply them).
            # An address with a per-address subscription gets its samples from
            # _on_adv_sample, which sees every advertisement of this one too.
            _rs = rec.get("rssi")
            if _rs is not None and addr not in self._adv_unsubs:
                self._rssi_samples.setdefault(addr, {}).setdefault(
                    src, deque(maxlen=32)
                ).append((seen, float(_rs)))
            # Track when each radio last sent us anything (independent of age filtering)
            if src != "_unknown" and (src not in self._radio_last_heard or self._radio_last_heard[src] < seen):
                self._radio_last_heard[src] = seen
        except Exception as e:
            _QUIET_COUNTS["ble:on_adv"] += 1
            _LOGGER.debug("BLE adv parse failed: %s", e)

    def _seed_from_discovered(self) -> None:
        """Populate cache with per-scanner RSSI data from ALL scanners.

        HA's deduplicated APIs (async_discovered_service_info, async_register_callback)
        only return ONE scanner's reading per device.  For indoor positioning we need
        RSSI from EVERY scanner that sees each device.

        Primary method: iterate each scanner's own device cache via the habluetooth
        manager (same pattern Bermuda uses).  Each scanner maintains its own dict of
        discovered devices with per-scanner RSSI — no deduplication.

        Fallback: async_discovered_service_info (deduplicated, only 1 scanner per device).
        """
        try:
            _seeded_scanner = False
            _scanner_count = 0
            _total_ads = 0
            # ── Primary: per-scanner iteration (full RSSI matrix) ──
            try:
                # The engine's copy of each receiver's own list stands where Home Assistant's Bluetooth manager
                # stood. The bridge fills it with the records of the paths PATH_LIST and PATH_LIST_END.
                manager = self.lists
                if manager is not None:
                    seen = _now()
                    _mono_now = time.monotonic()
                    scanners_list = list(manager.async_current_scanners())
                    _scanner_count = len(scanners_list)
                    for scanner in scanners_list:
                        src = getattr(scanner, "source", None)
                        if not src:
                            continue
                        dev_adv = getattr(scanner, "discovered_devices_and_advertisement_data", None)
                        if dev_adv is None:
                            continue
                        # Per-device timestamps of when the scanner ACTUALLY
                        # last heard each device (monotonic, Bermuda-style).
                        # Without them, reseeding would stamp every cached
                        # entry as heard-now, laundering stale readings as
                        # fresh every 30 s for as long as the cache holds them.
                        _stamps = getattr(scanner, "discovered_device_timestamps", None) or {}
                        for ble_device, adv_data in dev_adv.values():
                            addr = getattr(ble_device, "address", None)
                            if not addr:
                                continue
                            rssi = getattr(adv_data, "rssi", None)
                            _stamp = _stamps.get(addr)
                            if _stamp is not None:
                                # Stamps are monotonic; > 1e9 means a unix-epoch
                                # implementation — handle both.
                                if float(_stamp) > 1e9:
                                    _age = max(0.0, time.time() - float(_stamp))
                                else:
                                    _age = max(0.0, _mono_now - float(_stamp))
                                dev_seen = seen - dt.timedelta(seconds=_age)
                            else:
                                # No stamp from this scanner — HA's own adapter
                                # keeps none when HA runs it through bleak
                                # (Bluetooth "degraded mode": no kernel mgmt
                                # socket), and HA passes an unchanged advert
                                # to no callback, so a steady device heard
                                # there aged from its first report while still
                                # advertising (review rounds 13-14). The
                                # manager's last advert for the address —
                                # overall, or among connectable scanners, where
                                # the host adapter still counts when a passive
                                # proxy holds the overall record — is updated
                                # on every one, unchanged or not: its time,
                                # when THIS scanner is the one it came from.
                                # Otherwise keep the existing record's age
                                # rather than refreshing it; only brand-new
                                # entries get stamped now.
                                _lt = None
                                for _conn in (False, True):
                                    try:
                                        _last = manager.async_last_service_info(addr, _conn)
                                    except Exception:  # noqa: BLE001
                                        _QUIET_COUNTS["ble:seed_last_info"] += 1
                                        _last = None
                                    if _last is not None and str(getattr(_last, "source", "")) == str(src):
                                        _lt = getattr(_last, "time", None)
                                        break
                                if isinstance(_lt, (int, float)) and _lt != 0:
                                    _age = max(0.0, (time.time() if float(_lt) > 1e9 else _mono_now) - float(_lt))
                                    dev_seen = seen - dt.timedelta(seconds=_age)
                                else:
                                    _lt = None
                                    _prev = self._seen_by_source.get(addr, {}).get(str(src))
                                    dev_seen = _prev.seen if _prev else seen
                            if str(src) != "_unknown":
                                self._radio_last_heard[str(src)] = seen
                            _total_ads += 1
                            _held = self._seen_by_source.get(addr, {}).get(str(src))
                            # The advert we already hold, read again: nothing
                            # new, so nothing to do. The reseed runs every poll
                            # now (each scanner's view at most a poll old), and
                            # on a busy street most of a scanner's list has not
                            # changed since the last one. A small tolerance:
                            # the same advert's time is worked out afresh from
                            # two clocks on each read.
                            if (_held is not None and (_stamp is not None or _lt is not None)
                                    and dev_seen <= _held.seen + _SAME_ADVERT):
                                continue
                            raw = _raw_adv(ble_device, adv_data)
                            if _held is not None and _held.raw is not None and _held.raw == raw:
                                # A new advert saying what the last one said:
                                # only its signal and time are new. Skips
                                # re-formatting its data, the costly part.
                                rec = dict(_held.record)
                                rec["rssi"] = int(rssi) if rssi is not None else None
                                rec["last_seen"] = dev_seen.isoformat()
                                rec["address_type"] = address_type_of(ble_device, self._esphome_public_ok)
                            else:
                                rec = _service_info_to_record_from_adv(
                                    addr, src, rssi, ble_device, adv_data, dev_seen,
                                    esphome_ok=self._esphome_public_ok,
                                )
                            self._note_address_type(addr, rec.get("address_type"))
                            if addr not in self._seen_by_source:
                                self._seen_by_source[addr] = {}
                                self.new_addresses += 1
                            self._seen_by_source[addr][str(src)] = _Adv(record=rec, seen=dev_seen, raw=raw)
                    _seeded_scanner = True
                    self.seed_method = "per_scanner"
                    self.seed_scanner_count = _scanner_count
                    self.seed_device_readings = _total_ads
                    self.seed_error = ""
                else:
                    self.seed_error = "get_manager() returned None"
            except Exception as _mgr_err:
                _QUIET_COUNTS["ble:seed_scanner_iteration"] += 1
                self.seed_error = f"scanner iteration: {_mgr_err}"

            # The legacy fallback read Home Assistant's deduplicated list when the manager did not load. The
            # engine's copy of the lists always exists, so the fallback has no case here.
            if not _seeded_scanner:
                self.seed_method = "deduplicated"

            self._last_reseed = _now()
        except Exception as e:
            _QUIET_COUNTS["ble:seed_from_discovered"] += 1
            _LOGGER.debug("BLE seed failed: %s", e)

    @property
    def callback_active(self) -> bool:
        """True if at least one BLE callback is registered. The bridge holds them, and its input message says so."""
        return bool(self._unsubs) or self.callbacks_held

    @property
    def unique_address_count(self) -> int:
        return len(self._seen_by_source)

    def clear_scanner(self, source: str) -> int:
        """Remove all cached advertisements from a specific scanner.

        Returns the number of address entries cleaned.
        """
        cleared = 0
        for addr in list(self._seen_by_source):
            if source in self._seen_by_source[addr]:
                del self._seen_by_source[addr][source]
                # Its signal samples go with them: left here, an address gone
                # from the cache kept them for good (the age prune walks the cache).
                _samples = self._rssi_samples.get(addr)
                if _samples is not None:
                    _samples.pop(source, None)
                cleared += 1
                if not self._seen_by_source[addr]:
                    del self._seen_by_source[addr]
                    self._address_types.pop(addr, None)
                    self._rssi_samples.pop(addr, None)
        return cleared

    def _cap_addresses(self, now: dt.datetime) -> None:
        """Over cache_max_addrs: drop the addresses heard longest ago, down to
        90% of the cap so the sort is not paid again on the next build."""
        cap = self.cache_max_addrs
        if not cap or len(self._seen_by_source) <= cap:
            return
        def _last(addr: str) -> dt.datetime:
            return max((a.seen for a in self._seen_by_source[addr].values()), default=now)
        keep = int(cap * 0.9)
        for addr in sorted(self._seen_by_source, key=_last)[:len(self._seen_by_source) - keep]:
            del self._seen_by_source[addr]
            self._rssi_samples.pop(addr, None)
            self._address_types.pop(addr, None)

    def get_snapshot(self, max_ads: int = 1000, max_age_s: int = 900) -> Dict[str, Any]:
        """Return a lightweight BLE snapshot for the UI.

        radios: active scanners/adapters (local + remote proxies)
        advertisements: recently seen advertisements with RSSI + metadata

        We include a small diagnostics object so the UI can surface why BLE might look empty.
        """
        diag: Dict[str, Any] = {
            "ok": True,
            "seeded": False,
            "callback_active": self.callback_active,
            "adv_cache_size": sum(len(v) for v in self._seen_by_source.values()),
            "unique_cached": self.unique_address_count,
            "errors": [],
        }

        try:
            now = _now()
            radios: List[Dict[str, Any]] = []
            _rate_low = self._rate_health_tick()
            try:
                # The receivers of the input message `receivers` stand where Home Assistant's scanner list stood.
                # Each one has the attributes of a scanner that the rules below read (receiver_lists.Receiver).
                scanners = self.receivers
                if scanners is not None:
                    for s in scanners:
                        src = getattr(s, "source", None)
                        name = getattr(s, "name", None)
                        connectable = getattr(s, "connectable", None)
                        scanning = getattr(s, "scanning", None)
                        adapter = getattr(s, "adapter", None)
                        # ACTIVE vs PASSIVE scanning — whether the radio
                        # TRANSMITS. An active scanner sends SCAN_REQ and reads
                        # the SCAN_RSP that comes back; a passive one only
                        # listens. This is habluetooth's BluetoothScanningMode
                        # and is NOT `connectable` (which is about opening GATT
                        # connections) and NOT `scanning` (which only says the
                        # scanner is running). Three separate facts.
                        #
                        # AUTO is a real third value: the scanner starts
                        # passive and the manager promotes it to active on
                        # demand, so `current_mode` genuinely changes over
                        # time. current_mode is what it is doing NOW;
                        # requested_mode is what was asked for.
                        cur_mode = _scanning_mode(s, "current_mode")
                        req_mode = _scanning_mode(s, "requested_mode")

                        _radio_src = _coerce_source(src) or ""
                        _lh = self._radio_last_heard.get(_radio_src)
                        _lh_s = round((now - _lh).total_seconds(), 1) if _lh else None
                        radios.append({
                            "source": _radio_src,
                            "name": str(name or ""),
                            "connectable": bool(connectable) if connectable is not None else None,
                            "scanning": bool(scanning) if scanning is not None else None,
                            "scan_mode": cur_mode,
                            "requested_scan_mode": req_mode,
                            "adapter": str(adapter or "") if adapter is not None else "",
                            "last_heard_s": _lh_s,
                            "receiver_type": receiver_type(s),
                        })
                        # Only while this scanner's drop is on: a healthy
                        # house's radios are exactly as before.
                        if _radio_src in _rate_low:
                            radios[-1]["adv_rate_low"] = True
                # The legacy branch for a Home Assistant with no scanner list gave one row with a count of the
                # scanners. The input message always holds a list, so that branch has no case here.
            except Exception as e:
                _quiet_error("ble:snapshot_scanner_list")
                diag["ok"] = False
                diag["errors"].append(f"scanner_list_failed: {e!s}")
                radios = []

            # Periodically reseed from HA's discovered-service-info API.
            # This is essential for proxy scanners (Shelly, etc.) whose
            # advertisements arrive via HA's scanner infrastructure but NOT
            # through async_register_callback.  Default 30s; aggressive mode
            # (5s) can be enabled in settings for HA 2026.4+ where habluetooth
            # dedup suppresses repeat callbacks from passive proxies.
            _RESEED_INTERVAL_S = 5
            _median_s = 5.0
            try:
                from .const import DOMAIN, DATA_SETTINGS
                _st = self.engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
                if _st:
                    _RESEED_INTERVAL_S = reseed_interval_s(_st.data)
                    _median_s = median_window_s(_st.data)
            except Exception:
                _quiet_error("ble:snapshot_settings")
                pass
            # How late a passive proxy's reports can arrive — the Find My
            # report's "late" (findmy.py _report_lag) reads it here.
            diag["reseed_interval_s"] = _RESEED_INTERVAL_S
            _needs_reseed = (
                not self._seen_by_source
                or self._last_reseed is None
                # The legacy feed compared the time since the last reseed with the interval here. The bridge
                # keeps that timer now: it reads each receiver's own list at the interval, and it marks the batch
                # of a whole read. The reseed runs at the first snapshot after that mark, at its legacy place.
                or self._reseed_due
            )
            if _needs_reseed:
                self._reseed_due = False
                try:
                    self._seed_from_discovered()
                    diag["seeded"] = True
                except Exception as e:
                    diag["ok"] = False
                    diag["errors"].append(f"seed_failed: {e!s}")

            ads: List[Dict[str, Any]] = []
            # Prune old entries from cache to prevent unbounded growth: past
            # cache_age_s (4 h unless the timeout setting says otherwise).
            # Previously a fixed 30 min — too aggressive, caused beacons/tags
            # to vanish from the objects list before users could find/tag them.
            _prune_age = self.cache_age_s
            _prune_addrs: List[str] = []
            for addr, src_map in self._seen_by_source.items():
                _dead = [s for s, a in src_map.items() if (now - a.seen).total_seconds() > _prune_age]
                for s in _dead:
                    del src_map[s]
                if not src_map:
                    _prune_addrs.append(addr)
            for addr in _prune_addrs:
                del self._seen_by_source[addr]
                self._rssi_samples.pop(addr, None)
                self._address_types.pop(addr, None)
            self._cap_addresses(now)
            self._sync_tracking()

            # Collect per-address records, keeping ALL per-source readings for
            # each address.  The max_ads cap applies to unique *addresses* (not
            # total per-source records) so that multiple scanners don't crowd
            # out devices.
            _since = now - dt.timedelta(seconds=_median_s)    # the median's window starts here
            addr_best_age: Dict[str, float] = {}  # addr → best (lowest) age_s
            addr_records: Dict[str, List[Dict[str, Any]]] = {}
            for addr, src_map in self._seen_by_source.items():
                for src, a in src_map.items():
                    age_s = (now - a.seen).total_seconds()
                    if max_age_s and age_s > max_age_s:
                        continue
                    rec = dict(a.record)
                    rec["age_s"] = age_s
                    # Median-of-N: a 1-2 Hz beacon emits many ads per poll
                    # window but the cache keeps only the newest per source.
                    # Report the median of the last poll's real samples
                    # (median_window_s) — BLE noise is heavy-tailed and the
                    # median rejects multipath fade outliers the single
                    # latest ad can't.
                    _sd = self._rssi_samples.get(addr, {}).get(src)
                    if _sd:
                        # One datetime comparison for each sample: up to 32 for
                        # each address and receiver, at every poll.
                        _fresh = sorted(r for (t, r) in _sd if t >= _since)
                        if len(_fresh) >= 3:
                            _m = len(_fresh) // 2
                            rec["rssi"] = round(
                                _fresh[_m] if len(_fresh) % 2
                                else (_fresh[_m - 1] + _fresh[_m]) / 2.0,
                                1,
                            )
                    addr_records.setdefault(addr, []).append(rec)
                    prev = addr_best_age.get(addr)
                    if prev is None or age_s < prev:
                        addr_best_age[addr] = age_s

            # Cap by unique address count (most recently seen first). Two
            # addresses heard at the same instant go by address, so which one
            # the cap keeps does not depend on the order they arrived in.
            sorted_addrs = sorted(addr_best_age, key=lambda a: (addr_best_age[a], a))
            if max_ads and len(sorted_addrs) > max_ads:
                sorted_addrs = sorted_addrs[:max_ads]
            kept = set(sorted_addrs)
            for addr in sorted_addrs:
                ads.extend(addr_records[addr])

            # Sort: most recently seen first; adverts of the same age by
            # address. Addresses of one age used to come in the order of a
            # walk over a set, which changes with each restart, and the
            # object list is built in this order. (One address heard by
            # several receivers at one instant keeps the order its receivers
            # were first heard in: the sort is stable.)
            ads.sort(key=lambda x: (x.get("age_s", 1e9), str(x.get("address") or "")))

            # --- Synthetic radios for orphaned sources ---
            # Some scanners (e.g. Shelly BLE proxies) relay advertisements
            # through HA but don't appear in async_current_scanners().  If we
            # see a source in our advertisement cache that has no matching
            # radio entry, create a synthetic one so it shows up in the
            # scanner list, calibration UI, and everywhere else.
            known_sources = {r["source"] for r in radios if r.get("source")}
            orphan_sources: Dict[str, dt.datetime] = {}  # source → latest seen
            for src_map in self._seen_by_source.values():
                for src, adv_obj in src_map.items():
                    if src and src != "_unknown" and src not in known_sources:
                        prev = orphan_sources.get(src)
                        if prev is None or adv_obj.seen > prev:
                            orphan_sources[src] = adv_obj.seen
            for src, last_seen in orphan_sources.items():
                _lh_s = round((now - last_seen).total_seconds(), 1)
                radios.append({
                    "source": src,
                    "name": src,  # best-effort; enrichment in websocket.py adds device name
                    "connectable": False,
                    # HA dropped this scanner; only its cached readings
                    # remain (up to the BLE timeout, 4 h by default). It
                    # is listening only if it was heard just now.
                    "scanning": _lh_s < 120,
                    "scan_mode": None,
                    "requested_scan_mode": None,
                    "adapter": "",
                    "last_heard_s": _lh_s,
                })
            if orphan_sources:
                diag["synthetic_radios"] = len(orphan_sources)

            diag["adv_cache_size"] = sum(len(v) for v in self._seen_by_source.values())
            diag["unique_addresses"] = len(addr_best_age)
            diag["unique_after_cap"] = len(kept)
            self._note_scan_mode_flips(radios)

            return {
                "radios": radios,
                "advertisements": ads,
                "diag": diag,
            }
        except Exception as e:
            _quiet_error("ble:snapshot")
            _LOGGER.debug("BLE snapshot failed: %s", e)
            return {"radios": [], "advertisements": [], "diag": {"ok": False, "errors": [str(e)]}}
DATA_KEY = "bluetooth_live"

# At most this many confirmed public addresses are kept (the oldest confirmed go first).
PUBLIC_MAX = 2000
# Written into the file; a file without it (0.38.211) is not read.
PUBLIC_STORE_RULE = 2
# ESPHome 2022.12.0 was the first to send the address type with its adverts
# (esphome#4115); before it the field is missing, and reads 0, "public".
ESPHOME_TYPE_SINCE = (2022, 12)


def esphome_sends_address_type(version: Any) -> bool:
    """True for an ESPHome firmware version that sends the address type."""
    m = re.match(r"\s*(\d{4})\.(\d{1,2})\b(.*)", str(version or ""))
    if not m:
        return False
    ym = (int(m.group(1)), int(m.group(2)))
    if ym != ESPHOME_TYPE_SINCE:
        return ym > ESPHOME_TYPE_SINCE
    return "dev" not in m.group(3)  # 2022.12.0-dev builds came before the change too


async def async_setup_bluetooth_live(engine: Engine) -> BluetoothLive:
    """Make the engine's feed, and load its confirmed public addresses.

    The bridge registers Home Assistant's callbacks and reads each receiver's
    list (CONVERSION_PLAN.md, section 7), so this function makes no call to
    Home Assistant. The store of the retired maker lookup belongs to the
    bridge, which removes it.
    """
    bl = BluetoothLive(engine)
    try:
        from .const import PUBLIC_ADDRESSES_STORE_KEY  # noqa: PLC0415
        from .storage.stored import Store  # noqa: PLC0415
        await bl.async_load_public(Store(engine.database, PUBLIC_ADDRESSES_STORE_KEY))
    except Exception as e:  # noqa: BLE001
        _quiet_error("ble:setup_public_store")
        _LOGGER.debug("public address store unavailable: %s", e)
    engine.data.setdefault("padspan_ha", {})[DATA_KEY] = bl
    return bl


def get_bluetooth_live(engine: Engine) -> Optional[BluetoothLive]:
    return engine.data.get("padspan_ha", {}).get(DATA_KEY)


