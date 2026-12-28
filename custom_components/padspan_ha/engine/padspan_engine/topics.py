# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The state of each topic that the engine serves (CONVERSION_PLAN.md, section 6).

A topic replaces a legacy read that a screen repeats or keeps as its state.
`tools/conversion/tables/topics.json` names each topic with the legacy reads
that it replaces. A function here gives a topic's whole state as entities: an
object under its id for each thing that the legacy read listed. A stream
(streams.py) makes the snapshot and the deltas from that state.

A state holds nothing of one user. A signed link to a map's picture, which
the legacy read `maps_list` gave beside the maps, is for one user and one
session, so a client asks for it by a command.

NOT_YET names each topic of the table that no function serves yet. A test
holds the two lists to the table, so a topic cannot stay out of both.
"""
from __future__ import annotations

from typing import Any, Callable

from .const import DATA_CAPTURE, DATA_LOST_AND_FOUND, DATA_MAPS, DATA_MOVEMENT, DATA_SETTINGS, DOMAIN
from .context import Engine

Entities = dict[str, dict[str, Any]]


def _lost_and_found(engine: Engine, _role: str, _params: dict[str, Any]) -> Entities:
    """The last confirmed room of each device, with its time, under the device's key. The legacy read
    `lost_and_found_get` gave the same records as `records`."""
    store = engine.data.get(DOMAIN, {}).get(DATA_LOST_AND_FOUND)
    return dict(store.get_all()) if store is not None else {}


def _maps(engine: Engine, _role: str, _params: dict[str, Any]) -> Entities:
    """Each map under its id, as the legacy read `maps_list` gave it in `maps`."""
    store = engine.data.get(DOMAIN, {}).get(DATA_MAPS)
    if store is None:
        return {}
    return {str(entry["id"]): entry for entry in store.list_maps() if isinstance(entry, dict) and entry.get("id")}


# How many room changes the topic `movement` holds. The legacy Follow page asked for the last 60 of its device.
MOVEMENT_LIMIT = 60


def _movement(engine: Engine, _role: str, params: dict[str, Any]) -> Entities:
    """The last room changes of one device, which the parameter `device` names, as the legacy read
    `movement_history_get` gave them in `entries` for that device. A room change has no id of its own, so its
    entity's id is its time. Two changes of one device at one time get the ids `<time>` and `<time>#2`. With no
    device, the topic is empty: a list of each device's changes is a page that a client asks for by a command."""
    store = engine.data.get(DOMAIN, {}).get(DATA_MOVEMENT)
    device = str(params.get("device") or "")
    if store is None or not device:
        return {}
    found: Entities = {}
    for entry in store.get_history(device=device, limit=MOVEMENT_LIMIT):
        if not isinstance(entry, dict):
            continue
        key, number = str(entry.get("ts")), 1
        while key in found:
            number += 1
            key = f"{entry.get('ts')}#{number}"
        found[key] = entry
    return found


ENTRY = "entry"


def _status(engine: Engine, _role: str, _params: dict[str, Any]) -> Entities:
    """What the header and Health show of the integration's state: one entity `entry`, with the fields of the holder
    under the key `coordinator` (coordinator.py). The legacy read `status` gave the same object as the one item of
    `entries`. The fields are the config entry's scan interval and cloud values, which the bridge sends, the saved
    room list, and the time of the last start or of the last change of that list. With no holder, before the
    engine's start, the topic is empty, as the legacy read gave no entry."""
    from .const import DATA_COORDINATOR  # noqa: PLC0415

    coord = engine.data.get(DOMAIN, {}).get(DATA_COORDINATOR)
    return {ENTRY: coord.as_dict()} if coord is not None and hasattr(coord, "as_dict") else {}


STATUS = "status"
SESSION = "session:"


