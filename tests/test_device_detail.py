# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""One name, maker and type for each device, what it is, and the limits on reading it.

Byte strings marked "house" are as heard at a real house on 2026-11-02, with key
bytes cut. See tests/js/device_lists.mjs for how the lists gather them.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from custom_components.padspan_ha import bluetooth_live as BL
from custom_components.padspan_ha import device_detail as DD
from custom_components.padspan_ha import snapshot_builder as SB
from custom_components.padspan_ha import telemetry as TM
from custom_components.padspan_ha.const import DATA_OBJECT_HISTORY, DATA_SETTINGS, DOMAIN
from custom_components.padspan_ha.ws_common import RadioDeviceIndex, radio_display
from tests.test_findmy_snapshot import _make_house

_ROOT = Path(__file__).resolve().parents[1]
_NODE = shutil.which("node")
ADDR = "4C:11:22:33:44:55"


def _hex(*body):
    return " ".join(f"0x{b:02X}" for b in body)


def _obj(**over):
    return {"key": f"ble:{ADDR}", "kind": "ble", "address": ADDR, "name": ADDR, **over}


def _name(**over):
    d = DD.describe(_obj(**over))
    return d["best_name"], d["name_source"]


# ── n7: the ladder ────────────────────────────────────────────────────────────

FULL = dict(user_label="My tag", private_ble_name="Alice's iPhone", device={"name": "HA thing", "manufacturer": "Acme"},
            name="CP27", company_name="Samsung", maker_source="company_id")


# ── n8: what it is ────────────────────────────────────────────────────────────

APPLE = {
    # house, Find My status byte in the third place
    "airtag_separated": (_hex(0x12, 0x19, 0x10, *[0x11] * 25), "AirTag"),
    "airtag_near": (_hex(0x12, 0x02, 0x14, 0x03), "AirTag"),
    "accessory": (_hex(0x12, 0x02, 0x24, 0x01), "Find My accessory"),
    "apple_device": (_hex(0x12, 0x02, 0x00, 0x01), "Apple device"),
    "airpods_case": (_hex(0x12, 0x02, 0x2E, 0x02, 0x07, 0x11, 0x06, 0x39, *[0x22] * 15), "AirPods or Beats"),
    "airpods_open": (_hex(0x07, 0x19, 0x01, 0x14, 0x20, *[0x33] * 22), "AirPods or Beats"),
    "bits_3": (_hex(0x12, 0x02, 0x34, 0x01), "AirPods or Beats"),
    "nearby_info": (_hex(0x10, 0x05, 0x03, 0x18, 1, 2, 3), "Apple device"),
    "handoff_then_nearby": (_hex(0x0C, 0x0E, 0x00, *[0x44] * 13, 0x10, 0x06, 0x45, 0x1D, 1, 2, 3, 4), "Apple device"),
    "homekit": (_hex(0x06, 0x03, 1, 2, 3), "Apple Home accessory"),
    "ibeacon": (_hex(0x02, 0x15, *[0x55] * 21), "iBeacon"),
    "airplay": (_hex(0x09, 0x06, 1, 2, 3, 4, 5, 6, 0x16, 0x01, 0x02), None),
}


SVC = "0000{}-0000-1000-8000-00805f9b34fb"


NEARBY_ACTION = bytes([0x0F, 0x11, 0xC0, 0x08, 1, 2, 3, 0xAA, 0xAA, 0xAA, 0xBB, 0xBB, 0xBB, 0xCC, 0xCC, 0xCC, 0xDD, 0xDD, 0xDD])
AIRDROP = bytes([0x05, 0x12, *[0] * 8, 0x01, 0xAA, 0xAA, 0xBB, 0xBB, 0xCC, 0xCC, 0xDD, 0xDD, 0x00])
TETHER = bytes([0x0D, 0x04, 0xAA, 0xBB, 0xCC, 0xDD])


def test_scrubbing_happens_where_adverts_arrive_and_for_apple_only():
    assert BL._manuf_hex(76, TETHER) == _hex(0x0D, 0x04, 0, 0, 0, 0)
    assert BL._manuf_hex(117, TETHER) == _hex(*TETHER)


