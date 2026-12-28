# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The errors that are handled quietly on the hot path (quiet_errors.py), by a run.

A handler that catches everything and carries on says so in one line, so the
ones that really fire can be found. A fault in the poll, the smoothing, the
report's count of a poll or the Bluetooth feed adds one to its count and keeps
nothing else.

The linter holds the form of a counting line and of a handler that catches
everything (pyproject.toml, INT001 to INT003, S110 and S112). The part
quiet-sites of tools/conversion/static_checks.py holds that each handler has
its own site name and that SITES lists each one.

The cases of the poll's interval, the Kalman settings, the advertisement
callback and its maker data came from the legacy file tests/test_quiet_errors.py.
Each other case gives its function a faulty input, a faulty stored value or a
store that raises.
"""

from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from padspan_engine import bluetooth_live, ha_views, phone_report, presence_coordinator
from padspan_engine import quiet_errors as Q
from padspan_engine.adaptive_store import AdaptiveStore
from padspan_engine.calibration_store import MIN_SCANNER_SAMPLES
from padspan_engine.const import (
    DATA_ADAPTIVE, DATA_ALERTS, DATA_CALIBRATION, DATA_CAPTURE, DATA_MAPS, DATA_MODEL, DATA_MOVEMENT, DATA_SETTINGS,
    DATA_TAG_INTEGRATION, DATA_TRACEBACK, DOMAIN, OUTSIDE_FLOOR_ID,
)
from tests.engine import room_speed_sim as sim
from tests.engine.test_honest_accuracy_part2 import make_store
from tests.engine.test_poll_room_and_presence_fixes import TAG, _House

ADDRESS = "02:00:00:5A:5A:01"
PHONE = f"ble:{ADDRESS}"
BAD = "no number"
NOT_A_DICT = [1]      # stored settings that lost their form: each read by key raises


def _raises(*_args: Any, **_kwargs: Any) -> Any:
    raise RuntimeError("a made-up fault")


async def _raises_later(*_args: Any, **_kwargs: Any) -> Any:
    raise RuntimeError("a made-up fault")


async def _nothing(*_args: Any, **_kwargs: Any) -> None:
    return None


class _BrokenAdvert:
    """An advertisement whose source cannot be read."""

    address = ADDRESS

    @property
    def source(self):
        raise RuntimeError("a made-up fault")


class _NoTruthValue:
    """A store that raises when a rule asks whether it is there."""

    def __bool__(self) -> bool:
        raise RuntimeError("a made-up fault")


class _Model(sim.FakeModel):
    """The drawn house of the walk simulator. Each keyword stands in for one of its methods."""

    def __init__(self, **methods: Any) -> None:
        super().__init__()
        self.async_sync_receiver_beacon_pins = _nothing
        self.__dict__.update(methods)


def _two_receivers() -> tuple[dict[str, str], dict[str, str]]:
    return {"office": "Office", "landing": "Landing"}, {}


# ── The poll ────────────────────────────────────────────────────────────────

def _poll(settings: dict[str, Any] | None = None, *, stores: dict[str, Any] | None = None, polls: int = 1,
          heard: dict[str, int] | None = None, coord: dict[str, Any] | None = None, areas: Any = None,
          radios: Any = None) -> None:
    """Polls of a small house. heard: the readings of its tag, so an empty one lists no object. coord: what the
    solver holds before the first poll. radios: the receivers of a snapshot with no object."""
    house = _House()
    try:
        held = house.coord.engine.data[DOMAIN]
        held[DATA_SETTINGS].data.update(settings or {})
        held.update(stores or {})
        if areas is not None:
            house.coord.engine.areas = areas
        for name, value in (coord or {}).items():
            setattr(house.coord, name, value)
        for _ in range(polls):
            if radios is None:
                house.poll({TAG: 1.0} if heard else {}, heard)
            else:
                house._snap[0] = {"objects": {"list": []}, "ble": {"advertisements": [], "radios": radios}}
                house._loop.run_until_complete(house.coord._async_update_data())
    finally:
        house.close()


def _adjacency_that_does_not_save() -> None:
    """Fifty polls hear one tag in two rooms, and the model saves the neighbours of one room only."""
    saved = []

    async def _set(room: str, neighbours: list[str]) -> None:
        if room == "Office":
            raise RuntimeError("a made-up fault")
        saved.append((room, neighbours))

    _poll(heard={"office": -60, "landing": -62}, polls=50, stores={DATA_MODEL: _Model(
        sync_mode=lambda: "auto", async_sync_from_snapshot=_nothing, async_prune_non_radio_scanners=_nothing,
        get_scanner_mappings=_two_receivers, room_centroids_m=dict, async_set_adjacency=_set)})
    assert saved == [("Landing", ["Office"])]


POLL_CASES = {
    "presence:poll_interval": lambda: _poll({"presence_poll_interval_s": BAD}),
    "presence:radio_names": lambda: _poll(radios=7, stores={DATA_MODEL: _Model()}),
    "presence:poll_path_loss_fits": lambda: _poll(stores={DATA_CALIBRATION: _calibration(model=7)}),
    "presence:poll_floor_registry": lambda: _poll(stores={DATA_MODEL: _Model(async_sync_floors=_raises_later)}),
    "presence:poll_area_registry": lambda: _poll(areas=SimpleNamespace(async_list_areas=_raises)),
    "presence:poll_scanner_offsets": lambda: _poll({"scanner_offsets": {"office": BAD}}, heard={"office": -60}),
    # A whole number too large for a float. The rule itself handles a text.
    "presence:poll_vote_settings": lambda: _poll({"room_change_delay_s": 10 ** 400}),
    "presence:poll_receiver_beacons": lambda: _poll(
        stores={DATA_MODEL: _Model(async_sync_receiver_beacon_pins=_raises_later)}),
    "presence:poll_receiver_placements": lambda: _poll(
        stores={DATA_MAPS: SimpleNamespace(async_remove_beacons=_raises_later)}),
    "presence:poll_pinned_beacons": lambda: _poll(stores={DATA_MODEL: _Model(beacon_positions_m=_raises)}),
    "presence:poll_model_geometry": lambda: _poll(stores={DATA_MODEL: _Model(
        rf_barriers_m=lambda: [{"points_m": [[0.0, 0.0], [1.0, 1.0]], "attenuation_dbm": BAD}])}),
    "presence:poll_coverage_floor": lambda: _poll({"ref_power": BAD}, stores={DATA_MODEL: _Model(
        get_scanner_mappings=lambda: ({"yard": "Garden"}, {"yard": OUTSIDE_FLOOR_ID}))}),
    "presence:poll_capture_frame": lambda: _poll(
        stores={DATA_CAPTURE: SimpleNamespace(recording=True, record_frame=_raises)}),
    "presence:poll_traceback": lambda: _poll(stores={DATA_TRACEBACK: SimpleNamespace(record_frame=_raises)}),
    "presence:poll_adjacency": _adjacency_that_does_not_save,
    "presence:poll_tag_events": lambda: _poll(heard={"office": -60}, polls=6, stores={
        DATA_TAG_INTEGRATION: SimpleNamespace(async_emit_room_changes=_raises_later, has_held=lambda: False)}),
    "presence:poll_held_room_alerts": lambda: _poll(stores={DATA_ALERTS: _NoTruthValue()}, coord={
        "_room_alert_held": {TAG: "Office"}, "_room_alert_reported": {TAG: "Landing"}}),
    "presence:poll_tag_events_held": lambda: _poll(stores={DATA_TAG_INTEGRATION: SimpleNamespace(has_held=_raises)}),
}


# ── The solver's other functions ────────────────────────────────────────────

def _calibration(**data: Any) -> Any:
    store = make_store([])
    store.data.update(data)
    return store


def _adaptive(**data: Any) -> AdaptiveStore:
    store = AdaptiveStore(MagicMock())
    store.data.update(data)
    return store


def _coord(settings: Any = None, **stores: Any) -> presence_coordinator.PresenceCoordinator:
    engine = MagicMock()
    engine.data = {DOMAIN: {DATA_SETTINGS: SimpleNamespace(data={} if settings is None else settings), **stores}}
    coord = presence_coordinator.PresenceCoordinator(engine)
    coord._pending_room_changes = []
    return coord


def _smooth(settings: Any) -> None:
    _coord(settings)._smooth_room("k", "k", {"k": {"den_radio": -60.0}}, {"den_radio": "Den"})


def _smooth_a_room_heard_from_two_floors() -> None:
    """The Den's receivers are on two floors, and the stored attenuation of that pair of floors is no record."""
    coord = _coord({"adaptive_floor_detection": True},
                   **{DATA_ADAPTIVE: _adaptive(floor_pairs={"ground|upper": 7})})
    coord._smooth_room("k", "k", {"k": {"den_low": -60.0, "den_high": -65.0}}, {"den_low": "Den", "den_high": "Den"},
                       source_to_floor={"den_low": "ground", "den_high": "upper"})


