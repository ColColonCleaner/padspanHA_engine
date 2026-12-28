# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The messages of the contract's fixed part, as plain dataclasses.

A message is the payload of a frame, as a JSON object. `to_dict` and
`from_dict` turn a message into such an object and back. `from_dict` skips a
key that the class does not know and fills a missing field from its default,
so a newer side's extra field breaks no older reader. A field with no default
must be present.

    frame kind    message       direction
    INIT          Init          bridge to engine, the first frame
    COMMAND       Command       bridge to engine; the frame's stream field holds the request's number
    SUBSCRIBE     Subscribe     bridge to engine; the frame's stream field holds the stream's number
    SHUTDOWN      Shutdown      bridge to engine
    HELLO         Hello         engine to bridge, the first frame
    HEARTBEAT     Heartbeat     engine to bridge, each second
    REPLY         Reply         engine to bridge; the frame's stream field holds the request's number
    SNAPSHOT      Snapshot      engine to bridge, on the stream of the frame; the bridge passes it to each client
    DELTA         Delta         engine to bridge, on the stream of the frame; the bridge passes it to each client
    RESYNC        Resync        engine to bridge, on the stream of the frame; the bridge passes it to each client
    BATCH         Batch         bridge to engine, the advertisements of one window
    INPUT         Input         bridge to engine, one fact from Home Assistant
    POLL          Poll          engine to bridge, after each poll of the solver, with the stream and the seq 0

Two more messages go between a client and the bridge, and no frame carries
them: SubscribeRequest and Ack. MESSAGES lists every class, for the tool that
writes the schema and the client's types.
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import Any, TypeVar

T = TypeVar("T")


class ContractError(ValueError):
    """A payload that is no message of its class: no object, or a field with no default is missing."""


def to_dict(message: Any) -> dict[str, Any]:
    """The JSON object of a message."""
    if not dataclasses.is_dataclass(message) or isinstance(message, type):
        raise ContractError(f"{type(message).__name__} is no message")
    return dataclasses.asdict(message)


def from_dict(cls: type[T], data: Any) -> T:
    """The message of a JSON object. An unknown key is skipped, and a missing field takes its default."""
    if not isinstance(data, dict):
        raise ContractError(f"a {cls.__name__} is an object, and the payload is a {type(data).__name__}")
    values: dict[str, Any] = {}
    for item in dataclasses.fields(cls):  # type: ignore[arg-type]
        if item.name in data:
            values[item.name] = data[item.name]
        elif item.default is dataclasses.MISSING and item.default_factory is dataclasses.MISSING:
            raise ContractError(f"a {cls.__name__} needs the field {item.name}")
    return cls(**values)


@dataclass(frozen=True, slots=True)
class Init:
    """What the engine needs before it does anything: where its data lives, and Home Assistant's own settings."""

    config_dir: str
    data_dir: str
    contract_version: int
    time_zone: str = "UTC"
    unit_system: str = "metric"
    language: str = "en"
    latitude: float | None = None
    longitude: float | None = None


@dataclass(frozen=True, slots=True)
class Hello:
    """The engine's first frame. The epoch changes at each engine start."""

    contract_version: int
    epoch: int
    pid: int = 0


@dataclass(frozen=True, slots=True)
class Heartbeat:
    """Proof of life. `uptime_s` counts from the engine's start."""

    uptime_s: float = 0.0


@dataclass(frozen=True, slots=True)
class Command:
    """One command for the engine. `type` is the command's name, such as `padspan_ha/maps_list`."""

    type: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Reply:
    """The answer to one command. `error` is empty when `ok` is true.

    A refusal with a value in its sentence also holds `translation_key`, the sentence's template, and
    `translation_placeholders`, the values. They are the fields of the same names of Home Assistant's error message,
    and the bridge sends them on with the integration's domain, so a client says the sentence in its own language.
    `error` holds the English sentence with the values filled in."""

    ok: bool
    result: Any = None
    error: str = ""
    code: str = ""
    translation_key: str = ""
    translation_placeholders: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Subscribe:
    """A request for one stream: a topic for one class and one role, with the topic's parameters.

    `since_seq` and `epoch` are 0 for a new subscription. A client that comes back gives both, and it gets the
    deltas that it missed when the engine still holds them.
    """

    topic: str
    client_class: str = "desktop"
    role: str = "member"
    params: dict[str, Any] = field(default_factory=dict)
    since_seq: int = 0
    epoch: int = 0


