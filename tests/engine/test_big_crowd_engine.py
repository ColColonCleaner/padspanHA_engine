# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A big Bluetooth crowd (#91) on the engine's build: the cases of the legacy file tests/test_big_crowd.py that
read the module's two crowds `big` and `before`.

Past HOLD_STRANGERS_OVER strangers in the object history, each live update carries what was heard in the last 15
minutes, everything someone looks after and every entity. The older strangers stay in the history and come on
request (snapshot_builder.held_objects, padspan_ha/objects_held), each as the list showed it before, folded by the
guessing merges as it was. tests/engine/test_big_crowd_engine_part2.py holds the cases that make their own crowd.

The legacy cases ran the legacy build on the legacy harness tests/golden_snapshot.py, with strangers added to the
harness's history file. Here the house is the harness's own house, as the reference set `snapshot_builds` holds
it, with the same rows added to its history file (tests/engine/big_crowd.py). reference/build_replay.py gives that
house to the engine through the contract's input messages, feeds the harness's advertisements into the engine's
ingest, and runs the engine's build at the harness's six moments. Each name that a legacy case changed in the
legacy module is changed in padspan_engine.snapshot_builder. A legacy websocket handler call is a call of the
engine's command of the same name (commands.run), and its reply's result is the payload that the handler sent.

