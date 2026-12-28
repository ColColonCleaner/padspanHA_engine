# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The link of each robot vacuum to a map of the house, as the bridge sends it in the input `robots`.

The robot vacuums' stores are the bridge's (robot_fleet.py and vacuum_import.py stay in the integration's folder). A
rule of the engine reads only each robot's link: which map is the robot's own, and which map of the robot it was lined
up from (scan_correct.py, `_robovac_maps` and `map_ident`). The bridge sends the links in the input `robots`
(contract/messages.py, ROBOT_KEYS and ROBOT_LINK_KEYS), and this module keeps them.

`loaded(engine)` has the name and the answer of the legacy `robot_fleet.loaded(hass)`: one object for each robot, the
first robot first and then in the order in which a person added them, each with the attribute `data` that holds
`{"link": ...}`. So a moved line that reads `RF.loaded(...)` keeps its form. With no input yet it gives an empty list.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from .const import DOMAIN
from .contract import messages

# The object table's key of the last input `robots`, in its checked form.
ROBOTS = "_robots"


def _link(value: Any) -> dict[str, Any] | None:
    """A link with the keys of ROBOT_LINK_KEYS alone, or None for a link that is no object."""
    if not isinstance(value, dict):
        return None
    return {key: value[key] for key in messages.ROBOT_LINK_KEYS if key in value}


def take_input(engine: Any, data: Any) -> None:
    """An input message of the kind `robots`: the link of each robot vacuum, in the bridge's order. The engine keeps
    each item that is an object, with its `id` as text and its link. Each other key of an item and of a link is
    dropped, and a link that is no object is None."""
    values = data if isinstance(data, dict) else {}
    items = values.get("robots") if isinstance(values.get("robots"), list) else []
    engine.data.setdefault(DOMAIN, {})[ROBOTS] = [{"id": "" if item.get("id") is None else str(item["id"]), "link": _link(item.get("link"))}
                                                  for item in items if isinstance(item, dict)]


def loaded(engine: Any) -> list[SimpleNamespace]:
    """Each robot of the last input `robots`, in its order, as an object with the attribute `data` that holds its
    link. An empty list with no input yet."""
    return [SimpleNamespace(data={"link": item["link"]}) for item in engine.data.get(DOMAIN, {}).get(ROBOTS) or []]