def _capture(engine: Engine, _role: str, _params: dict[str, Any]) -> Entities:
    """The signal capture's state and its sessions. The entity `status` holds what the legacy read `capture_status`
    gave: the recorder's live state, and `enabled`, the setting that allows a capture. Each session of the legacy
    read `capture_list` is an entity under `session:<its id>`. A client orders the sessions by their start, `t0`."""
    held = engine.data.get(DOMAIN, {})
    store, settings = held.get(DATA_CAPTURE), held.get(DATA_SETTINGS)
    status = store.status() if store is not None else {
        "recording": False, "session_id": "", "frames": 0, "objects": 0, "bytes": 0, "sources": 0, "gt_room": "",
        "truncated": 0, "started_ts": 0, "ends_ts": 0}
    status["enabled"] = (getattr(settings, "data", None) or {}).get("rssi_capture_enabled") is True
    found: Entities = {STATUS: status}
    for session in (store.list_sessions() if store is not None else []):
        if session.get("id"):
            found[f"{SESSION}{session['id']}"] = session
    return found


DEVICES = "devices"
DEVICE = "device:"
OBJECTS = "objects"
SNAPSHOT = "snapshot"
ORDER = "order"
_DEVICES_ENTITIES = "_devices_entities"


def devices_entities(snap: dict[str, Any]) -> Entities:
    """The screen's copy of the live snapshot (snapshot_builder.screen_copy) as entities. The legacy read
    `live_snapshot` gave the whole object as `snapshot`, and a client makes that object again with `snapshot_of`.

    - `device:<key>`: one device of `objects.list`, with each field that the legacy object had. A second device
      with the same key gets the id `device:<key>#2`.
    - `objects`: each other field of the `objects` part, such as the summary and the receivers' own beacons, and
      `order`, the device entities' ids in the order of the legacy list.
    - `snapshot`: each other top-level field, such as the radios, the map of each room's tags and the calibration
      status.
    """
    found: Entities = {}
    objects = snap.get(OBJECTS) if isinstance(snap.get(OBJECTS), dict) else {}
    order: list[str] = []
    for device in objects.get("list") or []:
        if not isinstance(device, dict):
            continue
        key, number = f"{DEVICE}{device.get('key')}", 1
        while key in found:
            number += 1
            key = f"{DEVICE}{device.get('key')}#{number}"
        found[key] = device
        order.append(key)
    found[OBJECTS] = {**{name: value for name, value in objects.items() if name != "list"}, ORDER: order}
    found[SNAPSHOT] = {name: value for name, value in snap.items() if name != OBJECTS}
    return found


def snapshot_of(entities: Entities) -> dict[str, Any]:
    """The legacy `snapshot` object from the entities of the topic `devices`: what a client shows. A field with the
    value null in the legacy object is not in an entity, so it is not in the result (streams.py)."""
    objects = dict(entities.get(OBJECTS) or {})
    order = objects.pop(ORDER, [])
    return {**(entities.get(SNAPSHOT) or {}), OBJECTS: {**objects, "list": [entities[key] for key in order if key in entities]}}


def _devices(engine: Engine, _role: str, _params: dict[str, Any]) -> Entities:
    """Each device that the engine follows, with its room, its place and its signal, and the other parts of the
    legacy read `live_snapshot`. The state is the engine's last screen copy, which the engine's process makes after
    each poll of the solver while a stream of this topic, of `people` or of `receivers` is open. The function gives the same object until the next
    copy, so the process knows with no comparison that a window has no change."""
    from .snapshot_builder import SCREEN_COPY  # noqa: PLC0415 - the build's module is large, and a topic that no client reads needs none of it

    held = engine.data.get(DOMAIN, {})
    snap = held.get(SCREEN_COPY)
    if not isinstance(snap, dict):
        return {}
    made = held.get(_DEVICES_ENTITIES)
    if made is None or made[0] is not snap:
        made = held[_DEVICES_ENTITIES] = (snap, devices_entities(snap))
    return made[1]


