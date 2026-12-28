# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The messages of the contract's fixed part, and the engine's payload codec."""
from __future__ import annotations

import dataclasses

import pytest

from padspan_engine import codec
from padspan_engine.contract import CONTRACT_VERSION, messages
from padspan_engine.contract.messages import Command, ContractError, Hello, Init, Reply, Subscribe, from_dict, to_dict

ALL = [messages.Init, messages.Hello, messages.Heartbeat, messages.Command, messages.Reply, messages.Subscribe, messages.Resync,
       messages.Shutdown]


def test_a_message_goes_to_an_object_and_comes_back_equal() -> None:
    sent = Subscribe(topic="map:7", client_class="wall", role="administrator", params={"floor": 1}, since_seq=12, epoch=99)
    assert from_dict(Subscribe, to_dict(sent)) == sent


def test_a_message_survives_the_codec() -> None:
    sent = Init(config_dir="/config", data_dir="/config/padspan_ha", contract_version=CONTRACT_VERSION, time_zone="America/Chicago",
                latitude=1.5, longitude=None)
    assert from_dict(Init, codec.loads(codec.dumps(to_dict(sent)))) == sent


def test_an_unknown_key_is_skipped() -> None:
    assert from_dict(Hello, {"contract_version": 1, "epoch": 5, "new_field": "x"}) == Hello(contract_version=1, epoch=5)


def test_a_missing_field_takes_its_default() -> None:
    assert from_dict(Command, {"type": "padspan_ha/maps_list"}) == Command(type="padspan_ha/maps_list", data={})
    assert from_dict(Reply, {"ok": True}) == Reply(ok=True, result=None, error="", code="")


def test_a_missing_field_with_no_default_is_refused_by_name() -> None:
    with pytest.raises(ContractError, match="a Hello needs the field epoch"):
        from_dict(Hello, {"contract_version": 1})


def test_a_payload_that_is_no_object_is_refused() -> None:
    with pytest.raises(ContractError, match="a Hello is an object, and the payload is a list"):
        from_dict(Hello, [1, 2])


def test_only_a_message_goes_to_an_object() -> None:
    with pytest.raises(ContractError, match="is no message"):
        to_dict({"type": "x"})
    with pytest.raises(ContractError, match="is no message"):
        to_dict(Hello)


@pytest.mark.parametrize("cls", ALL)
def test_each_message_is_frozen_and_has_slots(cls) -> None:
    assert dataclasses.is_dataclass(cls)
    assert cls.__dataclass_params__.frozen
    assert hasattr(cls, "__slots__")


def test_the_default_of_a_field_that_holds_an_object_is_not_shared() -> None:
    first, second = Command(type="a"), Command(type="b")
    assert first.data == {} and first.data is not second.data


def test_a_batch_carries_the_bridges_two_clocks_its_records_and_the_mark_of_a_read_of_the_lists() -> None:
    content = {"name": "Example Tag", "tx_power": -9, "manufacturer_data": {"65535": "00000001"}}
    sent = messages.Batch(now=10_000.5, wall=1_790_000_000.5, lists_read=["receiver_c", "receiver_d"], records=[
        [messages.PATH_CALLBACK, "02:00:00:5A:5A:01", "receiver_a", -60, 10_000.4, content],
        [messages.PATH_SAMPLE, "02:00:00:5A:5A:01", "receiver_b", -71, 10_000.45],
        [messages.PATH_LIST, "02:00:00:5A:5A:01", "receiver_c", -80, None, None],
        [messages.PATH_LIST_END, "02:00:00:5A:5A:02", "receiver_c"],
    ])
    assert from_dict(messages.Batch, codec.loads(codec.dumps(to_dict(sent)))) == sent
    # No mark is null, and a read that found no receiver is an empty list: the two differ.
    assert from_dict(messages.Batch, {}) == messages.Batch(now=0.0, wall=0.0, records=[], lists_read=None)
    assert from_dict(messages.Batch, {"lists_read": []}).lists_read == []
    assert messages.CONTENT_RESEND_S < messages.CONTENT_HOLD_S


def test_the_four_paths_of_a_record_differ_and_each_key_of_an_advertisement_and_of_a_receiver_is_named_once() -> None:
    assert messages.PATHS == (0, 1, 2, 3) and len(set(messages.PATHS)) == 4
    assert len(set(messages.ADVERT_KEYS)) == len(messages.ADVERT_KEYS) and "manufacturer_data" in messages.ADVERT_KEYS
    assert len(set(messages.RECEIVER_KEYS)) == len(messages.RECEIVER_KEYS) and messages.RECEIVER_KEYS[0] == "source"
    assert "receivers" in messages.INPUT_KINDS and len(set(messages.INPUT_KINDS)) == len(messages.INPUT_KINDS)
    assert messages.RECEIVERS_KEYS == ("receivers", "callbacks", "per_address", "espresense_prefix", "tasmota")


def test_the_codec_writes_a_dataclass_as_an_object_and_reads_utf8() -> None:
    data = codec.dumps(Hello(contract_version=1, epoch=2, pid=3))
    assert codec.loads(data) == {"contract_version": 1, "epoch": 2, "pid": 3}
    assert codec.loads(codec.dumps({"room": "Küche"})) == {"room": "Küche"}


def test_the_codec_refuses_bytes_that_are_no_json_and_a_value_that_json_cannot_hold() -> None:
    with pytest.raises(codec.CodecError):
        codec.loads(b"{not json")
    with pytest.raises(codec.CodecError):
        codec.dumps({"when": object()})