@dataclass(frozen=True, slots=True)
class Snapshot:
    """The whole state of one stream: each entity by its id. It is the first event of a subscription.

    The frame's header carries the same `seq`. The payload carries it too, because the bridge passes the payload's
    bytes to each client with no decode, and a client needs the number.
    """

    seq: int
    epoch: int
    entities: dict[str, dict[str, Any]] = field(default_factory=dict)
    event: str = "snapshot"


@dataclass(frozen=True, slots=True)
class Delta:
    """What changed on one stream since the event before it.

    `upserts` holds each new or changed entity by its id, and a changed entity carries only its changed fields.
    `removals` holds the id of each entity that left.

    A field that left an entity comes with the value null, because a delta cannot say in another way that a field
    is gone. So a client takes a field with the value null as a field that is not there, and a snapshot holds no
    null field.
    """

    seq: int
    epoch: int
    upserts: dict[str, dict[str, Any]] = field(default_factory=dict)
    removals: list[str] = field(default_factory=list)
    event: str = "delta"


@dataclass(frozen=True, slots=True)
class Resync:
    """The engine cannot serve the stream from the client's seq, and the client takes a new snapshot.

    `reason` is one of RESYNC_REASONS. After `behind` and `epoch`, a new subscribe gives a snapshot. After
    `not_ready`, the engine has not made its stores yet, and the bridge subscribes again after the engine's start.
    The engine gives the same reason for a topic whose state it could not make at that moment, and the bridge
    subscribes again later. After `unknown_topic`, `bad_request` and `not_allowed`, a new subscribe gives the same answer, so the bridge
    sends none. `not_allowed` says that the stream's role may not read the topic.
    """

    reason: str = ""
    epoch: int = 0
    event: str = "resync"


# Why the engine sends a resync: the ring does not reach back to the client's seq, the client's epoch is another
# engine start's, the engine has not made its stores yet, the engine serves no such topic, the subscribe frame does
# not fit the stream that holds its number, or the stream's role may not read the topic.
RESYNC_BEHIND = "behind"
RESYNC_EPOCH = "epoch"
RESYNC_NOT_READY = "not_ready"
RESYNC_UNKNOWN_TOPIC = "unknown_topic"
RESYNC_BAD_REQUEST = "bad_request"
RESYNC_NOT_ALLOWED = "not_allowed"
RESYNC_REASONS = (RESYNC_BEHIND, RESYNC_EPOCH, RESYNC_NOT_READY, RESYNC_UNKNOWN_TOPIC, RESYNC_BAD_REQUEST, RESYNC_NOT_ALLOWED)

