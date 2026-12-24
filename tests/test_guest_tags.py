# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Guest tags (0.38.178): a tag lent to a guest, and the stay it is lent for.
Off until chosen in Settings; with it off nothing runs and nothing is written.

The cases of the stays are in tests/engine/test_guest_tags.py, and the cases of the commands are in
tests/engine/test_ws_guests.py. This file keeps the access rule of the commands, which the bridge's handlers hold."""

from __future__ import annotations

from tests import product_source


def test_changes_are_admin_only():
    """The refusal of each command while the guest tags are off is a case of tests/engine/test_ws_guests.py, where
    the commands' bodies are."""
    src = (product_source.INTEGRATION / "ws_guests.py").read_text(encoding="utf-8")
    for name in ("ws_guest_tag_mark", "ws_guest_tag_unmark", "ws_guest_session_start", "ws_guest_session_update",
                 "ws_guest_session_end", "ws_guest_session_forget"):
        head = src.split(f"async def {name}(", 1)[0].rsplit("@websocket_api.websocket_command", 1)[1]
        assert "@websocket_api.require_admin" in head, name
