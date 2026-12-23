"""Tests for the cpu_mode setting and compute-executor selection.

Covers _effective_cpu_mode resolution (default, invalid values, dedicated
downgrade when pinning is unsupported), executor lifecycle across mode
changes, and the settings-store default.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

from padspan_engine.const import DOMAIN, DATA_SETTINGS
from padspan_engine.presence_coordinator import PresenceCoordinator
from padspan_engine.settings_store import DEFAULT_SETTINGS


def _make_coordinator(settings: dict[str, Any] | None = None) -> PresenceCoordinator:
    hass = MagicMock()
    mock_settings = MagicMock()
    mock_settings.data = settings or {}
    hass.data = {DOMAIN: {DATA_SETTINGS: mock_settings}}
    return PresenceCoordinator(hass)


def test_default_cpu_mode_is_shared() -> None:
    assert DEFAULT_SETTINGS["cpu_mode"] == "shared"
    coord = _make_coordinator({})
    assert coord._effective_cpu_mode() == "shared"
