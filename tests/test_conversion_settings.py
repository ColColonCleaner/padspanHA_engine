# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""tools/conversion/settings_table.py gives each legacy settings key its owner and its kind.

The cases on the rule use made-up keys and modules. The last cases compare the
committed table with the source.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from tests.legacy_worktree import needs_legacy_worktree

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "conversion" / "settings_table.py"
TABLES = ROOT / "tools" / "conversion" / "tables"
SIDES = {"solver.py": "engine", "store.py": "split", "lights.py": "bridge", "ws_maps.py": "command", "old.py": "retire"}
PKG = "custom_components/padspan_ha/"


def _load():
    spec = importlib.util.spec_from_file_location("settings_table", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


st = _load()


def _setting(key: str, readers: list[str], has_default: bool = True, in_schema: bool = True) -> dict:
    return {"key": key, "has_default": has_default, "in_schema": in_schema, "python_files": [PKG + r for r in readers]}


def _row(key: str, readers: list[str], **kind) -> dict:
    return st.classify(_setting(key, readers, **kind), SIDES)


def test_a_key_that_only_bridge_modules_read_goes_to_the_bridge() -> None:
    row = _row("follow_on", ["lights.py"])
    assert (row["owner"], row["basis"]) == ("bridge", "bridge readers only")


def test_a_key_that_an_engine_or_a_split_module_reads_goes_to_the_engine_also_with_a_bridge_reader() -> None:
    assert _row("poll_s", ["solver.py", "lights.py"])["owner"] == "engine"
    assert _row("keep_days", ["store.py"])["basis"] == "an engine reader"


def test_a_key_that_only_a_command_file_reads_goes_to_the_engine() -> None:
    row = _row("map_zoom", ["ws_maps.py", "lights.py"])
    assert (row["owner"], row["basis"]) == ("engine", "a command file reads it")


def test_a_key_with_no_python_reader_goes_to_the_engine() -> None:
    row = _row("panel_skin", [])
    assert (row["owner"], row["basis"]) == ("engine", "no reader")


def test_the_modules_that_touch_every_key_and_the_report_modules_are_no_readers() -> None:
    row = _row("panel_skin", ["settings_store.py", "ws_settings.py", "ws_factory_reset.py", "telemetry.py", "addon_report.py", "trial_end.py"])
    assert row["readers"] == {} and row["basis"] == "no reader"


def test_a_module_that_the_rebuild_does_not_carry_is_no_owner() -> None:
    assert _row("old_flag", ["old.py"])["basis"] == "no reader"
    assert _row("old_flag", ["old.py", "lights.py"])["owner"] == "bridge"


def test_a_licence_key_goes_to_the_bridge_whoever_reads_it() -> None:
    row = _row("license_tier_override", ["solver.py"])
    assert (row["owner"], row["basis"]) == ("bridge", "licence key")
    # The licence key itself has the word in the middle of its name.
    for key in ("forensics_license_key", "forensics_license_expires", "a_licence_of_any_name"):
        row = _row(key, ["solver.py"])
        assert (row["owner"], row["basis"]) == ("bridge", "licence key"), key
    assert _row("silence_alerts", ["solver.py"])["owner"] == "engine"


def test_a_choice_has_a_default_and_the_save_command_accepts_it() -> None:
    assert _row("a", [])["kind"] == "choice"
    assert _row("a", [], has_default=True, in_schema=False)["kind"] == "state"
    assert _row("a", [], has_default=False, in_schema=True)["kind"] == "state"


def test_an_override_changes_the_owner_and_an_extra_key_gets_a_row() -> None:
    extra = {"overrides": {"follow_on": {"owner": "engine", "why": "its pair is an engine key"}},
             "extra": [{"key": "stamp_done", "owner": "engine", "kind": "state", "why": "a one-time stamp"}]}
    table = st.build_table([_setting("follow_on", ["lights.py"])], SIDES, extra)
    rows = {r["key"]: r for r in table["settings"]}
    assert rows["follow_on"]["owner"] == "engine" and rows["follow_on"]["basis"].startswith("override: ")
    assert rows["stamp_done"] == {"key": "stamp_done", "owner": "engine", "kind": "state", "basis": "extra: a one-time stamp", "readers": {}}
    assert table["counts"] == {"engine choice": 1, "engine state": 1, "bridge choice": 0, "bridge state": 0}


@pytest.fixture(scope="module")
def committed() -> dict:
    return json.loads((TABLES / "settings.json").read_text(encoding="utf-8"))


@needs_legacy_worktree
def test_the_committed_table_is_current() -> None:
    assert st.main(["--check", str(TABLES / "settings.json")]) == 0


def test_the_committed_table_holds_each_extra_key_and_no_key_twice(committed) -> None:
    keys = [r["key"] for r in committed["settings"]]
    assert len(keys) == len(set(keys))
    extra = json.loads((TABLES / "settings-extra.json").read_text(encoding="utf-8"))
    assert {e["key"] for e in extra["extra"]} <= set(keys)
    assert sum(committed["counts"].values()) == len(keys)


def test_no_licence_key_goes_to_the_engine(committed) -> None:
    names = ("license", "licence")
    assert [r["key"] for r in committed["settings"] if any(n in r["key"] for n in names) and r["owner"] != "bridge"] == []
    owners = {r["key"]: r["owner"] for r in committed["settings"]}
    # The licence key, its end, the hash that locks the usage report to it, and the hashes of the refused keys.
    for key in ("forensics_license_key", "forensics_license_expires", "report_locked_key", "license_refused_keys"):
        assert owners[key] == "bridge", key