The crowd's first byte is 0xC4: a static random address, not a throwaway one, and with 0x02 clear none of the
guessing merges takes it, so each is one row in either list. FOLD and FOLD_HELD are strangers the merges do take
(one maker payload on random addresses, D4): one group led by a device heard a minute ago, one with no member heard
for hours.
"""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

import pytest

from padspan_engine import commands
from padspan_engine import snapshot_builder as SB
from padspan_engine.const import DATA_OBJECT_HISTORY, DATA_SETTINGS, DOMAIN
from tests.engine import big_crowd as bc
from tests.engine.big_crowd import FOLD_HELD_MD, FOLD_LEAD, FOLD_MD, FOLLOWED, HA_DEVICE, LABELLED_ONLY, LINKED, MERGE_KINDS, NOW, OFFICE, SOON
from tests.legacy_worktree import needs_legacy_worktree

# The reference set comes from the legacy harness, which runs from the worktree of the starting commit.
pytestmark = needs_legacy_worktree

OBJECTS, ADVERTS = "padspan_ha/objects_held", "padspan_ha/adverts_held"
_keys, _shown, _as_before = bc.keys, bc.shown, bc.as_before


@pytest.fixture(scope="module")
def big(reference_set, tmp_path_factory):
    mp = pytest.MonkeyPatch()
    try:
        return bc.builds(reference_set(bc.SET), tmp_path_factory.mktemp("big"), mp, 2500)
    finally:
        mp.undo()


@pytest.fixture(scope="module")
def before(reference_set, tmp_path_factory):
    """The same house with the switch out of reach: the list as it was."""
    mp = pytest.MonkeyPatch()
    try:
        return bc.builds(reference_set(bc.SET), tmp_path_factory.mktemp("before"), mp, 2500, over=10**9)
    finally:
        mp.undo()


async def _result(engine, name):
    reply = await commands.run(engine, name, {})
    assert reply.ok, f"{name} sent no result; error={reply.code}: {reply.error}"
    return reply.result


def test_past_the_count_the_update_carries_what_is_around_now_and_everyones_own(big):
    for b in big:
        objs = b["snap"]["objects"]["list"]
        assert b["strangers"] > SB.HOLD_STRANGERS_OVER
        # No stranger older than 15 minutes in the update.
        old = [o["key"] for o in objs if o.get("kind") in ("ble", "ibeacon") and not o.get("identified")
               and not o.get("user_label") and (o.get("age_s") or 0) > 900 and not o.get("device")
               and not o.get("linked_entities") and o["key"] != "ble:" + FOLLOWED]
        assert old == [], old[:5]
        keys = _keys(objs)
        # What someone looks after stays, however long unheard.
        for a in (LABELLED_ONLY, FOLLOWED, HA_DEVICE, LINKED, "C4:00:00:00:00:99"):
            assert "ble:" + a in keys, a
        # Every entity, and what was heard now.
        assert {o["key"] for o in objs if o.get("kind") == "entity"}
        assert all(any(o.get("entity_id") == e for o in objs) for e in ("device_tracker.tile_keys",))
    first = _keys(big[0]["snap"]["objects"]["list"])
    assert "ble:" + NOW in first and "ble:" + SOON in first and "ble:" + FOLD_LEAD in first
    assert len(big[0]["snap"]["objects"]["list"]) < 200
    # Fourteen minutes old at the first build, left out once past 15.
    assert "ble:" + SOON not in _keys(big[0]["held"])
    assert "ble:" + SOON not in _keys(big[2]["snap"]["objects"]["list"]) and "ble:" + SOON in _keys(big[2]["held"])


def test_shown_with_the_answer_the_list_and_its_counts_are_what_they_were_before(big, before):
    """The update's devices and the answer's are the list before, the merges'
    work in both (a listed device that took held rows carries them in the
    update, as it did), the counts and the report's merge counts too
    (merge_same_name, merge_same_data, dedup_absorbed, cached_objects, ...)."""
    for b_new, b_old in zip(big, before):
        _as_before(b_new, b_old)
        sm = b_new["snap"]["objects"]["summary"]
        assert sm["held_old"] > 2000 and sm["held_shown"] == len(b_new["held"]) == len(b_new["held_keys"])
        assert sm["held_since_ts"] == min(o["held_ts"] for o in b_new["held"])
        # Newest first.
        ts = [o["held_ts"] for o in b_new["held"]]
        assert ts == sorted(ts, reverse=True)
    # The folds: the 30 into the device heard a minute ago (in the update), the
    # 20 into the freshest of them; one of each MERGE_KINDS' held pairs too, both
    # of D3, D5, D6 and D7's.
    sm = big[0]["snap"]["objects"]["summary"]
    assert sm["held_shown"] == sm["held_old"] - 30 - 19 - 9
    lead = {o["key"]: o for o in big[0]["snap"]["objects"]["list"]}["ble:" + FOLD_LEAD]
    assert len(lead["all_addresses"]) == 31 and lead["_dedup_reason"] == "same_manuf_data"
    held_leads = [o for o in big[0]["held"] if o.get("manufacturer_data") == FOLD_HELD_MD]
    assert len(held_leads) == 1 and len(held_leads[0]["all_addresses"]) == 20


def test_each_merge_kind_between_a_listed_device_and_held_rows_folds_as_before(big, before):
    """D2 (an Eddystone ID: a louder held row leads and takes the listed one,
    which leaves the update), D3, D5, D6 and D7 (the listed device leads and
    carries the held ones in the update)."""
    b, w = big[0], before[0]
    old = {o["key"]: o for o in w["snap"]["objects"]["list"]}
    upd = {o["key"]: o for o in b["snap"]["objects"]["list"]}
    held = {o["key"]: o for o in b["held"]}
    for kind, (shape, _extra) in MERGE_KINDS.items():
        keys = ["ble:" + shape % i for i in range(3)]
        shown_before = [k for k in keys if k in old]
        assert len(shown_before) == 1, (kind, shown_before)
        if kind == "D2":
            assert shown_before[0] in held and keys[0] not in upd and len(held[shown_before[0]]["all_addresses"]) == 3
        else:
            assert shown_before == [keys[0]] and len(upd[keys[0]]["all_addresses"]) == 3, kind
    assert upd["ble:" + MERGE_KINDS["D7"][0] % 0]["name"] == "Unknown BLE (3 rotations)"


def _coordinator(settings: dict):
    """The engine's presence coordinator on a stand-in engine with these settings (the legacy make_coordinator of
    tests/test_poll_level.py)."""
    from padspan_engine.presence_coordinator import PresenceCoordinator
    engine = MagicMock()
    store = MagicMock()
    store.data = dict(settings)
    engine.data = {DOMAIN: {DATA_SETTINGS: store}}
    coord = PresenceCoordinator(engine)
    coord._pending_room_changes = []
    return coord


def _poll(coord, snap: dict) -> dict:
    """One poll of the coordinator over `snap`. Only the snapshot source and the resolver of private addresses are
    stand-ins (the legacy run_poll of tests/test_poll_level.py)."""
    resolver = MagicMock()
    resolver.has_devices.return_value = False

    async def _snap(_engine):
        return snap

    async def _get_resolver(_engine):
        return resolver

    with patch("padspan_engine.live_snapshot._live_snapshot", _snap), \
         patch("padspan_engine.private_ble_resolver.get_resolver", _get_resolver):
        return asyncio.run(coord._async_update_data())


def test_the_background_count_counts_the_held_devices(big, before):
    """presence_coordinator's background count (the report's background_n): the
    update's background objects and the held devices, as the whole list counted."""
    fields = ("key", "kind", "address", "age_s", "identified", "user_label")
    counts = []
    for objs, held_shown in ((before[0]["snap"]["objects"]["list"], 0),
                             (big[0]["snap"]["objects"]["list"], len(big[0]["held"]))):
        snap = {"objects": {"list": [{f: o.get(f) for f in fields if f in o} for o in objs]},
                "ble": {"advertisements": [], "radios": []}}
        snap["objects"]["summary"] = {"held_shown": held_shown} if held_shown else {}
        coord = _coordinator({"followed_addrs": [FOLLOWED]})
        _poll(coord, snap)
        counts.append(coord.last_object_counts)
    assert counts[0] == counts[1] and counts[0]["background"] > 2000


