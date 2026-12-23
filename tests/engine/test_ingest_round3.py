# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Signal-ingestion fixes, round 3 (2026-10-12)."""

from __future__ import annotations
import inspect
import types
from unittest.mock import AsyncMock, MagicMock

import pytest
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


def _rpa(irk: bytes, prand=b"\x4a\x12\x34") -> str:
    ct = Cipher(algorithms.AES(irk), modes.ECB()).encryptor()
    out = ct.update(b"\x00" * 13 + prand) + ct.finalize()
    return ":".join(f"{b:02X}" for b in prand + out[13:])


@pytest.mark.asyncio
async def test_a_reload_forgets_cached_unresolved_addresses():
    """A phone's address cached as unresolved stayed so for up to 20 minutes
    after its IRK was added, though the add reported a match."""
    from padspan_engine import private_ble_resolver as pr
    irk = bytes(range(16, 32))
    rpa = _rpa(irk)
    r = pr.PrivateBLEResolver(MagicMock())
    r._devices = []
    assert r.resolve_address(rpa) is None          # cached as unresolved
    src = inspect.getsource(pr.PrivateBLEResolver.async_load)
    # Swapped in, then the cache cleared: a resolve during the load sees the old list, never a half-built one.
    # The legacy load awaited the read of the system's Bluetooth bonds, and the swap came after that await. The
    # engine's load reads the bridge's input from memory and awaits nothing, so no resolve can run during it.
    swap = src.index("self._devices = devices")
    assert src.index("self._cache.clear()") > swap and "await " not in src
    r._cache.clear()                               # what async_load now does
    r._devices = [{"canonical_id": "irk:b", "name": "B", "irk_bytes": irk}]
    assert r.resolve_address(rpa) is not None


@pytest.mark.asyncio
async def test_a_reload_with_the_same_keys_keeps_the_cache():
    """The 5-minute reload cleared the cache every time: every address was
    AES-checked against every key again and counted as a first sighting
    again. Only a change of keys clears it."""
    from padspan_engine import private_ble_resolver as pr
    from padspan_engine.const import DOMAIN
    irk_a, irk_b = bytes(range(16)), bytes(range(16, 32))
    rpa_a, rpa_b = _rpa(irk_a), _rpa(irk_b, b"\x55\x66\x77")
    keys = [{"name": "A", "irk_hex": irk_a.hex()}]
    hass = MagicMock()
    hass.config_entries.async_entries = lambda domain: []
    hass.async_add_executor_job = AsyncMock(return_value=[])
    hass.states.async_all = lambda domain: []
    hass.data = {DOMAIN: {"settings": types.SimpleNamespace(data={"irk_devices": keys})}}
    r = pr.PrivateBLEResolver(hass)
    counted: list[str] = []
    r._count = counted.append
    await r.async_load()
    assert r.resolve_address(rpa_a)["canonical_id"] == f"irk:{irk_a.hex()}"
    assert r.resolve_address(rpa_b) is None
    assert counted == ["irk_resolved", "irk_unresolved_rpa"]

    await r.async_load()                          # same keys
    assert set(r._cache) == {rpa_a, rpa_b}
    assert r.resolve_address(rpa_a) is not None
    assert counted == ["irk_resolved", "irk_unresolved_rpa"]

    keys.append({"name": "B", "irk_hex": irk_b.hex()})
    await r.async_load()                          # B's address was cached unresolved
    assert r.resolve_address(rpa_b)["canonical_id"] == f"irk:{irk_b.hex()}"


@pytest.mark.asyncio
async def test_the_report_counts_a_cache_clear_only_when_the_keys_changed():
    """#148 from the field: irk_cache_cleared should read about 0 a day (every
    5-minute reload cleared it, ~288). Not the first load (nothing cached),
    not a reload with the same keys; once when a key is added."""
    from padspan_engine import private_ble_resolver as pr
    from padspan_engine.const import DOMAIN
    irk_a, irk_b = bytes(range(16)), bytes(range(16, 32))
    keys = [{"name": "A", "irk_hex": irk_a.hex()}]
    hass = MagicMock()
    hass.config_entries.async_entries = lambda domain: []
    hass.async_add_executor_job = AsyncMock(return_value=[])
    hass.states.async_all = lambda domain: []
    hass.data = {DOMAIN: {"settings": types.SimpleNamespace(data={"irk_devices": keys})}}
    r = pr.PrivateBLEResolver(hass)
    counted: list[str] = []
    r._count = counted.append
    await r.async_load()
    r.resolve_address(_rpa(irk_a))
    await r.async_load()                          # same keys
    assert "irk_cache_cleared" not in counted
    keys.append({"name": "B", "irk_hex": irk_b.hex()})
    await r.async_load()
    assert counted.count("irk_cache_cleared") == 1


def test_the_irk_cache_holds_a_full_snapshot_of_addresses():
    """At 4,096 a snapshot of 4,500 addresses evicted itself every build and
    every address was AES-checked against every IRK again."""
    from padspan_engine import private_ble_resolver as pr
    from padspan_engine.low_memory import SNAPSHOT_ADS
    assert pr._CACHE_MAX >= 2 * SNAPSHOT_ADS
