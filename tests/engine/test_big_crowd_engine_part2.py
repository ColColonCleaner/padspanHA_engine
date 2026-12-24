# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A big Bluetooth crowd (#91) on the engine's build: the cases of the legacy file tests/test_big_crowd.py that make
their own crowd, and the cases that need no build.

tests/engine/test_big_crowd_engine.py says how the legacy harness became the engine's replay of the reference set
`snapshot_builds` (tests/engine/big_crowd.py). Below the count nothing changes (tests/engine/test_build_replay.py
holds the house without a crowd byte for byte).
"""
from __future__ import annotations

import pytest

from padspan_engine import snapshot_builder as SB
from padspan_engine.const import DATA_OBJECT_HISTORY, DOMAIN
from tests.engine import big_crowd as bc
from tests.engine.big_crowd import LABELLED_ONLY, MERGE_KINDS, NOW, row
from tests.legacy_worktree import needs_legacy_worktree

_keys, _shown, _as_before = bc.keys, bc.shown, bc.as_before


@needs_legacy_worktree
def test_below_the_count_every_stranger_is_listed_as_before(monkeypatch, reference_set, tmp_path):
    builds = bc.builds(reference_set(bc.SET), tmp_path, monkeypatch, 1500)
    for b in builds:
        snap = b["snap"]
        assert b["strangers"] <= SB.HOLD_STRANGERS_OVER
        assert not [k for k in snap["objects"]["summary"] if k.startswith("held_")]
        assert "objects_held" not in snap.get("raw_counts", {}) and "held_log" not in snap["ble"]
        assert snap["objects"]["summary"]["total"] == len(snap["objects"]["list"])
        assert b["held"] == [] and b["hs"] is None
        assert not {SB._HELD, SB._HELD_ANSWER, SB._MERGE_MEMO, SB._HELD_ADS} & set(b["engine"].data[DOMAIN])
    listed = _keys(builds[0]["snap"]["objects"]["list"])
    assert set(bc.crowd(1500)) <= listed


# Several listed rows in one group with held ones (a short timeout, just after a
# restart), and a merge that changes what a later one takes.
D7X = "DA:EE:00:00:09:%02X"
L1, L2, H1 = "DA:EE:00:00:0A:01", "DA:EE:00:00:0A:02", "DA:EE:00:00:0A:03"
APPLE_NEAR = {"76": "0x10 0x05 0x01 0x1c 0x2a 0x3b"}
MS_PAYLOAD = {"6": "0x01 0x09 0x20 0x02 0x22 0x77"}


def _groups() -> dict:
    """Two listed bare rows and two held ones on one scanner set, with
    MERGE_KINDS' D7 three (D7: the old single pass makes one device of all
    seven); L1 (Apple and another maker's payload, heard a minute ago), L2
    (Apple's only) and H1 (the other maker's, held): D4 gives L1 H1's
    receiver, so D5 no longer puts L1 with L2 and MERGE_KINDS' D5 three, and
    L1 stays a device of its own, as before."""
    out = {"ble:" + D7X % i: row(D7X % i, age, sources=[]) for i, age in enumerate((60.0, 300.0, 4000.0, 6000.0))}
    out["ble:" + L1] = row(L1, 60.0, manufacturer_data={**APPLE_NEAR, **MS_PAYLOAD}, sources=[])
    out["ble:" + L2] = row(L2, 120.0, manufacturer_data=dict(APPLE_NEAR), sources=[])
    out["ble:" + H1] = row(H1, 5000.0, manufacturer_data=dict(MS_PAYLOAD))
    return out


@needs_legacy_worktree
def test_several_listed_rows_in_a_group_and_a_merge_that_changes_the_next_fold_as_the_old_single_pass(monkeypatch, reference_set, tmp_path):
    new = bc.builds(reference_set(bc.SET), tmp_path / "new", monkeypatch, 2500, extra=_groups())
    mp = pytest.MonkeyPatch()
    try:
        old = bc.builds(reference_set(bc.SET), tmp_path / "old", mp, 2500, over=10**9, extra=_groups())
    finally:
        mp.undo()
    for b_new, b_old in zip(new, old):
        _as_before(b_new, b_old)
    first, was = _shown(new[0]), {o["key"]: o for o in old[0]["snap"]["objects"]["list"]}
    d7 = ["ble:" + D7X % i for i in range(4)] + ["ble:" + MERGE_KINDS["D7"][0] % i for i in range(3)]
    assert [k for k in d7 if k in first] == ["ble:" + MERGE_KINDS["D7"][0] % 0]
    assert first[d7[4]]["name"] == was[d7[4]]["name"] == "Unknown BLE (7 rotations)"
    assert len(first[d7[4]]["all_addresses"]) == 7
    assert "ble:" + L1 in first and "ble:" + L2 not in first and "ble:" + H1 not in first
    assert first["ble:" + L1]["all_addresses"] == [L1, H1] and first["ble:" + L1]["_dedup_reason"] == "same_manuf_data"


# A followed Eddystone beacon heard a minute ago, and two louder held rows with its
# ID: D2 (no guard, the loudest stored signal leads) folds the followed one into a
# held row, as the list before did.
EDDY_FOLLOWED = "E2:EE:00:00:05:00"
EDDY_2 = {"0000feaa-0000-1000-8000-00805f9b34fb": "0x00 0xe7" + " 0x33" * 10 + " 0x44" * 6}


def _eddy_rows() -> dict:
    out = {}
    for i, (age, rssi) in enumerate(((60.0, -95), (4000.0, -45), (6000.0, -50))):
        a = "E2:EE:00:00:05:%02X" % i
        out["ble:" + a] = row(a, age, service_data=dict(EDDY_2), rssi=rssi)
    return out


@needs_legacy_worktree
def test_a_held_device_a_merge_gave_something_someone_looks_after_stays_listed(monkeypatch, reference_set, tmp_path):
    """The held lead that took the followed beacon is in the update (with the
    followed address), not held: everything someone looks after is in every
    update. The list with the answer is still the one before."""
    new = bc.builds(reference_set(bc.SET), tmp_path / "new", monkeypatch, 2500, extra=_eddy_rows(), followed=(EDDY_FOLLOWED,))
    mp = pytest.MonkeyPatch()
    try:
        old = bc.builds(reference_set(bc.SET), tmp_path / "old", mp, 2500, over=10**9, extra=_eddy_rows(),
                        followed=(EDDY_FOLLOWED,))
    finally:
        mp.undo()
    for b_new, b_old in zip(new, old):
        _as_before(b_new, b_old)
        upd = {o["key"]: o for o in b_new["snap"]["objects"]["list"]}
        lead = [o for o in upd.values() if EDDY_FOLLOWED in (o.get("all_addresses") or ())]
        assert [o["key"] for o in lead] == ["ble:E2:EE:00:00:05:01"], [o["key"] for o in lead]
        assert not {"ble:E2:EE:00:00:05:0%d" % i for i in range(3)} & _keys(b_new["held"])


# Name links (label_follow.py): followed devices on rotating addresses, unheard
# for hours; one's link says it uses another address now, a question is open
# about the other's. LONE is a stranger like them with no link. 0x48: a
# rotating address with 0x02 clear, so no guessing merge takes any of them.
NAMED_ROOT, NAMED_NOW = "48:EE:00:00:00:20", "48:EE:00:00:00:21"
ASKED_ROOT, ASKED = "48:EE:00:00:00:22", "48:EE:00:00:00:23"
LONE = "48:EE:00:00:00:24"


@needs_legacy_worktree
def test_a_name_links_addresses_are_never_held(monkeypatch, reference_set, tmp_path):
    """The address a name link says a named device uses now, and the one a
    question is open about, are in every update however long unheard (the link
    and the question show on the device's own row), never in the held ones; the
    same kind of stranger with no link is held."""
    t0 = bc.EPOCH0

    def links(engine):
        ll = engine.data[DOMAIN][SB._LABEL_LINKS]
        ll.links[NAMED_ROOT] = {"path": [{"a": NAMED_NOW, "by": "you", "ts": t0 - 9000.0}]}
        ll.asks[ASKED_ROOT] = {"a": ASKED, "why": "late", "ts": t0 - 600.0}

    extra = {"ble:" + a: row(a, age) for a, age in (
        (NAMED_ROOT, 10800.0), (NAMED_NOW, 7200.0), (ASKED_ROOT, 10800.0), (ASKED, 7200.0), (LONE, 7200.0))}
    builds = bc.builds(reference_set(bc.SET), tmp_path, monkeypatch, 2500, extra=extra, prep=links,
                       followed=(NAMED_ROOT, ASKED_ROOT))
    ll = builds[-1]["engine"].data[DOMAIN][SB._LABEL_LINKS]
    assert ll.current(NAMED_ROOT) == NAMED_NOW and ll.asks[ASKED_ROOT]["a"] == ASKED      # in place throughout
    for b in builds:
        assert b["strangers"] > SB.HOLD_STRANGERS_OVER
        listed, held = _keys(b["snap"]["objects"]["list"]), set(b["held_keys"]) | _keys(b["held"])
        for a in (NAMED_NOW, ASKED, NAMED_ROOT, ASKED_ROOT):
            assert "ble:" + a in listed and "ble:" + a not in held, a
        assert "ble:" + LONE in held and "ble:" + LONE not in listed


def test_forgetting_the_history_memos_lets_go_of_what_was_kept_about_its_rows():
    """The engine's part of the legacy case `test_a_factory_reset_lets_go_of_what_was_kept_about_its_rows`:
    forget_history_memos, which the factory reset calls. The reset itself (ws_factory_reset) stays with the legacy
    case, because it is a feature of the bridge."""
    dom = {DATA_OBJECT_HISTORY: {"ble:" + NOW: row(NOW, 60.0)}}
    for k in SB._HISTORY_MEMOS:
        dom[k] = {"kept": True}
    dom[SB._HELD_LOG] = log = {"seq": 3, "events": [], "cur": {"ble:" + NOW: 1.0}}
    SB.forget_history_memos(dom)
    assert not set(SB._HISTORY_MEMOS) & set(dom)
    # The log stays; the next build starts it again (a new epoch): a screen asks again.
    assert dom[SB._HELD_LOG] is log


@needs_legacy_worktree
def test_below_the_count_the_adverts_are_as_before(monkeypatch, reference_set, tmp_path):
    b = bc.builds(reference_set(bc.SET), tmp_path, monkeypatch, 1500)[-1]
    assert "held_ads" not in b["snap"]["ble"] and not any("held_ads" in r for r in b["snap"]["ble"]["radios"])
    assert b["held_ads"] == [] and SB._HELD_ADS not in b["engine"].data[DOMAIN]


def test_the_history_keeps_its_rows_and_its_expiry():
    """Held rows stay in the history: nothing is dropped for being held."""
    hist = {**bc.crowd(10)}
    assert SB._history_strangers(hist) == 10
    hist["ble:" + LABELLED_ONLY] = row(LABELLED_ONLY, 10.0, user_label="x")
    hist["ent"] = {"kind": "entity"}
    hist["irk:1"] = {"kind": "private_ble"}
    assert SB._history_strangers(hist) == 10