def test_an_advert_of_a_held_ibeacon_keeps_its_ids(big):
    """The sub-label and the UUID search read an advert's ibeacon_uuid, major and
    minor from its link, a held device's too."""
    row = {"key": "ibeacon:u1:1:2", "kind": "ibeacon", "name": "iBeacon u1", "ibeacon_uuid": "u1",
           "ibeacon_major": 1, "ibeacon_minor": 2}
    ad = {"address": "C4:66:00:00:00:01", "source": OFFICE, "age_s": 4000.0, "rssi": -80}
    SB._enrich_adverts(big[-1]["engine"], [ad], {ad["address"]: row}, False, lambda a, s=None: None, {id(row)})
    assert ad["_xref"] == {"key": row["key"], "kind": "ibeacon", "label": "iBeacon u1", "ibeacon_uuid": "u1",
                           "ibeacon_major": 1, "ibeacon_minor": 2}


def test_only_rows_a_merge_could_take_are_replayed_into_the_merges(big):
    """The held rows no merge can take (the crowd's 0xC4 addresses: 0x02
    clear) are not replayed into the merges; the ones one can are, each
    row's answer worked out once (kept by row from one build to the next)."""
    hs = big[-1]["hs"]
    plain = {r["key"] for r in hs["plain"]}
    assert any(k.startswith("ble:C4:5A") for k in plain)
    assert not any(k.startswith(("ble:D6:5A", "ble:DA:EE", "ble:E2:EE")) for k in plain)
    assert all(r is big[-1]["engine"].data[DOMAIN][DATA_OBJECT_HISTORY][r["key"]] for r in hs["plain"])
    memo = big[-1]["engine"].data[DOMAIN][SB._MERGE_MEMO]
    assert not any(k.startswith("ble:C4:5A") and v[1] for k, v in memo.items())
    hist = big[-1]["engine"].data[DOMAIN][DATA_OBJECT_HISTORY]
    assert all(v[0] is hist[k] for k, v in memo.items() if k in hist)


def _keep_this_build(monkeypatch, b):
    """The commands build the update first (_live_snapshot), and its cache
    lasts a few seconds: on a slow machine the test outlasts it and a new build
    brings new held sets. These tests are about the answer, so the build stays
    this one."""
    async def _same(engine):
        return b["snap"]
    monkeypatch.setattr(SB, "_live_snapshot", _same)


