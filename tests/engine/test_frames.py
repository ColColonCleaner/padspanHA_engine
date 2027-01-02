# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The frame of the contract: its bytes on the wire, and a decoder that takes bytes in pieces."""

from __future__ import annotations

import struct

import pytest

from padspan_engine.contract import frames
from padspan_engine.contract.frames import Decoder, Frame, FrameError, Kind, encode


def test_a_frame_is_its_length_then_a_header_of_16_bytes_then_the_payload() -> None:
    data = encode(Frame(Kind.DELTA, stream=7, seq=300, payload=b"abc"))
    assert data[:4] == struct.pack(">I", 16 + 3)
    assert data[4:20] == bytes([20, 0, 0, 0]) + struct.pack(">I", 7) + struct.pack(">Q", 300)
    assert data[20:] == b"abc"


def test_the_numbers_are_in_network_byte_order() -> None:
    data = encode(Frame(Kind.HELLO, stream=1, seq=2))
    assert data == b"\x00\x00\x00\x10" + b"\x11\x00\x00\x00" + b"\x00\x00\x00\x01" + b"\x00\x00\x00\x00\x00\x00\x00\x02"


def test_a_frame_with_no_stream_has_the_stream_and_the_seq_0() -> None:
    (frame,) = Decoder().feed(encode(Frame(Kind.HEARTBEAT)))
    assert (frame.kind, frame.stream, frame.seq, frame.payload) == (Kind.HEARTBEAT, 0, 0, b"")


def test_a_frame_comes_back_equal_from_the_decoder() -> None:
    sent = Frame(Kind.SNAPSHOT, stream=0xFFFFFFFF, seq=0xFFFFFFFFFFFFFFFF, payload=bytes(range(256)))
    assert Decoder().feed(encode(sent)) == [sent]


def test_the_decoder_takes_bytes_one_at_a_time() -> None:
    sent = [Frame(Kind.DELTA, 3, 1, b"first"), Frame(Kind.DELTA, 3, 2, b""), Frame(Kind.RESYNC, 3, 3, b"x" * 1000)]
    decoder = Decoder()
    got: list[Frame] = []
    for byte in b"".join(encode(f) for f in sent):
        got += decoder.feed(bytes([byte]))
    assert got == sent
    assert decoder.pending == 0


def test_the_decoder_gives_each_complete_frame_of_one_piece_and_keeps_the_rest() -> None:
    first, second = encode(Frame(Kind.BATCH, payload=b"one")), encode(Frame(Kind.BATCH, payload=b"two"))
    decoder = Decoder()
    assert decoder.feed(first + second[:5]) == [Frame(Kind.BATCH, payload=b"one")]
    assert decoder.pending == 5
    assert decoder.feed(second[5:]) == [Frame(Kind.BATCH, payload=b"two")]


def test_a_kind_that_the_reader_does_not_know_comes_through_as_its_number() -> None:
    (frame,) = Decoder().feed(encode(Frame(200, stream=1, seq=1, payload=b"new")))
    assert frame.kind == 200
    assert 200 not in set(Kind)


def test_a_frame_can_be_as_large_as_the_limit_and_no_larger() -> None:
    largest = Frame(Kind.SNAPSHOT, payload=bytes(frames.MAX_FRAME - frames.HEADER.size))
    assert len(encode(largest)) == 4 + frames.MAX_FRAME
    with pytest.raises(FrameError, match="over the limit"):
        encode(Frame(Kind.SNAPSHOT, payload=bytes(frames.MAX_FRAME - frames.HEADER.size + 1)))


def test_the_decoder_refuses_a_length_over_the_limit_before_it_buffers_the_frame() -> None:
    with pytest.raises(FrameError, match="over the limit"):
        Decoder().feed(struct.pack(">I", frames.MAX_FRAME + 1))


def test_the_decoder_refuses_a_length_shorter_than_the_header() -> None:
    with pytest.raises(FrameError, match="shorter than its header"):
        Decoder().feed(struct.pack(">I", 15) + bytes(15))


@pytest.mark.parametrize(
    "frame", [Frame(-1), Frame(256), Frame(1, stream=-1), Frame(1, stream=2**32), Frame(1, seq=-1), Frame(1, seq=2**64)]
)
def test_a_number_that_does_not_fit_its_field_is_refused(frame: Frame) -> None:
    with pytest.raises(FrameError, match="does not fit"):
        encode(frame)


def test_the_kinds_of_the_two_directions_do_not_overlap() -> None:
    to_engine = {k for k in Kind if k < 16}
    to_bridge = {k for k in Kind if k > 16}
    assert to_engine | to_bridge == set(Kind)
    assert {
        Kind.INIT,
        Kind.BATCH,
        Kind.INPUT,
        Kind.COMMAND,
        Kind.SUBSCRIBE,
        Kind.UNSUBSCRIBE,
        Kind.SHUTDOWN,
        Kind.RESULT,
    } == to_engine
    assert {
        Kind.HELLO,
        Kind.HEARTBEAT,
        Kind.SNAPSHOT,
        Kind.DELTA,
        Kind.RESYNC,
        Kind.REPLY,
        Kind.EVENT,
        Kind.REQUEST,
        Kind.POLL,
    } == to_bridge


def test_the_poll_frame_has_its_own_number_and_no_stream() -> None:
    """A newer kind takes the next free number, so an older reader counts it as a kind that it does not know."""
    # A number that two names share makes the second name an alias, which a walk of the class leaves out. The table
    # of the names holds each one.
    assert int(Kind.POLL) == 25 and len({int(k) for k in Kind.__members__.values()}) == len(Kind.__members__)
    (frame,) = Decoder().feed(encode(Frame(Kind.POLL, payload=b"{}")))
    assert (frame.kind, frame.stream, frame.seq, frame.payload) == (25, 0, 0, b"{}")
