# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How each old capture becomes a file of its own (upgrade_captures.py and storage/capture_file.py), with made-up captures."""

from __future__ import annotations

import json
from contextlib import closing
from typing import Any

import pytest

from padspan_engine.storage.connection import connect
from test_upgrade_devices import NOW, ONE, PHONE_KEY, TWO, Home, registry

PROXY, OTHER = "02:00:00:5A:5A:A1", "02:00:00:5A:5A:A2"
SQUARE = {"type": "poly", "points_m": [[0, 0], [10, 0], [10, 10], [0, 10]]}
FABRIC = {"floors": {"ground": {"rooms": {"Hall": SQUARE}}}}
KEYS = registry(Keys=[ONE])
# The made-up capture starts at this second, which is 2026-09-21 14:13:20 in UTC.
T = 1_790_000_000
FILE = "capture-20260921T141320Z.db"


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def header(**more: Any) -> dict[str, Any]:
    usual = {
        "t": "hdr",
        "sv": 1,
        "ts": T,
        "t0": T,
        "lbl": "Walk",
        "ver": "0.38.364",
        "src": [PROXY],
        "fbase": {"ground": 0.5},
    }
    return usual | {"set": {"assumed_device_height_m": 1.2}} | more


def frame(second: float, *seen: Any, **more: Any) -> dict[str, Any]:
    return {"t": "f", "ts": T + second, "o": list(seen)} | more


def device(key: str = ONE, address: str = ONE, **more: Any) -> dict[str, Any]:
    return {"k": key, "a": address, "t": "ble", "v": {"0": -60}} | more


def capture(home: Home, *lines: dict[str, Any] | str, key: str = "one", **session: Any) -> dict[str, Any]:
    """Writes one old capture, and gives the store that lists it."""
    folder = home.folder / ".storage" / "padspan_ha.capture_sessions"
    folder.mkdir(parents=True, exist_ok=True)
    text = "\n".join(line if isinstance(line, str) else json.dumps(line) for line in lines)
    (folder / f"{key}.jsonl").write_text(text, encoding="utf-8")
    return {"sessions": [{"id": key, "label": "Walk"} | session]}


def rows(home: Home, query: str) -> list[tuple]:
    with closing(connect(home.data / "captures" / FILE, read_only=True)) as db:
        return db.execute(query).fetchall()


def test_a_capture_becomes_a_file_of_its_own(home) -> None:
    end = {"t": "end", "ts": T + 20, "frames": 1, "stop_reason": "manual"}
    store = capture(home, header(), frame(10, device()), end)
    assert home.upgrade(devices=KEYS, capture=store) == []
    assert [path.name for path in (home.data / "captures").iterdir()] == [FILE]
    columns = "name, start_ms, end_ms, end_reason, device_selection, engine_version, solver_input_version"
    assert rows(home, f"SELECT {columns} FROM capture") == [
        ("Walk", T * 1000, (T + 20) * 1000, "user", "known", "0.38.364", 0)
    ]
    found = json.loads(rows(home, "SELECT solver_input FROM capture")[0][0])
    assert found == {
        "pre_engine_header": header(),
        "ids": {"scanners": {PROXY: 1}, "rooms": {"Hall": 1, "Kitchen": 2}, "floors": {"ground": 1}},
    }
    assert rows(home, "PRAGMA user_version") == [(1,)]
    assert rows(home, "PRAGMA application_id") == [(0x50644370,)]


@pytest.mark.parametrize(
    ("reason", "new"),
    [("duration", "planned_end"), ("size_cap", "size_limit"), ("unload", "engine_stop"), ("made up", "user")],
)
def test_a_capture_says_why_it_ended(home, reason, new) -> None:
    store = capture(home, header(lbl="", ver=None), {"t": "end", "ts": T, "stop_reason": reason}, keys=[ONE])
    home.upgrade(devices=KEYS, capture=store)
    assert rows(home, "SELECT name, end_ms, end_reason, device_selection, engine_version FROM capture") == [
        (None, T * 1000, new, "picked", "0")
    ]


def test_a_capture_with_no_end_ended_with_its_newest_line(home) -> None:
    store = capture(
        home, header(t0=None), frame(10, device()), frame(5, device()), '{"t": "f", "ts": 17', "", {"t": "f"}
    )
    home.upgrade(devices=KEYS, capture=store)
    assert rows(home, "SELECT start_ms, end_ms, end_reason FROM capture") == [
        (T * 1000, (T + 10) * 1000, "engine_restart")
    ]
    assert rows(home, "SELECT count(*) FROM capture_device_location") == [(1,)]


