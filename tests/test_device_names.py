# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Getting device makers right (the device detail plan's n1-n6, n13, n14).

The official lists behind every maker, what each list may be used for, the
wrong labels on Bluetooth → Advertisements, the tool that regenerates the
tables, and how much the usage report can see of all this. Merging and the
device identifiers have their own file (test_merge_guard.py).
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from custom_components.padspan_ha import ble_enrichment as BE
from custom_components.padspan_ha import device_tables as DT
from custom_components.padspan_ha.bluetooth_live import (
    _service_info_to_record,
    _service_info_to_record_from_adv,
    receiver_type,
)

_ROOT = Path(__file__).resolve().parents[1]
_INTEGRATION = next(p for p in (_ROOT / "custom_components").iterdir() if p.is_dir() and (p / "manifest.json").is_file())
_NODE = shutil.which("node")


@pytest.fixture
def maker(monkeypatch):
    """Every address in a known block, so only the rule decides."""
    monkeypatch.setattr(DT, "address_maker", lambda address: "Maker")


# ── n4: the online lookup is gone ───────────────────────────────────────────

def test_the_lookup_module_and_its_command_are_gone() -> None:
    assert not (_INTEGRATION / "vendor_lookup.py").exists()
    for rel in ("websocket.py", "www/padspan-ha/panel.js" if (_INTEGRATION / "www/padspan-ha").exists() else "websocket.py"):
        src = (_INTEGRATION / rel).read_text(encoding="utf-8")
        assert "vendor_lookup" not in src and "vendorLookup" not in src


def test_nothing_in_the_integration_names_the_services_any_more() -> None:
    hits = []
    for p in _INTEGRATION.rglob("*"):
        if not p.is_file() or p.suffix not in (".py", ".js", ".md", ".yaml"):
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        if "macvendors" in text.lower() or "maclookup" in text.lower():
            hits.append(p.name)
    assert hits == []


def test_the_public_wording_says_nothing_is_sent() -> None:
    if not (_ROOT / "site").is_dir():
        pytest.skip("the Bright tree has its own README and no site")
    readme = (_ROOT / "README.md").read_text(encoding="utf-8")
    assert "macvendors" not in readme and "maclookup" not in readme
    assert "Nothing is sent anywhere for this" in readme
    # The site's changelog keeps its history; what it claims today doesn't name them.
    lede = next(ln for ln in (_ROOT / "site" / "index.html").read_text(encoding="utf-8").splitlines() if "What leaves your house" in ln)
    assert "macvendors" not in lede and "so nothing is sent for those" in lede
    assert "macvendors" not in (_ROOT / "site" / "creators" / "index.html").read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_the_setting_is_dropped_from_an_older_file() -> None:
    from custom_components.padspan_ha.settings_store import DEFAULT_SETTINGS, RETIRED_SETTINGS, SettingsStore

    assert "vendor_lookup_enabled" in RETIRED_SETTINGS and "vendor_lookup_enabled" not in DEFAULT_SETTINGS
    store = SettingsStore.__new__(SettingsStore)

    class _Disk:
        saved = None

        async def async_load(self):
            return {"vendor_lookup_enabled": False, "room_change_delay_s": 12.0}

        async def async_save(self, data):
            type(self).saved = dict(data)

    store.store = _Disk()
    store.hass = SimpleNamespace(data={}, config=SimpleNamespace(path=lambda *a: "."),
                                 async_add_executor_job=lambda f, *a: _done(False))
    store.data = {}

    async def _first():
        return False

    store._first_run = _first
    await store.async_load()
    assert store.data["vendor_lookup_enabled"] is False and store.data["room_change_delay_s"] == 12.0
    assert _Disk.saved["vendor_lookup_enabled"] is False, "an older version read back with no key turns the lookup on"


def _done(value):
    fut = asyncio.get_event_loop().create_future()
    fut.set_result(value)
    return fut


def test_the_report_no_longer_lists_the_switch() -> None:
    from custom_components.padspan_ha import telemetry as T

    assert "vendor_lookup_enabled" not in repr({k: getattr(T, k) for k in dir(T) if k.isupper()})