def _smooth_a_change_of_floor() -> None:
    """A device goes from the Den up to the Loft, and the stored record of that pair of floors is no record."""
    coord = _coord(**{DATA_ADAPTIVE: _adaptive(floor_transitions={"ground|upper": 7})})
    areas, floors = {"den_radio": "Den", "loft_radio": "Loft"}, {"den_radio": "ground", "loft_radio": "upper"}
    rooms = [coord._smooth_room("k", "k", {"k": {radio: -50.0}}, areas, 1, 1, floors, now=1000.0 + 60.0 * n)
             for n, radio in enumerate(["den_radio"] * 3 + ["loft_radio"] * 12)]
    assert rooms[0] == "Den" and rooms[-1] == "Loft"


def _steadiness_with_a_fault() -> None:
    coord = _coord({"telemetry_enabled": True})
    coord._known_objs[PHONE] = {"identified": True}
    coord._note_steadiness({PHONE: {"room": "Den", "sources": [{"age_s": BAD}]}})


def _corroborate_with_a_fault() -> None:
    """A motion sensor that is off, and whose message gave no time of its last change."""
    coord = _coord()
    engine = coord.engine
    engine.areas, engine.devices, engine.entities, engine.states = (
        ha_views.Areas(), ha_views.Devices(), ha_views.Entities(), ha_views.States())
    engine.areas.replace([{"id": "den", "name": "Den"}])
    engine.entities.replace([{"entity_id": "binary_sensor.den_motion", "area_id": "den"}])
    engine.states.replace([{"entity_id": "binary_sensor.den_motion", "state": "off",
                            "attributes": {"device_class": "motion"}}])
    assert coord._room_corroborated("Den") is None


