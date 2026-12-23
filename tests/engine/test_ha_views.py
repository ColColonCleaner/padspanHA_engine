# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine gives a moved rule the facts of Home Assistant under the names that the rule reads (ha_views.py, context.py)."""
from __future__ import annotations

import asyncio
import datetime as dt
import threading

import pytest

from padspan_engine import presence_rules
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.ha_views import Areas, States
from padspan_engine.storage import db

STATES = [
    {"entity_id": "person.example_owner", "state": "home", "attributes": {"friendly_name": "Example Owner", "source": "device_tracker.example_phone"},
     "last_changed": 1_790_000_000.0},
    {"entity_id": "zone.home", "state": "1", "attributes": {"latitude": 10.0, "longitude": 20.0, "radius": 100.0},
     "last_changed": "2026-09-21T14:13:20+00:00"},
    {"entity_id": "device_tracker.example_phone", "state": "not_home", "attributes": {}},
]


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield Engine(database=connection, data_dir=tmp_path / "data")
    connection.close()


def test_the_states_answer_as_home_assistants_state_machine_does() -> None:
    states = States()
    states.replace(STATES)
    person = states.get("person.example_owner")
    assert (person.state, person.domain, person.object_id, person.name) == ("home", "person", "example_owner", "Example Owner")
    assert person.last_changed == dt.datetime.fromtimestamp(1_790_000_000.0, tz=dt.timezone.utc) == person.last_updated
    assert states.get("PERSON.Example_Owner") is person and states.get("person.nobody") is None
    assert [s.entity_id for s in states.async_all("zone")] == ["zone.home"]
    assert [s.entity_id for s in states.async_all(["zone", "person"])] == ["person.example_owner", "zone.home"]
    assert len(states.async_all()) == 3 and states.async_entity_ids("device_tracker") == ["device_tracker.example_phone"]
    assert states.get("zone.home").last_changed == dt.datetime(2026, 9, 21, 14, 13, 20, tzinfo=dt.timezone.utc)
    tracker = states.get("device_tracker.example_phone")
    assert tracker.name == "example phone" and tracker.last_changed is None and tracker.attributes == {}


def test_a_new_message_replaces_the_whole_set() -> None:
    states, areas = States(), Areas()
    states.replace(STATES)
    states.replace(STATES[:1] + [{"state": "no entity id"}, "no object"])
    assert states.async_entity_ids() == ["person.example_owner"]
    areas.replace([{"id": "hall", "name": "Hall", "floor_id": "ground"}, {"id": "den", "name": "Den"}])
    assert [(a.id, a.name, a.floor_id) for a in areas.async_list_areas()] == [("hall", "Hall", "ground"), ("den", "Den", None)]
    assert areas.async_get_area("den").name == "Den" and areas.async_get_area("attic") is None
    areas.replace([])
    assert areas.async_list_areas() == []


def test_a_moved_rule_reads_the_engines_settings_areas_and_states_with_its_legacy_lines(engine) -> None:
    class Settings:
        data = {"away_timeout_m": 12}

    assert presence_rules.away_timeout_s(engine) == 300.0              # no settings yet: the default of 5 minutes
    engine.data[DOMAIN] = {DATA_SETTINGS: Settings()}
    engine.areas.replace([{"id": "hall", "name": "Hall"}, {"id": "den", "name": "Den"}])
    engine.states.replace(STATES)
    rooms = {presence_rules.place_name("Hall"), presence_rules.place_name("Den")}
    assert rooms <= presence_rules.known_rooms(engine)
    context = presence_rules.home_context(engine, objects=[])
    assert rooms <= context["rooms"] and context["zones"] == presence_rules.home_zones(engine.states.async_all("zone"))
    assert context["zones"], "the zone of the input message gave no zone"
    assert presence_rules.away_timeout_s(engine) == 720.0


def test_the_engine_runs_a_blocking_function_and_a_coroutine_under_the_legacy_names(engine) -> None:
    async def run() -> tuple[str, str, str]:
        thread = await engine.async_add_executor_job(lambda: threading.current_thread().name)

        async def named() -> str:
            return asyncio.current_task().get_name()

        return thread, await engine.async_create_task(named(), name="padspan test task"), threading.current_thread().name

    worker, task_name, loop_thread = asyncio.run(run())
    assert worker != loop_thread and task_name == "padspan test task"


def test_the_engine_keeps_a_background_task_until_it_ends(engine) -> None:
    async def run() -> tuple[int, str, int]:
        gate = asyncio.Event()

        async def work() -> str:
            await gate.wait()
            return asyncio.current_task().get_name()

        task = engine.async_create_background_task(work(), "padspan forest training")
        held = len(engine.background_tasks)
        gate.set()
        name = await task
        await asyncio.sleep(0)
        return held, name, len(engine.background_tasks)

    assert asyncio.run(run()) == (1, "padspan forest training", 0)