def test_history_kept_by_an_older_version_is_scrubbed():
    cache = {"ble:X": {"kind": "ble", "address": "X", "manufacturer_data": {"76": _hex(*TETHER), "117": _hex(*TETHER)}}}
    SB._reenrich_history(cache)
    assert cache["ble:X"]["manufacturer_data"] == {"76": _hex(0x0D, 0x04, 0, 0, 0, 0), "117": _hex(*TETHER)}


def test_nothing_connects_to_a_device():
    src = (_ROOT / "custom_components" / "padspan_ha" / "device_detail.py").read_text(encoding="utf-8")
    assert not re.search(r"\b(establish_connection|BleakClient|BleakGATT|\.connect\()", src)


def test_reports_get_counts_and_no_detail():
    objs = [{"kind": "ble", "address": "AA", "name": "AA", "best_name": "Secret phone", "name_source": "broadcast",
             "what_it_is": "AirTag", "address_kind": "rotating", "how_known": "x"},
            {"kind": "ble", "address": "BB", "name": "BB", "best_name": "Apple device", "name_source": "maker", "address_kind": "fixed"}]
    out = TM._object_detail(objs)
    assert out["name_broadcast"] == 1 and out["name_maker"] == 1 and out["what"] == 1
    assert out["addr_rotating"] == 1 and out["addr_fixed"] == 1
    assert all(isinstance(v, int) for v in out.values()), "counts, never a name"


# ── n11: receiver names ───────────────────────────────────────────────────────

def _dev(name=None, by_user=None, **over):
    return SimpleNamespace(name=name, name_by_user=by_user, **over)


def test_a_receiver_has_one_name_with_no_address_tail():
    scanner = _dev("BLE-white3dprintedBOX (1C:DB:D4:74:D7:1E)")
    assert radio_display({"source": "x"}, scanner) == ("BLE-white3dprintedBOX", "ha")


def test_a_name_set_on_the_esphome_device_wins():
    scanner = _dev("TTGO BLE-Phonetracker (24:62:AB:F9:97:EE)")
    assert radio_display({"source": "x"}, scanner, _dev("Tracker TTGO BLE-Busyness")) == ("Tracker TTGO BLE-Busyness", "ha")
    assert radio_display({"source": "x"}, scanner, _dev("Tracker", "Shed")) == ("Shed", "ha_user")
    assert radio_display({"source": "x"}, _dev("S (24:62:AB:F9:97:EE)", "On scanner"), _dev("Tracker")) == ("On scanner", "ha_user")


def test_only_a_scanner_device_takes_its_via_device_s_name():
    idx = RadioDeviceIndex.__new__(RadioDeviceIndex)
    hub = _dev("Hub")
    idx._by_id = {"h": hub}
    assert idx.parent_of(_dev("S", via_device_id="h", connections={("bluetooth", "AA")})) is hub
    assert idx.parent_of(_dev("Node", via_device_id="h", connections={("mac", "AA")})) is None


def test_overview_floor_labels_use_it():
    src = (_ROOT / "custom_components/padspan_ha/www/padspan-ha/views/overview.js").read_text(encoding="utf-8")
    assert "(r.name || r.source" not in src, "floor labels read the raw scanner name"
    assert "radio.name || radio.source" not in src.replace("radio.display_name || radio.name || radio.source", "")


# ── Through the real builder ──────────────────────────────────────────────────

TAG, PC, BEACON = "D4:44:44:44:44:44", "4C:66:66:66:66:66", "48:87:2D:9D:D1:DB"


def _ad(addr, **over):
    return {"address": addr, "source": "kit", "rssi": -55.0, "age_s": 1.0, "name": addr, "manufacturer_data": {},
            "service_data": {}, "service_uuids": [], "connectable": False, **over}


@pytest.fixture
def house(monkeypatch):
    h = _make_house(monkeypatch, labels={}, followed=[])
    built = {}
    real = SB._build_live_snapshot

    async def _keep(hass):
        built["snap"] = await real(hass)
        SB.ensure_ads_enriched(hass, built["snap"])    # the build as a screen gets it (T0389 A188)
        return built["snap"]

    monkeypatch.setattr(SB, "_build_live_snapshot", _keep)
    h.settings = h.hass.data[DOMAIN][DATA_SETTINGS].data
    h.settings["apple_auto_classify"] = True
    h.built = built
    return h


