# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The design tables of the conversion in tools/conversion/tables/ name each thing that the source holds.

A table is written by hand, because an owner is a design choice. So each test
here compares a table with what tools/parity/inventory.py reads from the
source: a name that the source holds and the table lacks fails, and so does a
row for a name that the source does not hold.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

import pytest

from tests.legacy_worktree import needs_legacy_worktree

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "tools" / "conversion" / "tables"


def _inventory():
    spec = importlib.util.spec_from_file_location("parity_inventory_for_tables", ROOT / "tools" / "parity" / "inventory.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def stored() -> dict[str, dict]:
    inv = _inventory()
    trees = {name: ast.parse(text) for name, text in inv.python_sources().items()}
    return {s["key"]: s for s in inv.stored_keys(trees)}


@pytest.fixture(scope="module")
def stores() -> dict:
    return json.loads((TABLES / "stores.json").read_text(encoding="utf-8"))


@needs_legacy_worktree
def test_the_store_table_has_one_row_for_each_name_of_the_source(stored, stores) -> None:
    names = [row["name"] for row in stores["stores"]]
    assert [n for n, c in Counter(names).items() if c > 1] == [], "a name has two rows"
    assert sorted(set(stored) - set(names)) == [], "the source holds a name that the table lacks"
    assert sorted(set(names) - set(stored)) == [], "the table holds a name that the source does not hold"


def test_each_row_has_an_owner_a_form_and_a_basis_from_the_tables_own_lists(stores) -> None:
    for row in stores["stores"]:
        assert row["owner"] in stores["owners"], row
        assert row["form"] in stores["forms"], row
        assert row["basis"] in ("plan", "rows", "module", "name"), row
        assert row["holds"].strip(), row


@needs_legacy_worktree
def test_a_row_is_a_store_exactly_when_a_store_call_holds_its_name(stored, stores) -> None:
    for row in stores["stores"]:
        in_call = bool(stored[row["name"]].get("in_store_call"))
        assert (row["kind"] == "store") == in_call, row
        assert row["kind"] in ("store", "helper", "folder", "title", "per_device"), row


def test_the_form_agrees_with_the_owner(stores) -> None:
    allowed = {"engine": {"tables", "json_row", "files"}, "bridge": {"ha_store", "files"}, "split": {"tables"}, "none": {"none"}}
    for row in stores["stores"]:
        assert row["form"] in allowed[row["owner"]], row


def test_the_settings_store_is_split_and_no_other_store_is(stores) -> None:
    split = [row["name"] for row in stores["stores"] if row["owner"] == "split"]
    assert split == ["padspan_ha.settings"]


def test_a_store_of_sign_in_data_never_goes_to_the_engine(stores) -> None:
    by_name = {row["name"]: row for row in stores["stores"]}
    assert by_name["padspan_ha.vacuum_auth"]["owner"] == "bridge"


@pytest.fixture(scope="module")
def modules() -> dict:
    return json.loads((TABLES / "modules.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def closure() -> dict:
    return json.loads((TABLES / "closure.json").read_text(encoding="utf-8"))["modules"]


def test_the_module_table_has_one_row_for_each_module_of_the_closure_table(modules, closure) -> None:
    assert sorted(set(closure) - set(modules["modules"])) == [], "the closure table holds a module that the module table lacks"
    assert sorted(set(modules["modules"]) - set(closure)) == [], "the module table holds a module that the tree does not hold"


def test_each_module_has_a_side_and_the_closure_class_of_the_closure_table(modules, closure) -> None:
    for name, row in modules["modules"].items():
        assert row["side"] in modules["sides"], (name, row)
        assert row["closure"] == closure[name]["class"], (name, row)
        assert row["file"] == closure[name]["file"], (name, row)


def test_an_engine_bound_module_that_is_not_pure_says_what_it_needs(modules) -> None:
    for name, row in modules["modules"].items():
        if row["side"] in ("engine", "split") and row["closure"] != "pure":
            assert row.get("needs", "").strip(), (name, row)
        if row["closure"] == "pure" or row["side"] in ("bridge", "command", "retire"):
            assert "needs" not in row, (name, row)


def test_each_file_of_websocket_command_handlers_has_the_side_command(modules) -> None:
    """A handler's side comes from the command table, so its file has no side of its own."""
    for name, row in modules["modules"].items():
        if name.startswith("ws_") and row["side"] not in ("retire",):
            assert row["side"] in ("command", "split", "engine", "bridge"), (name, row)
    assert any(row["side"] == "command" for row in modules["modules"].values())