async def _prepare_devices(engine: Engine) -> None:
    from .snapshot_builder import refresh_screen_copy  # noqa: PLC0415

    await refresh_screen_copy(engine)


def _release_devices(engine: Engine) -> None:
    """Drops the screen's copy and the entities that each topic of the copy made from it. The process runs it when
    no stream of `devices`, `people` or `receivers` is open (SHARED_STATE)."""
    from .snapshot_builder import SCREEN_COPY  # noqa: PLC0415

    held = engine.data.get(DOMAIN, {})
    held.pop(SCREEN_COPY, None)
    held.pop(_DEVICES_ENTITIES, None)
    held.pop(_PEOPLE_ENTITIES, None)
    held.pop(_RECEIVERS_ENTITIES, None)


PEOPLE = "people"
_PEOPLE_ENTITIES = "_people_entities"
SLIM_SENT = "snapshot_slim_sent"


def people_entities(engine: Engine, snap: dict[str, Any]) -> Entities:
    """The slim copy of the screen's copy as entities, in the form of `devices_entities`. The setting
    `followed_addrs` gives the followed addresses, in upper case, as the legacy read made the set. On a fault of
    the slim copy, the quiet-error site `snapshot:ws_slim` counts it, and the entities hold the whole copy, as the
    legacy read then sent the whole copy. Each slim copy counts the event `snapshot_slim_sent` once."""
    from .quiet_errors import note as _quiet_error  # noqa: PLC0415
    from .report import bump  # noqa: PLC0415
    from .snapshot_builder import slim_snapshot  # noqa: PLC0415

    made = snap
    try:
        settings = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
        followed = {str(f).upper() for f in ((settings.data if settings else {}).get("followed_addrs") or []) if f}
        made = slim_snapshot(snap, followed)
        bump(engine, SLIM_SENT)
    except Exception:  # noqa: BLE001 - the whole copy goes instead, as in the legacy read
        _quiet_error("snapshot:ws_slim")
    return devices_entities(made)


def _people(engine: Engine, _role: str, _params: dict[str, Any]) -> Entities:
    """The slim set for a wall screen that draws people: each device that is no bare Bluetooth address, and each
    bare one that is identified, labelled, followed or placed in a room. The advertisement list is empty, the counts
    of `objects.summary` stay, and the field `slim` holds the two counts. A client makes the legacy slim object with
    `snapshot_of`. Each role gets the same content.

    The legacy read `live_snapshot` gave the slim copy when a screen asked for it and the setting
    `optimize_for_scale` was on. The engine serves this topic whatever that setting holds: a client chooses its
    topic, and the rule of the setting is the client's (CONVERSION_PLAN.md, section 6).

    The state comes from the screen's copy of the topic `devices`. The function gives the same object until the next
    copy. The legacy read counted `snapshot_slim_sent` once for each screen at each poll. One stream can serve many
    screens, so the engine counts once for each new copy that a stream of this topic reads."""
    from .snapshot_builder import SCREEN_COPY  # noqa: PLC0415

    held = engine.data.get(DOMAIN, {})
    snap = held.get(SCREEN_COPY)
    if not isinstance(snap, dict):
        return {}
    made = held.get(_PEOPLE_ENTITIES)
    if made is None or made[0] is not snap:
        made = held[_PEOPLE_ENTITIES] = (snap, people_entities(engine, snap))
    return made[1]


RECEIVERS = "receivers"
RECEIVER = "receiver:"
_RECEIVERS_ENTITIES = "_receivers_entities"


def receivers_entities(snap: dict[str, Any]) -> Entities:
    """The receivers of the screen's copy, the list `ble.radios`, as entities. Each record is an entity
    `receiver:<source>`, and a second record with the same source gets the id `receiver:<source>#2`. The entity
    `receivers` holds `order`, the receiver entities' ids in the order of the list, and nothing else."""
    ble = snap.get("ble") if isinstance(snap.get("ble"), dict) else {}
    found: Entities = {}
    order: list[str] = []
    for radio in ble.get("radios") or []:
        if not isinstance(radio, dict):
            continue
        key, number = f"{RECEIVER}{radio.get('source')}", 1
        while key in found:
            number += 1
            key = f"{RECEIVER}{radio.get('source')}#{number}"
        found[key] = radio
        order.append(key)
    found[RECEIVERS] = {ORDER: order}
    return found


