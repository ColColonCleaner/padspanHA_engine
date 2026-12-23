# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""
PadSpan HA — Private BLE Device Resolver
==========================================
Resolves Bluetooth Resolvable Private Addresses (RPAs) to canonical device
identities using IRKs registered in HA's built-in 'private_ble_device' component.

HOW IT WORKS
------------
Modern phones (iPhone, Android) rotate their Bluetooth MAC address every 10–15
minutes to prevent tracking.  They use a resolvable private address (RPA) scheme
from the BLE spec:

    hash  = AES-128-ECB(IRK, 0x000000000000000000000000 || prand)[0:3]
    address = prand[2] || prand[1] || prand[0] || hash[2] || hash[1] || hash[0]
              (where prand is 3 random bytes with bits 47-46 = "01")

Given the IRK (Identity Resolving Key), you can check any random MAC to see if
it was generated from that IRK — this is how HA's private_ble_device component
works, and how PadSpan finds rotating-MAC phones in the advertisement stream.

IBEACON SUPPORT
---------------
The HA Companion App iBeacon transmitter embeds a stable 16-byte UUID in Apple
manufacturer data (company ID 0x004C, sub-type 0x02).  This is parsed here as an
additional stable identifier independent of the MAC address.

WHERE THE KEYS COME FROM
------------------------
The bridge reads each key that Home Assistant or its host holds, and it sends
them as the input message `phone_keys` (the legacy file in the integration's
folder, `async_phone_keys`). The engine gets the key alone, with its name and
its source: a config entry's other data stays with the bridge. The keys that a
person adds in PadSpan are in the engine's own settings.

USAGE
-----
    resolver = PrivateBLEResolver(engine)
    await resolver.async_load()                    # the keys of the bridge's input, then PadSpan's own

    result = resolver.resolve_address("AA:BB:CC:DD:EE:FF")
    # → {"canonical_id": "irk:...", "name": "Alice's Phone", "kind": "private_ble"}
    # → None if address doesn't match any registered IRK

    ibeacon = resolver.parse_ibeacon(manufacturer_data_dict)
    # → {"uuid": "...", "major": 1, "minor": 2}  or None
"""
from __future__ import annotations

import base64
import logging
import time
from typing import Any

from .const import DOMAIN
from .context import Engine
from .contract import messages
from .quiet_errors import note as _quiet_error

_LOGGER = logging.getLogger(__name__)

# Resolvable Private Address: top byte bits 7-6 == 01 (0x40 mask)
_RPA_MASK = 0xC0
_RPA_VALUE = 0x40

# Cache resolved (address → canonical_id) mappings.
# RPAs change every ~15 minutes; cache for 20 minutes to avoid redundant AES checks.
_CACHE_TTL_S = 1200
# Upper bound on cached addresses. Every address heard is cached — resolved or
# not — and a real house hears ~1,800 objects a poll, most of them rotating
# RPAs from neighbours' phones that will never be seen again. Entries expired
# but were never evicted, so the dict only ever grew. Sweeping on insert once
# it is full keeps the AES-saving cache and bounds the memory.
# At least twice the addresses a snapshot carries (low_memory.SNAPSHOT_ADS,
# 5,000): at 4,096 a busy street's 4,500 addresses evicted each other every
# build, and every address cost an AES check per IRK again (13,500 checks,
# 0.2 s a build on a desktop, with 5 IRKs).
_CACHE_MAX = 16384


def _looks_generic(name: str, entry_id: str = "") -> bool:
    """True for a fallback/auto-derived label, not something a person named
    or HA's device registry gave — a MAC-ish or bare-hex string, the literal
    entry_id, or the "PadSpan Device" fallback. Used to decide whether a
    later source's name is worth adopting over an earlier one (see
    PrivateBLEResolver.async_load's _add_device)."""
    n = (name or "").strip()
    if not n or n == entry_id or n == "PadSpan Device":
        return True
    import re as _re  # noqa: PLC0415
    return bool(_re.fullmatch(r"[0-9A-Fa-f](?:[0-9A-Fa-f:-]*[0-9A-Fa-f])?", n)) and len(n.replace(":", "").replace("-", "")) >= 8