# ── n6: the wrong labels ────────────────────────────────────────────────────

def test_tx_power_minus_127_means_none_on_both_paths() -> None:
    dev = SimpleNamespace(details={}, name=None)
    si = SimpleNamespace(address="AA:BB:CC:DD:EE:FF", name=None, source="s", rssi=-60, time=0, device=dev,
                         manufacturer_data={}, service_data={}, service_uuids=[], tx_power=-127, connectable=True)
    assert _service_info_to_record(si)["tx_power"] is None
    si.tx_power = -12
    assert _service_info_to_record(si)["tx_power"] == -12
    si.tx_power = None
    si.advertisement = SimpleNamespace(tx_power=-127)
    assert _service_info_to_record(si)["tx_power"] is None
    import datetime as dt
    adv = SimpleNamespace(local_name=None, manufacturer_data={}, service_data={}, service_uuids=[], tx_power=-127)
    now = dt.datetime.now(dt.timezone.utc)
    assert _service_info_to_record_from_adv("AA:BB:CC:DD:EE:FF", "s", -60, dev, adv, now)["tx_power"] is None
    adv.tx_power = -4
    assert _service_info_to_record_from_adv("AA:BB:CC:DD:EE:FF", "s", -60, dev, adv, now)["tx_power"] == -4


# Run in node: tests/js/bt_labels.mjs reads the row and the details of each.
@pytest.mark.skipif(_NODE is None, reason="node is not installed")
def test_the_advertisements_screen_in_node() -> None:
    r = _run_js("bt_labels.mjs")
    assert r["cases"] >= 12


@pytest.mark.skipif(_NODE is None, reason="node is not installed")
def test_the_objects_lists_maker_column_in_node() -> None:
    r = _run_js("maker_column.mjs")
    assert r["cases"] >= 12


def _run_js(name: str) -> dict:
    r = subprocess.run([_NODE, str(_ROOT / "tests" / "js" / name), str(_ROOT).replace("\\", "/")],
                       capture_output=True, text=True, encoding="utf-8", timeout=120)
    lines = [json.loads(ln) for ln in r.stdout.splitlines() if ln.startswith("{")]
    summary = next((ln for ln in lines if ln.get("summary")), None)
    assert summary is not None, f"no result from {name}:\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}"
    failed = [ln["case"] for ln in lines if ln.get("ok") is False]
    assert r.returncode == 0 and not failed, f"{failed}\n{r.stderr[-3000:]}"
    return summary


# ── n13: the tables and the tool ────────────────────────────────────────────

def test_the_tables_are_numbers_and_names_only() -> None:
    data = _INTEGRATION / "data"
    assert sorted(p.name for p in data.iterdir()) == ["bt_companies.tsv", "bt_members.tsv", "mac_makers.bin"]
    for fname, key in (("bt_companies.tsv", r"[0-9A-F]{4}"), ("bt_members.tsv", r"[0-9a-f]{4}")):
        for line in (data / fname).read_text(encoding="utf-8").splitlines():
            assert re.fullmatch(key + r"\t[^\t]{1,30}", line), line
    blob = b"".join((data / f).read_bytes() for f in ("bt_companies.tsv", "bt_members.tsv", "mac_makers.bin")).lower()
    for word in (b"this document", b"as is", b"license agreement", b"bluetooth sig, inc", b"organization address"):
        assert word not in blob, word


def test_the_tables_are_listed_as_third_party_data() -> None:
    notices = _ROOT / "THIRD_PARTY_NOTICES.md"
    if not notices.is_file():
        pytest.skip("the Bright tree carries no notices file")
    text = notices.read_text(encoding="utf-8")
    assert "Bluetooth SIG" in text and "IEEE" in text and "tools/build_device_tables.py" in text
    for fname in ("bt_companies.tsv", "bt_members.tsv", "mac_makers.bin"):
        assert fname in text


def test_the_release_doesnt_depend_on_the_tool_or_the_lists() -> None:
    release = _ROOT / "scripts" / "release.py"
    if not release.is_file():
        pytest.skip("the Bright tree has no release script")
    src = release.read_text(encoding="utf-8")
    assert "build_device_tables" not in src and "standards-oui" not in src and "bluetooth-SIG" not in src
    src_int = (_INTEGRATION / "device_tables.py").read_text(encoding="utf-8")
    assert "aiohttp" not in src_int and "urllib" not in src_int and "async_get_clientsession" not in src_int


