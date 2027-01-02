# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the last correction of a floorplan becomes an act (upgrade_corrections.py), with made-up store files. The proof is
the engine's own undo: it must give the house that the upgrade creates from the stores before the correction."""

from __future__ import annotations

import copy
import hashlib
import json
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from padspan_engine.storage.configuration_changes import ENGINE, create_triggers
from padspan_engine.storage.connection import connect
from padspan_engine.storage.undo import undo
from padspan_engine.upgrade_corrections import TABLES
from test_upgrade_calibration import point
from test_upgrade_devices import NOW, ONE, Home, registry
from test_upgrade_floorplans import LENGTH, placed, plan

AT, AT_MS = "2026-05-06T07:08:09Z", 1778051289000
OUTLINE = {"type": "poly", "points_m": [[0, 0], [4, 0], [4, 4], [0, 4]]}
PIECE = {"floor_id": "ground", "x_m": 1, "y_m": 1, "rotation": 0}
RECIPE = {"kind": "bed", "width_m": 2, "depth_m": 2, "height_m": 0.5, "params": {}}
WALL = {"id": "w1", "floor_id": "ground", "material": "brick", "attenuation_dbm": 12, "points_m": [[0, 2], [3, 2]]}


def stores(size: float = 1, **more: Any) -> dict[str, Any]:
    """A home whose floorplan has a scale. Each thing on it is at its place on the image."""
    corners = [[x * size, y * size] for x, y in OUTLINE["points_m"]]
    zone = {"name": "Desk", "floor_id": "ground", "type": "poly", "points_m": [[0, 0], [size, 0], [size, size]]}
    wall = WALL | {"points_m": [[0, 2 * size], [3 * size, 2 * size]]}
    return {
        "maps": {"maps": [plan("a"), plan("s", kind="scan", scan={})]},
        "model": {"map_transforms": {"a": placed(0, 0, 8 * size, 4 * size), "s": placed(1, 1)}},
        "fabric": {
            "floors": {"ground": {"rooms": {"Hall": {"type": "poly", "points_m": corners}}}},
            "rf_barriers_m": [wall],
        },
        "house3d": {"pieces": {"fur_1": PIECE | {"x_m": size, "recipe": RECIPE}}},
        "subzones": {"zones": {"sz_1": zone}},
        "calibration": {"points": [point(id="p1", x_m=1.5 * size, y_m=2.5 * size, device_id=ONE)]},
        "devices": registry(Keys=[ONE]),
    } | more


def fingerprint(record: Any) -> str:
    return hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()[:20]


def corrected(before: dict[str, Any], after: dict[str, Any], **more: Any) -> dict[str, Any]:
    """The stores after a correction, with the old version's copy of each record that it changed."""

    def item(store: str, path: list[Any], old: Any, new: Any) -> dict[str, Any]:
        return {"store": store, "path": path, "before": [old], "after": fingerprint(new)}

    old, new = before["fabric"], after["fabric"]
    items = [
        item(
            "fabric",
            ["floors", "ground", "rooms", "Hall"],
            *(each["floors"]["ground"]["rooms"]["Hall"] for each in (old, new)),
        ),
        item("fabric", ["rf_barriers_m", {"id": "w1"}], old["rf_barriers_m"][0], new["rf_barriers_m"][0]),
        item("fabric", ["history"], [], []),
        item("house3d", ["pieces", "fur_1"], *(each["house3d"]["pieces"]["fur_1"] for each in (before, after))),
        item("zones", ["zones", "sz_1"], *(each["subzones"]["zones"]["sz_1"] for each in (before, after))),
    ]
    for axis in ("x_m", "y_m"):
        values = (each["calibration"]["points"][0][axis] for each in (before, after))
        items.append(item("cal", ["points", {"id": "p1"}, axis], *values))
    places = {
        name: {
            "before": before["model"]["map_transforms"][key],
            "after": fingerprint(after["model"]["map_transforms"][key]),
        }
        for name, key in (("plan", "a"), ("scan", "s"))
    }
    ledger = {"a": {"scan_id": "s", "room": "Hall", "at": AT, "items": items, "placements": places} | more}
    made = copy.deepcopy(after)
    made["model"]["scan_corrections"] = ledger
    return made


def house(path: Path) -> dict[str, list[tuple[Any, ...]]]:
    """Each row that the house has, without its times. A corner has no id here."""
    with closing(connect(path, read_only=True)) as db:
        found = {}
        for table, names in TABLES.items():
            columns = [row[1] for row in db.execute(f"PRAGMA table_info({table})")]
            left_out = {"updated_ms", "updated_by", "created_ms"} | (set() if names == ("id",) else {"id"})
            kept = ", ".join(name for name in columns if name not in left_out)
            found[table] = db.execute(f"SELECT {kept} FROM {table} ORDER BY {', '.join(names)}").fetchall()
        return found


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def undone(home: Home) -> list[Any]:
    """Undoes the act. Gives the rows that the undo could not change."""
    with closing(connect(home.data / "padspan.db")) as db:
        create_triggers(db)
        (act_id,) = db.execute("SELECT id FROM configuration_act").fetchone()
        return undo(db, [act_id], ENGINE, NOW + 1)


def old_house(tmp_path: Path, before: dict[str, Any]) -> dict[str, list[tuple[Any, ...]]]:
    other = Home(tmp_path / "before")
    other.folder.mkdir()
    other.upgrade(**before)
    return house(other.data / "padspan.db")


