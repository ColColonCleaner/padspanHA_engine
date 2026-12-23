# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""tools/conversion/closure.py gives each module of the integration its class for the move into the engine.

Each case builds a small package in a temporary folder, so no case depends on
what the integration holds today. One case at the end checks the committed
table against the tree.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from tests.legacy_worktree import needs_legacy_worktree

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "conversion" / "closure.py"
TABLE = ROOT / "tools" / "conversion" / "tables" / "closure.json"

FILES = {
    "__init__.py": "from homeassistant.core import HomeAssistant\nNAME = 1\n",
    "const.py": "X = 1\n",
    "geom.py": "import json\nimport numpy as np\nfrom .const import X\n",
    "store.py": "from homeassistant.helpers.storage import Store\n",
    "uses_store.py": "from .store import Store\n",
    "typed.py": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from homeassistant.core import HomeAssistant\nfrom .const import X\n",
    "uses_typed.py": "from .typed import X\n",
    "takes.py": "def run(hass, x):\n    return x\n",
    "reads.py": "def run(ctx):\n    hass = ctx.hass\n    return hass.data\n",
    "inner.py": "def f():\n    from homeassistant.util import dt\n    return dt\n",
    "from_init.py": "from . import NAME\n",
    "from_mod.py": "from . import const\n",
    "sub/__init__.py": "",
    "sub/leaf.py": "from ..const import X\n",
    "sub/up.py": "from .. import store\n",
    "sub/side.py": "from . import leaf\n",
    "www/skipped.py": "from homeassistant.core import HomeAssistant\n",
    "engine/run_padspan_engine.py": "import sys\n",
    "engine/padspan_engine/__init__.py": "",
}


def _load():
    spec = importlib.util.spec_from_file_location("closure", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def table(tmp_path):
    package = tmp_path / "custom_components" / "pkg"
    for name, text in FILES.items():
        path = package / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return _load().closure_table(package)


def _class(table, name: str) -> str:
    return table["modules"][name]["class"]


def test_a_module_with_no_home_assistant_import_is_pure(table) -> None:
    assert _class(table, "const") == "pure"
    assert _class(table, "geom") == "pure"
    assert _class(table, "from_mod") == "pure"


def test_a_pure_module_lists_its_third_party_imports_and_no_standard_library(table) -> None:
    assert table["modules"]["geom"]["third_party"] == ["numpy"]


def test_a_direct_home_assistant_import_binds_a_module_and_the_table_names_it(table) -> None:
    assert _class(table, "store") == "bound"
    assert table["modules"]["store"]["why"] == "store -> homeassistant.helpers.storage"


def test_an_import_inside_a_function_binds_a_module(table) -> None:
    assert _class(table, "inner") == "bound"


def test_an_import_of_a_bound_module_binds_the_importer_and_the_table_gives_the_chain(table) -> None:
    assert _class(table, "uses_store") == "bound"
    assert table["modules"]["uses_store"]["why"] == "uses_store -> store -> homeassistant.helpers.storage"


def test_a_name_from_the_package_runs_the_packages_own_file(table) -> None:
    assert _class(table, "from_init") == "bound"
    assert table["modules"]["from_init"]["why"] == "from_init -> __init__ -> homeassistant.core"


def test_a_module_from_the_package_does_not_run_through_the_packages_own_file(table) -> None:
    assert table["modules"]["from_mod"]["why"] == ""


def test_an_import_under_type_checking_alone_is_type_only_and_reaches_the_importer(table) -> None:
    assert _class(table, "typed") == "type_only"
    assert _class(table, "uses_typed") == "type_only"
    assert table["modules"]["uses_typed"]["why"] == "uses_typed -> typed -> homeassistant.core"


def test_a_hass_parameter_or_a_read_of_hass_data_is_a_hass_object(table) -> None:
    assert _class(table, "takes") == "hass_object"
    assert "run() takes hass" in table["modules"]["takes"]["why"]
    assert _class(table, "reads") == "hass_object"
    assert "hass.data" in table["modules"]["reads"]["why"]


def test_two_dots_reach_the_parent_package(table) -> None:
    assert _class(table, "sub.leaf") == "pure"
    assert _class(table, "sub.up") == "bound"
    assert table["modules"]["sub.up"]["why"] == "sub.up -> store -> homeassistant.helpers.storage"
    assert _class(table, "sub.side") == "pure"


def test_the_panels_folder_is_no_part_of_the_table(table) -> None:
    assert not any(name.startswith("www") for name in table["modules"])


def test_the_new_engine_package_is_no_part_of_the_table(table) -> None:
    assert not any(name.startswith("engine") for name in table["modules"])


def test_the_counts_equal_the_classes_and_each_module_names_its_file(table) -> None:
    counts = table["counts"]
    assert sum(counts.values()) == len(table["modules"])
    assert counts == {"pure": 6, "hass_object": 2, "type_only": 2, "bound": 6}
    assert table["modules"]["sub.leaf"]["file"] == "custom_components/pkg/sub/leaf.py"


def test_check_passes_on_a_current_file_and_fails_on_a_stale_one(tmp_path, capsys) -> None:
    closure = _load()
    package = tmp_path / "custom_components" / "pkg"
    package.mkdir(parents=True)
    (package / "const.py").write_text("X = 1\n", encoding="utf-8")
    out = tmp_path / "closure.json"
    assert closure.main(["--out", str(out)], package=package) == 0
    assert closure.main(["--check", str(out)], package=package) == 0
    (package / "more.py").write_text("Y = 2\n", encoding="utf-8")
    assert closure.main(["--check", str(out)], package=package) == 1
    assert "out of date" in capsys.readouterr().out


@needs_legacy_worktree
def test_the_committed_table_is_current() -> None:
    assert _load().main(["--check", str(TABLE)]) == 0