@pytest.fixture
def tool():
    path = _ROOT / "tools" / "build_device_tables.py"
    if not path.is_file():
        pytest.skip("the Bright tree has no tools folder")
    sys.path.insert(0, str(path.parent))
    try:
        import build_device_tables as tool_module  # noqa: PLC0415
        yield tool_module
    finally:
        sys.path.remove(str(path.parent))


@pytest.mark.parametrize("name,short", [
    ("Apple, Inc.", "Apple"), ("Samsung Electronics Co. Ltd.", "Samsung Electronics"), ("Microsoft", "Microsoft"),
    ("Google LLC", "Google"), ("Woan Technology (Shenzhen) Co., Ltd.", "Woan Technology"),
    ("Samsung Electronics Co.,Ltd", "Samsung Electronics"), ("Rohde & Schwarz GmbH & Co. KG", "Rohde & Schwarz"),
    ("Polar Electro OY", "Polar Electro"), ("3M", "3M"), ("AS", "AS"), ("Procter & Gamble", "Procter & Gamble"),
    ("A Very Long Company Name That Keeps On Going Technology", "A Very Long Company Name"),
])
def test_a_name_loses_its_legal_form(tool, name, short) -> None:
    assert tool.short_name(name) == short


def test_a_short_or_wrong_list_stops_the_tool(tool) -> None:
    with pytest.raises(SystemExit, match="only 1 entries"):
        tool.company_table("company_identifiers:\n  - value: 0x004C\n    name: 'Apple, Inc.'\n")
    wrong = "".join(f"  - value: 0x{i:04X}\n    name: 'Company {i}'\n" for i in range(tool.MIN_COMPANIES))
    with pytest.raises(SystemExit, match="0x004C"):
        tool.company_table(wrong)
    with pytest.raises(SystemExit, match="blocks"):
        tool.mac_table({"oui.csv": "Registry,Assignment,Organization Name,Organization Address\n", "mam.csv": "", "oui36.csv": ""})


def test_the_tool_builds_what_device_tables_reads(tool, monkeypatch, tmp_path) -> None:
    """A rebuild comes out the same, drops postal addresses and non-makers, and
    reads back through device_tables."""
    monkeypatch.setattr(tool, "MIN_BLOCKS", 1)
    head = "Registry,Assignment,Organization Name,Organization Address\n"
    csvs = {
        "oui.csv": (head + 'MA-L,F01898,"Apple, Inc.",1 Infinite Loop Cupertino CA US 95014\n'
                    'MA-L,AABBCC,IEEE Registration Authority,445 Hoes Lane\nMA-L,AABBCD,Private,\n'
                    'MA-L,001122,ACME CORP,Somewhere\nMA-L,001123,"Acme Corp, Inc.",Elsewhere\n'),
        "mam.csv": head + 'MA-M,AABBCC1,"Small Maker Ltd.",2 Road\n',
        "oui36.csv": head + 'MA-S,AABBCC123,"Tiny Maker GmbH",3 Street\n',
    }
    built = tool.mac_table(csvs)
    assert built == tool.mac_table(csvs), "the same every time"
    assert b"Infinite Loop" not in built and b"Road" not in built and b"Registration" not in built
    table = DT._MacTable(built)
    addr = lambda s: int(s.replace(":", ""), 16)  # noqa: E731
    assert table.lookup(addr("F0:18:98:12:34:56")) == "Apple"
    assert table.lookup(addr("AA:BB:CC:12:34:56")) == "Tiny Maker"
    assert table.lookup(addr("AA:BB:CC:1F:FF:FF")) == "Small Maker"
    assert table.lookup(addr("AA:BB:CC:20:00:00")) is None, "the parent's row isn't a maker"
    assert table.lookup(addr("AA:BB:CD:00:00:00")) is None, "nor is Private"
    assert table.lookup(addr("00:11:22:00:00:00")) == table.lookup(addr("00:11:23:00:00:00")) == "Acme"
    assert table.lookup(addr("00:00:00:00:00:00")) is None and table.lookup(addr("FF:FF:FF:FF:FF:FF")) is None
    assert len(table) == 5


