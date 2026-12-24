# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The capture's commands of the engine's side, on the engine's database and in its data folder (ws_capture.py).

These exist because the first version of `capture_start` reached for
`DATA_COORDINATOR` and got the PadSpanCoordinator — a different object from the
PresenceCoordinator that owns every piece of state a capture records. It raised
AttributeError on the first real click, and nothing in 649 tests noticed,
because nothing called the handler.

The store's own tests can't catch that: they hand `record_frame` its inputs
directly. Only a test that goes in through the command, from an object table
assembled the way the engine's start assembles it, ever touches the wiring.

Each case came from the legacy file tests/test_websocket_capture.py, unless its
docstring says that it is new. A case calls the command through `commands.run`,
and it asserts on the reply what the legacy case asserted on the connection.
"""
from __future__ import annotations

from datetime import timedelta
from unittest.mock import MagicMock

import pytest

from padspan_engine import commands
from padspan_engine.capture_store import CaptureStore
from padspan_engine.const import DATA_CAPTURE, DATA_MODEL, DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.settings_store import SettingsStore
from padspan_engine.storage import db, stored

# The two objects that are easy to confuse, and the reason this file exists.
PRESENCE_KEY = "presence_coordinator"
PHONE = "02:00:00:5A:5A:41"
START, STOP, MARK, GET, DELETE, REPLAY = (f"padspan_ha/capture_{verb}" for verb in ("start", "stop", "mark", "get", "delete", "replay"))


class FakePresenceCoordinator:
    """A PresenceCoordinator's shape, as capture_start actually uses it."""

    def __init__(self) -> None:
        self.update_interval = timedelta(seconds=5)
        self._scanner_positions = {"S1": (1.0, 2.0, "main"), "S2": (4.0, 2.0, "main")}
        self._room_centroids = {"Office": (2.0, 2.0)}
        self._floor_bounds = {"main": [0, 0, 10, 10]}
        self._scanner_abs_z = {"S1": 2.4}
        self._floor_bases = {"main": 0.0}
        self._floor_stack_idx = {"main": 0}
        self._rf_barriers: list = []
        self._use_metres = True
        self._pl_fits: dict = {}
        self._ema_rssi: dict = {}
        self._kalman_p: dict = {}
        self._silence_miss: dict = {}
        self._room_votes: dict = {}
        self._confirmed_room: dict = {}
        self._espresense_dist: dict = {}
        # DataUpdateCoordinator sets .data after its first successful poll;
        # None means nothing has run yet.
        self.data: dict | None = {"objects": {}}


class FakeOtherCoordinator:
    """The PadSpanCoordinator: no update_interval, no positioning state.

    Present so a handler that grabs the wrong one fails the way it failed live.
    """

    scan_interval = 10


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


