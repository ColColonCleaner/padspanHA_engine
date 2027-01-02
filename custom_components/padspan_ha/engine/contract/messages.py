# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The messages of the contract, as plain dataclasses.

A message is the payload of a frame, as a JSON object. `to_dict` and
`from_dict` turn a message into such an object and back. `from_dict` skips a
key that the class does not know and fills a missing field from its default,
so a newer side's extra field breaks no older reader. A field with no default
must be present.

    frame kind    message       direction
    INIT          Init          bridge to engine, the first frame
    COMMAND       Command       bridge to engine; the frame's stream field holds the request's number
    SUBSCRIBE     Subscribe     bridge to engine; the frame's stream field holds the stream's number
    RESULT        Result        bridge to engine; the frame's stream field holds the request's number
    SHUTDOWN      Shutdown      bridge to engine
    HELLO         Hello         engine to bridge, the first frame
    HEARTBEAT     Heartbeat     engine to bridge, every second
    REPLY         Reply         engine to bridge; the frame's stream field holds the request's number
    REQUEST       Request       engine to bridge; the frame's stream field holds the request's number
    SNAPSHOT      Snapshot      engine to bridge, on the stream of the frame; the bridge passes it to each client
    DELTA         Delta         engine to bridge, on the stream of the frame; the bridge passes it to each client
    RESYNC        Resync        engine to bridge, on the stream of the frame; the bridge passes it to each client

An UNSUBSCRIBE frame has no payload. The kinds BATCH, INPUT and EVENT in
frames.py have no message yet. Each one gets its message with the part of the
engine that reads or sends it.

UpgradeFacts is the result of a request, and UpgradeFailure is the data of one.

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
    """A payload that is not a message of its class: it is not an object, or a field with no default is missing."""


def to_dict(message: Any) -> dict[str, Any]:
    """The JSON object of a message."""
    if not dataclasses.is_dataclass(message) or isinstance(message, type):
        raise ContractError(f"{type(message).__name__} is not a message")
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
    """One command for the engine. `type` is the command's name, such as `padspan_ha/room_rename`."""

    type: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Reply:
    """The answer to one command. `error` is empty when `ok` is true.

    A refusal can also hold `translation_key`, the key of its sentence in the client's catalogs, and
    `translation_placeholders`, the values in the sentence. They are the fields with the same names in Home Assistant's
    error message, and the bridge sends them on with the integration's domain, so a client says the sentence in its
    own language. `error` holds the English sentence with the values filled in."""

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
    bytes to each client without decoding them, and a client needs the number.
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

    A field that left an entity comes with the value null, because a delta has no other way to say that a field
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
    `not_ready`, the engine cannot give the topic's state at that moment, and the bridge subscribes again later.
    After `unknown_topic`, `bad_request` and `not_allowed`, a new subscribe gives the same answer, so the bridge
    sends none. `not_allowed` says that the stream's role may not read the topic.
    """

    reason: str = ""
    epoch: int = 0
    event: str = "resync"


# Why the engine sends a resync: the ring does not reach back to the client's seq, the client's epoch is from another
# engine start, the engine cannot give the topic's state now, the engine serves no such topic, the subscribe frame
# does not fit the stream that holds its number, or the stream's role may not read the topic.
RESYNC_BEHIND = "behind"
RESYNC_EPOCH = "epoch"
RESYNC_NOT_READY = "not_ready"
RESYNC_UNKNOWN_TOPIC = "unknown_topic"
RESYNC_BAD_REQUEST = "bad_request"
RESYNC_NOT_ALLOWED = "not_allowed"
RESYNC_REASONS = (
    RESYNC_BEHIND,
    RESYNC_EPOCH,
    RESYNC_NOT_READY,
    RESYNC_UNKNOWN_TOPIC,
    RESYNC_BAD_REQUEST,
    RESYNC_NOT_ALLOWED,
)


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
class Request:
    """The engine asks the bridge for one action in Home Assistant, and it reads the answer. `type` is one of
    BRIDGE_REQUESTS. The frame's stream field carries the request's number."""

    type: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Result:
    """The bridge's answer to one Request, on the same request number. `error` is empty when `ok` is true."""

    ok: bool
    result: Any = None
    error: str = ""


@dataclass(frozen=True, slots=True)
class UpgradeFacts:
    """What the upgrade from the pre-engine version needs to know about Home Assistant. The bridge gives it after Home
    Assistant started, as the result of the request `give_upgrade_facts`."""

    # Each floor with its `floor_id`, `name` and `level`, and each area with its `area_id`, `name` and `floor_id`.
    floors: list[dict[str, Any]] = field(default_factory=list)
    areas: list[dict[str, Any]] = field(default_factory=list)
    # The device class of each entity that has one, by the entity's id.
    entity_classes: dict[str, str] = field(default_factory=dict)
    # Each scanner with its `source`, and the `device_id` and the `area_id` of its device.
    scanners: list[dict[str, Any]] = field(default_factory=list)
    # Each person's name and the id of that person's user, both by the id of the `person` entity.
    persons: dict[str, str] = field(default_factory=dict)
    users: dict[str, str] = field(default_factory=dict)
    # The id of each notify entity, and the target that the pre-engine version picked for a notification with no target.
    notify_entities: list[str] = field(default_factory=list)
    automatic_notify_target: str = ""
    # The hardware address of each WLED controller, by its device in Home Assistant.
    wled_addresses: dict[str, str] = field(default_factory=dict)
    # Each store file that nothing can read and that a person gave up.
    continue_without: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class UpgradeFailure:
    """Why the upgrade created no database. The bridge creates a repair issue from it. `store_file_name` is empty when no
    single file is the reason."""

    reason: str
    store_file_name: str = ""


# The actions that the engine can ask of the bridge. An action gets its name here, with its data and what its result
# holds, when the engine part that needs it is written. The engine asks for no other one, and the bridge refuses every
# other one. An `act` is something else: a saved change to the configuration (storage/configuration_changes.py).
UPGRADE_FACTS = "give_upgrade_facts"  # no data; the result is an UpgradeFacts message
UPGRADE_FAILED = "report_failed_upgrade"  # the data is an UpgradeFailure message; the result is empty
BRIDGE_REQUESTS: tuple[str, ...] = (UPGRADE_FACTS, UPGRADE_FAILED)
# How long the engine waits for a Result. After that time, the action counts as not done.
REQUEST_TIMEOUT_S = 10.0


MESSAGES = (
    Init,
    Hello,
    Heartbeat,
    Command,
    Reply,
    Subscribe,
    Snapshot,
    Delta,
    Resync,
    SubscribeRequest,
    Ack,
    Shutdown,
    Request,
    Result,
    UpgradeFacts,
    UpgradeFailure,
)