def receivers_of(entities: Entities) -> list[dict[str, Any]]:
    """The legacy list `ble.radios` from the entities of the topic `receivers`. A field with the value null in the
    legacy list is not in an entity, so it is not in the result (streams.py)."""
    order = (entities.get(RECEIVERS) or {}).get(ORDER) or []
    return [entities[key] for key in order if key in entities]


def _receivers(engine: Engine, _role: str, _params: dict[str, Any]) -> Entities:
    """Each receiver of the house with its live state, as the legacy read `live_snapshot` gave it in `ble.radios`.
    Each role gets the same content. The state comes from the screen's copy of the topic `devices`, and the function
    gives the same object until the next copy."""
    from .snapshot_builder import SCREEN_COPY  # noqa: PLC0415

    held = engine.data.get(DOMAIN, {})
    snap = held.get(SCREEN_COPY)
    if not isinstance(snap, dict):
        return {}
    made = held.get(_RECEIVERS_ENTITIES)
    if made is None or made[0] is not snap:
        made = held[_RECEIVERS_ENTITIES] = (snap, receivers_entities(snap))
    return made[1]


MAP = "map"


def _map(engine: Engine, _role: str, params: dict[str, Any]) -> Entities:
    """One map, which the parameter `id` names: one entity `map`, with the fields of the record that the topic `maps`
    gives under that id. With no id, with an id that no map has, and with no store, the topic is empty, so a deleted
    map gives a delta that removes the entity. Each role gets the same content."""
    store = engine.data.get(DOMAIN, {}).get(DATA_MAPS)
    map_id = str(params.get("id") or "")
    if store is None or not map_id:
        return {}
    entry = store.get_map(map_id)
    return {MAP: entry} if isinstance(entry, dict) else {}


GUESTS = "guests"
_GUESTS_WHOLE = "_guests_whole"
_GUESTS_ENTITIES = "_guests_entities"
ADMINISTRATOR = "administrator"


def _guests(engine: Engine, role: str, _params: dict[str, Any]) -> Entities:
    """The guest tags, the stays, and the visitors who are in the house now: one entity `guests`, with the fields of
    the two legacy reads `guests_get` and `guests_here`. An administrator gets each field. A member gets each field
    while the setting Enhanced security is off, and `enabled` alone while it is on, as the legacy reads gave a
    member. The state is what the engine's process made last (`PREPARE`), at most once in 10s (`PREPARE_EVERY_S`),
    and the function gives the same object until the next one, or until the setting changes what a member gets."""
    from .ws_common import enhanced_security_on  # noqa: PLC0415

    held = engine.data.get(DOMAIN, {})
    whole = held.get(_GUESTS_WHOLE)
    if not isinstance(whole, dict):
        return {}
    full = role == ADMINISTRATOR or not enhanced_security_on(engine)
    made = held.get(_GUESTS_ENTITIES)
    if made is None or made[0] is not whole:
        made = held[_GUESTS_ENTITIES] = (whole, {})
    if full not in made[1]:
        made[1][full] = {GUESTS: whole if full else {"enabled": whole.get("enabled")}}
    return made[1][full]


async def _prepare_guests(engine: Engine) -> None:
    """The whole state, as an administrator gets it: the legacy read `guests_get`, which reads the live snapshot,
    and the visitors of the legacy read `guests_here`."""
    from .ws_guests import guests_get, guests_here  # noqa: PLC0415

    whole = await guests_get(engine)
    whole["here"] = guests_here(engine, True)["here"]
    engine.data.setdefault(DOMAIN, {})[_GUESTS_WHOLE] = whole


