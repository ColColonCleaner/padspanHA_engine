# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The frame: the unit that crosses the pipes between the bridge and the engine.

On the wire, a frame is:

    length    4 bytes, unsigned, network byte order: the count of the bytes that follow
    header    16 bytes: the kind (1 byte), 3 bytes of zero, the stream (4 bytes), the seq (8 bytes),
              each number unsigned and in network byte order
    payload   the rest: bytes that the payload codec wrote

The length counts the header and the payload, and it is at most MAX_FRAME.
The header lets the bridge route a frame without decoding its payload. For a
frame that belongs to no stream, the stream and the seq are 0. A command and
its reply carry the request's number in the stream field. So do a request
from the engine to the bridge and its result.

A reader takes a kind that it does not know as a frame like any other, and
the code above it decides what to do with it. So a newer side can send a new
kind to an older side.
"""

from __future__ import annotations

import enum
import struct
from dataclasses import dataclass

LENGTH = struct.Struct(">I")
HEADER = struct.Struct(">B3xIQ")
MAX_FRAME = 16 * 1024 * 1024
MAX_STREAM = 0xFFFFFFFF
MAX_SEQ = 0xFFFFFFFFFFFFFFFF


class Kind(enum.IntEnum):
    """The kinds of the contract's fixed part. 1 to 15 go from the bridge to the engine, 17 to 31 the other way."""

    INIT = 1
    BATCH = 2
    INPUT = 3
    COMMAND = 4
    SUBSCRIBE = 5
    UNSUBSCRIBE = 6
    SHUTDOWN = 9
    RESULT = 10

    HELLO = 17
    HEARTBEAT = 18
    SNAPSHOT = 19
    DELTA = 20
    RESYNC = 21
    REPLY = 22
    EVENT = 23
    REQUEST = 24
    POLL = 25


class FrameError(ValueError):
    """A frame that breaks the wire format. The stream of bytes cannot be read past it."""


@dataclass(frozen=True, slots=True)
class Frame:
    kind: int
    stream: int = 0
    seq: int = 0
    payload: bytes = b""


def encode(frame: Frame) -> bytes:
    """The bytes of one frame, with its length in front."""
    if not 0 <= frame.kind <= 0xFF:
        raise FrameError(f"the kind {frame.kind} does not fit in one byte")
    if not 0 <= frame.stream <= MAX_STREAM:
        raise FrameError(f"the stream {frame.stream} does not fit in 4 bytes")
    if not 0 <= frame.seq <= MAX_SEQ:
        raise FrameError(f"the seq {frame.seq} does not fit in 8 bytes")
    length = HEADER.size + len(frame.payload)
    if length > MAX_FRAME:
        raise FrameError(f"a frame of {length} bytes is over the limit of {MAX_FRAME}")
    return LENGTH.pack(length) + HEADER.pack(frame.kind, frame.stream, frame.seq) + frame.payload


class Decoder:
    """Turns a stream of bytes into frames. Bytes can arrive in pieces of any size."""

    def __init__(self) -> None:
        self._buffer = bytearray()

    def feed(self, data: bytes) -> list[Frame]:
        """Each frame that is complete after these bytes, in order."""
        self._buffer += data
        frames: list[Frame] = []
        while True:
            if len(self._buffer) < LENGTH.size:
                return frames
            (length,) = LENGTH.unpack_from(self._buffer)
            if length < HEADER.size:
                raise FrameError(f"a frame of {length} bytes is shorter than its header of {HEADER.size}")
            if length > MAX_FRAME:
                raise FrameError(f"a frame of {length} bytes is over the limit of {MAX_FRAME}")
            end = LENGTH.size + length
            if len(self._buffer) < end:
                return frames
            kind, stream, seq = HEADER.unpack_from(self._buffer, LENGTH.size)
            payload = bytes(self._buffer[LENGTH.size + HEADER.size : end])
            del self._buffer[:end]
            frames.append(Frame(kind, stream, seq, payload))

    @property
    def pending(self) -> int:
        """The count of bytes of a frame that is not complete yet."""
        return len(self._buffer)
