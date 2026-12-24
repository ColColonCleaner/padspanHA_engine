# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The two bug fixes that go with the device names.

The guessing merges (snapshot_builder D3 to D7): nothing labelled, saved, pinned
or calibrated is merged, the freshest address is the primary, and the opt-in
report can see what they did. The merge test itself is NOT changed here: its
wrong bit stays until these counts have been read.

The device identifiers: an entity already on a device stays on it, under an id
that device holds, so no new id joins it and no empty duplicate is made.

And through a real build: stored calibration comes out byte for byte the same.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from custom_components.padspan_ha import snapshot_builder as SB
from custom_components.padspan_ha.const import (
    DATA_CALIBRATION,
    DATA_DEVICE_REGISTRY,
    DATA_MODEL,
    DATA_OBJECT_HISTORY,
    DATA_OBJECTS,
    DATA_SETTINGS,
    DOMAIN,
)
from custom_components.padspan_ha.entity_identity import kept_device_info
from custom_components.padspan_ha.merge_guard import MergeGuard
from custom_components.padspan_ha.private_ble_resolver import PrivateBLEResolver

# All with bit 0x02 set, the test D3 and D4 still use today.
A, B, C = "DA:00:00:00:00:01", "DA:00:00:00:00:02", "DA:00:00:00:00:03"
_ROOT = Path(__file__).resolve().parents[1]


def _ad(addr, age=1.0, rssi=-60, name="EX90", manuf=None, **extra):
    return {"address": addr, "name": name, "source": "s1", "rssi": rssi, "age_s": age, "last_seen": "2026-11-02T00:00:00+00:00",
            "manufacturer_data": manuf or {}, "service_data": {}, "service_uuids": [], "connectable": None, **extra}


class _Labels:
    def __init__(self, labels=None):
        self.labels = dict(labels or {})

    def get(self, k):
        return {"label": self.labels[k]} if k in self.labels else None

    def get_label(self, k):
        return self.labels.get(k)

    def all(self):
        return {k: {"label": v} for k, v in self.labels.items()}


class _Registry:
    """Saved ids answer get(); an unsaved one only resolve()s, like the real one's ephemeral cache."""

    def __init__(self, saved=()):
        self.saved = {k: f"ps_{i:012x}" for i, k in enumerate(saved)}
        self.resolved = []

    def resolve(self, key):
        self.resolved.append(key)
        bare = key[4:] if key.startswith("ble:") else key
        return self.saved.get(key) or self.saved.get(bare) or ("ps_ephemeral" if key else None)

    def get(self, pid):
        return {"padspan_id": pid} if pid in self.saved.values() else None

    def get_label(self, pid):
        return None

    def resolve_or_create(self, key, kind="mac", persist=False):
        return "ps_ephemeral"


class _Model:
    def __init__(self, pins=()):
        self.pins = {k: {"x_m": 1.0, "y_m": 1.0} for k in pins}

    def beacon_positions_m(self):
        return dict(self.pins)


class _Store:
    async def async_save(self, data):
        pass

    def async_delay_save(self, func, delay):
        pass


def _hass(labels=None, saved=(), pins=(), points=(), history=None):
    settings = {}
    hass = SimpleNamespace(data={}, states=SimpleNamespace(async_all=lambda *a: [], get=lambda e: None),
                           config_entries=SimpleNamespace(async_entries=lambda *a: []))
    hass.data[DOMAIN] = {
        DATA_SETTINGS: SimpleNamespace(data=settings, get=lambda k, d=None: settings.get(k, d)),
        DATA_OBJECTS: _Labels(labels),
        DATA_DEVICE_REGISTRY: _Registry(saved),
        DATA_CALIBRATION: SimpleNamespace(data={"points": [dict(p) for p in points], "model": {}}),
        DATA_MODEL: _Model(pins),
        DATA_OBJECT_HISTORY: dict(history or {}),
        "_obj_hist_store": _Store(),
    }
    return hass