async def test_the_build_gives_every_object_and_row_the_fields_and_history_none(house):
    objs, _x = await house.poll(0, [
        _ad(TAG, address_type="random", manufacturer_data={"76": APPLE["airtag_separated"][0]}),
        _ad(PC, address_type="random", manufacturer_data={"6": _hex(0x01, 0x09, 0x20)}),
        _ad(BEACON, name="EX90", address_type="public"),
    ])
    tag, pc, named = objs["ble:" + TAG], objs["ble:" + PC], objs["ble:" + BEACON]
    assert tag["what_it_is"] == "AirTag" and tag["address_kind"] == "rotating" and tag["name"] == TAG
    assert pc["what_it_is"] == "Windows PC" and pc["best_name"] == "Microsoft device" and pc["name"] == PC
    assert named["best_name"] == "EX90" and named["name_source"] == "broadcast" and named["address_kind"] == "fixed"
    # A row with an object reads the object's: 3,000 rows every 5 s shouldn't each carry it.
    rows = {a["address"]: a for a in house.built["snap"]["ble"]["advertisements"]}
    assert rows[PC]["_xref"]["key"] == "ble:" + PC and "best_name" not in rows[PC] and "how_known" not in rows[PC]
    cached = house.hass.data[DOMAIN][DATA_OBJECT_HISTORY]["ble:" + PC]
    assert not {"best_name", "what_it_is", "how_known", "address_kind"} & set(cached), "worked out fresh each build"


async def test_a_name_heard_once_stays_while_name_goes_back(house):
    await house.poll(0, [_ad(BEACON, name="EX90")])
    objs, _x = await house.poll(30, [_ad(BEACON)])
    o = objs["ble:" + BEACON]
    assert o["best_name"] == "EX90" and o["name_source"] == "broadcast", "never back down to a weaker name"
    assert o["name"] == BEACON, "the same-name merge still reads what it read"


# ── Calibration and identity stay as they are ─────────────────────────────────

def test_calibration_and_positioning_read_none_of_it():
    base = _ROOT / "custom_components" / "padspan_ha"
    for f in ("calibration_store.py", "ws_calibration.py", "presence_coordinator.py", "presence_rules.py",
              "device_registry.py", "merge_guard.py"):
        src = (base / f).read_text(encoding="utf-8")
        assert not re.search(r"best_name|what_it_is|how_known|address_kind|name_source|broadcast_name", src), f


@pytest.mark.parametrize("line", [
    'cs.deviceLabel = obj ? (obj.user_label || obj.name || value) : value;',
    'const bkLabel = obj.user_label || obj.name || obj.key;',
    'label: obj.user_label || obj.name || selKey,',
    'bs.pendingPlace = { key: obj.key, label: obj.user_label || obj.name || "", kind: obj.kind || "ble" };',
    'const bkLabel = bkObj.user_label || bkObj.name || bkKey;',
])
def test_what_calibration_saves_as_a_label_is_unchanged(line):
    src = (_ROOT / "custom_components/padspan_ha/www/padspan-ha/views/calibration.js").read_text(encoding="utf-8")
    assert line in src, "only what it shows moved; a saved label would change the store's bytes"


def test_the_purge_name_is_shown_only_and_the_purge_matches_by_the_placement():
    """Purge Data's name went to _bkName (T0389): it reaches only the confirm and
    the toast, and the points still match by the placement's own label and key.
    tests/js/beacon_tune_lists.mjs presses Erase calibration points on a drawn
    Beacon Tune card and answers the panel's dialog yes."""
    if _NODE is None:
        pytest.skip("node is not installed")
    res = subprocess.run([_NODE, str(_ROOT / "tests" / "js" / "beacon_tune_lists.mjs"), str(_ROOT).replace("\\", "/")],
                         capture_output=True, text=True, encoding="utf-8", timeout=120)
    lines = [ln for ln in res.stdout.strip().splitlines() if ln.startswith("{")]
    assert lines, res.stderr[-3000:]
    cases = json.loads(lines[-1])["cases"]
    erase = {k: v for k, v in cases.items() if "erase" in k.lower() or k.startswith(("the question", "the toast"))}
    assert len(erase) == 4 and all(v == "ok" for v in erase.values()), erase


def test_the_device_lists_in_node() -> None:
    r = subprocess.run([_NODE, str(_ROOT / "tests" / "js" / "device_lists.mjs"), str(_ROOT).replace("\\", "/")],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr + r.stdout
    assert json.loads(r.stdout.strip().splitlines()[-1])["cases"] >= 25
