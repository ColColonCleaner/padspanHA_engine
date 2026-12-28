# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A new install opens on its own house, not the demo one.

  1. A brand-new install is marked to switch (onboarding["live_first"]
     "pending") and starts in Sample until Home Assistant reports a
     Bluetooth scanner; every install from before keeps its mode.
  2. The first live snapshot that lists a scanner turns it to Live, once.
  3. Someone who picks a mode themselves first is never overridden.

The cases of 3, through the settings command, are in tests/engine/test_ws_settings_set_rules.py.
"""
from __future__ import annotations

from types import SimpleNamespace

from custom_components.padspan_ha.build_info import EDITION
from custom_components.padspan_ha.const import DATA_SETTINGS, DOMAIN
from custom_components.padspan_ha.settings_store import DEFAULT_SETTINGS
from tests.test_onboarding_proxy_health import _load


def _house(ob, mode="sample"):
    st = SimpleNamespace(data={"onboarding": ob, "data_mode": mode, "followed_addrs": []})

    async def _set(**kw):
        st.data.update(kw)
    st.async_set = _set
    tasks = []
    h = SimpleNamespace(data={DOMAIN: {DATA_SETTINGS: st, "calibration": SimpleNamespace(data={"points": []})}},
                        async_create_task=lambda c: tasks.append(c))
    return h, st, tasks


def test_a_brand_new_install_is_marked_and_starts_in_sample(tmp_path):
    storage = tmp_path / ".storage"
    storage.mkdir()
    data, saved = _load(None, storage)
    assert data["data_mode"] == "sample"
    if EDITION == "bright":        # the Atlas alone: never marked (test_bright_is_never_marked)
        assert "live_first" not in data["onboarding"]
        return
    assert data["onboarding"]["live_first"] == "pending"
    assert saved["onboarding"]["live_first"] == "pending"


def test_an_existing_install_is_never_marked(tmp_path):
    storage = tmp_path / ".storage"
    storage.mkdir()
    for loaded in ({"data_mode": "sample"}, {"data_mode": "live"}, {}):
        data, _ = _load(dict(loaded), storage)
        assert "live_first" not in data["onboarding"], loaded
        assert data["data_mode"] == loaded.get("data_mode", "sample")


# ═══ 4. after review ═════════════════════════════════════════════════════════

def test_bright_is_never_marked(tmp_path, monkeypatch):
    from custom_components.padspan_ha import settings_store as ss
    monkeypatch.setattr(ss, "EDITION", "bright")
    storage = tmp_path / ".storage"
    storage.mkdir()
    data, _ = _load(None, storage)
    assert "live_first" not in data["onboarding"] and data["data_mode"] == "sample"


def test_restore_and_bright_import_apply_it():
    from pathlib import Path
    cc = Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha"
    assert "data.update(live_first_kept(store_obj.data or {}, data))" in (cc / "ws_backup.py").read_text(encoding="utf-8")
    assert "data.update(live_first_kept(live_settings, data, from_bright=True))" in (cc / "bright_import.py").read_text(encoding="utf-8")