class PrivateBLEResolver:
    """Loads IRKs from HA Private BLE Device config entries and resolves RPAs."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        # [{canonical_id, name, irk_bytes}]
        self._devices: list[dict[str, Any]] = []
        # {address_upper: (canonical_id | None, expiry_ts)}
        self._cache: dict[str, tuple[str | None, float]] = {}
        self._loaded_at: float = 0.0
        self._unresolved_log_count: int = 0
        # For the opt-in usage report: which registered keys resolved at
        # least one address since the last report (canonical ids only — the
        # report takes the COUNT of this set, never its members).
        self._resolved_ids_window: set[str] = set()

    # ── public interface ──────────────────────────────────────────────────────

    async def async_load(self) -> None:
        """Read IRKs from private_ble_device, system Bluetooth bonds, mobile_app, and PadSpan settings."""
        # Built aside and swapped in at the end: cleared up front, a resolve
        # during the executor read below saw a half-built list and cached
        # "unresolved" for 20 minutes for phones whose IRK came later in it.
        devices: list[dict[str, Any]] = []
        source_info: list[dict[str, Any]] = []  # for UI status
        seen_irk_hex: dict[str, dict[str, Any]] = {}  # hex → the registered device dict

        def _add_device(irk_bytes: bytes, name: str, source: str, entry_id: str = "", via: str = "",
                        entity_id: str = "") -> None:
            """Register a device if its IRK hasn't been seen yet.

            Sources are tried in a fixed order (private_ble_device, system
            Bluetooth bonds, mobile_app, companion_sensor, PadSpan settings)
            and the first to see an IRK defines its identity — but "first
            wins" was also silently deciding the NAME, discarding a real
            friendly name from a later source forever if an earlier one only
            had a generic/auto-derived one (GitHub #69: a phone stayed an
            anonymous hex string in the beacon picker even though the user's
            own Private BLE integration had it named, because whichever
            source PadSpan checked first for that IRK had no usable name).
            Identity still belongs to whichever source saw it first; only the
            display name is upgradeable.

            `via` is where a PadSpan-saved key came from before it was saved
            ("irk_capture"); only the usage report reads it. `source` stays
            "padspan", which is what the panel's Remove button goes by.
            """
            # Normalise: we always store the hex of the byte order that actually matches.
            # Since _address_matches_irk tries both orders, either order is fine,
            # but we canonicalise to what we were given.
            h = irk_bytes.hex()
            h_rev = bytes(reversed(irk_bytes)).hex()
            existing = seen_irk_hex.get(h) or seen_irk_hex.get(h_rev)
            if existing is not None:
                if _looks_generic(existing["name"], "") and not _looks_generic(name, entry_id):
                    existing["name"] = name
                return
            canonical_id = f"irk:{h}"
            dev = {
                "canonical_id": canonical_id,
                "name": name,
                "irk_bytes": irk_bytes,
            }
            devices.append(dev)
            seen_irk_hex[h] = seen_irk_hex[h_rev] = dev
            source_info.append({
                "name": name, "source": source,
                "entry_id": entry_id, "via": via, "entity_id": entity_id,
            })

        try:
            # 1) to 3b) The keys that the bridge found in Home Assistant, in the legacy order of their sources: the
            #    Private BLE Device integration with each device's friendly name, the system's Bluetooth bonds, the
            #    Companion app's config entries, and its BLE Transmitter sensors. The bridge reads them, because a
            #    config entry holds more than a key, and it sends them as the input message `phone_keys`
            #    (contract/messages.py). A key that does not parse is left out, as before.
            _found = [k for k in (phone_keys(self._engine).get("keys") or []) if isinstance(k, dict)]
            for _key in _found:
                _source = _key.get("source")
                if _source not in messages.PHONE_KEY_SOURCES:
                    continue
                irk_bytes = _parse_irk(_key.get("irk"))
                if irk_bytes:
                    _add_device(irk_bytes, str(_key.get("name") or ""), _source, str(_key.get("entry_id") or ""),
                                entity_id=str(_key.get("entity_id") or ""))
                    if _source == "companion_sensor":
                        _LOGGER.info("Found IRK from BLE Transmitter sensor: %s", _key.get("entity_id"))
            _sys_irks = [k for k in _found if k.get("source") == "bluetooth_bond"]
            if _sys_irks:
                _LOGGER.info("Found %d IRK(s) from system Bluetooth bonds", len(_sys_irks))

            # 4) PadSpan settings — IRKs added directly via PadSpan UI
            try:
                _settings = self._engine.data.get(DOMAIN, {}).get("settings")
                if _settings:
                    for irk_entry in (_settings.data.get("irk_devices") or []):
                        irk_raw = irk_entry.get("irk_hex") or ""
                        irk_name = irk_entry.get("name") or "PadSpan Device"
                        if not irk_raw:
                            continue
                        irk_bytes = _parse_irk(irk_raw)
                        if irk_bytes:
                            _add_device(irk_bytes, irk_name, "padspan",
                                        via="irk_capture" if irk_entry.get("via") == "irk_capture" else "")
            except Exception as _ps_err:
                _quiet_error("resolver:load_padspan_irks")
                _LOGGER.debug("PadSpan IRK load: %s", _ps_err)

            if devices:
                _LOGGER.info(
                    "PrivateBLEResolver loaded %d private device(s): %s",
                    len(devices),
                    ", ".join(d["name"] for d in devices),
                )
            else:
                _LOGGER.debug("PrivateBLEResolver: no private BLE devices found")
        except Exception as err:
            _LOGGER.warning("PrivateBLEResolver load failed: %s", err)
        # Cached answers were given against the old key list: an address
        # cached as unresolved stayed so for up to 20 minutes after its
        # phone's IRK was added, though the add said it matched. Cleared
        # only when the keys changed: cleared on every 5-minute reload, each
        # address was AES-checked against every key again and counted as a
        # first sighting again. Names are looked up per resolve, not cached.
        def _keys(devs: list[dict[str, Any]]) -> set[tuple[str, bytes]]:
            return {(d["canonical_id"], d["irk_bytes"]) for d in devs}
        keys_changed = _keys(devices) != _keys(self._devices)
        self._devices = devices
        self._source_info = source_info
        if keys_changed:
            if self._cache:
                # The opt-in report (#148): about 0 a day, not every reload.
                self._count("irk_cache_cleared")
            self._cache.clear()
        self._loaded_at = time.monotonic()

    def resolve_address(self, address: str) -> dict[str, Any] | None:
        """
        Return {canonical_id, name} if the address resolves to a known private device.
        Returns None if unresolved or if address is not an RPA.

        Results are cached for _CACHE_TTL_S to avoid redundant AES ops on the same
        rotating address (an RPA stays valid for ~15 minutes).
        """
        if not self._devices:
            return None

        addr_upper = address.upper()
        now = time.monotonic()

        # Check cache
        cached = self._cache.get(addr_upper)
        if cached and now < cached[1]:
            cid = cached[0]
            if cid:
                dev = next((d for d in self._devices if d["canonical_id"] == cid), None)
                if dev:
                    return {"canonical_id": cid, "name": dev["name"], "kind": "private_ble"}
            return None

        # Check if it's even an RPA before running crypto
        if not _is_rpa(addr_upper):
            self._remember(addr_upper, None, now)
            return None

        # A first sighting of this address (not merely an expired cache line):
        # the cumulative counters below count each address once.
        first_sighting = addr_upper not in self._cache

        # Try each registered IRK
        for dev in self._devices:
            try:
                if _address_matches_irk(addr_upper, dev["irk_bytes"]):
                    _LOGGER.debug(
                        "Resolved RPA %s → %s (%s)",
                        addr_upper, dev["canonical_id"], dev["name"],
                    )
                    self._remember(addr_upper, dev["canonical_id"], now)
                    if first_sighting:
                        self._resolved_ids_window.add(dev["canonical_id"])
                        self._count("irk_resolved")
                    return {"canonical_id": dev["canonical_id"], "name": dev["name"], "kind": "private_ble"}
            except Exception as err:
                _LOGGER.warning("IRK match error for %s: %s", addr_upper, err)
        if first_sighting:
            self._count("irk_unresolved_rpa")

        # Log first few unresolved RPAs for debugging (helps diagnose IRK byte-order issues)
        _unresolved = getattr(self, "_unresolved_log_count", 0)
        if _unresolved < 5:
            self._unresolved_log_count = _unresolved + 1
            _LOGGER.info(
                "Unresolved RPA %s (checked %d IRK(s)). If your phone is nearby, "
                "the IRK byte order may be wrong or the IRK value is incorrect.",
                addr_upper, len(self._devices),
            )

        self._remember(addr_upper, None, now)
        return None

    def _count(self, event: str) -> None:
        """One tick of the opt-in usage report's counter — a no-op unless the
        report is on (telemetry.bump decides)."""
        try:
            from .report import bump  # noqa: PLC0415
            bump(self._engine, event)
        except Exception:
            _quiet_error("resolver:count")
            pass

    def take_resolved_ids(self) -> set[str]:
        """The keys that resolved anything since the last take, then reset."""
        out = set(self._resolved_ids_window)
        self._resolved_ids_window = set()
        return out

    # The identity sources async_load() draws from. Fixed set, so an
    # unexpected value can never travel in the usage report as a label.
    # "irk_capture": a PadSpan key saved from an irk-capture ESP32 (its
    # record's `via`), counted apart from "padspan".
    IDENTITY_SOURCES = ("private_ble_device", "bluetooth_bond", "mobile_app",
                        "companion_sensor", "padspan", "irk_capture", "other")

    def identities(self) -> list[tuple[str, str, str, str, str]]:
        """(canonical id, source label, name, config entry id, entity id) for
        each registered key, the label one of IDENTITY_SOURCES; the entry and
        entity where the key came from one (a Private BLE Device or Companion
        app entry, a BLE Transmitter sensor). The usage report reads the label;
        the rest stays in Home Assistant (phone_report.py reads it only to tell
        a phone from a watch, and which phone it is)."""
        out: list[tuple[str, str, str, str, str]] = []
        for dev, info in zip(self._devices, getattr(self, "_source_info", [])):
            info = info or {}
            src = str(info.get("via") or info.get("source") or "other")
            out.append((str(dev.get("canonical_id") or ""), src if src in self.IDENTITY_SOURCES else "other",
                        str(dev.get("name") or ""), str(info.get("entry_id") or ""), str(info.get("entity_id") or "")))
        return out

    def identity_breakdown(self, resolved_ids: set[str]) -> dict[str, Any]:
        """Per-identity resolution outcome, for the opt-in usage report.

        `rpas_seen` / `rpas_resolved` cannot answer "does IRK resolution
        work". `count_rpas` counts every structurally-resolvable address on
        the air, which is every rotating device in radio range and therefore
        mostly other people's phones. A low ratio is the ordinary result in a
        normal home, and reading it as a failure is a mistake that has already
        been made once.

        The question that can be answered is per key: of the identities this
        install actually registered, how many resolved anything? A key that is
        present and never matches is the real failure, and until now it looked
        identical to having no key at all.

        `resolved_ids` is passed in rather than taken here so the caller keeps
        control of the window: a preview must not reset what a send consumes.

        Counts and fixed source labels only. Device names never leave here.
        """
        by_source: dict[str, dict[str, int]] = {}
        total = 0
        resolving = 0
        for cid, src, _name, _entry, _entity in self.identities():
            slot = by_source.setdefault(src, {"total": 0, "resolving": 0})
            slot["total"] += 1
            total += 1
            if cid in resolved_ids:
                slot["resolving"] += 1
                resolving += 1
        return {
            "total": total,
            "resolving": resolving,
            # The metric that did not exist: registered and producing nothing.
            "silent": max(0, total - resolving),
            "by_source": by_source,
            # Without this every zero above is unreadable — "none configured"
            # and "none working" are the same number and very different bugs.
            "has_any": total > 0,
        }

    def _remember(self, addr: str, cid: str | None, now: float) -> None:
        """Cache a resolution, evicting expired entries once the cache is full.

        If it is still full after that — thousands of live, unexpired
        addresses — the quarter nearest expiry go, so a burst of new
        neighbours cannot pin the cache at its bound with entries that will
        be useless in a few minutes anyway.
        """
        if len(self._cache) >= _CACHE_MAX:
            self._cache = {a: v for a, v in self._cache.items() if v[1] > now}
            if len(self._cache) >= _CACHE_MAX:
                for a in sorted(self._cache, key=lambda a: self._cache[a][1])[: _CACHE_MAX // 4]:
                    del self._cache[a]
        self._cache[addr] = (cid, now + _CACHE_TTL_S)

    def has_devices(self) -> bool:
        return bool(self._devices)

    @property
    def device_count(self) -> int:
        return len(self._devices)

    def count_rpas(self, addresses: list[str] | set[str]) -> int:
        """Count how many addresses in the list are Resolvable Private Addresses."""
        return sum(1 for a in addresses if _is_rpa(a.upper()))

    def get_status(self) -> dict[str, Any]:
        """Return status info for the UI."""
        # The bridge says both with the keys, because both come from Home Assistant's config entries.
        _input = phone_keys(self._engine)
        has_integration = bool(_input.get("has_private_ble_integration"))
        mobile_apps: list[str] = [str(title) for title in _input.get("mobile_apps") or []]

        # Merge source_info into device entries for unified UI display.
        # _devices and _source_info are appended in lockstep — join by index,
        # not by name: a name-keyed join collapsed duplicate titles and put
        # the wrong entry_id on delete rows.
        _si_list = list(getattr(self, "_source_info", []) or [])
        # Refresh friendly names from the device registry at read time — the
        # resolver caches names at load, so renames otherwise only show after
        # a restart or IRK add/remove.
        _dev_reg = None
        try:
            from .ha_views import device_registry as _dr  # noqa: PLC0415
            _dev_reg = _dr.async_get(self._engine)
        except Exception:
            _quiet_error("resolver:status_registry")
            pass
        devs = []
        for i, d in enumerate(self._devices):
            si = _si_list[i] if i < len(_si_list) else {}
            name = d["name"]
            if _dev_reg is not None and si.get("source") == "private_ble_device" and si.get("entry_id"):
                try:
                    from .ha_views import device_registry as _dr  # noqa: PLC0415
                    for _dev in _dr.async_entries_for_config_entry(_dev_reg, si["entry_id"]):
                        _friendly = _dev.name_by_user or _dev.name
                        if _friendly and isinstance(_friendly, str):
                            name = _friendly
                            break
                except Exception:
                    _quiet_error("resolver:status_device_name")
                    pass
                if name != d["name"]:
                    d["name"] = name        # resolve() labels pick it up too
                    si["name"] = name
            devs.append({
                "name": name,
                "canonical_id": d["canonical_id"],
                "source": si.get("source", ""),
                "entry_id": si.get("entry_id", ""),
            })
        return {
            "irk_count": len(self._devices),
            "devices": devs,
            "source_info": getattr(self, "_source_info", []),
            "has_private_ble_integration": has_integration,
            "mobile_apps": mobile_apps,
            "crypto_available": crypto_available(),
        }

    # ── iBeacon ───────────────────────────────────────────────────────────────

    @staticmethod
    def parse_ibeacon(manufacturer_data: dict[str, Any]) -> dict[str, Any] | None:
        """
        Parse Apple iBeacon from manufacturer_data dict.

        The HA Companion App iBeacon transmitter uses:
            manufacturer_data = {76: <bytes>}   (Apple company ID = 0x004C = 76)
        The bytes payload: [0x02, 0x15, <16-byte UUID>, <2-byte major>, <2-byte minor>, <1-byte TX power>]
        """
        try:
            # Apple company ID is 76 (0x004C) — may be stored as int key or string
            payload: bytes | None = None
            for k in (76, "76", "0x004c", "0x004C"):
                raw = manufacturer_data.get(k)
                if raw is not None:
                    if isinstance(raw, (bytes, bytearray)):
                        payload = bytes(raw)
                    elif isinstance(raw, str):
                        # HA stores manufacturer_data as hex string "0x4A 0x17 ..."
                        payload = bytes(int(x, 16) for x in raw.split())
                    break

            if not payload or len(payload) < 23:
                return None
            if payload[0] != 0x02 or payload[1] != 0x15:
                return None

            uuid_bytes = payload[2:18]
            major = int.from_bytes(payload[18:20], "big")
            minor = int.from_bytes(payload[20:22], "big")

            # Format UUID as standard 8-4-4-4-12
            h = uuid_bytes.hex()
            uuid = f"{h[0:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"

            # TX Power byte (index 22) — factory-calibrated RSSI at 1 m, signed int8.
            # ESPresense uses this to automatically set ref_power per iBeacon.
            raw_tx = payload[22]
            tx_power = raw_tx if raw_tx < 128 else raw_tx - 256  # convert to signed

            return {"uuid": uuid, "major": major, "minor": minor, "tx_power": tx_power}
        except Exception:
            _quiet_error("resolver:parse_ibeacon")
            return None


# ── module-level singleton per engine instance ────────────────────────────────
# Keyed by engine object id to support test harnesses with multiple engine instances.
_resolvers: dict[int, PrivateBLEResolver] = {}


DATA_PHONE_KEYS = "phone_keys"


def phone_keys(engine: Engine) -> dict[str, Any]:
    """The last input message of the kind `phone_keys`, or an empty one before the bridge sent it."""
    found = engine.data.get(DOMAIN, {}).get(DATA_PHONE_KEYS)
    return found if isinstance(found, dict) else {}


def take_input(engine: Engine, data: dict[str, Any]) -> None:
    """The input message of the kind `phone_keys`. The resolver reads the keys again at its next use, and not
    only after its 5 minutes."""
    engine.data.setdefault(DOMAIN, {})[DATA_PHONE_KEYS] = dict(data) if isinstance(data, dict) else {}
    resolver = _resolvers.get(id(engine))
    if resolver is not None:
        resolver._loaded_at = 0.0


async def get_resolver(engine: Engine) -> PrivateBLEResolver:
    """Return (and lazily refresh) the cached resolver for this engine instance."""
    engine_id = id(engine)
    resolver = _resolvers.get(engine_id)
    if resolver is None:
        resolver = PrivateBLEResolver(engine)
        _resolvers[engine_id] = resolver

    # Reload IRK list every 5 minutes (catches newly-added Private BLE Devices)
    if time.monotonic() - resolver._loaded_at > 300:
        await resolver.async_load()

    return resolver


# ── crypto helpers ────────────────────────────────────────────────────────────

def _is_rpa(address: str) -> bool:
    """Return True if address is a BLE Resolvable Private Address."""
    try:
        msb = int(address.split(":")[0], 16)
        return (msb & _RPA_MASK) == _RPA_VALUE
    except Exception:
        _quiet_error("resolver:is_rpa")
        return False


_crypto_ok: bool | None = None  # None = untested, True/False after first attempt


def _address_matches_irk(address: str, irk: bytes) -> bool:
    """
    Check if a BLE RPA was generated from the given IRK.

    Algorithm (BLE Core Spec Vol 3, Part H, §2.2.2 — ``ah`` function):
        rpa        = unhexlify(address)       — 6 bytes, MSB-first
        prand      = rpa[0:3]                 — upper 24 bits (bits 47-46 = "01")
        hash_value = rpa[3:6]                 — lower 24 bits
        plaintext  = b'\\x00'*13 + prand      — zero-padded to 128 bits
        ct         = AES-128-ECB(irk, plaintext)
        match      = (ct[13:16] == hash_value)  — least-significant 24 bits of ct

    Tries FOUR byte order permutations to handle LE/BE ambiguity across
    iOS, Android, HA storage, Apple Keychain, and nRF Connect exports.
    """
    global _crypto_ok  # noqa: PLW0603

    try:
        import binascii  # noqa: PLC0415
        from cryptography.hazmat.primitives.ciphers import (  # noqa: PLC0415
            Cipher, algorithms, modes,
        )
        from cryptography.hazmat.backends import default_backend  # noqa: PLC0415

        rpa = binascii.unhexlify(address.replace(":", "").replace("-", ""))
        prand = rpa[:3]
        hash_value = rpa[3:]
        plaintext = b"\x00" * 13 + prand

        def _test(key: bytes) -> bool:
            cipher = Cipher(algorithms.AES(key), modes.ECB(), backend=default_backend())
            enc = cipher.encryptor()
            ct = enc.update(plaintext) + enc.finalize()
            return ct[13:] == hash_value

        # Build unique set of byte order permutations
        irk_rev = bytes(reversed(irk))
        # Swap 8-byte halves (seen in some Android exports)
        irk_swap = irk[8:] + irk[:8]
        irk_swap_rev = bytes(reversed(irk_swap))

        tested: set[bytes] = set()
        for candidate in (irk, irk_rev, irk_swap, irk_swap_rev):
            if candidate in tested:
                continue
            tested.add(candidate)
            if _test(candidate):
                if _crypto_ok is None:
                    _crypto_ok = True
                return True

        if _crypto_ok is None:
            _crypto_ok = True  # crypto works even though no match
        return False
    except ImportError as exc:
        if _crypto_ok is None:
            _crypto_ok = False
            _LOGGER.error(
                "IRK resolution DISABLED — missing Python cryptography library: %s. "
                "Install 'cryptography' package or the Private BLE Device integration.",
                exc,
            )
        return False
    except Exception as exc:
        if _crypto_ok is not False:
            _crypto_ok = False
            _LOGGER.error(
                "IRK resolution FAILED — AES crypto error: %s. "
                "Private BLE devices will NOT be resolved until this is fixed.",
                exc,
            )
        return False


def crypto_available() -> bool:
    """Return whether the cryptography library is available for IRK resolution."""
    global _crypto_ok  # noqa: PLW0603
    if _crypto_ok is not None:
        return _crypto_ok
    try:
        from cryptography.hazmat.primitives.ciphers import (  # noqa: PLC0415,F401
            Cipher, algorithms, modes,
        )
        from cryptography.hazmat.backends import default_backend  # noqa: PLC0415,F401
        _crypto_ok = True
        return True
    except ImportError:
        _crypto_ok = False
        _LOGGER.error(
            "IRK resolution DISABLED — 'cryptography' Python package not available. "
            "Private BLE device tracking will not work."
        )
        return False


def _parse_irk(raw: Any) -> bytes | None:
    """Parse IRK from whatever format HA stored it (bytes, hex string, base64 string, irk:-prefixed base64).

    Returns the 16-byte IRK.  _address_matches_irk handles byte order
    permutations, so we return the bytes as-decoded without guessing endianness.
    """
    try:
        if isinstance(raw, (bytes, bytearray)):
            b = bytes(raw)
            if len(b) == 16:
                return b
        if isinstance(raw, str):
            s = raw.strip()
            # Strip "irk:" prefix (HA's private_ble_device stores IRKs this way)
            if s.lower().startswith("irk:"):
                s = s[4:]
            # Try hex (32 hex chars, with or without separators)
            clean = s.replace(":", "").replace("-", "").replace(" ", "")
            if len(clean) == 32:
                try:
                    b = bytes.fromhex(clean)
                    if len(b) == 16:
                        return b
                except ValueError:
                    pass
            # Try base64 — return bytes as decoded; _address_matches_irk tries
            # both byte orders so we don't need to guess endianness here.
            try:
                b = base64.b64decode(s)
                if len(b) == 16:
                    return b
            except Exception:
                _quiet_error("resolver:parse_irk_base64")
                pass
            # Some base64 strings have padding stripped
            for pad in ("=", "==", "==="):
                try:
                    b = base64.b64decode(s + pad)
                    if len(b) == 16:
                        return b
                except Exception:
                    _quiet_error("resolver:parse_irk_base64_padded")
                    pass
    except Exception:
        _quiet_error("resolver:parse_irk")
        pass
    return None

