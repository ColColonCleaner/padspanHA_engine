
from __future__ import annotations

from padspan_engine import snapshot_builder as SB


def test_the_switch_stays_on_down_to_the_lower_count():
    over, under = SB.HOLD_STRANGERS_OVER, SB.HOLD_STRANGERS_UNDER
    assert (over, under) == (2000, 1800)
    assert SB._hold_next(False, over) is False and SB._hold_next(False, over + 1) is True
    assert SB._hold_next(True, under) is True and SB._hold_next(True, under - 1) is False
    assert SB._hold_next(True, over + 500) is True and SB._hold_next(False, under - 500) is False


def test_the_held_log_says_what_joined_and_left_and_not_what_aged_out():
    dom: dict = {}
    # A new log (the build before held nothing) starts empty, with its own epoch.
    first = SB._held_log(dom, "log", 1000.0, {"k1": 10.0, "k2": 20.0}, set(), 10.0)
    assert first["events"] == [] and (first["seq"], first["from"]) == (0, 1) and first["epoch"]
    one = SB._held_log(dom, "log", 1002.0, {"k1": 10.0, "k2": 20.0, "k4": 25.0}, set(), 10.0)
    assert one["events"] == [["k4", 1]] and (one["seq"], one["from"]) == (1, 1) and one["epoch"] == first["epoch"]
    # k1 left by age (older than the oldest still held), k2 otherwise (a merge
    # took it, the history let go of it, a mask), k4 is listed again, k3 joined.
    nxt = SB._held_log(dom, "log", 1005.0, {"k3": 30.0}, {"k4"}, 15.0)
    assert nxt["events"] == [["k4", 1], ["k3", 1], ["k2", 0]] and nxt["seq"] == 3
    # The last 30 s only: a screen that has seen fewer than from - 1 missed some.
    late = SB._held_log(dom, "log", 1036.0, {"k3": 30.0}, set(), 30.0)
    assert late["events"] == [] and (late["seq"], late["from"]) == (3, 4)
    # At most _HELD_LOG_CAP entries.
    many = SB._held_log(dom, "log", 1040.0, {f"m{i}": 40.0 for i in range(SB._HELD_LOG_CAP + 20)}, set(), 40.0)
    assert len(many["events"]) == SB._HELD_LOG_CAP and many["from"] == many["seq"] - SB._HELD_LOG_CAP + 1
    # Holding again after a build that held nothing: a new log, a new epoch.
    again = SB._held_log(dom, "log", 1045.0, {"k9": 45.0}, set(), 45.0, again=True)
    assert again["events"] == [] and again["seq"] == 0 and again["epoch"] != first["epoch"]


# ── _non_resolvable_private, once per row ────────────────────────────────────

def _nrpa_rows() -> dict:
    rows = {}
    for i, (first, extra) in enumerate([
            (0x12, {}), (0x10, {"address_type": "random"}), (0x10, {}), (0x10, {"espresense_random": True}),
            (0x2A, {"address_type": "public"}), (0x2A, {"eddystone_uid": "eddy:1:2"}), (0x48, {}), (0xC4, {}),
            (0x10, {"espresense_id": "apple:iphone13-4"}), (0x30, {"kind": "entity"})]):
        addr = "%02X:00:00:00:00:%02X" % (first, i)
        rows["ble:" + addr] = {"key": "ble:" + addr, "kind": "ble", "address": addr, **extra}
    return rows


def test_the_sweep_gives_the_same_answers_with_the_memo_and_works_each_row_out_once(monkeypatch):
    rows = _nrpa_rows()
    plain = dict(rows)
    want = SB.evict_nrpa_strangers(plain, lambda r: r["address"].endswith("00"))
    calls = []
    real = SB._non_resolvable_private
    monkeypatch.setattr(SB, "_non_resolvable_private", lambda r: calls.append(r["key"]) or real(r))
    memo: dict = {}
    first = dict(rows)
    assert SB.evict_nrpa_strangers(first, lambda r: r["address"].endswith("00"), memo) == want
    assert first == plain
    n = len(calls)
    assert n == len(rows)
    # The next build: the same rows, no answer worked out again.
    assert SB.evict_nrpa_strangers(first, lambda r: False, memo)[1:] == (want[1], 0)
    assert len(calls) == n
    # A row heard again is a new dict: its answer is worked out again, and can change.
    k = next(k for k, r in first.items() if r.get("address_type") == "random")
    first[k] = {**first[k], "address_type": "public"}
    assert SB.evict_nrpa_strangers(first, lambda r: False, memo)[1] == want[1] - 1
    assert calls[n:] == [k]


def test_the_memo_lets_go_of_rows_that_left_the_history():
    memo = {f"gone{i}": ({}, False) for i in range(1500)}
    SB.evict_nrpa_strangers(_nrpa_rows(), lambda r: False, memo)
    assert set(memo) == set(_nrpa_rows())