def test_an_undo_gives_the_house_before_the_correction(home, tmp_path) -> None:
    before, after = stores(), stores(1.5)
    after["model"]["map_transforms"]["a"]["reference_measurements"] = [LENGTH]
    after["model"]["map_transforms"]["s"] = placed(2, 2)
    home.upgrade(**corrected(before, after))
    assert home.rows(
        "SELECT act_type, acted_ms, author_type FROM configuration_act JOIN author ON author.id = acted_by"
    ) == [("floorplan_correction", AT_MS, "upgrade")]
    now = house(home.data / "padspan.db")
    assert undone(home) == []
    then = house(home.data / "padspan.db")
    assert then == old_house(tmp_path, before)
    for table in ("floorplan", "floorplan_known_length", "room_corner", "floor_component_point", "house_object"):
        assert now[table] != then[table]
    assert now["subzone_corner"] != then["subzone_corner"] and now["calibration_point"] != then["calibration_point"]
    assert not list(home.data.glob("correction*"))


@pytest.mark.parametrize("count", [3, 5])
def test_an_undo_gives_an_outline_its_old_corners(home, tmp_path, count) -> None:
    """The person took the outline from the scan, with fewer corners or with more."""
    before, after = stores(), stores(1.5)
    corners = [[0, 0], [6, 0], [6, 5], [3, 6], [0, 6]][:count]
    after["fabric"]["floors"]["ground"]["rooms"]["Hall"] = {"type": "poly", "points_m": corners}
    after["calibration"] = before["calibration"]
    for each in (before, after):
        each["fabric"]["floors"]["ground"]["rooms"]["Kitchen"] = OUTLINE
    home.upgrade(**corrected(before, after))
    # The first corner of the hall and all corners of the kitchen stay, whatever their ids are.
    query = "SELECT count(*) FROM configuration_change WHERE table_name = 'room_corner'"
    assert home.rows(query) == [(max(4, count) - 1,)]
    assert undone(home) == []
    assert house(home.data / "padspan.db") == old_house(tmp_path, before)


def test_what_changed_after_the_correction_stays(home) -> None:
    before, after = stores(), stores(1.5)
    made = corrected(before, after)
    made["house3d"]["pieces"]["fur_1"]["x_m"] = 9
    home.upgrade(**made)
    assert undone(home) == []
    assert home.rows("SELECT placed_x_m FROM house_object WHERE form_type = 'bed'") == [(9,)]
    assert home.rows("SELECT max(x_m) FROM room_corner") == [(4,)]


def test_a_floorplan_that_moved_since_then_has_no_act(home) -> None:
    made = corrected(stores(), stores(1.5))
    made["model"]["map_transforms"]["a"]["origin_x_m"] = 3
    notes = home.upgrade(**made)
    assert ("correction_cannot_be_undone", "a", None, None) in notes
    assert home.rows("SELECT count(*) FROM configuration_act") == [(0,)]


def test_a_correction_with_other_things_has_no_act(home) -> None:
    """Without the wall, each later wall would have another id."""
    before, after = stores(), stores(1.5)
    made = corrected(before, after)
    wall = next(item for item in made["model"]["scan_corrections"]["a"]["items"] if {"id": "w1"} in item["path"])
    wall["before"] = []
    assert ("correction_cannot_be_undone", "a", None, None) in home.upgrade(**made)
    assert home.rows("SELECT count(*) FROM configuration_act") == [(0,)]


def test_the_points_of_a_vacuum_are_no_part_of_a_correction(home) -> None:
    """Such a point takes its place from its standstill, which the second conversion does not have."""
    before, after = stores(), stores(1.5)
    robot = point(id="p2", label="[robot] rr_1 Hall (tag 0.1 m above the floor)", x_m=3, y_m=5, device_id=ONE)
    for each in (before, after):
        each["calibration"]["points"].append(robot)
        each["vacuum"] = {
            "robot": {"entity": "vacuum.robo"},
            "link": {
                "to_m": [1, 0, 0, 0, 1, 0],
                "map_id": "v",
                "floor_id": "ground",
                "auto_linked": {"at": "2026-01-01T00:00:00+00:00"},
            },
            "runs": [
                {
                    "id": "rr_1",
                    "started": "2026-03-01T00:00:00+00:00",
                    "stops": [
                        {"x_m": 3, "y_m": 5, "map_id": "v", "ts_start": "2026-03-01T00:00:00+00:00", "point_id": "p2"}
                    ],
                }
            ],
        }
    home.upgrade(**corrected(before, after))
    assert home.rows("SELECT x_m, vacuum_standstill_id FROM calibration_point ORDER BY id") == [(2.25, None), (None, 1)]
    assert home.rows("SELECT count(*) FROM configuration_change WHERE table_name = 'calibration_point'") == [(1,)]


def test_only_a_moved_scan_is_a_correction_too(home) -> None:
    """The old version kept it under the scan's own key."""
    before, after = stores(), stores()
    after["model"]["map_transforms"]["s"] = placed(2, 2)
    places = {"plan": {"before": placed(1, 1), "after": fingerprint(placed(2, 2))}}
    after["model"]["scan_corrections"] = {"s": {"scan_id": "s", "at": AT, "items": [], "placements": places}}
    home.upgrade(**after)
    assert undone(home) == []
    assert home.rows("SELECT placed_origin_x_m FROM floorplan WHERE name = 'Plan s'") == [(1,)]
    assert before["model"]["map_transforms"]["s"] == placed(1, 1)