@dataclass(frozen=True, slots=True)
class Batch:
    """The advertisements of one ingest window, 100ms by default.

    `now` is the bridge's monotonic clock when it made the batch, and `wall` is its wall clock, both in seconds.
    The engine works each age out from these two and never from its own clock, so a replay of a recorded stream
    gives the same ages. The bridge sends the batch of each window, also when the window holds no record. A reading's
    age at a solve comes from the clocks of the newest batch, so those clocks must move in a quiet window too.

    A record is a list, to keep a batch small. Its places, in this order:

        path      how the reading arrived, one of the PATH_ numbers below
        address   the device's address
        source    the receiver that heard it
        rssi      the signal strength in dBm, or null
        time      the advertisement's time on the clock of `now`, or null when the receiver keeps no time
        data      the advertisement's content as an object with the keys of ADVERT_KEYS, or null for the last
                  content of that path, address and source

    A record ends after its last place with a value. The legacy feed treats each path in its own way
    (CONVERSION_PLAN.md, section 7), so the engine must know the path:

        PATH_CALLBACK   Home Assistant's general callback: the cache record and a sample for the median
        PATH_SAMPLE     the callback for one address: a sample for the median alone
        PATH_LIST       an entry of the receiver's own list that is new or changed: the engine's copy of that list
        PATH_LIST_END   an entry that left the receiver's own list

    When the bridge may send null for the content. On the two callback paths, when the content equals the last
    one and the bridge sent that one less than CONTENT_RESEND_S before, on the clock of `now`. The engine holds
    a content for CONTENT_HOLD_S after it arrived, so neither side's table grows with each address that passes.
    On the list path, when the content equals the entry's last one. An entry that left a list and comes back
    carries its content again.

    The time of a list entry is the receiver's own time stamp for the address. For a receiver that keeps no
    stamp, the bridge gives the time of Home Assistant's last advertisement for the address when that receiver
    heard it, and null otherwise.

    `lists_read` is null in a batch of readings alone. In the batch in which the bridge read each receiver's own
    list to its end, it names the source of each receiver that the bridge read, in the bridge's order, also a
    receiver with an empty list. The engine runs the reseed over its copy of the lists at its next poll.

    `mqtt` is null, or the messages of the receivers that report over MQTT, in their order of arrival. The bridge
    subscribes to their topics, and the engine parses each message and holds each feed's cache. A message is a
    list, and its places, in this order:

        feed      the feed that the message is for, one of MQTT_FEEDS
        topic     the message's MQTT topic
        payload   the message's payload as text
        time      the message's arrival on the clock of `now`, or null for the time of the batch

    The engine hands the messages to their feeds after the batch's records. A message for a feed that the input
    `receivers` has not switched on is counted and dropped. So is a message whose topic its feed's subscription
    does not take: ESPresense's `<prefix>/devices/#` and `<prefix>/rooms/#`, and Tasmota's `stat/+/BLE` and
    `tele/+/BLE`. A time that is no finite number counts as null.
    """

    now: float = 0.0
    wall: float = 0.0
    records: list[list[Any]] = field(default_factory=list)
    lists_read: list[str] | None = None
    mqtt: list[list[Any]] | None = None


# The bridge sends a callback's content again after this time, and the engine holds a content for the second time.
CONTENT_RESEND_S = 60.0
CONTENT_HOLD_S = 120.0


PATH_CALLBACK = 0
PATH_SAMPLE = 1
PATH_LIST = 2
PATH_LIST_END = 3
PATHS = (PATH_CALLBACK, PATH_SAMPLE, PATH_LIST, PATH_LIST_END)
# The keys of an advertisement's content. `name` is the name that Home Assistant gives the device, and `local_name`
# the name in the advertisement. The manufacturer data and the service data are objects of hexadecimal text by
# company number and by UUID. The last three keys are what a receiver says of the address's type.
ADVERT_KEYS = ("name", "local_name", "tx_power", "manufacturer_data", "service_data", "service_uuids", "connectable",
               "address_type", "bluez_address_type", "details_source")
# The feeds of a message in the field `mqtt` of a batch: ESPresense's topics under its prefix, and Tasmota's BLE topics.
MQTT_ESPRESENSE = "espresense"
MQTT_TASMOTA = "tasmota"
MQTT_FEEDS = (MQTT_ESPRESENSE, MQTT_TASMOTA)


@dataclass(frozen=True, slots=True)
class Input:
    """One fact from Home Assistant that the engine's logic reads, beside the advertisements.

    `kind` names the fact, and `data` holds it whole: the bridge sends the kind again at each change. The kinds of
    the first cut are in INPUT_KINDS. Phase 1's inventory of the Home Assistant inputs settles the list.
    """

    kind: str
    data: dict[str, Any] = field(default_factory=dict)


INPUT_KINDS = ("home", "areas", "phone_keys", "entity_states", "bridge_settings", "features", "receivers", "devices", "entities",
               "config_entries",
               "ripple", "alert_rules", "robots")