def _release_guests(engine: Engine) -> None:
    held = engine.data.get(DOMAIN, {})
    held.pop(_GUESTS_WHOLE, None)
    held.pop(_GUESTS_ENTITIES, None)


SETUP = "setup"
_SETUP_WHOLE = "_setup_whole"
_SETUP_ENTITIES = "_setup_entities"
# What a member's stream holds, by the topic table: the phones. The tips are for a person who can make the fix.
SETUP_MEMBER_FIELDS = ("phones",)


def _setup(engine: Engine, role: str, _params: dict[str, Any]) -> Entities:
    """What Setup and the Overview show of the house's readiness: one entity `setup`, with the fields of the two
    legacy reads `setup_phones` and `setup_tips`. An administrator gets each field: the phones that PadSpan follows
    as a person's, the accuracy tips that apply, and the plans that the tip `plan_shape` names. A member gets the
    phones alone, as the legacy read of the tips gave a member none. The state is what the engine's process made
    last (`PREPARE`), and the function gives the same object for a role until the next one."""
    held = engine.data.get(DOMAIN, {})
    whole = held.get(_SETUP_WHOLE)
    if not isinstance(whole, dict):
        return {}
    full = role == ADMINISTRATOR
    made = held.get(_SETUP_ENTITIES)
    if made is None or made[0] is not whole:
        made = held[_SETUP_ENTITIES] = (whole, {})
    if full not in made[1]:
        made[1][full] = {SETUP: whole if full else {name: whole[name] for name in SETUP_MEMBER_FIELDS if name in whole}}
    return made[1][full]


async def _prepare_setup(engine: Engine) -> None:
    """The whole state, as an administrator gets it: the legacy read `setup_tips`, and the legacy read
    `setup_phones`, which asks the resolver of the phone keys."""
    from .setup_checks import setup_phones_get, setup_tips_get  # noqa: PLC0415

    whole = setup_tips_get(engine)
    whole["phones"] = (await setup_phones_get(engine))["phones"]
    engine.data.setdefault(DOMAIN, {})[_SETUP_WHOLE] = whole


def _release_setup(engine: Engine) -> None:
    held = engine.data.get(DOMAIN, {})
    held.pop(_SETUP_WHOLE, None)
    held.pop(_SETUP_ENTITIES, None)


OCCUPANCY = "occupancy"
_OCCUPANCY_STATE = "_occupancy_state"


def _occupancy(engine: Engine, _role: str, _params: dict[str, Any]) -> Entities:
    """How many people are in the building and in each room: one entity `occupancy`, with the fields of the legacy
    read `occupancy_estimate`. Each role gets the same fields, as the legacy read gave each user. The state is what
    the engine's process made last (`PREPARE`), and the function gives the same object until the next one."""
    made = engine.data.get(DOMAIN, {}).get(_OCCUPANCY_STATE)
    return made if isinstance(made, dict) else {}


async def _prepare_occupancy(engine: Engine) -> None:
    """The legacy read `occupancy_estimate`. It reads the live advertisements and the views of Home Assistant, and it
    sends samples to the performance sampler, so it is no read of a store, and the process runs it."""
    from .ws_occupancy import compute_occupancy_estimate  # noqa: PLC0415

    estimate = await compute_occupancy_estimate(engine)
    engine.data.setdefault(DOMAIN, {})[_OCCUPANCY_STATE] = {OCCUPANCY: estimate}


def _release_occupancy(engine: Engine) -> None:
    engine.data.get(DOMAIN, {}).pop(_OCCUPANCY_STATE, None)


CALIBRATION = "calibration"
_CALIBRATION_STATE = "_calibration_state"
# The field of the legacy read that no stream holds: each calibration point with its readings is bulk data, and a
# client reads the points in pages with the command `calibration_points`.
CALIBRATION_BY_COMMAND = ("points",)
POINTS_REVISION = "points_revision"