async def test_the_answer_is_worked_out_once_a_build_and_a_screen_gets_a_recent_one(monkeypatch, big):
    """Once a build; a screen asking within 10 s of the last one worked out
    gets that one (any build's: its log says which), never an empty one, and
    the 10 s run from when it was worked out, not from the last ask."""
    b = big[-1]
    engine, dom = b["engine"], b["engine"].data[DOMAIN]
    _keep_this_build(monkeypatch, b)
    first = await SB.held_objects(engine)
    assert await SB.held_objects(engine) is first
    runs = []
    real = SB._held_row
    monkeypatch.setattr(SB, "_held_row", lambda hs, o, plain: runs.append(1) or real(hs, o, plain))
    sent = []
    monkeypatch.setitem(dom, SB._HELD, dict(dom[SB._HELD]))         # the next build
    at = dom[SB._HELD_ANSWER]["at"] = SB.time.monotonic()
    sent.append(await _result(engine, OBJECTS))
    assert runs == [] and sent[0]["list"] is first["list"] and sent[0]["log"] == first["log"]
    assert dom[SB._HELD_ANSWER]["at"] == at                          # asking moved nothing
    dom[SB._HELD_ANSWER]["at"] = at - 11                             # 11 s after it was worked out
    sent.append(await _result(engine, OBJECTS))
    assert len(runs) == len(sent[1]["list"]) == len(first["list"]) and sent[1]["built_s_ago"] >= 0
    assert (await SB.held_objects(engine))["list"] is sent[1]["list"]
    assert not [k for k in dom if "asked" in k]


async def test_a_quick_second_ask_for_the_adverts_gets_the_last_complete_answer(monkeypatch, big):
    b = big[-1]
    engine, dom = b["engine"], b["engine"].data[DOMAIN]
    _keep_this_build(monkeypatch, b)
    # The build's own answer is stamped by the replay's clock (its monotonic starts at 10,000 s), which cannot be
    # set against the real one: on a machine up less than that, it looks recent however far back it was put. This
    # test works out its own.
    monkeypatch.delitem(dom, SB._HELD_ADS_ANSWER, raising=False)
    sent = []
    monkeypatch.setitem(dom, SB._HELD_ADS, {**dom[SB._HELD_ADS], "ads": [dict(a) for a in dom[SB._HELD_ADS]["ads"]],
                                            "done": False})
    sent.append(await _result(engine, ADVERTS))
    first = sent[0]["advertisements"]
    assert len(first) == len(b["held_ads"]) > 0 and all("_xref" in a for a in first)
    # The next build keeps its own held adverts, not enriched yet: the screen
    # opened two seconds later gets the last complete answer, not none.
    nxt = {**dom[SB._HELD_ADS], "ads": [{k: v for k, v in a.items() if k != "_xref"} for a in first], "done": False}
    monkeypatch.setitem(dom, SB._HELD_ADS, nxt)
    sent.append(await _result(engine, ADVERTS))
    assert sent[1]["advertisements"] is first and nxt["done"] is False
    dom[SB._HELD_ADS_ANSWER]["at"] = SB.time.monotonic() - 11       # worked out 11 s ago
    sent.append(await _result(engine, ADVERTS))
    assert sent[2]["advertisements"] is nxt["ads"] and nxt["done"] is True and all("_xref" in a for a in nxt["ads"])