# The input kind `robots` has one key, `robots`: one item for each robot vacuum store that the bridge holds loaded,
# the first robot first and then in the order in which a person added them. The robots' stores are the bridge's, and
# the engine's rules read only each robot's link to a map of the house (robot_links.py):
#   id     the robot's id in the bridge's list of robots
#   link   null, or the link with the keys of ROBOT_LINK_KEYS:
#            map_id         the map of the house that is the robot's own map
#            robot_map_id   the id of the robot's own map that the link was made from
#            floor_id       the floor of that map
#            dock           the robot's dock, as the link holds it
# The bridge sends the kind after INIT and at each change of a link or of the list. The message holds no address of a
# robot and no sign-in data. Until the first message the engine knows no robot.
ROBOTS_KEYS = ("robots",)
ROBOT_KEYS = ("id", "link")
ROBOT_LINK_KEYS = ("map_id", "robot_map_id", "floor_id", "dock")
# The key of the input of the kind `alert_rules`: `rules`, one for each Follow alert that a person set, with the keys
# of ALERT_RULE_KEYS. The bridge keeps the alert settings, because they hold an e-mail address and a notify target.
# The engine's solver decides when an alert goes, so it gets the rule and no address:
#   key              the key under which the alert is saved: an address or a device key
#   on_room_change, on_arrive, on_depart   which moves send the alert
#   watch_rooms      the rooms whose entry sends a room alert, or an empty list for each room
#   padspan_id       the device's stable id, or null
#   has_target       whether the alert has an e-mail address or a notify target
# The bridge sends the kind at its start, also when no alert is set, and after each change to an alert. Until the
# first message the engine sends no alert, and it moves no alert with a device (the request alert_move).
ALERT_RULES_KEYS = ("rules",)
ALERT_RULE_KEYS = ("key", "on_room_change", "on_arrive", "on_depart", "watch_rooms", "padspan_id", "has_target")
# The keys of the input of the kind `bridge_settings`: the three values of PadSpan's config entry that the legacy
# setup copied into the holder under the key `coordinator`, and that the topic `status` shows. The config entry is
# Home Assistant's, so only the bridge can read it. The bridge sends the kind after INIT and after each change of
# the config entry. The config entry also holds a key for the cloud hub. That key is a credential, so the bridge
# keeps it, and no message of the contract carries it.
#   scan_interval   the scan interval in seconds, from the entry's options or its data
#   enable_cloud    whether the entry has the cloud hub on
#   hub_url         the address of the cloud hub, or empty text
BRIDGE_SETTINGS_KEYS = ("scan_interval", "enable_cloud", "hub_url")
# The keys of the input of the kind `features`: which gated features are open. The licence key and its state stay
# in the bridge's own store, and no message of the contract carries the key, its end or its plan. The bridge works
# the first two values out with the legacy rules of licence.py, and the engine's gates read them (the engine's
# licence.py):
#   tier      the tier that this install runs at: "free", "bright" or "pro" (the legacy effective_tier)
#   addons    the name of each add-on that this install may use (the legacy addons_allowed)
#   has_key   true or false: whether the install's settings hold a licence key that is not empty text. It is no part
#             of a key. The engine's rule that turns Live Aboard on once reads it (settings_store.py,
#             free_basics_3d_once), because an install with a key had the 3D house to choose
# The bridge sends the kind after INIT and after each change of one of the three values: a change to the key, the
# daily check of the key, and the end of a key's or an add-on's grace. Until the first message the engine runs at
# the tier "free" with no add-on, and the rule that reads `has_key` waits. The engine takes a tier that the ladder
# does not know as "free", it leaves out an add-on that it does not know, and it takes a `has_key` that is not true
# or false as no answer.
FEATURES_KEYS = ("tier", "addons", "has_key")
# The keys of the input of the kind `home`: Home Assistant's own settings, as the Init message holds them at the
# engine's start. The bridge sends the kind when one of them changes.
HOME_KEYS = ("time_zone", "unit_system", "language", "latitude", "longitude")
# One more key of the input `home`, which the Init message does not hold: `started_at`, the time when PadSpan came up
# in Home Assistant, as ISO text in UTC. The legacy read `model_get` gave it as `ha_started_at`, and the Lights map
# takes no state change at or before that time as a motion. The engine can start again while Home Assistant runs on,
# so the time is the bridge's fact. The bridge sends it in an input `home` after INIT.
# The input `home` also holds `country`, Home Assistant's country code such as "DE", for the first Showcase look of a
# forested home that the command settings_set chooses (ws_settings.py, _forested_home).
HOME_INPUT_KEYS = (*HOME_KEYS, "started_at", "country")
# The keys of the input of the kind `phone_keys`: each phone key (IRK) that Home Assistant or its host holds, and two
# facts for the status that the Settings card shows. `keys` is in the order of the sources below, which decides whose
# name a key takes. `mobile_apps` holds the title of each Companion app's config entry.
PHONE_KEYS_KEYS = ("keys", "has_private_ble_integration", "mobile_apps")
# One key: the key as text (hexadecimal or base64, as its source held it), its name, its source, and the config
# entry or the entity that held it. The message holds nothing else of a config entry.
PHONE_KEY_KEYS = ("irk", "name", "source", "entry_id", "entity_id")
PHONE_KEY_SOURCES = ("private_ble_device", "bluetooth_bond", "mobile_app", "companion_sensor")
# The key of the input of the kind `config_entries`: `entries`, each one with the keys of CONFIG_ENTRY_KEYS. A config
# entry of Home Assistant holds secrets, such as a Companion app's webhook id and its secret, or a phone key. So this
# kind carries an entry of a domain that CONFIG_ENTRY_DATA names, and of its data only the keys that stand there:
#   mobile_app            what kind of phone the app runs on, for the opt-in report's count of phones
#   private_ble_device    no data: the engine reads which entries exist, by their ids
#   bermuda               no data: the snapshot build reads the entries' ids, to know which devices are Bermuda's
#   esphome               no data: the receiver audit names the ESPHome entries of a receiver's device, by their titles
# The bridge sends no other key, and the engine's view drops each other key and each other domain.
CONFIG_ENTRIES_KEYS = ("entries",)
CONFIG_ENTRY_KEYS = ("entry_id", "domain", "title", "data")
CONFIG_ENTRY_DATA = {"mobile_app": ("model", "manufacturer", "os_name"), "private_ble_device": (), "bermuda": (), "esphome": ()}
# The key of the input of the kind `ripple`: `kinds` holds {entity id: "room", "device" or "line"} for the motion
# sensors of the Ripple integration while PadSpan reads Ripple, and an empty object in each other case. The bridge
# works it out, because the rule reads Home Assistant's registries, the loaded integrations and the licence.
RIPPLE_KEYS = ("kinds",)
# The five kinds that hold a part of Home Assistant's state machine, its registries or its config entries. Each
# one's data holds lists under the keys below, and each list is whole: an entry that is not in a new message is
# gone. The engine's views of
# ha_views.py give each entry under the attribute names that Home Assistant gives it.
#   areas          `areas` and `floors`, from the area registry and the floor registry
#   entity_states  `states`, the states that the engine's logic reads
#   devices        `devices`, from the device registry
#   entities       `entities`, from the entity registry
#   config_entries `entries`, the few facts of a config entry that CONFIG_ENTRY_DATA allows
VIEW_LISTS = {"areas": ("areas", "floors"), "entity_states": ("states",), "devices": ("devices",), "entities": ("entities",),
              "config_entries": ("entries",)}
