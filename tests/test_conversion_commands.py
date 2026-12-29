# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""tools/conversion/command_table.py gives each legacy websocket command its class, its side and its fate.

Each case runs the rule on made-up commands. The tool's own `--check` compares
the committed table with the source, and the part command-tables of
tools/conversion/static_checks.py holds the rules of the table's rows.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "conversion" / "command_table.py"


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
