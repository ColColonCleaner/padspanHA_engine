# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""tools/conversion/store_shape.py prints the structure of a store file and none of its values.

Every address, name and room in these cases is made up.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "conversion" / "store_shape.py"
STORE = {
    "version": 3,
    "key": "padspan_ha.sample",
    "data": {
        "points": [
            {"x_m": 1.5, "label": "Desk", "readings": [{"source": "AA:BB:CC:5A:5A:01", "rssi": -60}]},
            {"x_m": 2, "label": None, "readings": []},
        ],
        "devices": {f"AA:BB:CC:5A:5A:{n:02d}": {"label": f"Tag {n}", "seen": n} for n in range(6)},
        "limits": {"min": 1, "max": 9},
    },
}


def _load():
    spec = importlib.util.spec_from_file_location("store_shape", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ss = _load()


def test_each_path_has_its_types_and_its_count() -> None:
    lines = ss.shape_lines(STORE)
    assert "version: int (1)" in lines
    assert "data.points: list (1)" in lines
    assert "data.points[]: object (2)" in lines
    assert "data.points[].x_m: float, int (2)" in lines
    assert "data.points[].label: null, str (2)" in lines
    assert "data.points[].readings[].rssi: int (1)" in lines
    assert "(root): object (1)" in lines


def test_an_object_whose_keys_are_data_shows_as_one_placeholder() -> None:
    lines = ss.shape_lines(STORE)
    assert "data.devices.{}: object (6)" in lines
    assert "data.devices.{}.label: str (6)" in lines
    assert not any("AA:BB" in line for line in lines)


def test_a_small_object_of_the_code_keeps_its_keys() -> None:
    lines = ss.shape_lines(STORE)
    assert "data.limits.min: int (1)" in lines and "data.limits.max: int (1)" in lines


def test_no_value_reaches_the_output() -> None:
    text = "\n".join(ss.shape_lines(STORE))
    for value in ("Desk", "Tag 1", "-60", "padspan_ha.sample", "1.5"):
        assert value not in text


def test_keys_are_data_by_a_common_shape_or_by_the_look_of_the_keys() -> None:
    same_shape = {f"room_{chr(97 + n)}": {"floor": n, "name": "x"} for n in range(5)}
    assert ss.keys_are_data(same_shape)
    by_look = {f"sensor {n}": n for n in range(5)}
    assert ss.keys_are_data(by_look)
    code_names = {"alpha": 1, "beta": 2, "gamma": 3, "delta": 4, "epsilon": 5}
    assert not ss.keys_are_data(code_names)
    assert not ss.keys_are_data({f"AA:{n}": {"a": 1} for n in range(4)}), "fewer keys than the limit"


def test_the_command_reads_a_folder_and_skips_a_file_by_its_name(tmp_path, capsys) -> None:
    (tmp_path / "padspan_ha.sample").write_text(json.dumps(STORE), encoding="utf-8")
    (tmp_path / "padspan_ha.settings").write_text(json.dumps({"data": {"license_key": "made-up"}}), encoding="utf-8")
    assert ss.main(["--skip", "padspan_ha.settings", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "== padspan_ha.sample:" in out and "data.points[].x_m" in out
    assert "padspan_ha.settings" not in out and "license_key" not in out and "made-up" not in out


def test_a_file_that_is_no_json_is_named_and_the_command_fails(tmp_path, capsys) -> None:
    (tmp_path / "broken").write_text("{not json", encoding="utf-8")
    assert ss.main([str(tmp_path / "broken")]) == 1
    assert "not read: JSONDecodeError" in capsys.readouterr().out
