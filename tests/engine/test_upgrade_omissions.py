# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Each record of an old store is a row, or the upgrade's list names it (docs/07_UPGRADE.md, 7.3.6).

One made-up home has a good record and a broken one in each part of each store. The test deletes one record and runs the
upgrade again. When no row and no note changes, the upgrade drops that record without a word.
"""

from __future__ import annotations

import copy
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from padspan_engine import upgrade
from padspan_engine.storage.connection import connect
from padspan_engine.upgrade_run import Facts
from test_upgrade import store
from test_upgrade_ai_acts import batch
from test_upgrade_ai_sessions import find, reject, seen, session
from test_upgrade_calibration import point
from test_upgrade_corrections import corrected
from test_upgrade_corrections import stores as corrected_stores
from test_upgrade_devices import NOW, registry

KEYS, BAG, CUP, OLD_TAG, SCANNER = (f"02:00:00:5A:5A:{end}" for end in ("01", "02", "03", "04", "A1"))
SHARED = "ibeacon:0000000a-0000-4000-8000-00000000000b:1:2"
T = 1_790_000_000
ISO = "2026-05-06T07:08:09+00:00"
SQUARE = [[5, 0], [8, 0], [8, 3], [5, 3]]
RECIPE = {"kind": "sofa", "params": {}, "colors": ["#102030"], "width_m": 2.0, "depth_m": 0.9, "height_m": 0.8}
PLACE = {"x_m": 1, "y_m": 2, "floor_id": "ground"}
FACTS = Facts(
    ({"floor_id": "ground", "name": "Ground", "level": 0},),
    ({"area_id": "hall", "name": "Hall", "floor_id": "ground"},),
)

# The parts of each old store that hold records, by the path to the part. A part with no name is the whole store.
RECORDS: dict[str, tuple[str, ...]] = {
    "calibration": ("points", "cleared", "radio"),
    "capture": ("sessions",),
    "devices": ("devices",),
    "fabric": (
        "floors/ground/rooms",
        "rf_barriers_m",
        "scanner_positions_m",
        "light_positions_m",
        "beacon_positions_m",
        "light_heights_m",
        "beacon_heights_m",
    ),
    "findmy_bridge": ("tags",),
    "follow_alerts": ("",),
    "forensics": ("addrs",),
    "guests": ("tags", "sessions"),
    "house3d": ("pieces", "lights", "openings", "devices", "figures", "rooms", "floors"),
    "label_links": ("links", "asks", "hint_off", "quiet", "refused"),
    "location_truth": ("days",),
    "lost_and_found": ("",),
    "maps": ("maps",),
    "model": ("floors", "room_meta", "scanners", "map_transforms", "scan_corrections", "plans_moved_from"),
    "movement_history": ("",),
    "object_history": ("",),
    "objects": ("",),
    "plan_ai": (
        "sessions",
        "lineups",
        "rooms",
        "scales",
        "rejects",
        "batches",
        "lineup_batches",
        "room_batches",
        "scale_batches",
    ),
    "public_addresses": ("addresses",),
    # The part `added` belongs to the files of the outings (test_upgrade_outings.py).
    "robot_beacon": ("survey",),
    "shared_beacons": ("ids",),
    "subzones": ("zones",),
    "vacuum": ("fleet", "runs", "robot/presets", "cleanup/aside", "wifi/readings", "wifi/moving"),
    "wled_looks": ("devices",),
}


def home() -> dict[str, Any]:
    """The made-up home, as its old stores."""
    before, after = corrected_stores(), corrected_stores(1.5)
    stores = corrected(before, after)
    devices = registry(Keys=[KEYS], Bag=[BAG], Broken=["made up"])
    fabric = stores["fabric"]
    fabric["floors"]["ground"]["rooms"] |= {"Kitchen": {"type": "poly", "points_m": SQUARE}, "Broken": {"type": "poly"}}
    fabric["rf_barriers_m"] += [{"id": "w2", "floor_id": "ground"}]
    fabric |= {
        "scanner_positions_m": {SCANNER: PLACE | {"z_m": 1.5}, "made-up-node": {"x_m": None}},
        "light_positions_m": {"light.hall": PLACE, "made up": PLACE},
        "beacon_positions_m": {KEYS: PLACE, "made up": PLACE},
        "light_heights_m": {"light.hall": 1.9},
        "beacon_heights_m": {KEYS: 0.4},
    }
    stores["house3d"]["pieces"]["fur_2"] = {"recipe": RECIPE, "x_m": None, "label": "Broken"}
    stores["house3d"] |= {
        "lights": {"light.hall": {"kind": "pendant"}, "no light": {"kind": "pot"}},
        "openings": {
            "door_00000001": {"kind": "door", "floor_id": "ground", "a_m": [6, 0], "b_m": [7, 0]},
            "win_00000001": {"kind": "window", "floor_id": "ground"},
            "w9": {"type": "sliding"},
        },
        "devices": {f"ble:{BAG}": {"recipe": RECIPE | {"kind": "bag"}}, "irk:1": {"recipe": RECIPE}},
        "figures": {"person.ann": {"params": {"style": "simple"}}, "made up": {"params": {}}},
        "rooms": {"Kitchen": {"floor": "tile"}, "Gone": {"floor": "tile"}},
        "floors": {"ground": {"outside": "#405060"}, "gone": {"outside": "#405060"}},
    }
    stores["maps"]["maps"].append({"id": "b", "name": "Old", "floor_id": "gone", "image": {"width": 4, "height": 2}})
    stores["model"] |= {
        "floors": [{"id": "ground", "floor_to_floor_m": 3.1}, {"id": "loft", "name": "Loft", "level": 1}],
        "room_meta": {"Kitchen": {"floor_id": "ground", "color": "#123456"}, "Attic": {"floor_id": "ground"}},
        "scanners": {SCANNER: {"room": "Hall"}, "espresense_desk": {"room": "Kitchen"}},
        "plans_moved_from": {"a": {"origin_x_m": 1, "origin_y_m": 1, "at": ISO, "stood": {}}},
    }
    stores["model"]["scan_corrections"]["gone"] = {"at": ISO}
    stores["subzones"]["zones"]["sz_2"] = {"name": "Broken", "floor_id": "ground"}
    stores["calibration"] |= {"cleared": {"espresense_desk": ISO}, "radio": {"kind": "visits", "made": T}}
    stores["calibration"]["points"] += [point(id="p2", x_m=6, y_m=2, device_id=KEYS), {"id": "p3"}]
    kept = {"kind": "sofa", "recipe": RECIPE, "floor_id": "ground", "x_m": 6, "y_m": 2, "rotation": 0}
    stores["house3d"]["pieces"]["fur_3"] = kept
    sign = seen("a", stores["model"]["map_transforms"]["a"])
    return stores | {
        "devices": devices,
        "capture": {"sessions": [{"id": "gone", "label": "Walk"}]},
        "findmy_bridge": {"tags": {OLD_TAG: {"addr": OLD_TAG, "type": 1, "last_ts": T, "past": [OLD_TAG]}}},
        "follow_alerts": {KEYS: {"on_arrive": True, "notify_service": "notify.phone"}, "made up": {"on_arrive": True}},
        "forensics": {"addrs": {CUP: {"name": "Band", "sessions": [[T, T + 9, -70, [SCANNER]]]}, "made up": {}}},
        "guests": {
            "tags": {"ps_000000000002": {"label": "Tag"}, "ps_0000000000ff": {"label": "Gone"}},
            "sessions": {"gs_1": {"id": "gs_1", "pid": "ps_000000000002", "name": "A", "start": T, "ended": T + 9}},
        },
        "label_links": {
            "links": {KEYS: {"path": [{"a": KEYS, "by": "you", "ts": T}, {"a": CUP, "by": "you", "ts": T + 1}]}},
            "asks": {KEYS: {"a": OLD_TAG, "why": "gap", "ts": T}},
            "hint_off": [BAG],
            "quiet": {KEYS: NOW / 1000 + 60},
            "refused": {BAG: ["02:00:00:5A:5A:0F"]},
        },
        "location_truth": {"days": {"2026-07-01": {"dock": {"n": 1, "floor": 1, "room_n": 1, "room": 1}}, "odd": {}}},
        "lost_and_found": {KEYS: {"room": "Hall", "ts": T + 50}, "made up": {"room": "Hall", "ts": T, "label": "Cap"}},
        "movement_history": [
            {"device": KEYS, "from": None, "to": "Hall", "ts": T},
            {"device": KEYS, "from": "Hall", "to": "Kitchen", "ts": T + 20},
            {"device": "made up", "label": "Old tag", "from": "Hall", "to": "Kitchen", "ts": T},
        ],
        "object_history": {f"ble:{KEYS}": {"_first_seen": T, "_last_seen_ts": T + 9}, "made up": {"_first_seen": T}},
        "objects": {CUP: {"label": "Cup", "tagged_at": ISO}},
        "plan_ai": {
            "sessions": {"one": session(plans=[sign], suggestions={"s1": find()})},
            "lineups": {"two": session(plans=[sign])},
            "rooms": {"three": session(plans=[sign])},
            "scales": {"four": session(plans=[seen("gone")])},
            "rejects": {"r1": reject() | sign, "r2": reject(map_id="gone")},
            "batches": {"b1": batch({"target": "pieces/fur_3", "before": kept | {"x_m": 5}, "after": kept})},
            "lineup_batches": {"b2": batch({"map_id": "a"}, session="two")},
            "room_batches": {"b3": batch({"target": "lights/light.hall"}, session="three")},
            "scale_batches": {"b4": batch(session="four", map_id="a")},
        },
        "public_addresses": {"addresses": {CUP: T}, "rule": 2},
        "robot_beacon": {
            "added": {"bo1": {"recs": ["p2"], "pts": ["p2"]}},
            "survey": {"ground": [{"id": "ground:6:10"}]},
        },
        "shared_beacons": {"ids": {SHARED: {"macs": {CUP: 1}, "heir": CUP, "since": T}}},
        "vacuum": {
            "robot": {
                "entity": "vacuum.robo",
                "presets": [{"id": "a", "name": "Evening", "rooms": ["Hall"]}, {"id": "b", "name": "Broken"}],
            },
            "link": {"to_m": [0.001, 0, 0, 0, 0.001, 0], "map_id": "a", "floor_id": "ground", "robot_map_id": "7"},
            "fleet": [{"id": "2", "name": "Second", "url": "http://two.local"}],
            "runs": [
                {"id": "rr_1", "started": ISO, "ended": "2026-05-06T07:23:09+00:00", "state": "finished", "stops": []}
            ],
            "cleanup": {"aside": {SCANNER: {"before": ISO}}},
            "wifi": {
                "readings": [{"ts": 1_778_051_309, "state": "connected", "signal": -61, "x_m": 1, "y_m": 1}],
                "moving": [
                    {"kind": "moving", "ts": 1_778_051_339, "state": "connected", "signal": -55, "x_m": 1, "y_m": 1}
                ],
            },
        },
        "wled_looks": {
            "devices": {"0200005a5a01": {"device_id": "one", "join": "wled"}, "made up": {"name": "Broken"}}
        },
    }


def part_of(data: Any, path: str) -> Any:
    for step in filter(None, path.split("/")):
        data = data[step]
    return data


def records() -> Iterator[Any]:
    for name, parts in RECORDS.items():
        data = home()[name]
        for path in parts:
            part = part_of(data, path)
            for key in part if isinstance(part, dict) else range(len(part)):
                yield pytest.param(name, path, key, id=f"{name}-{path or 'all'}-{key}".replace(":", ""))


def result(folder: Path, stores: dict[str, Any]) -> dict[str, list[tuple[Any, ...]]]:
    """Every row after the upgrade. `upgrade_store_file` has the hash of each file, so it stays out."""
    folder.mkdir()
    for name, data in stores.items():
        store(folder, name, data)
    upgrade.run_upgrade(folder, folder / "padspan_ha", NOW, facts=FACTS)
    with closing(connect(folder / "padspan_ha" / "padspan.db", read_only=True)) as db:
        tables = [name for (name,) in db.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")]
        left_out = ("upgrade_store_file", "sqlite_sequence")
        return {table: db.execute(f"SELECT * FROM {table}").fetchall() for table in tables if table not in left_out}


@pytest.fixture(scope="module")
def whole(tmp_path_factory: pytest.TempPathFactory) -> dict[str, list[tuple[Any, ...]]]:
    return result(tmp_path_factory.mktemp("whole") / "home", home())


def test_the_made_up_home_has_no_other_store_with_records() -> None:
    assert set(home()) == set(RECORDS)


@pytest.mark.parametrize(("name", "path", "key"), list(records()))
def test_a_record_is_a_row_or_the_list_names_it(tmp_path, whole, name, path, key) -> None:
    stores = copy.deepcopy(home())
    del part_of(stores[name], path)[key]
    assert result(tmp_path / "home", stores) != whole
