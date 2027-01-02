# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The run of the upgrade, its files and its report (upgrade.py and upgrade_files.py), and the configuration keys."""

from __future__ import annotations

import gzip
import json
import re
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from padspan_engine import configuration_keys, upgrade, upgrade_configuration, upgrade_files
from padspan_engine.storage.connection import connect
from padspan_engine.upgrade_files import UpgradeRefused
from padspan_engine.upgrade_notes import Notes

LIST = (Path(__file__).parents[2] / "docs/reference/CONFIGURATION.md").read_text(encoding="utf-8")
ROWS = re.findall(r"^\| `([^`]+)` \| (.+?) \| (.+?) \| (FN\d{3}) \| (.+?) \|$", LIST, re.M)


def store(config: Path, name: str, data: Any, *, version: int = 1) -> Path:
    """A store file as Home Assistant writes it, with made-up data."""
    path = config / ".storage" / f"padspan_ha.{name}"
    path.parent.mkdir(exist_ok=True)
    path.write_text(
        json.dumps({"version": version, "minor_version": 1, "key": path.name, "data": data}), encoding="utf-8"
    )
    return path


def rows(data: Path, query: str) -> list[tuple]:
    with closing(connect(data / "padspan.db", read_only=True)) as db:
        return db.execute(query).fetchall()


def convert(**old: Any) -> dict[str, Any]:
    """The rows for these old keys alone. The key for the scanners' lists has its old default here."""
    found = upgrade_configuration.convert({"ble_reseed_interval_s": 0} | old, Notes())
    return found


# -- the run ------------------------------------------------------------------------------------------------------------


@pytest.fixture
def home(tmp_path) -> tuple[Path, Path]:
    """The config folder of a made-up home, and the engine's folder in it."""
    store(
        tmp_path,
        "settings",
        {"units_feet": True, "away_timeout_m": 5000, "license_key": "made-up-key", "cpu_mode": "made up"},
    )
    return tmp_path, tmp_path / "padspan_ha"


def test_the_upgrade_creates_a_database_with_its_rows_and_its_report(home) -> None:
    config, data = home
    assert upgrade.is_needed(config, data)
    notes = upgrade.run_upgrade(config, data, 777)
    assert not upgrade.is_needed(config, data)
    found = "SELECT configuration_key, value, created_ms, author_type FROM configuration_general JOIN author ON author.id = created_by ORDER BY 1"
    assert rows(data, found) == [
        ("device_away_after_s", 86400, 777, "upgrade"),
        ("panel_lengths_in_feet", 1, 777, "upgrade"),
        ("scanner_list_interval_s", 5, 777, "upgrade"),
    ]
    assert rows(data, "SELECT store_file_name, length(file_sha256), outcome FROM upgrade_store_file") == [
        ("padspan_ha.settings", 64, "read")
    ]
    assert rows(data, "SELECT note_number, pre_engine_key, note_type, old_value, new_value FROM upgrade_note") == [
        (1, "away_timeout_m", "number_outside_range", "300000", "86400"),
        (2, "cpu_mode", "value_not_readable", "made up", None),
    ]
    assert len(notes.found) == 2
    # No act records the upgrade, so nobody can undo it by accident.
    assert rows(data, "SELECT count(*) FROM configuration_act") == [(0,)]


def test_the_store_files_stay_as_they_are_and_no_copy_has_a_license_key(home) -> None:
    config, data = home
    forbidden = store(config, "vacuum_auth.2", {"password": "made-up-password"})
    store(config, "energy", {"made": "up"})
    store(config, "vacuum.2", {"made": "up"})
    before = {path: path.read_bytes() for path in (config / ".storage").iterdir()}
    upgrade.run_upgrade(config, data, 1)
    assert {path: path.read_bytes() for path in (config / ".storage").iterdir()} == before
    copies = {path.name: gzip.decompress(path.read_bytes()) for path in (data / "pre-upgrade").iterdir()}
    assert sorted(copies) == ["padspan_ha.settings.gz", "padspan_ha.vacuum.2.gz"]
    assert json.loads(copies["padspan_ha.settings.gz"]) == {
        "units_feet": True,
        "away_timeout_m": 5000,
        "cpu_mode": "made up",
    }
    everything = b"".join(copies.values()) + (data / "padspan.db").read_bytes()
    assert b"made-up-key" not in everything and b"made-up-password" not in everything
    assert forbidden.name not in {name for (name,) in rows(data, "SELECT store_file_name FROM upgrade_store_file")}