def test_the_committed_tables_load_in_a_fresh_process() -> None:
    """No Home Assistant, no network: just the files, as a release ships them."""
    code = ("import importlib.util, sys;"
            f"s = importlib.util.spec_from_file_location('dt', {str(_INTEGRATION / 'device_tables.py')!r});"
            "m = importlib.util.module_from_spec(s); sys.modules['dt'] = m; s.loader.exec_module(m);"
            "m.load_tables(); print(m.table_sizes()['mac_blocks'], m.company(76), m.service_owner('fef3'))")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    n, company, owner = r.stdout.split()
    assert int(n) >= 50000 and company == "Apple" and owner == "Google"


# ── n14: what the usage report can see ──────────────────────────────────────

@pytest.mark.parametrize("cls,kind", [
    ("ESPHomeScanner", "esphome"), ("ShellyBLEScanner", "shelly"), ("HaScanner", "ha_adapter"),
    ("HaScannerMgmt", "ha_adapter"), ("RuuviGatewayScanner", "ruuvi"), ("SomethingNew", "other"),
])
def test_a_receiver_type_comes_from_its_scanner_class(cls, kind) -> None:
    assert receiver_type(type(cls, (), {})()) == kind


def test_the_report_counts_objects_never_naming_them() -> None:
    from custom_components.padspan_ha.telemetry import _object_detail

    objs = [
        {"kind": "ble", "address": "AA:BB:CC:DD:EE:01", "name": "AA:BB:CC:DD:EE:01"},
        {"kind": "ble", "address": "AA:BB:CC:DD:EE:02", "name": "EX90", "company_name": "Volvo", "maker_source": "company_id"},
        {"kind": "ble", "address": "AA:BB:CC:DD:EE:03", "name": "AA:BB:CC:DD:EE:03", "maker_guess": "Espressif"},
        {"kind": "ibeacon", "address": "ibeacon:x", "name": "ibeacon:x", "user_label": "Keys", "company_name": "Google",
         "maker_source": "service_uuid", "device_type": "iBeacon"},
        {"kind": "ble", "address": "AA:BB:CC:DD:EE:05", "name": "AA:BB:CC:DD:EE:05", "company_name": "Apple",
         "maker_source": "address", "auto_class": "AirTag"},
        {"kind": "entity", "name": "Car", "company_name": "Nope", "maker_source": "company_id"},
        "not a dict",
    ]
    out = _object_detail(objs)
    assert out == {"total": 5, "named": 2, "maker": 4, "type": 2, "maker_company_id": 1, "maker_guess": 1,
                   "maker_service_uuid": 1, "maker_address": 1}
    text = json.dumps(out)
    for word in ("EX90", "Volvo", "Espressif", "Keys", "Google", "Apple", "AA:BB"):
        assert word not in text


def test_the_new_fields_need_no_server_deploy() -> None:
    """Nested in env and health, which telemetry.php already allows. One level
    deep, so stats.php adds them up by itself."""
    php = _ROOT / "server" / "telemetry.php"
    if not php.is_file():
        pytest.skip("the Bright tree has no server folder")
    src = php.read_text(encoding="utf-8")
    assert "'env'" in src and "'health'" in src
    from custom_components.padspan_ha.telemetry import _object_detail

    out = _object_detail([{"kind": "ble", "address": "A", "name": "A", "company_name": "X", "maker_source": "company_id"}])
    assert all(isinstance(v, int) for v in out.values())


def test_the_install_base_page_gives_the_plain_names() -> None:
    src = (_INTEGRATION / "www" / "padspan-ha" / "views" / "installbase.js")
    if not src.is_file():
        pytest.skip("renamed in the Bright tree")
    text = src.read_text(encoding="utf-8")
    for word in ("ESPHome proxy", "Home Assistant's own adapter", "Shelly", "What the receivers are",
                 "How much devices say about themselves", '"scanner_types"', '"object_detail"', '"device_ids"'):
        assert word in text, word
