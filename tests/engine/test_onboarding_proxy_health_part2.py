# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""New installs and deaf proxies (0.38.165).

  1. A brand-new install starts with the iPhone setup steps on; every
     install from before keeps what it had (off by default), whatever its
     settings file looks like.
  2. A new install's time to its first room and first calibration point,
     as buckets, once, in the opt-in report; never for an older install.
  3. A proxy that suddenly hears far fewer advertisements than it usually
     does: no alarm on normal noise or an emptied room, a drop seen, and
     cleared on recovery; nothing in a healthy house's snapshot.
"""
from __future__ import annotations

import asyncio
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from padspan_engine import settings_store as ss



def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


async def _exec(fn, *a):
    return fn(*a)


def _load(loaded, storage: Path | None):
    saved: dict = {}
    store = ss.SettingsStore.__new__(ss.SettingsStore)
    if storage is not None:
        # The engine holds Home Assistant's config folder, where the legacy test gave `hass.config.path`.
        store.engine = SimpleNamespace(config_dir=storage.parent, async_add_executor_job=_exec)
    store.store = SimpleNamespace(async_load=AsyncMock(return_value=loaded),
                                  async_save=AsyncMock(side_effect=lambda d: saved.update(d)))
    data = _run(store.async_load())
    return data, saved


# ═══ 1. the iPhone guide: on for new installs only ═══════════════════════════

def test_the_default_itself_is_unchanged():
    assert ss.DEFAULT_SETTINGS["iphone_irk_guide"] is False
    assert ss.DEFAULT_SETTINGS["onboarding"] == {}


def test_a_brand_new_install_gets_the_guide_and_is_measured(tmp_path):
    storage = tmp_path / ".storage"
    storage.mkdir()
    (storage / "core.config_entries").write_text("{}")      # HA's own files are not PadSpan's
    before = time.time()
    data, saved = _load(None, storage)
    assert data["iphone_irk_guide"] is True
    assert before <= data["onboarding"]["setup_ts"] <= time.time() + 1
    assert saved["iphone_irk_guide"] is True and saved["onboarding"] == data["onboarding"]
    # The next start reads that file back: an existing install from then on.
    again, _ = _load(dict(saved), storage)
    assert again["onboarding"] == data["onboarding"] and again["iphone_irk_guide"] is True


def test_no_storage_folder_yet_is_a_new_install(tmp_path):
    data, _ = _load(None, tmp_path / ".storage")
    assert data["iphone_irk_guide"] is True


def test_an_existing_install_keeps_what_it_has(tmp_path):
    storage = tmp_path / ".storage"
    storage.mkdir()
    for loaded in ({"data_mode": "live"}, {"iphone_irk_guide": False}, {}):
        data, _ = _load(dict(loaded), storage)
        assert data["iphone_irk_guide"] is False and data["onboarding"] == {}, loaded
    data, _ = _load({"iphone_irk_guide": True}, storage)
    assert data["iphone_irk_guide"] is True and data["onboarding"] == {}


def test_a_lost_settings_file_beside_other_padspan_files_is_not_new(tmp_path):
    storage = tmp_path / ".storage"
    storage.mkdir()
    for other in ("padspan_ha.calibration", "padspan_ha.settings.corrupt.1729000000"):
        (storage / other).write_text("{}")
        data, _ = _load(None, storage)
        assert data["iphone_irk_guide"] is False and data["onboarding"] == {}, other
        (storage / other).unlink()


def test_a_file_of_a_bridge_store_alone_says_nothing_about_a_first_run(tmp_path):
    """The engine's rule, which the legacy build did not have: the bridge keeps stores of its own in .storage, and it
    can write one before the engine starts. Each name here is a store that tools/conversion/tables/stores.json gives
    to the bridge."""
    storage = tmp_path / ".storage"
    storage.mkdir()
    for other in ("padspan_ha.energy", "padspan_ha.follow_alerts"):
        (storage / other).write_text("{}")
    data, _ = _load(None, storage)
    assert data["iphone_irk_guide"] is True and data["enhanced_security"] is True
    # A store whose name starts as an engine store's name is another store: `calibration_x` is no `calibration`.
    (storage / "padspan_ha.calibration_x").write_text("{}")
    assert _load(None, storage)[0]["iphone_irk_guide"] is True
    (storage / "padspan_ha.calibration").write_text("{}")
    assert _load(None, storage)[0]["iphone_irk_guide"] is False


def test_unsure_is_not_new():
    # No engine (the older tests' harness), an engine that the bridge gave no config folder yet, or a scan that fails.
    data, _ = _load(None, None)
    assert data["iphone_irk_guide"] is False and data["onboarding"] == {}
    store = ss.SettingsStore.__new__(ss.SettingsStore)
    store.engine = SimpleNamespace(config_dir=None, async_add_executor_job=_exec)
    assert _run(store._first_run()) is False
    store.engine = SimpleNamespace(config_dir=Path("x"), async_add_executor_job=AsyncMock(side_effect=OSError("io")))
    assert _run(store._first_run()) is False
