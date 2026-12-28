"""The PadSpan Pro licence gate, and where light placement is (not) written.

`_padspan_pro_active` is the single gate for every Pro feature. Light
placement is gated on its real write path — `fabric_light_position_set` /
`fabric_light_remove`, see test_fabric_lights.py — and the per-photo `lights`
list that maps_update used to accept is gone.

The case of maps_update and the key `lights` is in tests/engine/test_ws_maps_update.py, because the command
maps_update is the engine's.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from custom_components.padspan_ha import websocket as ws
from custom_components.padspan_ha.const import DOMAIN, DATA_SETTINGS


# ---------------------------------------------------------------------------
# _padspan_pro_active
# ---------------------------------------------------------------------------


def test_padspan_pro_active_false_when_no_settings_store() -> None:
    hass = MagicMock()
    hass.data = {}
    assert ws._padspan_pro_active(hass) is False


def test_padspan_pro_active_false_when_key_blank_or_whitespace() -> None:
    hass = MagicMock()
    hass.data = {DOMAIN: {DATA_SETTINGS: SimpleNamespace(data={"forensics_license_key": "   "})}}
    assert ws._padspan_pro_active(hass) is False


def test_padspan_pro_active_true_when_key_set() -> None:
    hass = MagicMock()
    hass.data = {DOMAIN: {DATA_SETTINGS: SimpleNamespace(data={"forensics_license_key": "PSPAN-AAAA-BBBB-CCCC-DDDD"})}}
    assert ws._padspan_pro_active(hass) is True
