
from __future__ import annotations
from unittest.mock import AsyncMock, MagicMock

from padspan_engine import ws_common as C


def test_a_house_with_no_settings_yet_is_off():
    assert C.enhanced_security_on(MagicMock()) is False