def test_the_upgrade_runs_only_once(home) -> None:
    config, data = home
    upgrade.run_upgrade(config, data, 1)
    with pytest.raises(UpgradeRefused, match="runs only once"):
        upgrade.run_upgrade(config, data, 2)
    recorded = dict(rows(data, "SELECT store_file_name, file_sha256 FROM upgrade_store_file"))
    assert upgrade.changed_stores(config, recorded) == []
    store(config, "settings", {"units_feet": False})
    assert upgrade.changed_stores(config, recorded) == ["padspan_ha.settings"]


@pytest.mark.parametrize(
    "content, reason",
    [
        ("{not json", "is not readable"),
        ('{"version": 1, "key": "padspan_ha.other", "data": {}}', "does not hold a store"),
        ('{"version": 2, "key": "padspan_ha.fabric", "data": {}}', "has the version 2"),
    ],
)
def test_a_file_that_nothing_can_read_stops_the_upgrade_until_a_person_gives_it_up(home, content, reason) -> None:
    config, data = home
    (config / ".storage" / "padspan_ha.fabric").write_text(content, encoding="utf-8")
    with pytest.raises(UpgradeRefused, match=reason) as refused:
        upgrade.run_upgrade(config, data, 1)
    assert refused.value.store == "padspan_ha.fabric"
    assert not data.exists()
    upgrade.run_upgrade(config, data, 1, continue_without=frozenset({"padspan_ha.fabric"}))
    assert rows(data, "SELECT store_file_name, outcome FROM upgrade_store_file") == [
        ("padspan_ha.fabric", "unreadable"),
        ("padspan_ha.settings", "read"),
    ]


def test_a_file_that_the_old_version_set_aside_is_in_the_report_and_its_keys_are_not_copied(home) -> None:
    config, data = home
    aside = config / ".storage" / "padspan_ha.settings.unreadable.2027-01-01"
    aside.write_text('{"license_key": "made-up-key"', encoding="utf-8")
    upgrade.run_upgrade(config, data, 1)
    assert (aside.name, "unreadable") in rows(data, "SELECT store_file_name, outcome FROM upgrade_store_file")
    assert [path.name for path in (data / "pre-upgrade").iterdir()] == ["padspan_ha.settings.gz"]


def test_a_stop_in_the_middle_leaves_no_database_and_the_next_start_begins_again(home) -> None:
    config, data = home
    code = (
        "import os, sys; sys.path.insert(0, sys.argv[1]); import conftest; from pathlib import Path;"
        "from padspan_engine import upgrade; upgrade._write_report = lambda run: os._exit(9);"
        "upgrade.run_upgrade(Path(sys.argv[2]), Path(sys.argv[3]), 1)"
    )
    command = [sys.executable, "-c", code, str(Path(__file__).parent), str(config), str(data)]
    done = subprocess.run(command, capture_output=True, timeout=60, check=False)
    assert done.returncode == 9, done.stderr
    assert upgrade.is_needed(config, data)
    upgrade.run_upgrade(config, data, 2)
    assert rows(data, "SELECT count(*) FROM configuration_general") == [(3,)]
    assert sorted(path.name for path in data.iterdir()) == ["padspan.db", "pre-upgrade"]


def test_a_new_home_needs_no_upgrade(tmp_path) -> None:
    (tmp_path / ".storage").mkdir()
    (tmp_path / ".storage" / "padspan_ha.vacuum_auth").write_text("{}", encoding="utf-8")
    assert not upgrade.is_needed(tmp_path, tmp_path / "padspan_ha")


# -- the configuration keys ------------------------------------------------------------------------------------------------


def test_the_code_and_the_document_have_the_same_keys_with_the_same_defaults() -> None:
    documented = {
        key: None if default == "none" else default.strip("'") for key, _value, default, _function, _old in ROWS
    }
    coded = {key.name: None if key.default is None else str(key.default) for key in configuration_keys.KEYS.values()}
    assert coded == documented and len(coded) > 100
    assert [
        key.name for key in configuration_keys.KEYS.values() if key.default is not None and key.fault_of(key.default)
    ] == []


def test_each_old_key_of_the_document_is_converted() -> None:
    documented = {name for *_rest, old in ROWS for name in re.findall(r"`([a-z0-9_]+)`", old)}
    assert documented - upgrade_configuration.OLD_KEYS == set()
    # Only the two old themes are in the second table of the document.
    assert upgrade_configuration.OLD_KEYS - documented == {"light_theme", "day_theme"}
    for old_key, (new_key, _convert) in upgrade_configuration.ONE_TO_ONE.items():
        assert any(key == new_key and f"`{old_key}`" in old for key, _v, _d, _f, old in ROWS), old_key