def _calibration(engine: Engine, _role: str, _params: dict[str, Any]) -> Entities:
    """The calibration model's figures, the held-out result, the radio model, and the counts of the automatic
    points: one entity `calibration`, with the fields of the legacy read `calibration_get` but `points`. In place of
    the points it holds `points_revision`, the calibration store's number that goes up at each change of the points:
    a client asks the paged command `calibration_points` again when the number changes. The state is what the
    engine's process made last (`PREPARE`), and the function gives the same object until the next one."""
    made = engine.data.get(DOMAIN, {}).get(_CALIBRATION_STATE)
    return made if isinstance(made, dict) else {}


async def _prepare_calibration(engine: Engine) -> None:
    """The legacy read `calibration_get`. It loads the calibration store where the engine did not load it yet, it
    brings the record of the shared Beacons up to date, and its held-out result starts a run in the background when
    the result is stale. So it is no read of a store, and the process runs it."""
    from .ws_calibration import _get_cal_store, calibration_get  # noqa: PLC0415

    read = await calibration_get(engine)
    fields = {name: value for name, value in read.items() if name not in CALIBRATION_BY_COMMAND}
    fields[POINTS_REVISION] = (await _get_cal_store(engine)).points_revision
    engine.data.setdefault(DOMAIN, {})[_CALIBRATION_STATE] = {CALIBRATION: fields}


def _release_calibration(engine: Engine) -> None:
    engine.data.get(DOMAIN, {}).pop(_CALIBRATION_STATE, None)


MODEL = "model"


def _model(engine: Engine, _role: str, _params: dict[str, Any]) -> Entities:
    """The house model, as the legacy read `model_get` gave it: one entity `model`, with a field for each field of
    that read. A save of a room, a receiver, a wall or a map's placement changes one field, and the delta holds that
    field alone."""
    from .ws_model import model_get  # noqa: PLC0415 - the stores' modules load at the engine's start, not for a topic's table

    return {MODEL: model_get(engine)}


SETTINGS = "settings"
CPU_PINNING = "cpu_pinning_supported"
# The setting that holds each phone whose key PadSpan knows, and the field of a phone's record that holds the key.
PHONE_KEYS = "irk_devices"
PHONE_KEY_FIELD = "irk_hex"


def _settings(engine: Engine, role: str, _params: dict[str, Any]) -> Entities:
    """What the legacy read `settings_get` gave, as two entities. The entity `settings` holds a field for each key
    of the engine's settings store, so a save changes one field and the delta holds that field alone. The entity
    `cpu_pinning_supported` holds in `value` whether the engine's host can pin a thread to a core.

    No stream holds a key that belongs to the bridge, and each licence key is such a key: the bridge serves its own
    keys. A save can put such a key into the store's memory until the next start, so the function reads each key's
    owner. An administrator's stream holds the phones of `irk_devices` as the store holds them. A member's stream
    holds each phone's record without the phone's key, as the legacy read gave it to a member."""
    from .presence_coordinator import PresenceCoordinator  # noqa: PLC0415 - the stores' modules load at the engine's start
    from .storage.importer import belongs_to_the_bridge  # noqa: PLC0415

    store = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    if store is None:
        return {}
    # The legacy read ran the Live Aboard default before its answer (settings_store.free_basics_3d_once). The state
    # function cannot wait, so it starts the rule as a task, and the next state holds what the rule changed.
    from .settings_store import free_basics_3d_start  # noqa: PLC0415

    free_basics_3d_start(engine)
    fields = {key: value for key, value in store.data.items() if not belongs_to_the_bridge(key)}
    if role != ADMINISTRATOR:
        fields[PHONE_KEYS] = [{name: value for name, value in record.items() if name != PHONE_KEY_FIELD}
                              for record in fields.get(PHONE_KEYS) or [] if isinstance(record, dict)]
    return {SETTINGS: fields, CPU_PINNING: {"value": PresenceCoordinator.cpu_pinning_supported()}}