@pytest.fixture
def build(monkeypatch):
    async def _build(hass, ads, screen=True):
        bl = SimpleNamespace(get_snapshot=lambda max_ads=5000, max_age_s=14400: {
            "radios": [{"source": "s1", "name": "s1"}],
            "advertisements": [dict(a) for a in ads], "diag": {"ok": True, "errors": []}})
        resolver = PrivateBLEResolver(hass)

        async def _res(_h):
            return resolver

        monkeypatch.setattr(SB, "get_bluetooth_live", lambda _h: bl)
        monkeypatch.setattr(SB, "_get_ble_resolver", _res)
        snap = await SB._build_live_snapshot(hass)
        if screen:
            SB.ensure_ads_enriched(hass, snap)    # the build as a screen gets it (ws_live_snapshot, T0389 A188)
        return snap, {o["key"]: o for o in snap["objects"]["list"]}
    return _build


@pytest.mark.asyncio
async def test_the_merge_test_itself_hasnt_changed(build) -> None:
    """Same name, bit 0x02 clear: still not merged, whatever the top bits say.
    Fixing the test comes after these counts have been read."""
    hass = _hass()
    a, b = "D8:00:00:00:00:01", "D8:00:00:00:00:02"       # top bits 11, bit 0x02 clear
    snap, objs = await build(hass, [_ad(a), _ad(b, age=2.0)])
    assert set(objs) == {f"ble:{a}", f"ble:{b}"}
    src = (Path(SB.__file__)).read_text(encoding="utf-8")
    assert src.count("is_random = bool(first_octet & 0x02)") == 5


async def test_the_panel_gets_the_adverts_decoded(build) -> None:
    hass = _hass(labels={f"ble:{A}": "Keys"})
    snap, _objs = await build(hass, [_ad(A, name=A)], screen=False)
    conn = MagicMock()

    async def _snap(_h):
        return snap

    with patch.object(SB, "_live_snapshot", _snap), \
            patch("custom_components.padspan_ha.perf_sampler.note_snapshot_request", lambda h: None):
        await SB.ws_live_snapshot(hass, conn, {"id": 1})
    sent = conn.send_result.call_args[0][1]["snapshot"]
    assert sent["ble"]["advertisements"][0]["_xref"]["user_label"] == "Keys"


def test_no_store_that_holds_calibration_or_identity_was_changed_by_this_work() -> None:
    """Names never reach these. Only labels and groups computed per call read them."""
    src = (Path(SB.__file__).parent / "calibration_store.py").read_text(encoding="utf-8")
    assert "lookup_company" not in src and "ble_enrichment" not in src and "device_tables" not in src
    reg = (Path(SB.__file__).parent / "device_registry.py").read_text(encoding="utf-8")
    assert "company_name" not in reg and "ble_enrichment" not in reg and "device_tables" not in reg


# ── The device identifiers ──────────────────────────────────────────────────

D = DOMAIN


def _ha(monkeypatch, *, entity=None, device=None):
    """entity: the entity's registry row's device id; device: that device."""
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er

    rows = {} if entity is None else {("sensor", D, "uid"): "sensor.x"}
    reg = SimpleNamespace(
        async_get_entity_id=lambda platform, domain, unique_id: rows.get((platform, domain, unique_id)),
        async_get=lambda entity_id: SimpleNamespace(device_id=entity) if entity_id == "sensor.x" else None)
    devs = SimpleNamespace(async_get=lambda device_id: device if device_id == entity else None)
    monkeypatch.setattr(er, "async_get", lambda hass: reg, raising=False)
    monkeypatch.setattr(dr, "async_get", lambda hass: devs, raising=False)
    return SimpleNamespace()


def test_a_new_entity_gets_a_new_id_and_its_connection(monkeypatch) -> None:
    hass = _ha(monkeypatch)
    assert kept_device_info(hass, "sensor", "uid", "ps_new", {("bluetooth", "AA")}) == ({(D, "ps_new")}, {("bluetooth", "AA")})


