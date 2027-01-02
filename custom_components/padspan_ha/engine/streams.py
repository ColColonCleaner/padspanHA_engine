# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""One stream of a topic: its snapshot, its deltas and its ring (CONVERSION_PLAN.md, section 6).

A stream is one topic for one client class and one role. Its state is a set of
entities, each one an object under its id. A client's first event is a
snapshot, the whole state. Each later event is a delta, which holds only what
changed: each new entity whole, each changed entity with its changed fields
alone, and the id of each entity that left.

The topic's source gives the stream the whole state whenever it has a new one
(`offer`). The stream sends nothing then. At the end of each window of its
class, 250ms for `desktop` and 1000ms for `wall`, the engine asks the stream
for one delta (`flush`): the difference between what the clients hold and the
newest state that the source gave. So ten changes during one window cost one
delta, and a window with no change costs none.

A field that leaves an entity. A delta cannot say that a field is gone,
because a changed entity carries only its changed fields. So such a field
goes out with the value null, and for a stream a field with the value null is
the same as a field that is not there. A snapshot holds no null field.

The ring. The stream keeps the bytes of its last deltas: 60s deep, and at
most 256 deltas or 5MB. A client that comes back with its last `seq` and the
engine's epoch gets each delta that it missed (`since`). When the ring does
not reach back to that `seq`, or when the epoch is from another engine start, the
client gets a resync and takes a new snapshot.

This module holds no topic and sends no frame. The engine's process owns the
windows and the frames.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any

from . import codec
from .contract import messages

WINDOW_S = {"desktop": 0.25, "wall": 1.0}
ROLES = ("administrator", "member")
RING_S = 60.0
RING_MAX = 256
RING_BYTES = 5 * 1024 * 1024

Entities = dict[str, dict[str, Any]]


def _clean(entities: Any) -> Entities:
    """The source's state as the stream holds it: each entity an object under a text id, with no null field."""
    found: Entities = {}
    if isinstance(entities, dict):
        for key, entity in entities.items():
            if isinstance(entity, dict):
                found[str(key)] = {str(name): value for name, value in entity.items() if value is not None}
    return found


def same(a: Any, b: Any) -> bool:
    """Whether two values are the same JSON value. Python treats `0` and `False` as equal, and also `1` and `1.0`, and
    each pair is two different values for a client. So the types must be equal too, at each depth."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same(a[key], b[key]) for key in a)
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b, strict=True))
    return bool(a == b)


def difference(old: Entities, new: Entities) -> tuple[Entities, list[str]]:
    """What a delta holds for the step from `old` to `new`: the upserts and the removals.

    A new entity is whole. A changed entity holds each field whose value differs, and each field that left it with
    the value null. An entity with no change is not in the upserts.
    """
    upserts: Entities = {}
    for key, entity in new.items():
        before = old.get(key)
        if before is None:
            upserts[key] = dict(entity)
            continue
        changed = {name: value for name, value in entity.items() if name not in before or not same(before[name], value)}
        changed.update({name: None for name in before if name not in entity})
        if changed:
            upserts[key] = changed
    return upserts, sorted(key for key in old if key not in new)


@dataclass(frozen=True)
class Event:
    """One event of a stream, as the engine's process sends it: the frame's kind, its `seq` and its payload."""

    kind: str  # "snapshot", "delta" or "resync"
    seq: int
    payload: bytes


class Stream:
    """The state, the sequence number and the ring of one stream."""

    def __init__(
        self, topic: str, client_class: str, role: str, epoch: int, params: dict[str, Any] | None = None
    ) -> None:
        if client_class not in WINDOW_S:
            raise ValueError(f"{client_class} is not a client class")
        if role not in ROLES:
            raise ValueError(f"{role} is not a role")
        self.topic = topic
        self.client_class = client_class
        self.role = role
        self.params = dict(params or {})
        self.epoch = epoch
        self.seq = 0
        # What each client holds after the last event, and the source's newest state, which no delta holds yet. Each
        # entity is held as its encoded bytes: a store changes its own lists and objects in place, and a state that
        # held the store's objects would change with them, so no delta would carry the change.
        self._held: dict[str, bytes] = {}
        self._offered: dict[str, bytes] | None = None
        self._ring: deque[tuple[float, int, bytes]] = deque()
        self._ring_bytes = 0

    @property
    def window_s(self) -> float:
        return WINDOW_S[self.client_class]

    @property
    def state(self) -> Entities:
        """What each client holds after the last event."""
        return {key: codec.loads(entity) for key, entity in self._held.items()}

    def begin(self, entities: Any) -> None:
        """The state of a new stream, before its first client. No delta carries it: the first event is a snapshot."""
        self._held = {key: codec.dumps(entity) for key, entity in _clean(entities).items()}

    def offer(self, entities: Any) -> None:
        """The topic's source has a new whole state. The next window's delta takes it as it is at this moment."""
        self._offered = {key: codec.dumps(entity) for key, entity in _clean(entities).items()}

    def snapshot(self) -> Event:
        """The whole state as each client holds it now, with the current `seq`. It is a client's first event, and
        the answer to a resync. A state that the source offered and that no delta holds yet is not in it: the next
        window's delta brings it to each client alike."""
        message = messages.Snapshot(seq=self.seq, epoch=self.epoch, entities=self.state)
        return Event("snapshot", self.seq, codec.dumps(messages.to_dict(message)))

    def flush(self, now: float) -> Event | None:
        """The window's delta, or None when the offered state equals what the clients hold. `now` is the engine's
        monotonic clock, for the ring's depth."""
        offered, self._offered = self._offered, None
        if offered is None:
            return None
        # An entity with the same bytes did not change. Every other one is decoded and compared field by field.
        old = {key: codec.loads(entity) for key, entity in self._held.items() if offered.get(key) != entity}
        new = {key: codec.loads(entity) for key, entity in offered.items() if self._held.get(key) != entity}
        upserts, removals = difference(old, new)
        removals = sorted(key for key in removals if key not in offered)
        if not upserts and not removals:
            self._held = offered  # the same content, as the source orders its keys now
            return None
        self.seq += 1
        self._held = offered
        message = messages.Delta(seq=self.seq, epoch=self.epoch, upserts=upserts, removals=removals)
        payload = codec.dumps(messages.to_dict(message))
        self._ring.append((now, self.seq, payload))
        self._ring_bytes += len(payload)
        self._trim(now)
        return Event("delta", self.seq, payload)

    def _trim(self, now: float) -> None:
        """The ring's three bounds. The newest delta always stays."""
        while len(self._ring) > 1 and (
            len(self._ring) > RING_MAX or self._ring_bytes > RING_BYTES or now - self._ring[0][0] > RING_S
        ):
            _then, _seq, payload = self._ring.popleft()
            self._ring_bytes -= len(payload)

    def since(self, seq: int, epoch: int, now: float) -> list[Event] | None:
        """Each delta after `seq`, for a client that comes back, or None when the client must take a new snapshot:
        the epoch is from another engine start, the client is ahead of the stream, or the ring does not reach back to
        the delta after `seq`. A client that missed nothing gets an empty list."""
        self._trim(now)
        if epoch != self.epoch or seq > self.seq or seq < 0:
            return None
        if seq == self.seq:
            return []
        if not self._ring or self._ring[0][1] > seq + 1:
            return None
        return [Event("delta", number, payload) for _then, number, payload in self._ring if number > seq]

    def resync(self, reason: str) -> Event:
        """The event that tells a client to take a new snapshot."""
        return Event(
            "resync", self.seq, codec.dumps(messages.to_dict(messages.Resync(reason=reason, epoch=self.epoch)))
        )