def test_a_capture_that_nothing_can_read_goes_to_the_list(home) -> None:
    sessions = []
    for number, first in enumerate((header(sv=2), header(t="f"), header(ts=None, t0=None), "")):
        sessions += capture(home, first, key=f"c{number}")["sessions"]
    (home.folder / ".storage" / "capture.jsonl").write_text(json.dumps(header()), encoding="utf-8")
    sessions += [{"id": "gone", "label": ""}, {"label": "x"}, {"id": "../capture", "label": "y"}]
    assert home.upgrade(capture={"sessions": sessions}) == [
        *(("capture_not_readable", f"c{number}", "Walk", None) for number in range(4)),
        ("capture_not_readable", "gone", None, None),
        ("capture_not_readable", None, "x", None),
        ("capture_not_readable", "../capture", "y", None),
    ]
    assert not (home.data / "captures").exists()


def test_an_upgrade_that_starts_again_replaces_the_file(home) -> None:
    (home.data / "captures").mkdir(parents=True)
    (home.data / "captures" / FILE).write_text("an older try")
    home.upgrade(capture=capture(home, header()))
    assert rows(home, "SELECT name FROM capture") == [("Walk",)]


# -- the devices and the signals ------------------------------------------------------------------------------------------


def test_each_signal_has_its_address_and_its_scanner(home) -> None:
    signals = {"0": -60, "1": -70.5, "7": -50, "x": -50}
    weak = device(v={"0": 0, "1": -127, "2": None, "x": -50}, e={"0": 1})
    lines = [
        header(),
        frame(0, device(e={"0": 2.5})),
        {"t": "env", "ts": T + 5, "src": [PROXY, OTHER]},
        frame(5, device(v=signals, e={"0": -1}), device(v=signals)),
        frame(10, weak),
    ]
    home.upgrade(devices=KEYS, capture=capture(home, *lines))
    columns = "capture_device_address_id, reported_ms / 1000, scanner_id, rssi_dbm, espresense_distance_m"
    assert rows(home, f"SELECT {columns} FROM capture_signal_strength") == [
        (1, T, 1, -60, 2.5),
        (1, T + 5, 1, -60, 0),
        (1, T + 5, 2, -70.5, None),
    ]
    assert rows(home, "SELECT * FROM capture_input_change") == [((T + 5) * 1000, json.dumps({"src": [PROXY, OTHER]}))]
    assert json.loads(rows(home, "SELECT solver_input FROM capture")[0][0])["ids"]["scanners"] == {PROXY: 1, OTHER: 2}
    assert home.rows("SELECT feed_source_id, retired_ms FROM scanner ORDER BY id") == [(PROXY, NOW), (OTHER, NOW)]


def test_an_address_ends_when_another_one_follows(home) -> None:
    second = "02:00:00:5A:5A:B2"
    lines = [frame(0, device()), frame(5, device(address=second)), frame(10, device()), frame(15, device(address=""))]
    home.upgrade(devices=KEYS, capture=capture(home, header(), *lines))
    columns = "device_id, address_or_espresense_id, start_ms / 1000 - 1790000000, end_ms / 1000 - 1790000000"
    assert rows(home, f"SELECT {columns} FROM capture_device_address ORDER BY id") == [
        (1, ONE, 0, 5),
        (1, second, 5, 10),
        (1, ONE, 10, None),
    ]


def test_a_device_that_the_home_does_not_know_has_a_negative_id(home) -> None:
    state = {"ema": {"0": -61}}
    seen = [device(w=state), device("gone", TWO), device("gone too", "x"), device(f"ble:{ONE}", ONE), {"a": ONE}]
    store = capture(home, header(), frame(0, device(w={})), frame(5, *seen), names={ONE: "Old name", "gone": "Cup"})
    home.upgrade(devices=KEYS, capture=store)
    assert rows(home, "SELECT * FROM capture_device ORDER BY device_id DESC") == [
        (1, "Old name", json.dumps(state)),
        (-1, "Cup", None),
        (-2, None, None),
    ]
    assert rows(home, "SELECT device_id FROM capture_device_location ORDER BY solved_ms, device_id") == [
        (1,),
        (-2,),
        (-1,),
        (1,),
    ]
    assert rows(home, "SELECT count(*) FROM capture_signal_strength") == [(4,)]