HOUSE3D = "house3d"
_HOUSE3D_STATE = "_house3d_state"
# The add-on whose gate decides the furniture of the scanned plans: Advanced map creation.
SCAN_PIECES_ADDON = "maps"


def _house3d(engine: Engine, _role: str, _params: dict[str, Any]) -> Entities:
    """The 3D house of Live Aboard: one entity `house3d`, with the fields of the legacy read `house3d_get` that the
    engine makes. `enabled` is the switch, `data` is the 3D file with no owner token of a shared piece, `writable`
    says whether this version can write the file, and `counts` holds the count of each section. `scan_pieces` holds
    the furniture of the scanned plans, and `models` holds the catalog entry of each furniture model that a piece
    names. Each of these two fields is absent while it holds nothing. Each role gets the same fields, as the legacy
    read gave each user. The state is what the engine's process made last (`PREPARE`), and the function gives the
    same object until the next one."""
    made = engine.data.get(DOMAIN, {}).get(_HOUSE3D_STATE)
    return made if isinstance(made, dict) else {}


async def _prepare_house3d(engine: Engine) -> None:
    """The legacy read `house3d_get`, without the two fields that the bridge's module of the robot vacuum makes. It
    loads the 3D store where the engine did not load it yet, and it reads the catalog file of each model library in
    a worker thread. So it is no read of a store, and the process runs it. A file that the store cannot read raises
    ReadFailed, and the first stream then gets a resync with the reason `not_ready`. The furniture of the scanned
    plans and the models are guides to draw: an error in one of them costs that field alone, as in the legacy read."""
    from .house3d_library import without_tokens  # noqa: PLC0415
    from .house3d_models import _config_dir, models_for  # noqa: PLC0415
    from .house3d_store import async_get_store, enabled, writable  # noqa: PLC0415
    from .licence import hass_addon_gate  # noqa: PLC0415
    from .quiet_errors import note as _quiet_error  # noqa: PLC0415
    from .ws_house3d_import import scan_pieces  # noqa: PLC0415

    store = await async_get_store(engine)
    data = store.data
    fields = {"enabled": enabled(engine), "data": without_tokens(data), "writable": writable(data), "counts": store.counts()}
    try:
        pieces = scan_pieces(engine) if hass_addon_gate(engine, SCAN_PIECES_ADDON) else None
        if pieces:
            fields["scan_pieces"] = pieces
    except Exception:  # noqa: BLE001 - a guide to draw, and the file is what the view came for
        _quiet_error("topics:house3d_scan_pieces")
    try:
        models = await engine.async_add_executor_job(models_for, _config_dir(engine), data)
        if models["items"]:
            fields["models"] = models
    except Exception:  # noqa: BLE001 - a model to draw, and the file is what the view came for
        _quiet_error("topics:house3d_models")
    engine.data.setdefault(DOMAIN, {})[_HOUSE3D_STATE] = {HOUSE3D: fields}


def _release_house3d(engine: Engine) -> None:
    engine.data.get(DOMAIN, {}).pop(_HOUSE3D_STATE, None)


