# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""tools/conversion/ha_inputs.py lists what each engine-bound module reads from Home Assistant.

The cases on the rule use made-up source. The last case compares the committed
inventory with the source.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

from tests.legacy_worktree import needs_legacy_worktree

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "conversion" / "ha_inputs.py"
SOURCE = '''
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar, entity_registry
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
import homeassistant.components.bluetooth as bt
from .const import DOMAIN


def run(hass: HomeAssistant):
    state = hass.states.get("light.kitchen")
    other = hass.states.get("light.hall").state
    zone = hass.config.time_zone
    store = hass.data[DOMAIN]["store"]
    hass.bus.async_fire("padspan_ha_room", {})
    hass.async_create_task(store.async_save())
    return hass.something_new.call()
'''


def _load():
    spec = importlib.util.spec_from_file_location("ha_inputs", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hi = _load()


def test_a_from_import_keeps_its_module_and_its_names() -> None:
    uses = hi.read_module(SOURCE)
    assert uses["imports"]["homeassistant.core"] == ["HomeAssistant", "callback"]
    assert uses["imports"]["homeassistant.helpers.storage"] == ["Store"]


def test_a_from_import_of_a_package_takes_modules_so_each_name_joins_the_path() -> None:
    imports = hi.read_module(SOURCE)["imports"]
    assert "homeassistant.helpers.area_registry" in imports and "homeassistant.helpers.entity_registry" in imports
    assert "homeassistant.util.dt" in imports
    assert "homeassistant.helpers" not in imports and "homeassistant.util" not in imports


def test_a_plain_import_and_no_relative_import_is_counted() -> None:
    imports = hi.read_module(SOURCE)["imports"]
    assert "homeassistant.components.bluetooth" in imports
    assert not any("const" in name for name in imports)


def test_a_chain_on_hass_is_counted_once_to_its_third_name() -> None:
    hass = hi.read_module(SOURCE)["hass"]
    assert hass["hass.states.get"] == 2
    assert hass["hass.config.time_zone"] == 1
    assert hass["hass.data"] == 1
    assert hass["hass.bus.async_fire"] == 1
    assert hass["hass.async_create_task"] == 1
    assert hass["hass.something_new.call"] == 1
    assert "hass.states" not in hass and "hass.config" not in hass


def test_each_use_gets_the_group_of_the_first_rule_that_fits() -> None:
    assert hi.group_of("hass.states.get") == "states"
    assert hi.group_of("homeassistant.helpers.area_registry") == "registries"
    assert hi.group_of("hass.config.time_zone") == "config"
    assert hi.group_of("homeassistant.util.dt") == "config"
    assert hi.group_of("homeassistant.components.bluetooth") == "bluetooth"
    assert hi.group_of("homeassistant.helpers.storage") == "storage"
    assert hi.group_of("hass.bus.async_fire") == "acts"
    assert hi.group_of("homeassistant.components.websocket_api") == "acts"
    assert hi.group_of("hass.async_create_task") == "runtime"
    assert hi.group_of("hass.data") == "data"
    assert hi.group_of("homeassistant.core") == "types"
    assert hi.group_of("hass.something_new.call") == "other"


def test_a_prefix_fits_only_at_a_dot() -> None:
    assert hi.group_of("hass.statesman.get") == "other"
    assert hi.group_of("hass.state") == "runtime"


def test_the_inventory_holds_only_the_engine_bound_modules_that_use_home_assistant() -> None:
    sources = {"a.py": SOURCE, "b.py": SOURCE, "c.py": "X = 1\n", "d.py": SOURCE}
    table = hi.build_inventory(sources, {"a.py": "engine", "b.py": "bridge", "c.py": "split", "d.py": "split"})
    assert sorted(table["modules"]) == ["a.py", "d.py"]
    groups = table["modules"]["a.py"]["groups"]
    assert groups == {"acts": 1, "bluetooth": 1, "config": 2, "data": 1, "other": 1, "registries": 2, "runtime": 1, "states": 2,
                      "storage": 1, "types": 1}
    assert table["totals"] == {group: 2 * count for group, count in groups.items()}


@needs_legacy_worktree
def test_the_committed_inventory_is_current() -> None:
    assert hi.main(["--check", str(ROOT / "tools" / "conversion" / "tables" / "ha-inputs.json")]) == 0
