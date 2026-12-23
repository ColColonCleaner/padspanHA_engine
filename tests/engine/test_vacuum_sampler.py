# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A sampler of one address takes its packets from the engine's feed (vacuum_sampler.py, bluetooth_live.py, ingest.py).

The legacy sampler registered a callback of its own for the address with Home Assistant, or it read each scanner's
latest record once a second. In the engine the bridge holds both. The sampler listens on the feed for the records of
the path for one address, or it reads the engine's copy of each receiver's list. The three classes that sample are
StopSampler, SignalLog of robot_signal.py and Ears of signal_locator.py.
"""
from __future__ import annotations

import pytest

from padspan_engine import bluetooth_live, robot_signal, signal_locator
from padspan_engine.context import Engine
from padspan_engine.contract.messages import PATH_CALLBACK, PATH_LIST, PATH_SAMPLE, Batch
from padspan_engine.ingest import Ingest
from padspan_engine.storage import db
from padspan_engine.vacuum_sampler import StopSampler

TAG, PHONE = "02:00:00:5A:5A:01", "02:00:00:5A:5A:02"
HALL, DESK = "0A:00:00:5A:5A:11", "0A:00:00:5A:5A:12"
NOW, WALL = 5_000.0, 1_790_000_000.0


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield Engine(database=connection, data_dir=tmp_path / "data")
    connection.close()


def _feed(engine: Engine, per_address: bool) -> Ingest:
    """The engine's feed as its setup registers it, with the bridge's word on the callback for one address."""
    live = bluetooth_live.BluetoothLive(engine)
    engine.data.setdefault("padspan_ha", {})[bluetooth_live.DATA_KEY] = live
    ingest = Ingest(live)
    ingest.receivers({"receivers": [], "callbacks": True, "per_address": per_address})
    return ingest


def _batch(at: float, *records: list) -> Batch:
    return Batch(now=NOW + at, wall=WALL + at, records=list(records))


def test_the_sampler_hears_each_packet_of_its_address_where_the_bridge_follows_each_address(engine) -> None:
    ingest = _feed(engine, per_address=True)
    sampler = StopSampler(engine, TAG.lower(), timed=True)
    sampler.start()
    assert sampler.mode == "every"
    ingest.apply(_batch(1.0,
                        [PATH_SAMPLE, TAG, HALL, -60, NOW + 0.2, None],
                        [PATH_SAMPLE, TAG, HALL, -62, NOW + 0.3, None],     # the same data again: a packet all the same
                        [PATH_SAMPLE, TAG, DESK, -75, NOW + 0.4, None],
                        [PATH_SAMPLE, PHONE, HALL, -50, NOW + 0.5, None],   # another address
                        [PATH_CALLBACK, TAG, HALL, -61, NOW + 0.6, None]))  # the general callback is no packet for it
    assert sampler.samples == {HALL: [-60.0, -62.0], DESK: [-75.0]}
    # Each packet keeps the time when its receiver heard it, and not the time of the batch that carried it.
    assert sampler.timed == {HALL: [(NOW + 0.2, -60.0), (NOW + 0.3, -62.0)], DESK: [(NOW + 0.4, -75.0)]}

    sampler.stop()
    ingest.apply(_batch(2.0, [PATH_SAMPLE, TAG, HALL, -64, NOW + 1.5, None]))
    assert sampler.samples[HALL] == [-60.0, -62.0], "a stopped sampler heard a packet"
    assert not ingest.live._listeners, "the feed kept a listener after its sampler stopped"


def test_a_packet_with_no_time_of_its_own_counts_as_heard_at_its_batchs_time(engine) -> None:
    ingest = _feed(engine, per_address=True)
    sampler = StopSampler(engine, TAG, timed=True)
    sampler.start()
    ingest.apply(_batch(1.0,
                        [PATH_SAMPLE, TAG, HALL, -60, None, None],
                        [PATH_SAMPLE, TAG, HALL, -61, 0, None],
                        [PATH_SAMPLE, TAG, HALL, -62, NOW + 9.0, None],          # after the batch: no time of a packet
                        [PATH_SAMPLE, TAG, HALL, -63, WALL, None]))              # a wall clock time: the same
    assert sampler.timed == {HALL: [(NOW + 1.0, -60.0), (NOW + 1.0, -61.0), (NOW + 1.0, -62.0), (NOW + 1.0, -63.0)]}


def test_the_sampler_polls_the_engines_copy_of_each_receivers_list_where_the_bridge_follows_no_address(engine) -> None:
    ingest = _feed(engine, per_address=False)
    sampler = StopSampler(engine, TAG, timed=True)
    sampler.start()
    assert sampler.mode == "poll" and not ingest.live._listeners
    ingest.apply(_batch(1.0, [PATH_LIST, TAG, HALL, -60, NOW + 0.5, None], [PATH_LIST, PHONE, HALL, -40, NOW + 0.6, None],
                        [PATH_SAMPLE, TAG, DESK, -70, NOW + 0.7, None]))
    sampler.poll()
    sampler.poll()                                             # the same record: one packet is never counted twice
    assert sampler.samples == {HALL: [-60.0]} and sampler.timed == {HALL: [(NOW + 0.5, -60.0)]}
    ingest.apply(_batch(2.0, [PATH_LIST, TAG, HALL, -58, NOW + 1.5, None], [PATH_LIST, TAG, DESK, -72, NOW + 1.6, None]))
    sampler.poll()
    assert sampler.samples == {HALL: [-60.0, -58.0], DESK: [-72.0]}


def test_with_no_feed_the_sampler_keeps_the_buffers_samples_alone(engine) -> None:
    sampler = StopSampler(engine, TAG)
    sampler.start()
    sampler.poll()
    sampler.stop()
    assert sampler.mode == "poll" and sampler.samples == {}
    buffered = [{"source": HALL, "rssi_samples": [-61.0, -62.0]}]
    assert sampler.merged(buffered) == buffered


def test_a_listener_that_raises_does_not_take_the_packet_from_the_next_listener(engine) -> None:
    ingest = _feed(engine, per_address=True)
    heard: list[float] = []

    def broken(_info) -> None:
        raise RuntimeError("a listener's own fault")

    end_broken = ingest.live.listen(TAG, broken)
    end_good = ingest.live.listen(TAG, lambda info: heard.append(info.rssi))
    ingest.apply(_batch(1.0, [PATH_SAMPLE, TAG, HALL, -60, NOW + 0.5, None]))
    assert heard == [-60]
    end_broken()
    end_broken()                                               # a second end changes nothing
    ingest.apply(_batch(2.0, [PATH_SAMPLE, TAG, HALL, -61, NOW + 1.5, None]))
    end_good()
    assert heard == [-60, -61] and not ingest.live._listeners


def test_a_cleans_signal_log_puts_a_packet_into_the_bin_of_the_time_when_it_was_heard(engine) -> None:
    ingest = _feed(engine, per_address=True)
    # The clean began at the bridge's wall time WALL. The log's clock is the bridge's wall clock of the message in work.
    log = robot_signal.start(engine, TAG, WALL)
    assert log is not None and log.mode == "every"
    ingest.apply(_batch(7.0,
                        [PATH_SAMPLE, TAG, HALL, -60, NOW + 6.9, None],     # heard 0.1s before the batch: bin 3
                        [PATH_SAMPLE, TAG, HALL, -64, NOW + 6.8, None],
                        [PATH_SAMPLE, TAG, DESK, -80, NOW + 1.0, None]))    # heard 6s before the batch: bin 0
    # rows() names a receiver by its place in the sorted list: the hall is 0 and the desk is 1.
    assert log.rows() == ([HALL, DESK], [[0, [[1, 1, -80.0]]], [3, [[0, 2, -62.0]]]])
    log.stop()
    ingest.apply(_batch(9.0, [PATH_SAMPLE, TAG, HALL, -50, NOW + 8.9, None]))
    assert log.rows()[1][-1] == [3, [[0, 2, -62.0]]], "a closed log took a packet"


def test_the_signal_maps_ears_take_each_packet_of_the_last_seconds_from_the_feed(engine) -> None:
    ingest = _feed(engine, per_address=True)
    locator = signal_locator.SignalLocator(engine)
    ingest.tick(NOW, WALL)
    locator._listen({TAG}, NOW)
    assert locator._ears[TAG][0].mode == "every"
    ingest.apply(_batch(1.0, [PATH_SAMPLE, TAG, HALL, -60, NOW + 0.5, None], [PATH_SAMPLE, TAG, HALL, -64, NOW + 0.9, None]))
    # At 5s both packets of the hall count. The poll's own reading gives the desk, which gave no packet yet.
    assert locator._reading({TAG}, NOW + 5.0, {HALL: -90.0, DESK: -77.0}) == {HALL: -62.0, DESK: -77.0}
    ingest.apply(_batch(14.0, [PATH_SAMPLE, TAG, DESK, -70, NOW + 13.5, None]))
    # At 14s the hall's packets are older than the window, and the hall is a receiver that gives packets, so the
    # poll's own reading of it does not count. The desk's packet alone is too little, so the poll's reading stands.
    assert locator._reading({TAG}, NOW + 14.0, {HALL: -90.0, DESK: -77.0}) == {HALL: -90.0, DESK: -77.0}
    ingest.apply(_batch(15.0, [PATH_SAMPLE, TAG, HALL, -66, NOW + 14.5, None]))
    assert locator._reading({TAG}, NOW + 15.0, {HALL: -90.0, DESK: -77.0}) == {HALL: -66.0, DESK: -70.0}
    locator.stop()
    assert not ingest.live._listeners