AREA_KEYS = ("id", "name", "floor_id")
FLOOR_KEYS = ("floor_id", "name", "level")
STATE_KEYS = ("entity_id", "state", "attributes", "last_changed", "last_updated")
# `identifiers` and `connections` are lists of pairs of texts. `effective_area_id` is the area that a child device
# takes from its parent, which Home Assistant's device_registry.async_get_effective_area_id gives. `disabled_by` is
# the word of Home Assistant's DeviceEntryDisabler, or null for an enabled device.
DEVICE_KEYS = ("id", "name", "name_by_user", "area_id", "effective_area_id", "identifiers", "connections", "via_device_id",
               "manufacturer", "model", "sw_version", "hw_version", "config_entries", "config_entry_id", "disabled_by")
# `disabled_by` is the word of Home Assistant's RegistryEntryDisabler, or null for an enabled entity.
ENTITY_KEYS = ("entity_id", "device_id", "area_id", "platform", "config_entry_id", "unique_id", "disabled_by")
# The keys of the input of the kind `receivers`: the list of Home Assistant's scanners, whether the bridge holds Home
# Assistant's general callback, and whether it follows each address with a callback of its own.
# `espresense_prefix` is ESPresense's topic prefix as text, or null while that feed is off. `tasmota` is true while the
# feed of Tasmota's BLE topics is on, and false otherwise. The engine holds a feed's cache while its feed is on, and a
# message whose feed is off is dropped. An input with neither key changes neither feed.
RECEIVERS_KEYS = ("receivers", "callbacks", "per_address", "espresense_prefix", "tasmota")
# The keys of one receiver in that list, as Home Assistant's Bluetooth integration gives them. `class_name` is the
# name of the scanner's class, and `esphome_version` the firmware version of an ESPHome proxy.
RECEIVER_KEYS = ("source", "name", "connectable", "scanning", "scan_mode", "requested_scan_mode", "adapter",
                 "class_name", "esphome_version")


