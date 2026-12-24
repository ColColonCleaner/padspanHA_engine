# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The two commands that give what a big crowd's live update leaves out: `objects_held` and `adverts_held`
(snapshot_builder.py).

Each case is new. The legacy cases of the two handlers are in tests/test_big_crowd.py, and they use that file's
crowd of a whole build, which has no engine form yet. A case here gives the engine the held state of a build, and
stands in for the build itself, so it holds the rules of the handlers alone: the build runs first, a screen that
asks gets a recent answer, and the answer of the devices holds the seconds since its build.
"""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from padspan_engine import commands
from padspan_engine import snapshot_builder as SB
from padspan_engine.const import DOMAIN

OBJECTS, ADVERTS = "padspan_ha/objects_held", "padspan_ha/adverts_held"
TAG = "02:00:00:5A:5A:31"


@pytest.fixture
def house(monkeypatch):
    """An engine with no held state, and a stand-in for the build that counts each run."""
    engine = SimpleNamespace(data={DOMAIN: {}}, builds=0)

    async def _build(_engine):
        _engine.builds += 1
        return {}
    monkeypatch.setattr(SB, "_live_snapshot", _build)
    return engine


async def _result(engine, name):
    reply = await commands.run(engine, name, {})
    assert reply.ok, f"{name} sent no result; error={reply.code}: {reply.error}"
    return reply.result


async def test_a_house_with_no_crowd_gets_the_empty_answers_after_a_build(house):
    objects = await _result(house, OBJECTS)
    assert house.builds == 1, "the command runs the build first, so the answer is the newest build's"
    assert 0.0 <= objects.pop("built_s_ago") < 1.0
    assert objects == {"list": [], "log": None, "now": None}
    assert await _result(house, ADVERTS) == {"advertisements": [], "log": None}
    assert house.builds == 2


async def test_the_held_devices_come_with_the_seconds_since_their_build(house):
    dom = house.data[DOMAIN]
    build = {"rows": [], "plain": [], "now": time.time() - 30}
    rows = [{"key": f"ble:{TAG}", "held_ts": 1.0}]
    answer = {"list": rows, "log": {"epoch": "e1", "seq": 4}, "now": build["now"]}
    dom[SB._HELD] = build
    dom[SB._HELD_ANSWER] = {"held": build, "answer": answer, "at": time.monotonic()}
    got = await _result(house, OBJECTS)
    assert got["list"] is rows and got["log"] == {"epoch": "e1", "seq": 4} and got["now"] == build["now"]
    assert 30.0 <= got["built_s_ago"] < 31.0
    assert answer == {"list": rows, "log": {"epoch": "e1", "seq": 4}, "now": build["now"]}, "the kept answer has no new key"


async def test_a_screen_that_asks_gets_a_recent_answer_of_another_build_and_an_old_one_is_worked_out(house):
    dom = house.data[DOMAIN]
    earlier = {"rows": [], "plain": [], "now": 1_790_000_000.0}
    rows = [{"key": f"ble:{TAG}", "held_ts": 1.0}]
    dom[SB._HELD_ANSWER] = {"held": earlier, "answer": {"list": rows, "log": {"epoch": "e1", "seq": 4}, "now": earlier["now"]},
                            "at": time.monotonic()}
    newest = dom[SB._HELD] = {"rows": [], "plain": [], "now": 1_790_000_005.0, "log": {"epoch": "e1", "seq": 6}}
    assert (await _result(house, OBJECTS))["list"] is rows, "worked out within the last seconds: that one is given"
    dom[SB._HELD_ANSWER]["at"] = time.monotonic() - SB._HELD_ASK_EVERY_S - 1
    got = await _result(house, OBJECTS)
    assert got["list"] == [] and got["log"] == {"epoch": "e1", "seq": 6} and got["now"] == newest["now"]
    assert dom[SB._HELD_ANSWER]["held"] is newest


async def test_the_held_adverts_come_with_the_log_and_a_recent_complete_answer_stands_in(house):
    dom = house.data[DOMAIN]
    ads = [{"address": TAG, "source": "02:00:00:5A:5A:11", "_xref": {"key": f"ble:{TAG}"}}]
    done = {"done": True, "ads": ads, "log": {"epoch": "e1", "seq": 9, "events": []}, "state": {"now": 1_790_000_000.0}}
    dom[SB._HELD_ADS] = done
    assert await _result(house, ADVERTS) == {"advertisements": ads, "log": {"epoch": "e1", "seq": 9}, "now": 1_790_000_000.0}
    # The next build's adverts are not enriched yet. A screen that asks within the last seconds gets the last
    # complete answer, and the next build's adverts stay as they are.
    nxt = {"done": False, "ads": [{"address": TAG}], "log": {"epoch": "e1", "seq": 12}, "state": {"now": 1_790_000_005.0}}
    dom[SB._HELD_ADS] = nxt
    dom[SB._HELD_ADS_ANSWER] = {"held": done, "at": time.monotonic()}
    got = await _result(house, ADVERTS)
    assert got["advertisements"] is ads and got["log"] == {"epoch": "e1", "seq": 9} and nxt["done"] is False