def _usual_move_with_a_fault() -> None:
    assert _coord(**{DATA_ADAPTIVE: _adaptive(transition_counts={"Den": 7})})._usual_move("Den", "Hall") is False


def _nudge_with_a_fault() -> None:
    coord = _coord(**{DATA_ADAPTIVE: _adaptive(transition_counts={"Den": 7})})
    assert coord._fusion_nudge("Den", "Den", {"Den": -60.0, "Hall": -61.0}) == "Den"


def _excluded_with_a_fault() -> None:
    coord = _coord({"excluded_scanners": ["den_radio"]})
    assert coord._excluded_sources() == {"den_radio"}
    coord.engine.data[DOMAIN][DATA_SETTINGS].data["excluded_scanners"] = 7
    assert coord._excluded_sources() == {"den_radio"}, "the last good value stays"


def _choice_with_a_fault() -> None:
    assert _coord(NOT_A_DICT)._choice_on("positioning_stay_put") is False


def _room_floor_setting_with_a_fault() -> None:
    assert _coord(NOT_A_DICT)._room_floor_setting() is False


def _prefer_with_a_fault() -> None:
    assert _coord(**{DATA_CALIBRATION: _calibration(points=7)})._prefer_knn_now() is False


def _heldout_with_a_fault() -> None:
    coord = _coord(NOT_A_DICT)
    coord._maybe_refresh_heldout()
    coord.engine.async_create_task.assert_not_called()


def _door_with_a_fault() -> None:
    """The first wall's link is a list in place of an entity id. The second wall's door still opens."""
    coord = _coord()
    coord.engine.states = ha_views.States()
    coord.engine.states.replace([{"entity_id": "binary_sensor.den_door", "state": "on"}])
    coord._rf_barriers = [{"linked_entity_id": link, "material": "metal", "attenuation_dbm": 12.0}
                          for link in (["binary_sensor.den_door"], "binary_sensor.den_door")]
    coord._door_debounce["binary_sensor.den_door"] = ("on", 1, None)
    coord._resolve_door_attenuation()
    assert [wall["attenuation_dbm"] for wall in coord._rf_barriers] == [12.0, 0.0]


def _automations_with_a_fault() -> None:
    asyncio.run(_coord(NOT_A_DICT)._run_automations(set(), set(), {}, 0.0))