@dataclass(frozen=True, slots=True)
class SubscribeRequest:
    """What a client sends with the command `padspan_ha/subscribe`. The bridge adds the role from the user."""

    topic: str
    client_class: str = "desktop"
    params: dict[str, Any] = field(default_factory=dict)
    since_seq: int = 0
    epoch: int = 0


@dataclass(frozen=True, slots=True)
class Ack:
    """What a client sends once a second with the command `padspan_ha/ack`: the latest seq of each subscription."""

    seqs: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Shutdown:
    """The bridge asks the engine to stop."""

    reason: str = ""


@dataclass(frozen=True, slots=True)
class Event:
    """One event that the engine gives Home Assistant's event bus. The bridge fires it with this type and this data.

    The bridge fires a type of BUS_EVENTS alone, and it counts each other type. So a fault in the engine cannot put
    an event of Home Assistant's own, such as `call_service`, on the bus.
    """

    type: str
    data: dict[str, Any] = field(default_factory=dict)


# The events of Home Assistant's bus that the legacy rules of the engine fire, by the name that an automation of the
# home listens for: a device arrived, a device departed, and a change of a guest's stay.
BUS_EVENTS = ("padspan_device_arrived", "padspan_device_departed", "padspan_ha_guest")


@dataclass(frozen=True, slots=True)
class Request:
    """The engine asks the bridge for one act on Home Assistant, and it reads the answer. `type` is one of
    BRIDGE_REQUESTS. The frame's stream field carries the request's number."""

    type: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Result:
    """The bridge's answer to one Request, on the same request number. `error` is empty when `ok` is true."""

    ok: bool
    result: Any = None
    error: str = ""


# The acts that the engine asks of the bridge, with the data of each one and what the result holds.
#   guest_notify   a guest stay's notice: `session` (the stay's id), `target` (the stay's notify target, or empty for
#                  a notification in Home Assistant), `title` and `message`. The result is true when it went.
#   follow_alert   a Follow alert: `rule` (the key of the alert's rule, by which the bridge finds the address and the
#                  notify target in its own settings), `title`, `message` and `key`, the device's key, for the link
#                  to its Follow page. A result that is not ok holds the reason's code in `result` (not_found,
#                  send_failed, no_notify or not_allowed) and its text in `error`.
#   rule_switch    a rule of the solver switches one entity: `entity_id`, `on` and `source`. The bridge switches a
#                  power team's member as its team, and the result is the entity id that it switched. The bridge
#                  refuses an entity that is no light, switch, scene or script, as the engine does before it asks.
#   alert_move     a device's alert goes with the device to another key, when the engine tells two beacons of one
#                  id apart: `old`, `new` and `own`, the new key's own address. The bridge moves the alert in its
#                  settings by the legacy rule, and the result is true when it moved one. It then sends the input
#                  `alert_rules` again.
#   auto_backup    the automatic backup before a risky change of an engine command, in PadSpan's own backup list,
#                  which the bridge holds: `note` (what the list shows), `store_keys` (the legacy name of each store
#                  that the backup takes), and the legacy options `mark_absent`, `slot`, `exact` and `slot_keep`. The
#                  bridge takes each named store's part from the engine, writes the backup by the legacy rules, and
#                  reads it back. The result is the backup's id. A result that is not ok means that no backup is
#                  there, and the command that asked does not go on.
#   device_area_set a receiver's device goes into an area of Home Assistant: `device_id`, and `area_id`, which is null
#                  for no area. The engine names the device and the area from its views, and the bridge writes the
#                  device registry. The result is true. A result that is not ok holds the registry's reason in
#                  `error`, and the command that asked refuses with it.
#   subzone_entities_remove  the two entities of a sub-zone that the engine removed leave Home Assistant's entity
#                  registry: `zone_id`, the sub-zone's id. The bridge makes a sub-zone's entities and knows their
#                  unique ids, so it finds each one by its id and removes it. An entity that is not in the registry
#                  is no fault. The result is true. A result that is not ok leaves the entities in Home Assistant,
#                  and the command that asked still gives its result, because the sub-zone is gone from the store.
#   alert_rooms_rename  a room has a new name, because its area in Home Assistant has one: `old` and `new`, the two
#                  names. The bridge renames the room in each Follow alert's watched rooms, in its alert settings, by
#                  the rule of area_rename.rename_in_alerts, and saves them. The result is the count of the alerts
#                  that changed. It then sends the input `alert_rules` again. A result that is not ok stops the
#                  rename at that store, as a save that failed stops it.
#   tasmota_list_request  a Tasmota device that reports its scan counts and no list gets asked for its list: `topic`,
#                  the device's own topic word. The bridge publishes `cmnd/<topic>/BLEDevices` with empty text. It
#                  refuses an empty topic word, a word that holds `/`, `+`, `#` or a control character, and a word
#                  from which it received no message on `stat/<topic>/BLE` or `tele/<topic>/BLE`. The result is
#                  true. The request is narrow on purpose: the engine can ask for this one command of a device that
#                  reports its Bluetooth scan, and for no other MQTT publish.
BRIDGE_REQUESTS = ("guest_notify", "follow_alert", "rule_switch", "alert_move", "auto_backup", "device_area_set",
                   "subzone_entities_remove", "alert_rooms_rename", "tasmota_list_request")
