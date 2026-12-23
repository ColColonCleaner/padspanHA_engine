# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Each device's own strength at 1m (pure: no Home Assistant object, no I/O, no clock).

Tags send at different strengths, and one strength for every sender places a loud tag nearer every receiver than a
quiet one at the same spot. This module gives each device its strength by ESPresense's order
(ESPresense firmware v5.0.1, main/BleFingerprint.cpp get1mRssi, types in main/rssi.h and main/BleUuids.h):

  1. the device's own value, set by the owner or worked out from its pin (calibration store "tx_1m" "devices")
  2. an iBeacon's own advertised strength at 1m (the payload's measured power byte)
  3. its type's amount: Apple, Tile, iTag, Nut, Mi Flora, an exposure notice (the owner may change each amount)
  4. the advertised TX Power Level (AD type 0x0A), added to the house's strength
  5. the house's strength (the settings' "RSSI at 1m")

ESPresense's reference is a 0dBm transmitter at 1m, and a device of no known type sits 6dB under it (DEFAULT_TX -6).
PadSpan's setting is the usual tag's strength at 1m, so a device of no known type keeps it, and each type's amount and
a TX Power Level are taken against ESPresense's unknown device: Apple 0 - (-6) = +6dB, Tile -4 + 6 = +2dB, and so on.

The result is a difference from the house's strength (dB), which the solver adds to each receiver's own strength at 1m
(Projects T0389).
"""

from __future__ import annotations

from typing import Any

UNKNOWN_TX = -6.0          # ESPresense's DEFAULT_TX: a device of no known type, against a 0dBm transmitter
TYPE_TX = {                # ESPresense's main/rssi.h
    "apple": 0.0, "tile": -4.0, "itag": -10.0, "nut": -12.0, "flora": -10.0, "exposure": -12.0,
}
TYPE_DB = {t: v - UNKNOWN_TX for t, v in TYPE_TX.items()}       # against PadSpan's usual tag
TYPE_SERVICES = {          # ESPresense's main/BleUuids.h, 16-bit service UUIDs
    "feed": "tile", "ffe0": "itag", "1803": "nut", "fe95": "flora", "fd6f": "exposure",
}
APPLE_COMPANY = 0x004C
IBEACON_1M = (-100.0, -20.0)   # a measured power byte outside this is no strength at 1m (ESPresense skips -120)
TX_LEVEL = (-40.0, 20.0)       # a TX Power Level outside this is no radiated power
DEVICE_1M = (-100.0, -20.0)    # what the owner may set for a device
TYPE_LIMIT_DB = 30.0           # what the owner may set for a type's amount, either way


def _short_uuid(u: Any) -> str:
    """A service UUID as its 16-bit form ('feed') where it is one, else its whole lower-case text."""
    s = str(u or "").strip().lower()
    if len(s) == 36 and s.endswith("-0000-1000-8000-00805f9b34fb") and s.startswith("0000"):
        return s[4:8]
    if s.startswith("0x"):
        s = s[2:]
    return s


def device_type(obj: dict[str, Any] | None) -> str | None:
    """The device's type for its strength: a service UUID ESPresense knows, else Apple by its maker number.
    An iBeacon uses Apple's number whoever made it, so its payload (0x02 0x15) is no Apple device."""
    if not isinstance(obj, dict):
        return None
    for u in obj.get("service_uuids") or ():
        t = TYPE_SERVICES.get(_short_uuid(u))
        if t:
            return t
    manuf = obj.get("manufacturer_data") or {}
    apple = manuf.get(APPLE_COMPANY, manuf.get(str(APPLE_COMPANY)))
    if apple is not None and not _is_ibeacon_payload(apple):
        return "apple"
    return None


def _is_ibeacon_payload(payload: Any) -> bool:
    if isinstance(payload, str):
        try:
            payload = bytes(int(x, 16) for x in payload.split())
        except ValueError:
            return False
    return isinstance(payload, (bytes, bytearray)) and len(payload) >= 2 and payload[0] == 0x02 and payload[1] == 0x15


def _num(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def strength(obj: dict[str, Any] | None, key: str, house: float, store: dict[str, Any] | None = None) -> tuple[float, str]:
    """(the device's strength at 1m in dBm, where it came from): "device", "ibeacon", "type", "tx_level" or "house"."""
    tx_1m = store if isinstance(store, dict) else {}
    own = _num((tx_1m.get("devices") or {}).get(key))
    if own is not None and DEVICE_1M[0] <= own <= DEVICE_1M[1]:
        return own, "device"
    obj = obj if isinstance(obj, dict) else {}
    tx = _num(obj.get("tx_power"))
    if str(key).startswith("ibeacon:") and tx is not None and IBEACON_1M[0] <= tx <= IBEACON_1M[1]:
        return tx, "ibeacon"
    t = device_type(obj)
    if t:
        amount = _num((tx_1m.get("types") or {}).get(t))
        amount = TYPE_DB[t] if amount is None or abs(amount) > TYPE_LIMIT_DB else amount
        return house + amount, "type"
    if not str(key).startswith("ibeacon:") and tx is not None and TX_LEVEL[0] <= tx <= TX_LEVEL[1]:
        return house + tx - UNKNOWN_TX, "tx_level"
    return house, "house"


def from_pin(readings: dict[str, float], distances_m: dict[str, float], receivers: dict[str, tuple[float, float]],
             house: float) -> float | None:
    """A pinned device's strength at 1m from what each receiver reads at its known distance: per receiver, its reading
    plus 10 n log10(distance) less the receiver's own difference from the house's strength (its strength at 1m in
    receivers, with its slope n), and the median over the receivers. None from fewer than three receivers."""
    import math  # noqa: PLC0415
    import statistics  # noqa: PLC0415
    vals = []
    for s, r in readings.items():
        d = distances_m.get(s)
        if d is None or d <= 0.3 or s not in receivers:
            continue
        ref_s, n_s = receivers[s]
        vals.append(r + 10.0 * n_s * math.log10(d) - (ref_s - house))
    return round(statistics.median(vals), 1) if len(vals) >= 3 else None
