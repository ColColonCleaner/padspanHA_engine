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
    RESYNC        Resync        engine to bridge, on the stream of the frame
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
    """The answer to one command. `error` is empty when `ok` is true."""

    ok: bool
    result: Any = None
    error: str = ""
    code: str = ""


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
class Resync:
    """The engine cannot serve the stream from the client's seq, and the client takes a new snapshot."""

    reason: str = ""


@dataclass(frozen=True, slots=True)
class Shutdown:
    """The bridge asks the engine to stop."""

    reason: str = ""