TOPICS: dict[str, Callable[[Engine, str, dict[str, Any]], Entities]] = {
    CALIBRATION: _calibration,
    "capture": _capture,
    DEVICES: _devices,
    GUESTS: _guests,
    HOUSE3D: _house3d,
    "lost_and_found": _lost_and_found,
    MAP: _map,
    "maps": _maps,
    MODEL: _model,
    "movement": _movement,
    OCCUPANCY: _occupancy,
    PEOPLE: _people,
    RECEIVERS: _receivers,
    SETTINGS: _settings,
    SETUP: _setup,
    "status": _status,
}
# Each topic that only an administrator may read, by the topic table. The bridge checks the rule before it sends a
# subscribe, and the engine checks it again, because a frame is no proof of the role.
ADMINISTRATOR_ONLY = ("capture",)
# Each topic whose content differs by the stream's role, by the topic table: each role may read it, and a member's
# stream holds the fields that the legacy reads gave a member.
BY_ROLE = (GUESTS, SETTINGS, SETUP)
# Each topic of the engine in the topic table that no function serves yet.
NOT_YET: tuple[str, ...] = ()
# A topic whose state the engine makes, and does not only read from a store. `PREPARE` makes the state: the process
# awaits it before the first stream's snapshot, and then after each poll of the solver and after each command that
# is no read (commands.READS), while a stream of the topic is open. `RELEASE` drops the state when the topic's last stream closes, so the engine makes nothing for a topic that
# no client reads. The state function of such a topic gives the same object until the next `PREPARE`.
PREPARE: dict[str, Callable[[Engine], Any]] = {
    CALIBRATION: _prepare_calibration, DEVICES: _prepare_devices, GUESTS: _prepare_guests, HOUSE3D: _prepare_house3d,
    OCCUPANCY: _prepare_occupancy, SETUP: _prepare_setup}
RELEASE: dict[str, Callable[[Engine], None]] = {
    CALIBRATION: _release_calibration, DEVICES: _release_devices, GUESTS: _release_guests, HOUSE3D: _release_house3d,
    OCCUPANCY: _release_occupancy, SETUP: _release_setup}
# A topic whose state comes from the state that the engine makes for another topic of PREPARE, with the name of that
# topic. For such a topic the process uses the other topic's `PREPARE` and `RELEASE`, and it counts the streams of
# both as one. So one poll makes one screen's copy for `devices`, `people` and `receivers`, and the copy stays while a
# stream of one of them is open. The screen's copy also writes a Lost and Found room, so one copy for each poll is a
# rule.
SHARED_STATE: dict[str, str] = {PEOPLE: DEVICES, RECEIVERS: DEVICES}
# A topic whose legacy read a screen repeated at its own interval, with that interval in seconds. After a poll of the
# solver, such a topic gets a new state only when that many seconds passed since the engine last made it. The first
# stream of the topic always gets a new state. A topic that is not in the table gets a new state after each poll.
# The legacy Guests view read again when its copy was older than 10s, and the legacy Atlas read the visitors every
# 15s. The read of the guests makes a live snapshot when the engine holds no new one. The topic `setup` is not in the
# table: its state takes less than 1ms on a house of 30 receivers, and the legacy Setup read the phones at each visit.
# No poll of the solver changes the 3D house. The legacy Live Aboard read it when its view opened and after each
# change of its own. A command changes the file, the switch, a plan's placement and a model library. The licence's
# answer arrives as an input and decides the furniture of the scanned plans, so the interval limits the age of that
# field. The 3D file can be large, and a window encodes a new state whole, so the engine does not make it at each poll.
PREPARE_EVERY_S: dict[str, float] = {GUESTS: 10.0, HOUSE3D: 30.0, OCCUPANCY: 30.0}
# After a command that changed something, the process makes the state of each open topic of PREPARE again at once,
# as the legacy panel read again at once after a command of its own. A topic of PREPARE_EVERY_S gets that state only
# when this table names it. The legacy Guests view read again after each of its commands. The legacy Overview read
# the occupancy estimate every 30s and at no other time. The legacy Live Aboard read the 3D house again after each
# change of its own.
PREPARE_AFTER_A_COMMAND: tuple[str, ...] = (GUESTS, HOUSE3D)


def state(engine: Engine, topic: str, role: str, params: dict[str, Any] | None = None) -> Entities:
    """The whole state of a topic for one role. KeyError for a topic that no function serves, and PermissionError
    for a role that may not read the topic."""
    source = TOPICS[topic]
    if topic in ADMINISTRATOR_ONLY and role != "administrator":
        raise PermissionError(f"the topic {topic} is for an administrator")
    return source(engine, role, dict(params or {}))
