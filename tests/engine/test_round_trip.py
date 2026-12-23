# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The round trip of the stores: how two stores differ, with no value, and the check of a whole config folder.

The check on a private copy of a real installation (test_private_data.py) runs
the same function as the last cases here, which use the made-up config folder.
"""
from __future__ import annotations

import json

from padspan_engine.storage import compare, importer, startup

ADDRESS = "02:00:00:5A:5A:01"


def test_two_equal_values_have_no_difference_and_a_whole_number_equals_its_float() -> None:
    store = {"points": [{"id": "a", "x_m": 1}], "options": {"keep_days": 7, "on": True, "name": None}}
    same = {"points": [{"id": "a", "x_m": 1.0}], "options": {"keep_days": 7, "on": True, "name": None}}
    assert compare.differences(store, same) == []


def test_each_kind_of_difference_names_its_place_and_no_value() -> None:
    expected = {"points": [{"id": "secret-a", "x_m": 1.5}, {"id": "secret-b"}], "options": {"keep_days": 7, "label": "Private Name"},
                "rooms": ["Kitchen"], "flag": True}
    actual = {"points": [{"id": "secret-a", "x_m": 2.5}], "options": {"label": 3, "extra": "Other Name"}, "rooms": {"Kitchen": 1}, "flag": 1}
    found = compare.differences(expected, actual)
    assert found == [
        "data.flag: another type (bool and number)",
        "data.options.extra: an extra key",
        "data.options.keep_days: a missing key",
        "data.options.label: another type (text and number)",
        "data.points: another length (2 and 1)",
        "data.points[].x_m: another value",
        "data.rooms: another type (list and object)",
    ]
    told = " ".join(found)
    for private in ("secret", "Private", "Other Name", "Kitchen", "1.5", "2.5"):
        assert private not in told


def test_a_key_that_is_data_shows_as_a_placeholder_and_equal_lines_are_counted() -> None:
    expected = {"devices": {f"02:00:00:5A:5A:{n:02X}": {"label": f"Name {n}", "room": "Hall"} for n in range(6)}}
    actual = {"devices": {f"02:00:00:5A:5A:{n:02X}": {"label": f"Other {n}", "room": "Hall"} for n in range(5)}}
    actual["devices"]["02:00:00:5A:5A:63"] = {"label": "New", "room": "Hall"}
    found = compare.differences(expected, actual)
    assert found == ["data.devices.{}.label: another value (5 times)", "data.devices.{}: a missing key", "data.devices.{}: an extra key"]
    assert "5A:5A" not in " ".join(found)


def test_an_allowed_path_gives_no_line() -> None:
    expected, actual = {"a": 1, "b": 2}, {"a": 1, "b": 3, "c": 4}
    assert compare.differences(expected, actual, {"data.b": "a legacy load function changes it", "data.c": "a default"}) == []
    assert compare.differences(expected, actual, {"data.b": "a legacy load function changes it"}) == ["data.c: an extra key"]


def test_the_keys_of_a_small_object_or_of_names_from_the_code_are_no_data() -> None:
    assert not compare.keys_are_data({ADDRESS: {"a": 1}})
    assert not compare.keys_are_data({"enabled": 1, "retention_days": 2, "tags": 3, "sessions": 4, "candidates": 5})
    assert compare.keys_are_data({f"room {n}": 1 for n in range(5)})


def test_each_entry_of_the_two_lists_of_the_round_trip_names_a_store_with_a_mapper_and_gives_a_reason() -> None:
    for entries in (importer.LOAD_CHANGES, importer.NOT_CARRIED):
        for store, paths in entries.items():
            assert store in importer.mappers(), store
            assert all(path.startswith("data") and reason for path, reason in paths.items()), store


def test_each_store_of_the_made_up_config_folder_comes_back_equal(synthetic_config, tmp_path) -> None:
    conn = startup.open_database(tmp_path / "data")
    try:
        startup.take_legacy_data(conn, synthetic_config, tmp_path / "data")
        differs, lacking = startup.round_trip(conn, synthetic_config / ".storage")
    finally:
        conn.close()
    assert differs == {} and lacking == []


def test_the_check_names_a_store_that_differs_a_store_that_the_folder_lacks_and_a_file_that_does_not_read(synthetic_config, tmp_path) -> None:
    storage = synthetic_config / ".storage"
    conn = startup.open_database(tmp_path / "data")
    try:
        startup.take_legacy_data(conn, synthetic_config, tmp_path / "data")
        guests = storage / "padspan_ha.guests"
        store = json.loads(guests.read_text(encoding="utf-8"))
        store["data"]["added_later"] = "Private Name"
        guests.write_text(json.dumps(store), encoding="utf-8")
        (storage / "padspan_ha.adaptive").unlink()
        (storage / "padspan_ha.forensics").write_text("{not json", encoding="utf-8")
        differs, lacking = startup.round_trip(conn, storage)
    finally:
        conn.close()
    assert differs == {"padspan_ha.guests": ["data.added_later: a missing key"],
                       "padspan_ha.forensics": ["the file does not read: the file is no JSON"]}
    assert lacking == ["padspan_ha.adaptive"]


def test_the_settings_count_by_their_engine_part(synthetic_config, tmp_path) -> None:
    storage = synthetic_config / ".storage"
    conn = startup.open_database(tmp_path / "data")
    try:
        startup.take_legacy_data(conn, synthetic_config, tmp_path / "data")
        data = json.loads((storage / importer.SETTINGS_STORE).read_text(encoding="utf-8"))["data"]
        assert set(data) - set(importer.engine_part_of_settings(data)), "the made-up settings hold no key of the bridge"
        differs, _lacking = startup.round_trip(conn, storage)
    finally:
        conn.close()
    assert importer.SETTINGS_STORE not in differs
