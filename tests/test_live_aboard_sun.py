# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard's sun switch (Projects T0389): follow the real sun (the default), or a fixed sun due south at a height.

atlas_3d_sun_follow and atlas_3d_sun_angle reach the 3D view through the attach options (views/lights_map.js).
live_aboard.js applySun reads live_aboard_house.js fixedSun while sunFollow is false, and the after-sunset look never
shows then. Settings → Live Aboard holds the switch and the height. tests/js/live_aboard_sun.mjs runs fixedSun for real.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.product_source import module_text

_ROOT = Path(__file__).resolve().parents[1]
_CC = _ROOT / "custom_components" / "padspan_ha"
_WWW = _CC / "www" / "padspan-ha"
_NODE = shutil.which("node")


def _js(p: Path) -> str:
    return p.read_text(encoding="utf-8").replace("\r\n", "\n")


@pytest.fixture(scope="module")
def harness() -> dict:
    if _NODE is None:
        pytest.skip("node is not installed")
    res = subprocess.run([_NODE, str(_ROOT / "tests" / "js" / "live_aboard_sun.mjs"), str(_WWW)],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    lines = [ln for ln in res.stdout.strip().splitlines() if ln.startswith("{")]
    assert lines, f"the harness itself failed:\n{res.stderr[-2000:]}"
    return json.loads(lines[-1])


def test_the_fixed_sun_is_due_south_at_the_height_and_clamped(harness) -> None:
    assert len(harness["cases"]) >= 8, harness["cases"]
    assert not harness["failures"], json.dumps(harness["failures"], indent=2)


def test_the_view_reads_the_fixed_sun_when_it_does_not_follow() -> None:
    la = _js(_WWW / "views" / "live_aboard.js")
    assert "sunRead = p.sunFollow === false ? HOUSE.fixedSun(p.sunAngle) : HOUSE.readSun(p.states, p.config, Date.now());" in la
    # A fixed sun never sets: the look after sunset does not show.
    assert "const nightNow = (p) => !(p && p.sunFollow === false)" in la
    lm = _js(_WWW / "views" / "lights_map.js")
    assert "sunFollow: h3.settings.atlas_3d_sun_follow !== false, sunAngle: h3.settings.atlas_3d_sun_angle," in lm


def test_settings_holds_the_switch_and_the_height() -> None:
    st = _js(_WWW / "views" / "settings.js")
    assert 'save("atlas_3d_sun_follow", want,' in st and 'save("atlas_3d_sun_angle", n,' in st
    assert "const sunOn = settings.atlas_3d_sun_follow !== false;" in st, "on by default"
    assert "aInp.disabled = sunOn;" in st, "the height counts only while the sun is fixed"
    assert 'n < 0 || n > 90' in st


def test_the_backend_keeps_the_switch_on_by_default_and_the_height_in_range() -> None:
    store = module_text("settings_store.py")
    assert '"atlas_3d_sun_follow": True,' in store and '"atlas_3d_sun_angle": 90,' in store
    ws = module_text("ws_settings.py")
    assert 'vol.Optional("atlas_3d_sun_follow"): bool,' in ws and 'vol.Optional("atlas_3d_sun_angle"): vol.Coerce(float),' in ws
    assert 'payload["atlas_3d_sun_angle"] = max(0.0, min(90.0, float(msg["atlas_3d_sun_angle"])))' in ws
