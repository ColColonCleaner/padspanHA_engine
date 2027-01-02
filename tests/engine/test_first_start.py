# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's first start in a home with old store files (first_start.py). The test takes the bridge's part."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import test_process
from padspan_engine import codec, process
from padspan_engine.contract import messages
from padspan_engine.contract.frames import Kind
from padspan_engine.storage import snapshots
from test_process import WAIT_S, Child, send_init, wait_for_the_database
from test_upgrade import rows, store

# The fixture that starts the engine as a child process.
start = test_process.start
FACTS = {
    "floors": [{"floor_id": "ground", "name": "Ground", "level": 0}],
    "areas": [{"area_id": "hall", "name": "Hall", "floor_id": "ground"}],
}


def request(child: Child) -> tuple[int, messages.Request]:
    """The engine's next request, with its number."""
    frame = child.next(Kind.REQUEST)
    return frame.stream, messages.from_dict(messages.Request, codec.loads(frame.payload))


def answer(child: Child, number: int, result: Any = None, *, ok: bool = True, error: str = "") -> None:
    child.send(Kind.RESULT, codec.dumps({"ok": ok, "result": result, "error": error}), stream=number)


def home(tmp_path: Path) -> Path:
    """The engine's data folder in a home with one old store file."""
    store(tmp_path, "settings", {"units_feet": True})
    return tmp_path / "data"


def failure(child: Child) -> dict[str, Any]:
    """What the engine says about its failed upgrade. Then it stops."""
    number, failed = request(child)
    assert failed.type == "report_failed_upgrade"
    answer(child, number)
    assert child.exit_code() == process.EXIT_UPGRADE
    assert "created no database" in child.stderr()
    return failed.data


def test_the_engine_asks_for_the_facts_and_creates_the_database(start, tmp_path) -> None:
    data = home(tmp_path)
    child = start()
    send_init(child, tmp_path)
    number, asked = request(child)
    assert (asked.type, asked.data) == ("give_upgrade_facts", {})
    answer(child, number, FACTS)
    wait_for_the_database(child, tmp_path)
    child.stop()
    assert rows(data, "SELECT name, home_assistant_floor_id FROM floor") == [("Ground", "ground")]
    assert rows(data, "SELECT name FROM room") == [("Hall",)]
    assert rows(data, "SELECT store_file_name, outcome FROM upgrade_store_file") == [("padspan_ha.settings", "read")]


def test_a_later_start_reads_no_store_file(start, tmp_path) -> None:
    home(tmp_path)
    first = start()
    send_init(first, tmp_path)
    answer(first, request(first)[0], FACTS)
    wait_for_the_database(first, tmp_path)
    first.stop()
    second = start()
    wait_for_the_database(second, tmp_path)
    second.stop()
    asked = []
    while (frame := second.frames.get(timeout=WAIT_S)) is not None:
        asked.append(frame.kind)
    assert Kind.REQUEST not in asked


def test_a_lost_database_comes_from_its_snapshot_and_not_from_the_store_files(start, tmp_path) -> None:
    data = home(tmp_path)
    first = start()
    send_init(first, tmp_path)
    answer(first, request(first)[0], FACTS)
    wait_for_the_database(first, tmp_path)
    first.stop()
    snapshots.create_snapshot(data / "padspan.db", data / snapshots.FOLDER, snapshots.BEFORE_UPGRADE, 1)
    (data / "padspan.db").unlink()
    second = start()
    wait_for_the_database(second, tmp_path)
    second.stop()
    assert rows(data, "SELECT name FROM room") == [("Hall",)]


def test_a_file_that_nothing_can_read_stops_the_engine_until_a_person_gives_it_up(start, tmp_path) -> None:
    data = home(tmp_path)
    broken = tmp_path / ".storage" / "padspan_ha.fabric"
    broken.write_text("{not json", encoding="utf-8")
    child = start()
    send_init(child, tmp_path)
    answer(child, request(child)[0], FACTS)
    found = failure(child)
    assert found["store_file_name"] == "padspan_ha.fabric" and "is not readable" in found["reason"]
    assert not (data / "padspan.db").exists()
    again = start()
    send_init(again, tmp_path)
    answer(again, request(again)[0], FACTS | {"continue_without": ["padspan_ha.fabric"]})
    wait_for_the_database(again, tmp_path)
    again.stop()
    assert ("padspan_ha.fabric", "unreadable") in rows(data, "SELECT store_file_name, outcome FROM upgrade_store_file")


def test_a_bridge_with_no_facts_stops_the_upgrade(start, tmp_path) -> None:
    data = home(tmp_path)
    child = start()
    send_init(child, tmp_path)
    answer(child, request(child)[0], ok=False, error="made-up reason")
    found = failure(child)
    assert found["store_file_name"] == "" and "made-up reason" in found["reason"]
    assert not (data / "padspan.db").exists()


def test_facts_that_are_no_message_stop_the_upgrade(start, tmp_path) -> None:
    data = home(tmp_path)
    child = start()
    send_init(child, tmp_path)
    answer(child, request(child)[0], ["no object"])
    assert failure(child)["reason"].startswith("ContractError: ")
    assert not (data / "padspan.db").exists()


def test_the_time_zone_comes_from_the_init_frame(start, tmp_path) -> None:
    """A day in the old store starts at midnight in the home."""
    data = home(tmp_path)
    store(tmp_path, "location_truth", {"days": {"2026-07-01": {"dock": {"n": 1, "floor": 1, "room_n": 1, "room": 1}}}})
    child = start()
    send_init(child, tmp_path)
    answer(child, request(child)[0], FACTS)
    wait_for_the_database(child, tmp_path)
    child.stop()
    assert rows(data, "SELECT day_start_ms FROM accuracy_daily_statistic") == [(1_782_882_000_000,)]
