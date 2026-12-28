# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard's heights onto the placement records.

house3d_heights.async_move_heights, on the owner's word (2026-10-05: "same
information store"): a height Live Aboard's file holds for a placed device
whose record has none decided is copied onto the record (a record that has a
height, or Default chosen, keeps it), one fabric write, read back from disk,
after a safety backup the first time. Live Aboard's file is never stripped:
an older PadSpan (rolled back to) still reads its heights there. A device
with no record keeps its height in the file. Idempotent, logged, safe across
a restart, and nothing at all while Live Aboard is off.

The module is in the engine package, and its cases are in tests/engine/test_house3d_heights.py and
tests/engine/test_house3d_heights_engine.py. This file keeps the two cases of the copy's callers: the engine's
process, which runs the copy once after the engine's start, and the settings command, which is the bridge's.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from tests.product_source import module_text


def test_it_runs_at_start_and_when_live_aboard_is_turned_on():
    # The legacy setup ran the copy in its background start, before the live feeds. The engine's process runs it
    # once after the engine's start, as the second step of the start's work that asks the bridge for a backup.
    start = module_text("start.py")
    assert "return await async_move_heights(engine)" in start
    assert start.index('"strip_ignored": await strip_ignored(engine)') < start.index('"move_heights": await move_heights(engine)')
    assert "create_task(start.after_start(self.engine)" in module_text("process.py")
    assert "async_move_heights" not in module_text("__init__.py")
    st = module_text("ws_settings.py")
    hook = st[st.index("await st.async_set(**payload)"):][:500]
    assert 'msg.get("atlas_3d_enabled") is True' in hook
    assert "engine.async_create_task(async_move_heights(engine))" in hook


def test_a_settings_save_turning_live_aboard_on_starts_the_move(monkeypatch):
    """The settings hook schedules the move; the move itself decides (off,
    below Pro, no file: nothing)."""
    from custom_components.padspan_ha import ws_settings as WS
    from custom_components.padspan_ha.const import DATA_SETTINGS, DOMAIN
    from tests.test_house3d_store import _house as _h
    from tests.test_house3d_store import _run
    h = _h(on=False)
    started = []
    h.async_create_task = lambda coro: (started.append(coro.cr_code.co_name), coro.close())
    st = h.data[DOMAIN][DATA_SETTINGS]

    async def _set(**kw):
        st.data.update(kw)
    st.async_set = _set
    conn = MagicMock()
    conn.user = MagicMock(is_admin=True)
    _run(WS.ws_settings_set(h, conn, {"id": 1, "type": "padspan_ha/settings_set", "atlas_3d_enabled": True}))
    assert "async_move_heights" in started
    started.clear()
    _run(WS.ws_settings_set(h, conn, {"id": 2, "type": "padspan_ha/settings_set", "atlas_3d_enabled": False}))
    assert "async_move_heights" not in started
