# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""tools/conversion/command_table.py gives each legacy websocket command its class, its side and its fate.

The cases on the rule use made-up commands. The last cases compare the
committed table with the source.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from tests.legacy_worktree import needs_legacy_worktree

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "conversion" / "command_table.py"
TABLES = ROOT / "tools" / "conversion" / "tables"


def _load():
    spec = importlib.util.spec_from_file_location("command_table", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ct = _load()


def _command(name: str, module: str = "ws_maps.py", fields: tuple = (), panel: tuple = ("views/maps.js",), admin: str = "") -> dict:
    return {"type": f"padspan_ha/{name}", "module": module, "fields": list(fields), "panel_files": list(panel), "admin": admin}


def test_the_last_deciding_word_of_a_name_gives_the_class() -> None:
    assert ct.class_of("padspan_ha/maps_list") == "read"
    assert ct.class_of("padspan_ha/maps_delete") == "act"
    assert ct.class_of("padspan_ha/telemetry_send_now") == "act"
    assert ct.class_of("padspan_ha/calibration_get_clear") == "act"
    assert ct.class_of("padspan_ha/live_snapshot") is None


def test_no_word_is_in_both_lists() -> None:
    assert ct.ACT_WORDS & ct.READ_WORDS == set()
    assert ct.ON_REQUEST_WORDS <= ct.READ_WORDS


def test_a_command_of_a_bridge_or_an_engine_module_takes_the_modules_side() -> None:
    row = ct.classify(_command("wled_get", "ws_wled.py"), "bridge", "engine", None)
    assert (row["side"], row["side_basis"]) == ("bridge", "module table")


def test_a_command_of_a_handler_file_or_a_split_module_takes_the_files_subject() -> None:
    for module_side in ("command", "split", None):
        row = ct.classify(_command("maps_list"), module_side, "engine", None)
        assert (row["side"], row["side_basis"]) == ("engine", "subject of the file")


def test_an_override_gives_the_class_the_side_and_the_fate_with_its_reason() -> None:
    row = ct.classify(_command("live_snapshot", fields=("slim",)), "split", "engine",
                      {"class": "read", "side": "bridge", "fate": "topic", "why": "each screen repeats it"})
    assert (row["class"], row["side"], row["side_basis"], row["fate"], row["why"]) == ("read", "bridge", "override", "topic", "each screen repeats it")


def test_a_read_with_no_field_becomes_a_topic_and_one_with_a_field_stays_a_command() -> None:
    assert ct.classify(_command("maps_list"), "command", "engine", None)["fate"] == "topic"
    assert ct.classify(_command("maps_get", fields=("map_id",)), "command", "engine", None)["fate"] == "command"


def test_a_read_that_runs_on_request_stays_a_command_also_with_no_field() -> None:
    assert ct.classify(_command("telemetry_preview"), "command", "bridge", None)["fate"] == "command"


def test_a_read_that_no_panel_file_calls_has_the_fate_none_and_an_act_has_no_fate() -> None:
    assert ct.classify(_command("robot_get", panel=()), "command", "bridge", None)["fate"] == "none"
    assert "fate" not in ct.classify(_command("maps_delete", panel=()), "command", "engine", None)


def test_a_row_says_never_for_a_command_that_needs_no_administrator() -> None:
    assert ct.classify(_command("maps_list"), "command", "engine", None)["admin"] == "never"
    assert ct.classify(_command("maps_delete", admin="always"), "command", "engine", None)["admin"] == "always"


def test_the_table_names_each_command_with_no_class_or_no_side_and_each_stray_override() -> None:
    extra = {"module_sides": {"ws_maps.py": "engine"}, "overrides": {"padspan_ha/gone": {"class": "read", "why": "x"}}}
    commands = [_command("maps_list"), _command("live_snapshot"), _command("wled_get", "ws_wled.py")]
    table, faults = ct.build_table(commands, {"ws_maps.py": "command", "ws_wled.py": "command"}, extra)
    assert [r["type"] for r in table["commands"]] == ["padspan_ha/live_snapshot", "padspan_ha/maps_list", "padspan_ha/wled_get"]
    assert any(f.startswith("padspan_ha/gone: an override of a command that the source does not hold") for f in faults)
    assert any(f.startswith("padspan_ha/live_snapshot: no class") for f in faults)
    assert any(f.startswith("padspan_ha/wled_get: no side") for f in faults)
    assert len(faults) == 3


def test_the_counts_sum_to_the_commands() -> None:
    extra = {"module_sides": {"ws_maps.py": "engine"}, "overrides": {}}
    table, faults = ct.build_table([_command("maps_list"), _command("maps_delete"), _command("maps_get", fields=("id",))],
                                   {"ws_maps.py": "command"}, extra)
    assert faults == []
    assert table["counts"] == {"engine read": 2, "engine act": 1, "bridge read": 0, "bridge act": 0}
    assert table["fates"] == {"topic": 1, "command": 1, "none": 0}


@pytest.fixture(scope="module")
def committed() -> dict:
    return json.loads((TABLES / "commands.json").read_text(encoding="utf-8"))


@needs_legacy_worktree
def test_the_committed_table_is_current() -> None:
    assert ct.main(["--check", str(TABLES / "commands.json")]) == 0


def test_the_committed_table_has_a_class_and_a_side_for_each_command(committed) -> None:
    rows = committed["commands"]
    assert len({r["type"] for r in rows}) == len(rows)
    assert sum(committed["counts"].values()) == len(rows)
    for row in rows:
        assert row["class"] in ("read", "act") and row["side"] in ("engine", "bridge"), row
        assert ("fate" in row) == (row["class"] == "read"), row


def test_each_override_says_why(committed) -> None:
    extra = json.loads((TABLES / "commands-extra.json").read_text(encoding="utf-8"))
    for name, change in extra["overrides"].items():
        assert change["why"].strip(), name
        assert set(change) <= {"class", "side", "fate", "why"}, name


def test_the_two_commands_with_no_screen_that_the_owner_kept_are_acts(committed) -> None:
    by_type = {r["type"]: r for r in committed["commands"]}
    for name in ("padspan_ha/lost_and_found_forget", "padspan_ha/subzone_from_piece"):
        assert by_type[name]["class"] == "act", name


def test_the_command_that_returns_the_licence_key_never_becomes_a_topic(committed) -> None:
    row = next(r for r in committed["commands"] if r["type"] == "padspan_ha/forensics_license_reveal")
    assert (row["side"], row["fate"]) == ("bridge", "command")