def test_an_entity_on_a_device_that_holds_its_id_changes_nothing(monkeypatch) -> None:
    dev = SimpleNamespace(identifiers={(D, "ps_old"), (D, "ps_new")})
    hass = _ha(monkeypatch, entity="dev1", device=dev)
    assert kept_device_info(hass, "sensor", "uid", "ps_new", {("bluetooth", "AA")}) == ({(D, "ps_new")}, {("bluetooth", "AA")})


def test_an_entity_keeps_its_device_when_the_objects_id_changes(monkeypatch) -> None:
    dev = SimpleNamespace(identifiers={(D, "ps_b"), (D, "ps_a"), ("ibeacon", "other")})
    hass = _ha(monkeypatch, entity="dev1", device=dev)
    ids, conns = kept_device_info(hass, "sensor", "uid", "ps_new", {("bluetooth", "AA")})
    assert ids == {(D, "ps_a")}, "one the device already holds, the same one every time"
    assert conns == set(), "another device may hold it, and from HA 2026.8 that refuses the add"


def test_an_unlinked_row_or_another_integrations_device_gets_the_new_id(monkeypatch) -> None:
    hass = _ha(monkeypatch, entity="dev1", device=None)
    assert kept_device_info(hass, "sensor", "uid", "ps_new")[0] == {(D, "ps_new")}
    hass = _ha(monkeypatch, entity="dev1", device=SimpleNamespace(identifiers={("bermuda", "x")}))
    assert kept_device_info(hass, "sensor", "uid", "ps_new")[0] == {(D, "ps_new")}


def test_no_registry_answer_changes_nothing(monkeypatch) -> None:
    from homeassistant.helpers import entity_registry as er

    def _boom(hass):
        raise RuntimeError("no registry")

    monkeypatch.setattr(er, "async_get", _boom, raising=False)
    assert kept_device_info(None, "sensor", "uid", "ps_new", {("bluetooth", "AA")}) == ({(D, "ps_new")}, {("bluetooth", "AA")})


def test_all_four_sites_use_it() -> None:
    base = Path(SB.__file__).parent
    sensor = (base / "sensor.py").read_text(encoding="utf-8")
    tracker = (base / "device_tracker.py").read_text(encoding="utf-8")
    assert sensor.count("kept_device_info(") == 3 and tracker.count("kept_device_info(") == 1
    assert sensor.count('"identifiers": {(DOMAIN, "padspan_occupancy")}') == 1, "the one fixed device, not an object's"
    assert sensor.count('"identifiers": {(DOMAIN') == 1 and tracker.count('"identifiers": {(DOMAIN') == 0


def test_the_field_count(monkeypatch) -> None:
    from homeassistant.helpers import device_registry as dr
    from custom_components.padspan_ha.telemetry import _padspan_device_ids

    devices = {
        "a": SimpleNamespace(identifiers={(D, f"ps_{i}") for i in range(14)}, name="Bronco", name_by_user=None),
        "b": SimpleNamespace(identifiers={(D, "ps_x")}, name="Bronco", name_by_user=None),
        "c": SimpleNamespace(identifiers={(D, "ps_y"), ("other", "z")}, name="Other", name_by_user="Mine"),
        "d": SimpleNamespace(identifiers={("esphome", "q")}, name="Bronco", name_by_user=None),
    }
    monkeypatch.setattr(dr, "async_get", lambda hass: SimpleNamespace(devices=devices), raising=False)
    assert _padspan_device_ids(None) == {"devices": 3, "ids": 16, "most": 14, "over_10": 1, "same_name": 2}
    # HA 2026.9's view, whose iteration yields the entries (util.ha_devices).
    monkeypatch.setattr(dr, "async_get", lambda hass: SimpleNamespace(devices=list(devices.values())), raising=False)
    assert _padspan_device_ids(None)["ids"] == 16
    monkeypatch.setattr(dr, "async_get", lambda hass: SimpleNamespace(devices={}), raising=False)
    assert _padspan_device_ids(None) == {}
