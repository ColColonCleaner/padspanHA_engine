# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A plan's stretch learnt from several scanned rooms, on the engine (scan_correct.py in the engine package, "Several
rooms").

The cases came from the legacy file tests/test_scan_correct_rooms.py. Each runs on the engine's database with the house
of scan_correct_commands.py, and each command goes through `commands.run`.
A made-up house only: no real house data.
"""
from __future__ import annotations

import json
import math

import pytest

from padspan_engine import fabric_truth as FT
from padspan_engine import scan_correct as S

from tests.engine.scan_correct_commands import (APPLY, K, PREVIEW, RECT, apply, call, everything, house, opened,  # noqa: F401
                                                preview, scan, trace, undo, uneven)

# n1 (1000 x 800 px) is given 10 x 8 m but truly is 8.5 x 6.4 (the kitchen, 3.4 x 2.4 m, is traced 4 x 3): its den,
# 3.0 x 2.0 m truly, traced from [0.55, 0.6].
_DEN = (0.55, 0.6, 0.55 + 3.0 / 8.5, 0.6 + 2.0 / 6.4)


async def _two_rooms(opened, folder, den=(3.0, 2.0), kitchen=None):  # noqa: F811
    engine, mdl, ms, cal = await house(opened, folder, **({"scan": kitchen} if kitchen else {}))
    trace(ms, "Den", *_DEN)
    scan(ms, mdl, "s2", "Den scan", [("Den", RECT(*den))])
    return engine, mdl, ms, cal


def _by(p: dict) -> dict:
    return {r["room"]: r for r in p["rooms_used"]}


async def test_two_rooms_that_agree_confirm_the_stretch_and_correct_together(opened, tmp_path):  # noqa: F811
    engine, mdl, ms, cal = await _two_rooms(opened, tmp_path)
    before = json.loads(everything(engine, mdl, ms, cal))
    p = await preview(engine)
    assert [(r["room"], r["scan_id"], r["primary"], r["used"]) for r in p["rooms_used"]] == [("Kitchen", "s1", True, True), ("Den", "s2", False, True)]
    assert p["joint"] == {"rooms": 2, "agree": True, "worst": None, "disagree": []}
    assert p["fit"]["factor"] == pytest.approx([0.85, 0.8], abs=1e-3) and p["fit"]["how"] == "measured"
    assert p["fit"]["size"]["rooms"] == 2 and p["fit"]["size"]["agree"] is True and p["fit"]["size"]["stretch"] == pytest.approx(1.0625, abs=1e-3), \
        "drawn 6 % too tall for its width: confirmed by two rooms"
    den = _by(p)["Den"]
    assert den["scan"] == "Den scan" and den["scan_m"] == pytest.approx([3.0, 2.0], abs=1e-3) and den["factor"] == pytest.approx([0.85, 0.8], abs=1e-3)
    assert den["stretch"] is True and den["disagrees"] is False and den["apart_pct"] == pytest.approx([0.0, 0.0], abs=0.1)
    out = await apply(engine, outline="rectangle")
    assert out["ok"] is True and out["plan_m"]["new"] == pytest.approx([8.5, 6.4], abs=0.01), out
    led = mdl.data[S.LEDGER]["n1"]
    assert [(r["scan_id"], r["room"], r["used"]) for r in led["rooms"]] == [("s1", "Kitchen", True), ("s2", "Den", True)], "one ledger, both rooms"
    s2 = mdl.map_transform("s2")
    assert (s2["origin_x_m"], s2["origin_y_m"], s2["scale_x_m"], s2["scale_y_m"]) == pytest.approx((0.45 + 8.5 * 0.55, 0.5 + 6.4 * 0.6, 3.0, 2.0), abs=0.005), \
        "the den's scan laid on the den, its size its own"
    assert math.cos(s2["rotation_rad"]) > 0.999
    assert (await preview(engine))["already"] is True
    assert (await call(engine, PREVIEW, scan_id="s2"))["undo"]["map_id"] == "n1", "the den's scan says it corrected the plan too"
    back = await undo(engine)
    assert back["ok"] is True and back["left_as_is"] == 0, back
    now = json.loads(everything(engine, mdl, ms, cal))
    assert now == before, [k for k in before if now[k] != before[k]]


async def test_two_rooms_that_disagree_are_named_and_one_is_left_out_only_by_its_tick(opened, tmp_path):  # noqa: F811
    """The den scanned 2.3 m deep where the plan's stretch says 2.0: it says the plan is drawn 8 % too wide, the kitchen
    6 % too tall. Neither is dropped for the owner: both are said, and the tick leaves one out."""
    engine, mdl, ms, cal = await _two_rooms(opened, tmp_path, den=(3.0, 2.3))
    p = await preview(engine)
    assert p["joint"]["agree"] is False and p["joint"]["disagree"] == ["Kitchen", "Den"] and p["joint"]["worst"] is None, p["joint"]
    by = _by(p)
    assert by["Den"]["used"] is True and by["Den"]["disagrees"] is True and by["Den"]["size"]["stretch"] == pytest.approx(0.85 / 0.92, abs=1e-3)
    assert by["Kitchen"]["size"]["stretch"] == pytest.approx(1.0625, abs=1e-3) and by["Den"]["apart_pct"][1] == pytest.approx(13.9, abs=0.3)
    assert p["fit"]["size"]["agree"] is False and p["fit"]["size"]["rooms"] == 2
    assert p["fit"]["factor"][1] != pytest.approx(0.8, abs=0.01), "both used until the owner says otherwise"
    q = await preview(engine, map_id="n1", room="Kitchen", leave_out=["Den"])
    by = _by(q)
    assert by["Den"]["used"] is False and by["Den"]["factor"] == pytest.approx([0.85, 0.92], abs=1e-3), "left out, and still said"
    assert q["joint"] == {"rooms": 1, "agree": True, "worst": None, "disagree": []} and q["fit"]["factor"] == pytest.approx([0.85, 0.8], abs=1e-3)
    s2 = json.dumps(mdl.map_transform("s2"), sort_keys=True)
    out = await apply(engine, outline="rectangle", leave_out=["Den"])
    assert out["ok"] is True and out["plan_m"]["new"] == pytest.approx([8.5, 6.4], abs=0.01), out
    assert [(r["room"], r["used"]) for r in mdl.data[S.LEDGER]["n1"]["rooms"]] == [("Kitchen", True), ("Den", False)]
    assert json.dumps(mdl.map_transform("s2"), sort_keys=True) == s2, "a room left out: its scan is not moved"
    assert (await call(engine, PREVIEW, scan_id="s2"))["undo"] is None, "nor did it correct the plan"


async def test_three_rooms_name_the_one_off_the_most(opened, tmp_path):  # noqa: F811
    engine, mdl, ms, cal = await _two_rooms(opened, tmp_path, den=(3.0, 2.3))
    trace(ms, "Study", 0.1, 0.6, 0.1 + 2.0 / 8.5, 0.6 + 3.0 / 6.4)
    scan(ms, mdl, "s3", "Study scan", [("Study", RECT(2.0, 3.0))], created="2026-12-18")
    p = await preview(engine)
    assert p["joint"]["worst"] == "Den" and "Den" in p["joint"]["disagree"] and p["joint"]["rooms"] == 3, p["joint"]


async def test_a_near_square_room_takes_the_way_an_elongated_one_says(opened, tmp_path):  # noqa: F811
    """Alone, the near-square kitchen could lie either way, so the owner is asked. With the den scanned (4.5 x 2.0 m: it
    can lie only one way, and says the plan is drawn 17 % too tall), the kitchen's way is the one that agrees: no
    question, the plan corrected to its true 10 x 8 m."""
    engine, mdl, ms, cal = await uneven(opened, tmp_path)
    trace(ms, "Den", 0.5, 0.5625, 0.95, 0.8125)
    scan(ms, mdl, "s2", "Den scan", [("Den", RECT(4.5, 2.0))])
    p = await preview(engine)
    assert "which_way" not in p and "ways" not in p, "the rooms together say which way"
    assert p["fit"]["factor"] == pytest.approx([1 / 1.14, 1 / 1.33], abs=0.002) and p["joint"]["agree"] is True and p["joint"]["rooms"] == 2
    assert p["fit"]["size"]["stretch"] == pytest.approx(1.1667, abs=0.002)
    alone = await preview(engine, map_id="n1", room="Kitchen", leave_out=["Den"])
    assert alone["which_way"] is True and len(alone["ways"]) == 2, "the den unticked: the kitchen alone can't say, and asks"
    out = await apply(engine, outline="rectangle")
    assert out["ok"] is True and out["plan_m"]["new"] == pytest.approx([10.0, 8.0], abs=0.02), out


async def test_two_near_square_rooms_still_ask(opened, tmp_path):  # noqa: F811
    engine, mdl, ms, cal = await uneven(opened, tmp_path)
    trace(ms, "Den", 0.55, 0.5, 0.88, 0.8875)                    # 3.3 x 3.1 m truly
    scan(ms, mdl, "s2", "Den scan", [("Den", RECT(3.3, 3.1))])
    before = json.loads(everything(engine, mdl, ms, cal))
    p = await preview(engine)
    assert p["which_way"] is True and p["turn"] is None and [w["turn"] for w in p["ways"]] == [False, True]
    laid, turned = p["ways"]
    assert laid["factor"] == pytest.approx([1 / 1.14, 1 / 1.33], abs=0.002) and turned["factor"][0] == pytest.approx(turned["factor"][1], abs=0.002)
    assert laid["size"]["rooms"] == 2 and laid["size"]["agree"] is True, "each way the two rooms agree: they can't say which"
    assert (await apply(engine, outline="rectangle"))["code"] == "which_way" and json.loads(everything(engine, mdl, ms, cal)) == before
    out = await apply(engine, outline="rectangle", turn=False)
    assert out["ok"] is True and out["plan_m"]["new"] == pytest.approx([10.0, 8.0], abs=0.02), out
    assert mdl.data[S.LEDGER]["n1"]["turn"] is False


async def test_the_rooms_of_one_scan_lie_one_way_round_together(opened, tmp_path):  # noqa: F811
    """Two near-square rooms, 3.24 x 3.0 m each. As two scans they can't say which way they lie (each way they agree);
    scanned together, in one frame, the den falls on the den only one way round: no question."""
    engine, mdl, ms, cal = await uneven(opened, tmp_path)
    trace(ms, "Den", 0.55, 0.5, 0.874, 0.875)                    # 3.24 x 3.0 m truly, from (5.5, 4.0)
    scan(ms, mdl, "s2", "Den scan", [("Den", RECT(3.24, 3.0))])
    assert (await preview(engine))["which_way"] is True, "as two scans: asked"
    ms.data["maps"] = [m for m in ms.data["maps"] if m["id"] not in ("s1", "s2")]
    den = [[x + 4.5, y + 3.0] for x, y in RECT(3.24, 3.0)]
    scan(ms, mdl, "s1", "Kitchen scan", [("Kitchen", RECT(3.24, 3.0)), (None, den)])
    p = await preview(engine)
    assert "which_way" not in p, p.get("ways")
    assert [(r["room"], r["scan_id"], r["orient"]) for r in p["rooms_used"]] == [("Kitchen", "s1", 0), ("Den", "s1", 0)], "one scan, one way"
    assert p["fit"]["factor"] == pytest.approx([1 / 1.14, 1 / 1.33], abs=0.002) and p["joint"] == {"rooms": 2, "agree": True, "worst": None, "disagree": []}
    out = await apply(engine, outline="rectangle")
    assert out["ok"] is True and out["plan_m"]["new"] == pytest.approx([10.0, 8.0], abs=0.02), out
    st, corner = mdl.map_transform("s1"), FT.placement_metres(mdl.map_transform("n1"), K[0], K[1])
    assert (st["origin_x_m"], st["origin_y_m"]) == pytest.approx(corner, abs=0.02) and math.cos(st["rotation_rad"]) > 0.999, \
        "laid so both its rooms fall on theirs, not a half turn round"


async def test_a_later_scan_checks_a_correction_already_made(opened, tmp_path):  # noqa: F811
    """The plan corrected from the kitchen; a den scanned later checks it. 6 % short, it says the plan is still drawn
    6 % too tall, and the two rooms disagree; 1.5 % off, it "agrees within 2 %". Either way the two rooms together are
    offered as a new correction, through the same backup, ledger and Undo."""
    engine, mdl, ms, cal = await house(opened, tmp_path)
    trace(ms, "Den", *_DEN)
    assert (await apply(engine, outline="rectangle"))["ok"] is True
    corrected = json.loads(everything(engine, mdl, ms, cal))
    scan(ms, mdl, "s2", "Den scan", [("Den", RECT(3.0, 2.0 * 0.94))])
    p = await call(engine, PREVIEW, scan_id="s2")
    c = p["check"]
    assert c["agrees"] is False and c["off_pct"] == pytest.approx(6.2, abs=0.1) and c["size"]["stretched"] is True and c["size"]["stretch"] > 1, c
    assert p["joint"]["agree"] is False and p["joint"]["disagree"] == ["Den", "Kitchen"]
    ms.data["maps"] = [m for m in ms.data["maps"] if m["id"] != "s2"]
    scan(ms, mdl, "s2", "Den scan", [("Den", RECT(3.0, 2.0 * 0.985))])
    p = await call(engine, PREVIEW, scan_id="s2")
    assert (p["map_id"], p["room"]) == ("n1", "Den")
    assert p["check"]["agrees"] is True and p["check"]["off_pct"] == pytest.approx(1.5, abs=0.1) and p["check"]["from"] == ["Kitchen scan"], p["check"]
    assert [(r["room"], r["scan_id"]) for r in p["rooms_used"]] == [("Den", "s2"), ("Kitchen", "s1")], "the kitchen, from the plan's correction"
    assert p["already"] is False and p["joint"]["agree"] is True
    assert p["fit"]["factor"] == pytest.approx([0.997, 0.997], abs=0.001), "together 0.6 % apart across and down: one scale, a little smaller"
    out = await call(engine, APPLY, scan_id="s2", map_id="n1", room="Den", outline="rectangle")
    assert out["ok"] is True, out
    assert {r["scan_id"] for r in mdl.data[S.LEDGER]["n1"]["rooms"]} == {"s1", "s2"}
    assert "check" not in await call(engine, PREVIEW, scan_id="s2"), "a correction it made is not checked against itself"
    back = await undo(engine)
    assert back["ok"] is True and back["left_as_is"] == 0, back
    now = json.loads(everything(engine, mdl, ms, cal))
    now["maps"]["maps"] = [m for m in now["maps"]["maps"] if m["id"] != "s2"]
    now["model"]["map_transforms"].pop("s2")
    led = corrected["model"].pop(S.LEDGER)
    assert S.LEDGER not in now["model"] and led["n1"]["scan_id"] == "s1", "one Undo: the plan's last correction's"
    assert now == corrected, [k for k in corrected if now[k] != corrected[k]]


async def test_across_and_down_within_three_percent_together_are_one_scale(opened, tmp_path):  # noqa: F811
    """The kitchen alone says 3.7 % between across and down (two scales); with the den, which says none, the rooms
    together say 1.8 %: one scale, the plan's size alone."""
    engine, mdl, ms, cal = await _two_rooms(opened, tmp_path, den=(3.0, 2.125), kitchen=RECT(3.4, 2.46))
    p = await preview(engine)
    assert p["fit"]["factor"][0] == p["fit"]["factor"][1] and p["fit"]["size"]["stretched"] is False and p["joint"]["agree"] is True
    alone = await preview(engine, map_id="n1", room="Kitchen", leave_out=["Den"])
    assert alone["fit"]["factor"] == pytest.approx([0.85, 0.82], abs=1e-3) and alone["fit"]["how"] == "measured"


async def test_a_room_alone_is_corrected_as_it_always_was(opened, tmp_path):  # noqa: F811
    engine, mdl, ms, cal = await house(opened, tmp_path)
    p = await preview(engine)
    assert not {"rooms_used", "joint", "check"} & set(p) and p["fit"]["size"]["rooms"] == 1 and p["fit"]["factor"] == [0.85, 0.8]
    scan(ms, mdl, "s2", "Den scan", [("Den", RECT(3.0, 2.0))])
    assert "rooms_used" not in await preview(engine), "a scan of a room not traced on the plan doesn't bear on it"


async def test_no_room_ticked_is_refused(opened, tmp_path):  # noqa: F811
    engine, mdl, ms, cal = await _two_rooms(opened, tmp_path)
    p = await preview(engine, map_id="n1", room="Kitchen", leave_out=["Kitchen", "Den"])
    assert p["ok"] is False and p["code"] == "no_rooms_used"
