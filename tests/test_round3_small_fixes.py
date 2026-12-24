# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Round 3 small fixes (2026-10-12): Traceback distance, Forensics count and
search race, scene rules, dump_devices, deleting a PadSpan device."""

from __future__ import annotations

import asyncio
import inspect
from pathlib import Path
from unittest.mock import MagicMock

from custom_components.padspan_ha.const import DATA_SETTINGS, DOMAIN

_VIEWS = Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha" / "www" / "padspan-ha" / "views"


def _run(coro):
    return asyncio.run(coro)


def test_distance_travelled_reads_the_recorded_metres():
    """Frames carry x_m/y_m; it read x/y/m, so every step fell back to the
    room centre and a day in one open-plan room showed 0 m."""
    src = (_VIEWS / "traceback.js").read_text(encoding="utf-8")
    assert "if (o.x_m != null && o.y_m != null) pos = [o.x_m, o.y_m];" in src


def _node_cases(name: str) -> dict:
    """A node harness under tests/js run on the shipped views (T0389): its cases by name."""
    import json
    import shutil
    import subprocess

    import pytest
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    res = subprocess.run([node, str(Path(__file__).parent / "js" / name), str(_VIEWS)],
                         capture_output=True, text=True, encoding="utf-8", timeout=90)
    lines = [ln for ln in res.stdout.strip().splitlines() if ln.startswith("{")]
    assert lines, res.stderr[-3000:]
    out = json.loads(lines[-1])
    return out.get("cases", out)


def test_forensics_more_count_uses_the_true_total():
    """tests/js/forensics_tables.mjs: a device with 4 sessions shipped and 12 in the window says "+8 more" in the table
    and 8 earlier sessions in the CSV. Either count from the shipped sessions alone fails."""
    got = _node_cases("forensics_tables.mjs")
    for name in ("total: the table counts every session in the window, not only those shipped",
                 "total: the CSV says how many earlier sessions it leaves out"):
        assert got.get(name, {}).get("ok") is True, (name, got.get(name))


def test_forensics_search_iterates_a_copy():
    """The query ran in the executor over the live dict the 60 s tick adds
    to and deletes from: "changed size during iteration", Search failed."""
    from custom_components.padspan_ha.forensics_store import ForensicsStore
    from custom_components.padspan_ha import ws_forensics
    assert "list(fs.addrs.items())" in inspect.getsource(ws_forensics)
    fs = ForensicsStore.__new__(ForensicsStore)
    fs.addrs = {}
    assert fs.query(0, 10, 500, [("AA", {"sessions": [[1, 5, -60, ["s1"]]], "name": ""})]) is not None


def test_a_scene_turn_off_rule_is_refused():
    """HA has no scene.turn_off: the rule saved fine and never did anything."""
    from custom_components.padspan_ha import ws_settings as WS
    from tests.test_house3d_store import _house as _h
    h = _h(on=False)
    st = h.data[DOMAIN][DATA_SETTINGS]

    async def _set(**kw):
        st.data.update(kw)
    st.async_set = _set
    conn = MagicMock()
    conn.user = MagicMock(is_admin=True)
    rules = [{"id": "a", "trigger": "arrive", "device_key": "k", "device_label": "Keys",
              "action": "turn_off", "entity_id": "scene.movie"},
             {"id": "b", "trigger": "arrive", "device_key": "k", "device_label": "Keys",
              "action": "turn_on", "entity_id": "scene.movie"}]
    _run(WS.ws_settings_set(h, conn, {"id": 1, "type": "padspan_ha/settings_set", "padspan_automations": rules}))
    assert [r["id"] for r in st.data["padspan_automations"]] == ["b"]
    assert 'ent.startsWith("scene.") && actionSel.value === "turn_off"' in (_VIEWS / "settings.js").read_text(encoding="utf-8")


def test_dump_devices_honours_notify_false_and_has_no_target():
    import custom_components.padspan_ha as pkg
    src = inspect.getsource(pkg)
    assert 'if not call.data.get("notify", True):' in src
    yaml = (Path(pkg.__file__).parent / "services.yaml").read_text(encoding="utf-8")
    block = yaml[yaml.index("dump_devices:"):yaml.index("wled_on:")]
    assert "target:" not in block


def test_a_padspan_device_can_be_deleted_from_its_page():
    """A device no labelled object uses any more can be deleted; one still in
    use, or the occupancy sensor's, is refused - its entities would not be
    created again until a restart."""
    import custom_components.padspan_ha as pkg
    coord = MagicMock()
    coord.data = {"ble:AA": {"user_label": "Keys", "padspan_id": "ps_live"}}
    hass = MagicMock()
    hass.data = {DOMAIN: {"presence_coordinator": coord}}
    dev = lambda uid: MagicMock(identifiers={(DOMAIN, uid)})
    assert asyncio.run(pkg.async_remove_config_entry_device(hass, MagicMock(), dev("ps_gone"))) is True
    assert asyncio.run(pkg.async_remove_config_entry_device(hass, MagicMock(), dev("ps_live"))) is False
    from custom_components.padspan_ha.const import DATA_SETTINGS
    from types import SimpleNamespace
    hass.data[DOMAIN][DATA_SETTINGS] = SimpleNamespace(data={"ha_entity_occupancy_enabled": True})
    assert asyncio.run(pkg.async_remove_config_entry_device(hass, MagicMock(), dev("padspan_occupancy"))) is False
    hass.data[DOMAIN][DATA_SETTINGS] = SimpleNamespace(data={"ha_entity_occupancy_enabled": False})
    assert asyncio.run(pkg.async_remove_config_entry_device(hass, MagicMock(), dev("padspan_occupancy"))) is True


def test_lost_and_found_is_fetched_again_after_a_minute():
    """Fetched once per panel lifetime, a wall tablet kept showing where the
    keys were yesterday; a failed fetch cached {} for good. Run in tests/js/objects_lost_found.mjs (T0389) with a clock
    it sets: read at the first draw, not again within a minute, again after it; a failed read keeps the last records."""
    got = _node_cases("objects_lost_found.mjs")
    assert len(got) == 4 and all(v == "ok" for v in got.values()), got


def test_insights_and_busy_times_need_no_floor_plan():
    """Traceback returned "No maps uploaded yet" before anything else, and
    Insights/Busy Times live only inside it - a rooms-only house had history
    but no way to see it. Run in tests/js/traceback_bits.mjs (T0389)."""
    cases = _traceback_bits()
    assert cases.get("no plan: Traceback says why and still offers Insights and Busy Times") == "ok", cases


def _traceback_bits() -> dict:
    """tests/js/traceback_bits.mjs: the real traceback.js drawn through tests/js/traceback_harness.mjs (T0389)."""
    import json
    import shutil
    import subprocess

    import pytest
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    res = subprocess.run([node, str(Path(__file__).parent / "js" / "traceback_bits.mjs")],
                         capture_output=True, text=True, encoding="utf-8", timeout=90)
    lines = [ln for ln in res.stdout.strip().splitlines() if ln.startswith("{")]
    assert lines, res.stderr[-3000:]
    return json.loads(lines[-1])["cases"]


def test_a_backwards_custom_range_is_swapped():
    """A custom range typed the wrong way round is swapped before Load asks for it; without the swap, it fails."""
    cases = _traceback_bits()
    for name in ("range: Playback offers a custom range with Load", "range: a range typed backwards is swapped before it loads",
                 "range: the load asks for the swapped range"):
        assert cases.get(name) == "ok", (name, cases.get(name))