def test_a_device_with_no_old_name_has_its_present_one(home) -> None:
    home.upgrade(devices=KEYS, capture=capture(home, header(), frame(0, device())))
    assert rows(home, "SELECT device_name FROM capture_device") == [("Keys",)]


def test_no_phone_key_reaches_the_file(home) -> None:
    key = f"irk:{PHONE_KEY}"
    points = [{"device_id": key.upper(), "label": f"[auto] {key}"}]
    home.upgrade(capture=capture(home, header(calp=points), frame(0, device(key, key))))
    assert PHONE_KEY not in (home.data / "captures" / FILE).read_bytes().decode("latin-1").lower()
    found = json.loads(rows(home, "SELECT solver_input FROM capture")[0][0])["pre_engine_header"]["calp"]
    assert found == [{"device_id": "irk", "label": "[auto] irk"}]
    assert rows(home, "SELECT address_or_espresense_id FROM capture_device_address") == [("irk",)]


# -- the answers and the statements ---------------------------------------------------------------------------------------


def test_each_answer_has_its_place_in_the_house(home) -> None:
    place = {"mx": 1.5, "my": 2.5, "mf": "ground", "r": "Hall", "c": 0.75}
    lines = [
        frame(0, device(**place, mz=0.4)),
        frame(1, device(**place | {"c": 7, "r": "Attic"})),
        frame(2, device(**place, p="Hall")),
        frame(3, device(**place | {"mf": "gone", "c": -1})),
        frame(4, device(**place | {"mf": ""})),
        frame(5, device()),
    ]
    home.floors = ("Ground", "Upper")
    home.upgrade(fabric=FABRIC, devices=KEYS, capture=capture(home, header(), *lines))
    columns = "floor_id, room_id, x_m, y_m, z_m, room_confidence_fraction"
    attic = home.rows("SELECT id FROM room WHERE name = 'Attic'")[0][0]
    hall = home.rows("SELECT id FROM room WHERE name = 'Hall'")[0][0]
    assert rows(home, f"SELECT {columns} FROM capture_device_location ORDER BY solved_ms") == [
        (1, hall, 1.5, 2.5, pytest.approx(0.9), 0.75),
        (1, attic, 1.5, 2.5, pytest.approx(1.7), 1),
        (1, None, 1.5, 2.5, pytest.approx(1.7), None),
        (None, hall, 1.5, 2.5, 1.2, 0),
        (None, hall, None, None, None, 0.75),
        (None, None, None, None, None, None),
    ]


def test_a_statement_ends_the_one_before_it(home) -> None:
    lines = [
        header(set={}),
        {"t": "gt", "ts": T, "room": "Hall", "keys": []},
        {"t": "gt", "ts": T + 5, "room": "Hall", "keys": [ONE, f"ble:{ONE}", "gone"], "x": 1, "y": 2},
        {"t": "gt", "ts": T + 9, "room": "", "keys": []},
        {"t": "gt", "ts": T + 12, "room": "Attic", "keys": [], "x": 1, "y": 2},
    ]
    home.upgrade(fabric=FABRIC, devices=KEYS, capture=capture(home, *lines))
    columns = "device_id, start_ms / 1000 - 1790000000, end_ms / 1000 - 1790000000, x_m, y_m, z_m, z_is_provisional"
    assert rows(home, f"SELECT {columns} FROM capture_statement ORDER BY id") == [
        (None, 0, 5, None, None, None, 0),
        (1, 5, 9, 1, 2, 1.5, 1),
        (-1, 5, 9, 1, 2, 1.5, 1),
        (None, 12, None, None, None, None, 0),
    ]


def test_a_frame_can_change_the_inputs(home) -> None:
    lines = [{"t": "env", "ts": T + 5, "s2a": {}}, frame(5, pi=2.0, vw=3, vt=2), frame(6)]
    home.upgrade(capture=capture(home, header(), *lines))
    assert [(at, json.loads(text)) for at, text in rows(home, "SELECT * FROM capture_input_change")] == [
        ((T + 5) * 1000, {"s2a": {}, "pi": 2.0, "vw": 3, "vt": 2})
    ]