async def _engine(database, tmp_path, *, enabled: bool = True) -> Engine:
    """A real engine with its real settings store and capture store, and the two coordinators under their keys."""
    engine = Engine(database=database, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {}
    settings = SettingsStore(engine)
    await settings.async_load()
    await settings.async_set(rssi_capture_enabled=enabled, rssi_capture_retention_days=14, room_change_delay_s=20.0,
                             kalman_q=0.125, kalman_r=8.0, data_mode="live")
    model = MagicMock()
    model.get_scanner_mappings.return_value = ({"S1": "Office", "S2": "Office"},
                                               {"S1": "main", "S2": "main"})
    model.room_geometry_m.return_value = {"Office": {}}
    cap = CaptureStore(engine)
    await cap.async_load()
    engine.data[DOMAIN].update({
        DATA_SETTINGS: settings,
        DATA_MODEL: model,
        DATA_CAPTURE: cap,
        PRESENCE_KEY: FakePresenceCoordinator(),
        # The decoy, under the key the broken version reached for.
        "coordinator": FakeOtherCoordinator(),
    })
    return engine


def _result(reply: messages.Reply) -> dict:
    assert reply.ok, f"the command sent no result; error={reply.code}: {reply.error}"
    return reply.result


async def test_starting_a_session_reads_the_presence_coordinator(database, tmp_path) -> None:
    """The regression. It has to reach the object that holds the state.

    Asserting on `sources` rather than merely on "no exception" is what makes
    this a wiring test: the count can only be right if the handler read the
    coordinator that actually has scanners on it.
    """
    engine = await _engine(database, tmp_path)
    cap = engine.data[DOMAIN][DATA_CAPTURE]

    res = _result(await commands.run(engine, START, {"minutes": 5, "label": "walk"}))

    assert res["ok"] is True
    assert res["sources"] == 2, "the handler did not see the coordinator's scanners"
    assert cap.recording is True

    # And the header carries the geometry, which is the other half of the
    # wiring. Read from disk, not from _pending: capture_start flushes so the
    # header lands before the first frame, which is the behaviour worth having.
    hdr = cap._path(res["session_id"]).read_text(encoding="utf-8").splitlines()[0]
    assert '"S1"' in hdr and '"Office"' in hdr
    # vote window: 20 s of room-change delay at a 5 s poll = 4 polls.
    assert '"vw":4' in hdr, hdr[:200]
    # The count for the opt-in report, which the legacy handler gave to telemetry.bump.
    assert engine.counts.get("capture_started") == 1


async def test_it_refuses_before_the_first_poll(database, tmp_path) -> None:
    """A session is only as real as the poll that feeds it.

    Started in the window after an HA restart, capture wrote a header, wrote
    an end line, and recorded zero frames — while reporting 22 healthy
    scanners, because that count comes from the fabric and not from anything
    having actually run. A recording that silently contains nothing is the
    worst failure this feature can have, so the precondition is checked.
    """
    engine = await _engine(database, tmp_path)
    engine.data[DOMAIN][PRESENCE_KEY].data = None      # has not polled yet

    reply = await commands.run(engine, START, {"minutes": 5})

    assert reply.ok is False and reply.result is None
    assert reply.code == "not_polling"
    assert reply.error == ("Positioning has not completed its first poll yet — wait a few "
                           "seconds after a restart and try again")
    assert engine.data[DOMAIN][DATA_CAPTURE].recording is False


async def test_it_refuses_while_the_feature_is_off(database, tmp_path) -> None:
    """The opt-in promise, enforced at the only door in."""
    engine = await _engine(database, tmp_path, enabled=False)

    reply = await commands.run(engine, START, {"minutes": 5})

    assert reply.ok is False and reply.result is None
    assert reply.code == "not_enabled"
    assert reply.error == "Enable RSSI Vector Capture in Settings → Features"
    assert engine.data[DOMAIN][DATA_CAPTURE].recording is False


async def test_a_second_start_does_not_orphan_the_first_session(database, tmp_path) -> None:
    """Two sessions writing one file would interleave two headers.

    Refusing is the only safe answer — the alternative silently corrupts the
    recording that was already running.
    """
    engine = await _engine(database, tmp_path)
    first = _result(await commands.run(engine, START, {"minutes": 5}))["session_id"]

    reply = await commands.run(engine, START, {"minutes": 5})
    assert reply.code == "already_recording" and reply.error == "A capture session is already running"
    assert engine.data[DOMAIN][DATA_CAPTURE]._session["id"] == first


async def test_stopping_when_idle_answers_instead_of_erroring(database, tmp_path) -> None:
    """"Not recording" is a fact about the world, not a failure of the call."""
    engine = await _engine(database, tmp_path)

    reply = await commands.run(engine, STOP, {})

    assert reply.ok is True
    assert _result(reply) == {"ok": False, "error": "Not recording"}


async def test_export_pages_the_file_and_reports_the_end(database, tmp_path) -> None:
    """The export transport. `eof` is the loop's only exit, so it has to be true."""
    engine = await _engine(database, tmp_path)
    sid = _result(await commands.run(engine, START, {"minutes": 5}))["session_id"]
    _result(await commands.run(engine, STOP, {}))

    page = _result(await commands.run(engine, GET, {"session_id": sid, "offset": 0, "limit": 2000}))
    assert page["eof"] is True
    assert page["lines"], "an exported session came back empty"

    reply = await commands.run(engine, GET, {"session_id": "nope", "offset": 0, "limit": 10})
    assert reply.code == "not_found" and reply.error == "No such capture session"


async def _recorded_session(engine: Engine) -> str:
    """Start a session, record a few real frames, stop it. Returns the session id."""
    cap = engine.data[DOMAIN][DATA_CAPTURE]
    sid = _result(await commands.run(engine, START, {"minutes": 5}))["session_id"]

    cap.mark_ground_truth("Office", x_m=0.0, y_m=0.0)
    obj = {"key": f"ble:{PHONE}", "kind": "ble", "address": PHONE,
           "identified": True, "room": "Office", "room_confidence": 0.9,
           "x_m": 1.0, "y_m": 0.0}
    # Spaced 5 s apart — MIN_FRAME_INTERVAL_S (1 s) would otherwise drop all
    # but the first if these landed within the same wall-clock second.
    coord = engine.data[DOMAIN][PRESENCE_KEY]
    for now in (1_700_000_000.0, 1_700_000_005.0, 1_700_000_010.0):
        cap.record_frame({obj["key"]: obj}, {obj["address"]: {"S1": -55.0}}, {},
                         {"S1": "Office"}, {"S1": "main"},
                         poll_s=5.0, vote_window=1, vote_threshold=1,
                         pinned={}, coord=coord, now=now)
    _result(await commands.run(engine, STOP, {}))
    return sid


async def test_replay_scores_a_finished_session(database, tmp_path) -> None:
    """The payoff (gap #13, best-in-class roadmap), wired end-to-end.

    The recorded object's OWN position (1.0, 0.0) against the ground-truth
    mark at the origin is a fixed 1 m error — the number this test proves
    reaches the command's reply.
    """
    engine = await _engine(database, tmp_path)
    sid = await _recorded_session(engine)

    res = _result(await commands.run(engine, REPLAY, {"session_id": sid}))

    assert res["ok"] is True
    assert res["baseline"]["position_scored_count"] >= 1
    assert res["baseline"]["mean_error_m"] == pytest.approx(1.0, abs=1e-6)
    assert "variant" not in res


async def test_replay_ab_runs_a_second_pass_under_overridden_settings(database, tmp_path) -> None:
    """An optional `settings` overlay replays the SAME frames a second time."""
    engine = await _engine(database, tmp_path)
    sid = await _recorded_session(engine)

    res = _result(await commands.run(engine, REPLAY, {"session_id": sid, "settings": {"room_change_delay_s": 0.0}}))

    assert "baseline" in res and "variant" in res
    assert res["variant_settings"]["room_change_delay_s"] == 0.0
    # Position accuracy is unaffected by a room-smoothing setting — see
    # capture_replay's module docstring for why position is not re-solved.
    assert res["variant"]["mean_error_m"] == res["baseline"]["mean_error_m"]


async def test_replay_refuses_a_session_still_recording(database, tmp_path) -> None:
    """Replaying a live session would read a half-written file mid-append."""
    engine = await _engine(database, tmp_path)
    sid = _result(await commands.run(engine, START, {"minutes": 5}))["session_id"]

    reply = await commands.run(engine, REPLAY, {"session_id": sid})
    assert reply.code == "still_recording" and reply.error == "Stop the session before replaying it"


async def test_replay_refuses_an_unknown_session(database, tmp_path) -> None:
    engine = await _engine(database, tmp_path)

    reply = await commands.run(engine, REPLAY, {"session_id": "nope"})
    assert reply.code == "not_found" and reply.error == "No such capture session"


async def test_a_mark_stamps_the_running_session_and_idle_is_an_answer(database, tmp_path) -> None:
    """New: the legacy suite had no case of the command `capture_mark`. A mark with no session answers as the legacy
    handler did, a mark on a session writes its ground-truth line, and a mark with no room is refused."""
    engine = await _engine(database, tmp_path)
    cap = engine.data[DOMAIN][DATA_CAPTURE]
    assert _result(await commands.run(engine, MARK, {"room": "Office"})) == {"ok": False, "error": "Not recording"}

    sid = _result(await commands.run(engine, START, {"minutes": 5}))["session_id"]
    reply = await commands.run(engine, MARK, {"room": "Office", "keys": [f"ble:{PHONE}"], "x_m": 1.5, "y_m": 2.0})
    assert reply == messages.Reply(ok=True, result={"ok": True, "room": "Office"})
    refused = await commands.run(engine, MARK, {})
    assert (refused.ok, refused.code, refused.error) == (False, "invalid_format", "the command needs the field room")
    _result(await commands.run(engine, STOP, {}))
    lines = cap._path(sid).read_text(encoding="utf-8").splitlines()
    assert '{"t":"gt"' in lines[1] and '"room":"Office"' in lines[1] and f'"keys":["ble:{PHONE}"]' in lines[1]
    assert '"x":1.5' in lines[1] and '"y":2.0' in lines[1]


async def test_a_delete_removes_a_finished_session_and_an_unknown_one_is_no_fault(database, tmp_path) -> None:
    """New: the legacy suite had no case of the command `capture_delete`."""
    engine = await _engine(database, tmp_path)
    cap = engine.data[DOMAIN][DATA_CAPTURE]
    sid = _result(await commands.run(engine, START, {"minutes": 5}))["session_id"]
    # The running session is no candidate.
    assert _result(await commands.run(engine, DELETE, {"session_id": sid})) == {"ok": True, "removed": False}
    _result(await commands.run(engine, STOP, {}))
    assert _result(await commands.run(engine, DELETE, {"session_id": sid})) == {"ok": True, "removed": True}
    assert not cap._path(sid).exists() and cap.list_sessions() == []
    assert _result(await commands.run(engine, DELETE, {"session_id": "nope"})) == {"ok": True, "removed": False}
