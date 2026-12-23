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


def test_the_store_table_has_one_row_for_each_name_of_the_source(stored, stores) -> None:
    names = [row["name"] for row in stores["stores"]]
    assert [n for n, c in Counter(names).items() if c > 1] == [], "a name has two rows"
    assert sorted(set(stored) - set(names)) == [], "the source holds a name that the table lacks"
    assert sorted(set(names) - set(stored)) == [], "the table holds a name that the source does not hold"


def test_each_row_has_an_owner_a_form_and_a_basis_from_the_tables_own_lists(stores) -> None:
    for row in stores["stores"]:
        assert row["owner"] in stores["owners"], row
        assert row["form"] in stores["forms"], row
        assert row["basis"] in ("plan", "rows", "name"), row
        assert row["holds"].strip(), row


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