@pytest.mark.parametrize(
    "name, good, bad",
    [
        ("solver_interval_s", (1, 2.5, 60), (0.9, 61, "5", True, None)),
        ("tips_enabled", (0, 1), (2, "1", True)),
        ("guest_stay_retention_days", (0, 7, 30, 90), (8, "7")),
        ("panel_theme", ("night", "day"), ("Night", 1, "")),
        ("espresense_topic_prefix", ("x",), ("", 1)),
        ("shared_library_house_prefix", ("abcdef",), ("abcde", "abcdefg")),
        ("configuration_act_retention_days", (1, 99999), (0,)),
    ],
)
def test_a_key_takes_only_its_own_values(name, good, bad) -> None:
    key = configuration_keys.KEYS[name]
    assert [value for value in good if key.fault_of(value)] == []
    assert [value for value in bad if not key.fault_of(value)] == []


@pytest.mark.parametrize(
    "old, new",
    [
        ({"away_timeout_m": 10}, {"device_away_after_s": 600}),
        ({"thing_away_timeout_h": 0.0}, {}),
        ({"thing_away_timeout_h": 2}, {"device_not_carried_away_after_s": 7200}),
        ({"presence_poll_interval_s": 5}, {}),
        ({"presence_poll_interval_s": 10}, {"solver_interval_s": 10}),
        ({"positioning_algorithm": "rf"}, {"solver_method": "trained_model"}),
        ({"yesterday_home_time": "08:00"}, {}),
        ({"yesterday_home_time": "07:30"}, {"morning_message_minute_of_day": 450}),
        (
            {"yesterday_home_lines": ["comings", "lights", "guests"]},
            {"morning_message_has_empty_rooms": 0, "morning_message_has_energy": 0},
        ),
        (
            {"tell_quiet": "22:00-06:30"},
            {"announcement_quiet_hours_start_minute_of_day": 1320, "announcement_quiet_hours_end_minute_of_day": 390},
        ),
        ({"vacation_mode_intensity": 100, "vacation_mode_end_at": 0, "vacation_mode_max_lights": 0}, {}),
        (
            {"vacation_mode_intensity": 35, "vacation_mode_end_at": 1700000000.5},
            {"vacation_switched_fraction": 0.35, "vacation_end_ms": 1700000000500},
        ),
        ({"vacation_mode_max_on_min": 15}, {"vacation_light_longest_time_s": 900}),
        ({"wall_text_arcmin": 20.0}, {}),
        ({"wall_text_arcmin": 30}, {"wall_text_size_degrees": 0.5}),
        ({"wall_screen_in": 10}, {"wall_screen_diagonal_m": 0.254}),
        ({"ai_credit_warn_pct": 75}, {"ai_monthly_credit_notification_fraction": 0.75}),
        ({"atlas_layout_v2": False}, {"atlas_layout": "classic"}),
        ({"theme_palette": "contrast"}, {"panel_theme": "high_contrast"}),
        ({"theme_palette": "ocean", "light_theme": True}, {"panel_theme": "light"}),
        ({"theme_palette": "ocean", "light_theme": True, "day_theme": True}, {"panel_theme": "day"}),
        ({"advanced_extra_tabs": ["qa"]}, {"main_list_qa": 1}),
        ({"accuracy_tips_hidden": ["one"]}, {}),
        ({"accuracy_tips_hidden": ["one", "all"]}, {"accuracy_tips_dismissed": 1}),
        ({"purpose": ["lights", "unknown", "plan", "lights"]}, {"purpose_lights": 1, "purpose_floorplan": 2}),
        ({"fabric_origin_lat": None, "espresense_companion_url": ""}, {}),
    ],
)
def test_an_old_value_becomes_the_new_one(old, new) -> None:
    assert convert(**old) == new


@pytest.mark.parametrize(
    "old",
    [
        {"units_feet": "yes"},
        {"away_timeout_m": "ten"},
        {"cpu_mode": ["shared"]},
        {"yesterday_home_time": "25:00"},
        {"tell_quiet": "22:00"},
        {"purpose": "lights"},
        {"theme_palette": "made up"},
        {"guest_retention_days": 8},
    ],
)
def test_a_value_that_no_rule_knows_is_in_the_report_and_the_default_holds(old) -> None:
    notes = Notes()
    assert upgrade_configuration.convert({"ble_reseed_interval_s": 0} | old, notes) == {}
    assert [(note.key, note.note_type) for note in notes.found] == [(next(iter(old)), "value_not_readable")]


def test_only_files_of_the_engine_are_store_files_of_the_engine(tmp_path) -> None:
    for name in (
        "fabric",
        "vacuum",
        "vacuum.3",
        "vacuum_auth",
        "vacuum_auth.3",
        "energy",
        "tell",
        "backups",
        "vacuumx",
    ):
        store(tmp_path, name, {})
    assert [path.name for path in upgrade_files.store_paths(tmp_path)] == [
        "padspan_ha.fabric",
        "padspan_ha.vacuum",
        "padspan_ha.vacuum.3",
    ]