def _auto_point_with_a_fault() -> None:
    coord = _coord({"beacon_auto_calibrate": True}, **{DATA_CALIBRATION: SimpleNamespace(async_add_point=_raises_later)})
    pinned = {PHONE: {"room": "Den", "floor_id": "ground", "x_m": 1.0, "y_m": 2.0}}
    for n in range(MIN_SCANNER_SAMPLES):
        asyncio.run(coord._inject_beacon_calibration(
            1000.0 + n, pinned, {PHONE: {"address": ADDRESS, "room": "Den"}}, {ADDRESS: {"den_radio": -60.0, "hall_radio": -70.0}}))
    assert coord._beacon_autocal_last == {PHONE: 1000.0 + MIN_SCANNER_SAMPLES - 1}


def _movement_with_a_fault() -> None:
    coord = _coord(**{DATA_MOVEMENT: SimpleNamespace(record=_raises_later)})
    coord._pending_room_changes = [(PHONE, "Den", "Hall")]
    asyncio.run(coord._record_movement({}))


SOLVER_CASES = {
    "presence:excluded_sources": _excluded_with_a_fault,
    "presence:note_steadiness": _steadiness_with_a_fault,
    "presence:smooth_kalman_settings": lambda: _smooth({"kalman_q": BAD}),
    "presence:smooth_path_loss_settings": lambda: _smooth({"path_loss_exp": BAD}),
    "presence:smooth_floor_attenuation": _smooth_a_room_heard_from_two_floors,
    "presence:smooth_adaptive_setting": lambda: _smooth(NOT_A_DICT),
    "presence:smooth_fusion_settings": lambda: _smooth(NOT_A_DICT),
    "presence:smooth_floor_transition": _smooth_a_change_of_floor,
    "presence:room_corroborated": _corroborate_with_a_fault,
    "presence:usual_move": _usual_move_with_a_fault,
    "presence:choice_setting": _choice_with_a_fault,
    "presence:room_floor_setting": _room_floor_setting_with_a_fault,
    "presence:prefer_knn_now": _prefer_with_a_fault,
    "presence:fusion_nudge": _nudge_with_a_fault,
    "presence:maybe_refresh_heldout": _heldout_with_a_fault,
    "presence:resolve_door_attenuation": _door_with_a_fault,
    "presence:run_automations": _automations_with_a_fault,
    "presence:beacon_cal_add_point": _auto_point_with_a_fault,
    "presence:record_movement": _movement_with_a_fault,
}


# ── The report's count of a poll ────────────────────────────────────────────

def _note_poll(settings: Any, **stores: Any) -> Any:
    """One poll of a house whose only device is a phone that a person named. Gives the report's window."""
    engine = MagicMock()
    engine.data = {DOMAIN: {DATA_SETTINGS: SimpleNamespace(data=settings), **stores}}
    engine.devices, engine.entities, engine.states, engine.config_entries = (
        ha_views.Devices(), ha_views.Entities(), ha_views.States(), ha_views.ConfigEntries())
    phone = {"key": PHONE, "kind": "ble", "address": ADDRESS, "age_s": 1.0, "room": "Den", "user_label": "iPhone",
             "address_type": "random"}
    phone_report.note_poll(engine, {PHONE: phone}, lambda key: True, now=1000.0, wall=1_790_000_000.0)
    return phone_report.window(engine)


def _classify_with_a_fault() -> None:
    assert _note_poll({"telemetry_enabled": True, "irk_devices": 7}).tracked == {}


def _count_with_a_fault() -> None:
    """The stored links between a phone's addresses lost their form."""
    assert len(_note_poll({"telemetry_enabled": True}, label_links=SimpleNamespace(links=7)).tracked) == 1


REPORT_CASES = {
    "phone_report:classify": _classify_with_a_fault,
    "phone_report:count": _count_with_a_fault,
    "phone_report:note_poll": lambda: _note_poll(NOT_A_DICT),
}


# ── The Bluetooth feed ──────────────────────────────────────────────────────

def _live() -> bluetooth_live.BluetoothLive:
    return bluetooth_live.BluetoothLive(MagicMock())


def _record(**content: Any) -> dict[str, Any]:
    """The record of a callback's reading."""
    return bluetooth_live._service_info_to_record(SimpleNamespace(
        **{"address": ADDRESS, "source": "den_radio", "rssi": -60, **content}))


def _list_record(**content: Any) -> dict[str, Any]:
    """The record of an entry of a receiver's own list."""
    return bluetooth_live._service_info_to_record_from_adv(
        ADDRESS, "den_radio", -60, SimpleNamespace(name="Tag"), SimpleNamespace(**content), bluetooth_live._now())


def _maker_data_with_a_fault() -> None:
    record = _record(manufacturer_data=7)
    assert record["address"] == ADDRESS and record["manufacturer_data"] == {}