def test_the_report_counts_a_builds_listed_and_held_devices_together_and_works_nothing_out(monkeypatch, big, before):
    """held_for_report gives the report a build's update and its held answer together, which count as the list
    before counted: the answer ensure_snapshot worked out and the update of its build, also when a build has landed
    since; it works nothing out (no row finished on the event loop).

    The engine's part of the legacy case of the same name. The legacy case read objects_total, objects_identified,
    objects_by_kind and object_detail from the bridge's report (telemetry.build_payload). The engine's part is the
    pair that the report counts, so this case holds the count of objects_total (the pair's length) and the keys of
    the pair. The three other counts are made by the bridge's report text, and stay with the legacy case."""
    def boom(*_a, **_k):
        raise AssertionError("the report worked held rows out")
    monkeypatch.setattr(SB, "_finish_held", boom)
    monkeypatch.setattr(SB, "_held_row", boom)

    def report(snap, answer_of):
        engine = MagicMock()
        engine.data = {DOMAIN: {"snapshot_cache": (0.0, snap)}}
        engine.data[DOMAIN][SB._HELD_ANSWER] = {"held": answer_of["hs"], "answer": {"list": answer_of["held"]}, "at": 0.0}
        return SB.held_for_report(engine)
    for n in (0, 1):
        was = before[n]["snap"]["objects"]["list"]
        # The answer is this build's, then an earlier one's (a build landed in between).
        for pair in (report(big[n]["snap"], big[n]), report(big[n + 1]["snap"], big[n])):
            obj_list = list(pair[0]) + list(pair[1])
            assert len(obj_list) == len(was)
            assert sorted(o["key"] for o in obj_list) == sorted(o["key"] for o in was)


def test_the_update_carries_the_adverts_of_now_and_of_what_it_lists(big):
    for b in big:
        ble = b["snap"]["ble"]
        listed = set()
        for o in b["snap"]["objects"]["list"]:
            listed.update(str(a).upper() for a in (o.get("address"), o.get("current_address"), *(o.get("all_addresses") or ())) if a)
        assert all(a["age_s"] <= 900 or a["address"].upper() in listed for a in ble["advertisements"])
        assert ble["held_ads"] == len(b["held_ads"])
        if b["held_ads"]:
            assert ble["held_since_ts"] == min(ble["held_at"] - a["age_s"] for a in b["held_ads"])
            assert ble["held_at"] == b["hs"]["now"]
        # Each receiver that heard a held advert says so; the others don't.
        assert {r["source"] for r in ble["radios"] if r.get("held_ads")} == {a["source"] for a in b["held_ads"]}
        assert all(a["age_s"] > 900 and a["address"].upper() not in listed for a in b["held_ads"])
    assert big[-1]["snap"]["ble"]["held_ads"] > 0          # adverts heard at the start are past 15 minutes by the end


def test_with_the_held_adverts_the_list_is_what_it_was_before(big, before):
    """The update's adverts and the held ones: every advert of the list
    before, each with its maker, type and services and the link to its device
    as before. An advert whose device is held carries that device's key, kind
    and label, and its own name and type (the device isn't in the update for
    the screen to read them from)."""
    for b_new, b_old in zip(big, before):
        old = {(a["address"], a["source"]): a for a in b_old["snap"]["ble"]["advertisements"]}
        new = {(a["address"], a["source"]): a for a in b_new["snap"]["ble"]["advertisements"] + b_new["held_ads"]}
        assert set(new) == set(old)
        held = set(b_new["held_keys"])
        listed = _keys(b_new["snap"]["objects"]["list"])
        for k, a in new.items():
            w = old[k]
            if a["_xref"] and "identified" not in a["_xref"]:              # its device is held
                assert (a["_xref"]["key"], a["_xref"]["kind"]) == (w["_xref"]["key"], w["_xref"]["kind"])
                assert a.get("best_name") and a.get("company_name") == w.get("company_name")
            elif a != w:
                # Before, the list's last row with the address won, an hours-old
                # row now held (a beacon pack's split twin); the update's own
                # device has it now. Nothing else differs.
                assert w["_xref"]["key"] in held and a["_xref"]["key"] in listed, k
                assert {f: v for f, v in a.items() if f != "_xref"} == {f: v for f, v in w.items() if f != "_xref"}, k


async def test_asking_changes_nothing_in_the_history(big):
    hist = big[-1]["engine"].data[DOMAIN][DATA_OBJECT_HISTORY]
    fold = [r for r in hist.values() if r.get("manufacturer_data") in (FOLD_MD, FOLD_HELD_MD)]
    before = [(dict(r["manufacturer_data"]), list(r.get("all_addresses") or [])) for r in fold]
    await SB.held_objects(big[-1]["engine"])
    assert [(dict(r["manufacturer_data"]), list(r.get("all_addresses") or [])) for r in fold] == before


