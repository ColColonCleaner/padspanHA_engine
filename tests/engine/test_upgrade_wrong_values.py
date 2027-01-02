# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""No value in a store file stops the upgrade (docs/07_UPGRADE.md, 7.4).

Each test gives about one field in ten a wrong value and runs the upgrade. The test's number chooses the fields and the
values, so a test that fails does so again.
"""

from __future__ import annotations

import copy
import random
from collections.abc import Iterator
from typing import Any

import pytest

from test_upgrade_omissions import home, result

WRONG = (None, "odd", "", -5, 0, 0.5, 1e6, -1e6, 1e30, True, False, [], {}, [None], [1, 2], {"a": None}, "x" * 900)
SHARE = 0.1


def fields(data: Any) -> Iterator[tuple[Any, Any]]:
    """Each object and each list that holds a plain value, with the value's key in it."""
    for key, value in list(data.items() if isinstance(data, dict) else enumerate(data)):
        if value and isinstance(value, (dict, list)):
            yield from fields(value)
        else:
            yield data, key


@pytest.mark.parametrize("number", range(40))
def test_a_wrong_value_stops_no_upgrade(tmp_path, number) -> None:
    chosen = random.Random(number)
    stores = copy.deepcopy(home())
    for holder, key in fields(stores):
        if chosen.random() < SHARE:
            holder[key] = copy.deepcopy(chosen.choice(WRONG))
    assert result(tmp_path / "home", stores)["upgrade_note"]