def _service_data_with_a_fault() -> None:
    record = _record(service_data=7, manufacturer_data={76: b"\x01"})
    assert record["service_data"] == {} and list(record["manufacturer_data"]) == ["76"]


def _list_maker_data_with_a_fault() -> None:
    record = _list_record(manufacturer_data=7, service_data={"fe9f": b"\x01"})
    assert record["manufacturer_data"] == {} and list(record["service_data"]) == ["fe9f"]


def _list_service_data_with_a_fault() -> None:
    record = _list_record(service_data=7, manufacturer_data={76: b"\x01"})
    assert record["service_data"] == {} and list(record["manufacturer_data"]) == ["76"]


def _source_with_a_fault() -> None:
    assert _record(source=7)["source"] == "7"


def _address_type_with_a_fault() -> None:
    device = SimpleNamespace(details={"address_type": 0, "source": "den_radio"})
    assert bluetooth_live.address_type_of(device, _raises) is None


def _listener_with_a_fault() -> None:
    live, told = _live(), []
    live.listen(ADDRESS, _raises)
    live.listen(ADDRESS, told.append)
    packet = SimpleNamespace(address=ADDRESS)
    live.tell_listeners(packet)
    assert told == [packet], "the next listener still hears the packet"


def _last_advert_with_a_fault() -> None:
    """A receiver that keeps no time stamp. The first of the two questions to the manager raises."""
    live = _live()

    def _last(address: str, connectable: bool) -> None:
        if not connectable:
            raise RuntimeError("a made-up fault")

    receiver = SimpleNamespace(source="den_radio", discovered_devices_and_advertisement_data={
        ADDRESS: (SimpleNamespace(address=ADDRESS, name="Tag", details={}), SimpleNamespace(rssi=-60))})
    live.lists = SimpleNamespace(async_current_scanners=lambda: [receiver], async_last_service_info=_last)
    live._seed_from_discovered()
    assert list(live._seen_by_source[ADDRESS]) == ["den_radio"] and live.seed_method == "per_scanner"


def _list_with_a_fault() -> None:
    """An entry of a receiver's list whose time is a text."""
    live = _live()
    live.lists.entry(ADDRESS, "den_radio", -60, BAD, {"name": "Tag"})
    live._seed_from_discovered()
    assert live.seed_method == "deduplicated" and live.seed_error.startswith("scanner iteration: ")


def _seed_with_a_fault() -> None:
    """The bridge's wall clock is no time, so neither the read of the lists nor its end can be stamped."""
    clock = bluetooth_live.time
    before = clock.now, clock.wall
    live = _live()
    clock.set(0.0, float("nan"))
    try:
        live._seed_from_discovered()
    finally:
        clock.set(*before)
    assert live._last_reseed is None


FEED_CASES = {
    "ble:coerce_source": _source_with_a_fault,
    "ble:address_type_of": _address_type_with_a_fault,
    "ble:record_manufacturer": _maker_data_with_a_fault,
    "ble:record_service_data": _service_data_with_a_fault,
    "ble:adv_record_manufacturer": _list_maker_data_with_a_fault,
    "ble:adv_record_service_data": _list_service_data_with_a_fault,
    "ble:listener": _listener_with_a_fault,
    "ble:on_adv_sample": lambda: _live()._on_adv_sample(_BrokenAdvert()),
    "ble:on_adv": lambda: _live()._on_adv(_BrokenAdvert()),
    "ble:seed_last_info": _last_advert_with_a_fault,
    "ble:seed_scanner_iteration": _list_with_a_fault,
    "ble:seed_from_discovered": _seed_with_a_fault,
}

CASES = {**POLL_CASES, **SOLVER_CASES, **REPORT_CASES, **FEED_CASES}


@pytest.mark.parametrize("site, run", CASES.items(), ids=list(CASES))
def test_a_fault_on_the_hot_path_adds_one_to_its_count_and_nothing_else(site, run, caplog):
    """The poll, the smoothing, the report's count and the Bluetooth feed each go on after a fault. The helper `note`
    also keeps the error's text and its time, which costs more. On the hot path only the count changes."""
    assert site not in Q.COUNTS, "a name never counted before must not raise"
    with caplog.at_level(logging.INFO):
        run()
    kept = {row["site"]: row for row in Q.listing()}
    assert kept[site] == {"site": site, "count": 1, "type": "", "text": "", "at": None}
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING] == []