def test_a_house_between_the_two_counts_keeps_what_it_had(monkeypatch, big, reference_set, tmp_path):
    n = big[0]["strangers"]                    # this house's count, about 2,550
    # On before, and still above the lower count: stays on though not past the upper.
    on = bc.builds(reference_set(bc.SET), tmp_path, monkeypatch, 2500, over=n + 100, under=n - 100, start_on=True)
    assert all(b["snap"]["objects"]["summary"].get("held_old") for b in on)
    assert all(b["engine"].data[DOMAIN][SB._HOLD_ON] is True for b in on[-1:])


def test_off_below_the_lower_count_and_not_on_again_until_past_the_upper(monkeypatch, big, reference_set, tmp_path):
    n = big[0]["strangers"]
    off = bc.builds(reference_set(bc.SET), tmp_path, monkeypatch, 2500, over=n + 100, under=n + 50, start_on=True)
    assert all("held_old" not in b["snap"]["objects"]["summary"] for b in off)
    assert off[-1]["engine"].data[DOMAIN][SB._HOLD_ON] is False


def test_the_update_logs_each_stranger_that_became_held_and_each_held_one_that_left_otherwise(big):
    """Each build's log entries: the devices held now and not at the build
    before (SOON, 14 minutes old at the first build, in the build whose update
    leaves it out), and the ones held before that are neither held nor listed
    now and didn't leave by age. The adverts' log the same, by address|source."""
    soon = False
    for prev, b in zip(big, big[1:]):
        log, was = b["snap"]["objects"]["summary"]["held_log"], prev["snap"]["objects"]["summary"]["held_log"]
        assert log == b["hs"]["log"] and b["log"] == {"epoch": log["epoch"], "seq": log["seq"]} and log["epoch"] == was["epoch"]
        listed = _keys(b["snap"]["objects"]["list"])
        mine = [e for n, e in enumerate(log["events"]) if log["from"] + n > was["seq"]]
        assert len(mine) == log["seq"] - was["seq"]
        cur, old, since = b["hs"]["ts"], prev["hs"]["ts"], b["hs"]["since"]
        assert {k for k, j in mine if j} == set(cur) - set(old)
        assert {k for k, j in mine if not j} == {k for k, t in old.items() if k not in cur and k not in listed and t >= since}
        soon = soon or ["ble:" + SOON, 1] in mine
        ads, ads_was = b["snap"]["ble"]["held_log"], prev["snap"]["ble"]["held_log"]
        mine_ads = [e for n, e in enumerate(ads["events"]) if ads["from"] + n > ads_was["seq"]]
        now_ads = {f"{a['address']}|{a['source']}" for a in b["held_ads"]}
        was_ads = {f"{a['address']}|{a['source']}" for a in prev["held_ads"]}
        assert {k for k, j in mine_ads if j} == now_ads - was_ads
    assert soon


async def test_the_answer_comes_over_the_command(monkeypatch, big):
    """The legacy case `test_the_answer_comes_over_the_websocket`, on the engine's two commands. The legacy case
    also read the message id of each reply (7 and 8): a command's reply carries no message id, so that part is left
    out. That the legacy websocket.py registers the two handlers stays with the legacy file."""
    b = big[-1]
    engine = b["engine"]
    _keep_this_build(monkeypatch, b)
    engine.data[DOMAIN].pop(SB._HELD_ANSWER, None)
    objects = await _result(engine, OBJECTS)
    assert objects and len(objects["list"]) == len(b["held"])
    assert objects["log"] == b["log"] and objects["built_s_ago"] >= 0
    adverts = await _result(engine, ADVERTS)
    assert len(adverts["advertisements"]) == len(b["held_ads"]) > 0
    assert adverts["log"]["seq"] == b["snap"]["ble"]["held_log"]["seq"]