# How long the engine waits for a Result. After it, the act counts as not done.
REQUEST_TIMEOUT_S = 10.0
# How long the engine waits for the Result of `auto_backup`: the bridge reads stores and writes a file for it.
AUTO_BACKUP_TIMEOUT_S = 60.0


@dataclass(frozen=True, slots=True)
class Poll:
    """The result of one poll of the solver. The engine sends it after each poll, and the bridge's features and entities read it.

    In the legacy build the solver ran inside Home Assistant, and the entities and the features at a poll's end read
    its result and a few of its values. The engine sends them in this message after each poll, after each event that
    the poll fired:

        number          the count of the polls that this engine process ran, this one included. The first poll has 1
        ok              the solver's `last_update_success` after the poll
        interval_s      the solver's interval in seconds
        result          the solver's `data` whole: each key with its object, and the key `__scanner_health__`. It is
                        null after a poll that is not ok, and the bridge then keeps the result before
        present         the present keys at the poll's end
        candidates      each key's candidate room, for each key with a candidate room
        receiver_rooms  the rooms of the receivers
        counts          the solver's `last_object_counts`
        radio_names     the name of each receiver by its source
        reasons         for each object of the result with a `user_label`: why it is in its room, as the solver's
                        `room_reason` gives it, with `room_held` beside it. `room_held` is true when the engine's
                        setting `hold_last_room_s` is above 0, the object has no room, and the solver still holds the
                        room that the object had before a short gap. The bridge adds `top_room_scores` itself
        unfollowed      each address whose record the feed ended since the last message. The bridge ends its
                        subscription for each one

    After a poll that is not ok, the message holds `number`, `ok`, `interval_s`, `radio_names` and `unfollowed`, and
    each other field holds its default. The legacy features at a poll's end did not run after a poll that failed.
    """

    number: int
    ok: bool
    interval_s: float = 5.0
    result: dict[str, Any] | None = None
    present: list[str] = field(default_factory=list)
    candidates: dict[str, str] = field(default_factory=dict)
    receiver_rooms: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    radio_names: dict[str, str] = field(default_factory=dict)
    reasons: dict[str, dict[str, Any]] = field(default_factory=dict)
    unfollowed: list[str] = field(default_factory=list)


MESSAGES = (Init, Hello, Heartbeat, Command, Reply, Subscribe, Snapshot, Delta, Resync, Batch, Input, SubscribeRequest, Ack, Shutdown,
            Event, Request, Result, Poll)
