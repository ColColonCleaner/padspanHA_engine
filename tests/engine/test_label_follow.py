# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A name that follows a rotating address, on screen only (label_follow.py).

2026-11-02, on the two options for a named device whose address rotates:
"Find a better way, none of these options is acceptable." The rule: evidence
before a link, a question when it falls one short, and a wrong link that can't
touch anything stored. Each rule has its test here, the forced wrong link last.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import time
from types import SimpleNamespace

import pytest

from padspan_engine import ha_views
from padspan_engine import label_follow as LF
from padspan_engine import snapshot_builder as SB
from padspan_engine.const import (
    DATA_CALIBRATION,
    DATA_DEVICE_REGISTRY,
    DATA_MODEL,
    DATA_OBJECT_HISTORY,
    DATA_OBJECTS,
    DATA_SETTINGS,
    DOMAIN,
)
from padspan_engine.private_ble_resolver import PrivateBLEResolver
from padspan_engine.storage import db, stored
from padspan_engine.ws_common import _DATA_SNAPSHOT_CACHE

# The engine form of the legacy stand-ins for the label store and the device registry, which the split put into the
# second part of this file.
from tests.engine.test_label_follow_part2 import _Labels, _Registry

A, B, C = "4A:00:00:00:00:01", "5B:00:00:00:00:02", "6C:00:00:00:00:03"
PLACE = {"kit": -50.0, "off": -70.0, "hall": -82.0}
ELSEWHERE = {"kit": -90.0, "off": -60.0, "hall": -55.0}
NOON = 1_800_000_000.0


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


class Air:
    """What the radios hear, poll by poll. heard() says an address sounded now."""

    def __init__(self, watched=(A), claimed=None, proven=None, state=None) -> None:
        self.t = NOON
        self.links = LF.LabelLinks(state)
        self.watched = {a: None for a in ([watched] if isinstance(watched, str) else watched)}
        self.claimed = set(self.watched) if claimed is None else set(claimed)
        self.proven = set(proven or ())
        self.heard_at: dict[str, tuple[float, dict]] = {}
        self.events: list[str] = []

    def heard(self, addr, place=PLACE, name="My Car", md=None, sd=None, su=None, kind=None) -> None:
        rec = {"address": addr, "name": name if name else addr, "manufacturer_data": md or {},
               "service_data": sd or {}, "service_uuids": su or []}
        if kind:
            rec["address_type"] = kind
        self.heard_at[addr] = (self.t, {"rec": rec, "place": dict(place)})

    def poll(self, dt=0.0) -> list[str]:
        self.t += dt
        records = {}
        for addr, (ts, entry) in self.heard_at.items():
            age = self.t - ts
            records[addr] = {**entry["rec"], "age_s": age, "last_seen": _iso(ts),
                             "sources": {s: {"rssi": r, "age_s": age} for s, r in entry["place"].items()}}
        out = self.links.step(self.t, records, self.watched, proven=self.proven, claimed=self.claimed)
        self.events += out
        return out

    def run(self, seconds, step=10.0, each=None) -> None:
        end = self.t + seconds
        while self.t < end:
            if each:
                each()
            self.poll(step)


def _hand_over(air: Air, new=B, old=A, **kw) -> None:
    """The old address is heard a while, stops, and the new one starts at once."""
    old_kw = kw.pop("old_kw", {})
    air.poll()
    air.run(30, each=lambda: air.heard(old, **old_kw))
    air.heard(new, **kw)
    air.run(400, each=lambda: air.heard(new, **kw))


# ── Rule 1: evidence, every piece of it ─────────────────────────────────────

def test_all_the_evidence_links_the_name() -> None:
    air = Air()
    _hand_over(air)
    assert air.links.current(A) == B
    assert air.events.count("label_link_linked") == 1
    assert air.links.links[A]["path"][0]["by"] == "evidence"


def test_the_name_it_sent_outlives_the_advert_that_carried_it() -> None:
    air = Air()
    air.poll()
    air.heard(A)
    air.poll(5.0)
    air.heard(A, name="")
    air.poll(5.0)
    air.heard(B)
    air.run(400, each=lambda: air.heard(B))
    assert air.links.current(A) == B


def test_its_last_report_being_one_far_receivers_doesnt_lose_the_others() -> None:
    """Seen on the house's recording: an address's very last report came from one
    receiver, and the pattern from the receivers before it was thrown away."""
    air = Air()
    air.poll()
    air.heard(A)
    air.poll(5.0)
    air.t += 90.0                         # the others have aged out by now
    air.heard(A, place={"hall": -82.0})
    air.poll(5.0)
    air.heard(B)
    air.run(400, each=lambda: air.heard(B))
    assert air.links.current(A) == A      # over a minute later it doesn't count: that's its own moment
    late = Air()
    late.poll()
    late.heard(A)
    late.poll(5.0)
    late.t += 40.0
    late.heard(A, place={"hall": -82.0})
    late.poll(5.0)
    late.heard(B)
    late.run(400, each=lambda: late.heard(B))
    assert late.links.current(A) == B


def test_a_distinctive_payload_counts_as_the_name_does() -> None:
    air = Air()
    payload = {"224": "0x01 0x36 0xCA 0x50 0xD8 0xF0"}
    _hand_over(air, name="", md=payload, old_kw={"name": "", "md": payload})
    assert air.links.current(A) == B


@pytest.mark.parametrize("payload", ["0x00 0x00 0x00 0x00 0x00 0x00 0x00", "0x12 0x02 0x00", "0x01 0x01 0x01 0x01 0x02 0x02"])
def test_a_payload_that_cant_tell_two_devices_apart_is_no_evidence(payload) -> None:
    air = Air()
    md = {"224": payload}
    _hand_over(air, name="", md=md, old_kw={"name": "", "md": md})
    assert air.links.current(A) == A


def test_apple_bytes_are_never_a_fingerprint() -> None:
    assert LF.distinctive_payloads({"manufacturer_data": {"76": "0x10 0x05 0xAA 0xBB 0xCC 0xDD 0xEE"}}) == {}


@pytest.mark.parametrize("name", ["4", "48:88:88:1A:89:D0", "A1B2C3D4", "Unknown", "BLE", "  "])
def test_a_fragment_or_an_address_is_no_name(name) -> None:
    assert LF.real_name({"name": name}) == ""


def test_the_old_address_must_have_stopped() -> None:
    air = Air()
    air.poll()

    def both():
        air.heard(A)
        air.heard(B)
    air.run(600, each=both)
    assert air.links.current(A) == A and not air.links.asks


def test_a_new_address_heard_long_before_the_old_one_stopped_doesnt_fit() -> None:
    air = Air()
    air.poll()
    air.heard(B)
    air.run(120, each=lambda: air.heard(A))
    air.run(400, each=lambda: air.heard(B))
    assert air.links.current(A) == A


def test_a_gap_over_the_limit_is_no_link_but_a_question() -> None:
    air = Air()
    air.poll()
    air.run(30, each=lambda: air.heard(A))
    air.run(LF.GAP_S + 60, step=10.0)
    air.heard(B)
    air.poll(1.0)
    air.run(60, each=lambda: air.heard(B))
    assert air.links.current(A) == A
    assert air.links.asks[A]["a"] == B and air.links.asks[A]["why"] == "gap"


def test_another_name_is_nothing_at_all_when_makers_differ() -> None:
    air = Air()
    _hand_over(air, name="Other", md={"224": "0x01"})
    assert air.links.current(A) == A and not air.links.asks


def test_a_different_maker_isnt_linked_or_asked_about() -> None:
    air = Air()
    _hand_over(air, md={"224": "0x01"}, old_kw={"md": {"117": "0x01"}})
    assert air.links.current(A) == A and not air.links.asks


def test_a_different_kind_of_apple_message_isnt_either() -> None:
    air = Air()
    _hand_over(air, md={"76": "0x10 0x05"}, old_kw={"md": {"76": "0x12 0x02"}})
    assert air.links.current(A) == A and not air.links.asks


def test_receivers_that_disagree_make_a_question_not_a_link() -> None:
    air = Air()
    _hand_over(air, place=ELSEWHERE)
    assert air.links.current(A) == A
    assert air.links.asks[A]["why"] == "place" and air.events.count("label_link_asked") == 1


def test_one_receiver_is_no_pattern() -> None:
    """At the house, with name and payload hidden, one receiver got 2 right and 13 wrong."""
    air = Air()
    one = {"kit": -50.0}
    _hand_over(air, place=one, old_kw={"place": one})
    assert air.links.current(A) == A and air.links.asks[A]["why"] == "place"


def test_two_receivers_are_a_pattern() -> None:
    air = Air()
    two = {"kit": -50.0, "off": -70.0}
    _hand_over(air, place=two, old_kw={"place": two})
    assert air.links.current(A) == B


def test_two_that_fit_link_neither_and_ask_nothing() -> None:
    air = Air()
    air.poll()
    air.run(30, each=lambda: air.heard(A))

    def both():
        air.heard(B)
        air.heard(C)
    both()
    air.run(400, each=both)
    assert air.links.current(A) == A and not air.links.asks


def test_two_named_devices_stopping_together_leave_the_new_one_with_neither() -> None:
    """Exactly one, from both sides: either could be the one that moved."""
    other = "4F:00:00:00:00:09"
    air = Air(watched=[A, other])
    air.poll()

    def both():
        air.heard(A)
        air.heard(other)
    air.run(30, each=both)
    air.heard(B)
    air.run(400, each=lambda: air.heard(B))
    assert air.links.current(A) == A and air.links.current(other) == other


@pytest.mark.parametrize("later", [3.0, 5.0, 20.0, 60.0])
def test_two_named_devices_stopping_seconds_apart_leave_the_new_one_with_neither(later) -> None:
    """Whichever stopped first used to link at once: the other didn't count until
    it had been silent for 90 s."""
    other = "4F:00:00:00:00:09"
    air = Air(watched=[A, other])
    air.poll()

    def both():
        air.heard(A)
        air.heard(other)
    air.run(30, each=both)
    air.t += later
    air.heard(other)
    air.heard(B)
    air.run(400, each=lambda: air.heard(B))
    assert air.links.current(A) == A and air.links.current(other) == other


def test_another_named_device_still_on_the_air_doesnt_stop_the_link() -> None:
    other = "4F:00:00:00:00:09"
    air = Air(watched=[A, other])
    air.poll()

    def both():
        air.heard(A)
        air.heard(other)
    air.run(30, each=both)
    air.heard(B)

    def on_air():
        air.heard(B)
        air.heard(other)
    air.run(400, each=on_air)
    assert air.links.current(A) == B and air.links.current(other) == other


def test_an_address_one_device_is_using_isnt_a_candidate_for_another() -> None:
    other = "4F:00:00:00:00:09"
    air = Air(watched=[A, other], state={"links": {other: {"path": [{"a": B, "by": "you", "ts": NOON}]}}})
    _hand_over(air)
    assert air.links.current(A) == A and air.links.current(other) == B


def test_the_question_goes_when_the_two_are_heard_at_once() -> None:
    air = Air()
    _weak(air)
    assert air.links.asks[A]["a"] == B
    md = {"76": "0x10 0x05 0x01"}

    def both():
        air.heard(A, name="", md=md)
        air.heard(B, name="", md=md)
    air.run(30, each=both)
    assert A not in air.links.asks and B in air.links.refused[A]


def _asked_then_stopped(air: Air) -> None:
    """A question open on B, then B stops too."""
    air.poll()
    air.run(30, each=lambda: air.heard(A))
    air.heard(B, place=ELSEWHERE)
    air.run(280, each=lambda: air.heard(B, place=ELSEWHERE))
    assert air.links.asks[A]["a"] == B
    air.run(160)


def test_the_question_closes_when_the_old_address_comes_back() -> None:
    """It stayed open for days with the device live, and it isn't a No: B isn't refused."""
    air = Air()
    _asked_then_stopped(air)
    air.heard(A)
    air.poll(5)
    assert A not in air.links.asks and B not in air.links.refused.get(A, [])
    assert not air.links.answer(A, B, True, air.t), "there is nothing left to say Yes to"
    air.run(60, each=lambda: air.heard(A))
    assert air.links.current(A) == A and "label_link_old_back" not in air.events
    assert B not in air.links.refused.get(A, [])


def test_a_stopped_address_with_an_old_stamp_doesnt_close_the_question() -> None:
    air = Air()
    _asked_then_stopped(air)
    air.run(600)
    assert air.links.asks[A]["a"] == B, "the old address has said nothing since it was asked"


def test_a_question_nobody_answered_goes_after_a_week() -> None:
    air = Air()
    _asked_then_stopped(air)
    air.t += LF.ASK_MAX_GAP_S + 1
    air.poll()
    assert A not in air.links.asks


def test_the_question_goes_when_its_address_is_named() -> None:
    air = Air()
    _weak(air)
    air.claimed.add(B)
    air.poll(1.0)
    assert A not in air.links.asks


@pytest.mark.parametrize("kind,addr,follows", [
    ("public", "5B:00:00:00:00:02", False),      # the radio's word beats the shape
    ("random", "CB:00:00:00:00:02", True),       # the radio's word for one not rotating-shaped
    (None, "5B:00:00:00:00:02", True),           # nobody said, and it is rotating-shaped
    (None, "CB:00:00:00:00:02", False),          # nobody said, and it isn't
])
def test_only_a_random_or_rotating_shaped_address_takes_part(kind, addr, follows) -> None:
    air = Air()
    _hand_over(air, new=addr, kind=kind)
    assert (air.links.current(A) == addr) is follows


def test_a_proven_or_named_address_is_never_a_candidate() -> None:
    for kw in ({"proven": {B}}, {"claimed": {A, B}}):
        air = Air(**kw)
        _hand_over(air)
        assert air.links.current(A) == A and not air.links.asks


def test_after_a_restart_nothing_on_the_air_looks_new() -> None:
    air = Air()
    air.heard(A)
    air.heard(B)
    air.run(400, each=lambda: air.heard(B))
    assert air.links.current(A) == A


def test_the_name_goes_on_along_the_chain_and_stays_stored_on_the_first_address() -> None:
    air = Air()
    _hand_over(air)
    air.run(30, each=lambda: air.heard(B))
    air.heard(C)
    air.run(400, each=lambda: air.heard(C))
    assert air.links.current(A) == C
    assert [p["a"] for p in air.links.links[A]["path"]] == [B, C]


def test_it_costs_nothing_when_nobody_is_watched() -> None:
    links = LF.LabelLinks()
    assert links.step(NOON, {A: {"address": A, "age_s": 1.0}}, {}) == []
    assert links.first_heard == {}


# ── Rule 3: ask instead of guess ────────────────────────────────────────────

def _weak(air: Air) -> None:
    """Same maker, kind, moment and place; nothing to compare it by."""
    md = {"76": "0x10 0x05 0x01"}
    _hand_over(air, name="", md=md, old_kw={"name": "", "md": md})


def _crowded(monkeypatch, budget, watched=5, others=50) -> Air:
    """Devices that each stop and start again on a new address, among others."""
    monkeypatch.setattr(LF, "SCAN_BUDGET", budget)
    olds = [f"4A:00:00:00:01:{i:02X}" for i in range(watched)]
    air = Air(watched=olds)
    air.poll()

    def all_old():
        for i, old in enumerate(olds):
            air.heard(old, name=f"Device {i}")
        for i in range(others):
            air.heard(f"7A:00:00:00:02:{i:02X}", name=f"Stranger {i}")
    air.run(30, each=all_old)
    return air


def _start_new(air: Air, watched=5) -> dict:
    news = {f"4A:00:00:00:01:{i:02X}": f"5B:00:00:00:03:{i:02X}" for i in range(watched)}

    def all_new():
        for i, new in enumerate(news.values()):
            air.heard(new, name=f"Device {i}")
    all_new()
    air.run(10, each=all_new)
    return news, all_new


def test_under_the_cap_nothing_waits_or_is_counted(monkeypatch) -> None:
    air = _crowded(monkeypatch, LF.SCAN_BUDGET)
    news, more = _start_new(air)
    air.run(200, each=more)
    assert all(air.links.current(o) == n for o, n in news.items())
    assert "label_link_capped" not in air.events


def test_at_the_cap_the_walks_are_bounded_and_counted(monkeypatch) -> None:
    """One walk a poll: the poll stays bounded, and it's said in the report."""
    air = _crowded(monkeypatch, 60)
    walks: list[int] = []
    real = LF.LabelLinks._may_walk

    def counted(self, root, records):
        ok = real(self, root, records)
        walks.append(ok)
        return ok
    monkeypatch.setattr(LF.LabelLinks, "_may_walk", counted)
    _start_new(air)
    air.t += 100
    del walks[:]
    capped = air.events.count("label_link_capped")
    air.poll(10)
    assert sum(walks) == 1 and len(walks) > 1
    assert air.events.count("label_link_capped") == capped + 1, "once a poll, however many waited"


def test_at_the_cap_every_device_gets_its_turn_and_still_links(monkeypatch) -> None:
    """Late, never wrong: one walk a poll and all five land inside the window."""
    air = _crowded(monkeypatch, 60)
    news, more = _start_new(air)
    air.run(200, each=more)
    assert all(air.links.current(o) == n for o, n in news.items())
    assert "label_link_capped" in air.events


def test_a_list_bigger_than_the_cap_still_gets_a_walk_each_poll(monkeypatch) -> None:
    air = _crowded(monkeypatch, 5)
    news, more = _start_new(air)
    air.run(200, each=more)
    assert all(air.links.current(o) == n for o, n in news.items())


def test_good_evidence_with_no_name_is_a_question() -> None:
    air = Air()
    _weak(air)
    assert air.links.current(A) == A
    assert air.links.asks[A] == {"a": B, "why": "weak", "ts": air.links.asks[A]["ts"]}


def test_no_data_at_all_isnt_even_a_question() -> None:
    air = Air()
    _hand_over(air, name="", old_kw={"name": ""})
    assert not air.links.asks


def test_yes_is_the_persons_link_for_that_link() -> None:
    air = Air()
    _weak(air)
    assert air.links.answer(A, B, True, air.t) is True
    assert air.links.current(A) == B and air.links.links[A]["path"][-1]["by"] == "you"
    assert A not in air.links.asks


def test_no_is_remembered_and_stops_asking() -> None:
    air = Air()
    _weak(air)
    assert air.links.answer(A, B, False, air.t) is True
    asked = air.events.count("label_link_asked")
    air.run(600, each=lambda: air.heard(B, name="", md={"76": "0x10 0x05 0x01"}))
    assert A not in air.links.asks and B in air.links.refused[A]
    assert air.events.count("label_link_asked") == asked


def test_after_a_yes_on_an_address_long_gone_the_next_one_is_still_asked_about() -> None:
    """A car wakes for 20 seconds, hours apart. The person answers long after the
    address it asked about stopped, and the next wake must not fall silent. It
    waits its turn: one question a day."""
    air = Air()
    air.watched = {A: {"name": "My Car", "_last_seen_ts": NOON - 3600.0, "_cache_age_s": 0.0, "address": A}}
    air.poll()
    air.poll(10.0)
    air.heard(B)
    air.poll(5.0)
    assert air.links.asks[A]["a"] == B and air.links.asks[A]["why"] == "gap"
    air.t += 7200.0
    del air.heard_at[B]
    assert air.links.answer(A, B, True, air.t) is True
    air.poll(600.0)
    air.heard(C)
    air.poll(5.0)
    assert A not in air.links.asks and air.events.count("label_link_held") == 1
    air.t += LF.ASK_EVERY_S
    air.heard(C)
    air.poll(5.0)
    assert air.links.asks[A]["a"] == C and air.links.current(A) == B


def test_only_the_question_on_the_table_can_be_answered() -> None:
    air = Air()
    _weak(air)
    assert air.links.answer(A, C, True, air.t) is False
    assert air.links.answer(C, B, True, air.t) is False
    assert air.links.current(A) == A


# ── Rule 3b: what a No covers, and how often it asks ────────────────────────
# The owner, by form, 2026-11-03: "That device, for a week". No more questions about
# that named device for 7 days, clear evidence can still link it, and otherwise at
# most 1 question per named device per day. It was 95 a day at 15-minute rotations.

ONE_RECEIVER = {"kit": -50.0}       # a link can never happen, so each rotation could ask
ROTATE_S = 900.0
DAY = 86400.0
D = "4D:00:00:00:00:04"


class Rotor:
    """A device on a new address every 15 minutes, keeping its name. Its old address
    stops at once, as a rotation does."""

    def __init__(self, air: Air, name="My Car", place=ONE_RECEIVER, prefix="5B") -> None:
        self.air, self.name, self.place, self.prefix = air, name, place, prefix
        self.n, self.cur, self.since = 0, None, 0.0

    def tick(self) -> None:
        if self.cur is None or self.air.t - self.since >= ROTATE_S:
            if self.cur:
                del self.air.heard_at[self.cur]
            self.n += 1
            self.cur = f"{self.prefix}:00:00:00:{self.n >> 8:02X}:{self.n & 0xFF:02X}"
            self.since = self.air.t
        self.air.heard(self.cur, name=self.name, place=self.place)


def _run_rotors(air: Air, seconds: float, rotors, roots=(A), answer=None, step=30.0) -> list[tuple[float, str, str]]:
    """Runs the rotations. Every question put up, as (when, device, address)."""
    roots = [roots] if isinstance(roots, str) else list(roots)
    asked: list[tuple[float, str, str]] = []
    shown = {root: (air.links.asks.get(root) or {}).get("ts") for root in roots}
    end = air.t + seconds
    while air.t < end:
        for rotor in rotors:
            rotor.tick()
        air.poll(step)
        for root in roots:
            ask = air.links.asks.get(root)
            if ask and ask["ts"] != shown[root]:
                shown[root] = ask["ts"]
                asked.append((ask["ts"], root, ask["a"]))
                if answer is not None:
                    assert air.links.answer(root, ask["a"], answer, air.t) is True
    return asked


def _first_stopped(air: Air, addr=A, place=ONE_RECEIVER, name="My Car") -> None:
    air.poll()
    air.run(30, each=lambda: air.heard(addr, place=place, name=name))
    del air.heard_at[addr]


@pytest.mark.parametrize("answer", [None, True], ids=["nobody answers", "yes every time"])
def test_a_device_rotating_every_15_minutes_gets_one_question_a_day(answer) -> None:
    air = Air()
    _first_stopped(air)
    rotor = Rotor(air)
    asked = _run_rotors(air, 6 * DAY, [rotor], answer=answer)
    gaps = [b[0] - a[0] for a, b in zip(asked, asked[1:])]
    assert 5 <= len(asked) <= 6 and all(gap >= DAY for gap in gaps), (len(asked), gaps)
    assert air.events.count("label_link_asked") == len(asked)
    assert air.events.count("label_link_held") >= 90 * 5, "each address held back is counted once"
    assert air.links.moves[A] >= rotor.n - 1, "the pointer to the IRK comes when it always did"


def test_the_days_question_follows_the_device_so_a_late_yes_lands_on_its_address_now() -> None:
    """Asked once, answered 20 hours later: on the address it uses now, not one it
    left 19 hours ago. Still one question and one count."""
    air = Air()
    _first_stopped(air)
    rotor = Rotor(air)
    asked = _run_rotors(air, 20 * 3600.0, [rotor])
    assert len(asked) == 1 and air.events.count("label_link_asked") == 1
    assert asked[0][2] != rotor.cur and air.links.asks[A]["a"] == rotor.cur and air.links.asks[A]["ts"] == asked[0][0]
    assert air.links.answer(A, asked[0][2], True, air.t) is False, "the address it has left isn't the question now"
    assert air.links.answer(A, rotor.cur, True, air.t) is True
    assert air.links.current(A) == rotor.cur


def test_a_no_means_no_questions_about_that_device_for_a_week() -> None:
    """The device is back on its first address on day 3 and rotates again, so the
    old rule's own end (7 days silent) can't be what keeps this quiet."""
    air = Air()
    _first_stopped(air)
    rotor = Rotor(air)
    first = _run_rotors(air, 3600.0, [rotor])
    assert len(first) == 1
    said_no = air.t
    newest = air.links.asks[A]["a"]
    assert newest == rotor.cur and air.links.answer(A, newest, False, said_no) is True
    assert newest in air.links.refused[A]
    air.events.clear()
    assert _run_rotors(air, 3 * DAY, [rotor]) == []
    del air.heard_at[rotor.cur]
    rotor.cur = None
    air.run(60, each=lambda: air.heard(A, place=ONE_RECEIVER))
    del air.heard_at[A]
    until = said_no + LF.NO_QUIET_S
    assert _run_rotors(air, until - air.t - 60.0, [rotor]) == []
    assert not air.links.asks and air.events.count("label_link_asked") == 0
    assert air.events.count("label_link_held") >= 90 * 6
    # The week is over: it may ask again, once.
    after = _run_rotors(air, 2 * 3600.0, [rotor])
    assert len(after) == 1 and after[0][0] >= until


def test_after_a_no_a_clear_evidence_link_still_lands() -> None:
    air = Air()
    _asked_then_stopped(air)
    assert air.links.answer(A, B, False, air.t) is True
    del air.heard_at[B]
    air.events.clear()
    air.run(30, each=lambda: air.heard(A))
    del air.heard_at[A]
    rotor = Rotor(air, place=PLACE, prefix="6C")
    assert _run_rotors(air, DAY, [rotor]) == [], "good evidence never needed to ask"
    assert air.events.count("label_link_linked") >= 90
    path = air.links.links[A]["path"]
    assert path[-1]["a"].startswith("6C:") and all(p["by"] == "evidence" for p in path)
    assert B in air.links.refused[A], "and never to the address it said No to"
    assert air.t < air.links.quiet[A], "the week still stands"


def test_a_no_about_one_device_leaves_another_device_asking() -> None:
    air = Air(watched=(A, D))
    air.poll()

    def both():
        air.heard(A, place=ONE_RECEIVER)
        air.heard(D, place=ONE_RECEIVER, name="Bike")
    air.run(30, each=both)
    del air.heard_at[A], air.heard_at[D]
    car, bike = Rotor(air), Rotor(air, name="Bike", prefix="6C")
    first = _run_rotors(air, 3600.0, [car, bike], roots=(A, D))
    assert sorted(q[1] for q in first) == sorted((A, D))
    ask = air.links.asks[A]
    assert air.links.answer(A, ask["a"], False, air.t) is True
    later = _run_rotors(air, 1.5 * DAY, [car, bike], roots=(A, D))
    assert [q[1] for q in later] == [D], "the bike's next day comes; the car stays quiet"
    assert A not in air.links.asks


def _restarted(air: Air, last_heard: float, drop=()) -> None:
    """The file as saved, a new run, and the first address known from its history."""
    state = json.loads(json.dumps(air.links.to_state()))
    for name in drop:
        state.pop(name)
    air.links = LF.LabelLinks(state)
    air.watched = {A: {"name": "My Car", "address": A, "_last_seen_ts": last_heard, "_cache_age_s": 0.0}}


@pytest.mark.parametrize("said_no", [False, True], ids=["one a day", "a week after a No"])
def test_the_rule_survives_a_restart(said_no) -> None:
    air = Air()
    _first_stopped(air)
    last_heard = air.t - 10.0
    rotor = Rotor(air)
    first = _run_rotors(air, 3600.0, [rotor])
    assert len(first) == 1
    if said_no:
        assert air.links.answer(A, air.links.asks[A]["a"], False, air.t) is True
    else:
        del air.links.asks[A]       # the question closed; the day isn't over
    start = (air.t, dict(air.heard_at), rotor.n, rotor.cur, rotor.since, air.links.to_state())
    _restarted(air, last_heard)
    assert _run_rotors(air, 3 * 3600.0, [rotor]) == []
    # And the same three hours with the note gone do ask, so that proved something.
    air.t, air.heard_at, rotor.n, rotor.cur, rotor.since, state = start
    air.links = LF.LabelLinks(state)
    _restarted(air, last_heard, drop=("quiet",))
    assert len(_run_rotors(air, 3 * 3600.0, [rotor])) == 1


def test_taking_the_name_away_ends_the_week_too() -> None:
    air = Air()
    _weak(air)
    air.links.answer(A, B, False, air.t)
    assert A in air.links.quiet
    air.watched = {D: None}
    air.poll(1.0)
    assert A not in air.links.quiet


@pytest.mark.parametrize("quiet", ["x", [A], {A: "soon"}, {A: None}])
def test_a_damaged_note_on_when_to_ask_is_ignored(quiet) -> None:
    links = LF.LabelLinks({"quiet": quiet})
    assert links.quiet == {}


# ── Rule 4: the pointer to the real fix ─────────────────────────────────────

def _row(addr, **kw) -> dict:
    return {"key": f"ble:{addr}", "kind": "ble", "address": addr, "name": addr, "rssi": -80, "age_s": 500.0, **kw}


def test_the_pointer_comes_with_the_third_move_and_dismisses_for_good() -> None:
    links = LF.LabelLinks({"moves": {A: LF.HINT_AFTER - 1}})
    rows = [_row(A, user_label="My Car")]
    assert not links.shows_anything()
    assert "irk_hint" not in LF.overlay(rows, links)[0]
    links.moves[A] = LF.HINT_AFTER
    assert LF.overlay(rows, links)[0]["irk_hint"] is True
    links.dismiss_hint(A)
    again = LF.LabelLinks(links.to_state())
    assert "irk_hint" not in LF.overlay(rows, again)[0]


def test_the_pointer_is_for_a_named_device() -> None:
    links = LF.LabelLinks({"moves": {A: 9}})
    assert "irk_hint" not in LF.overlay([_row(A)], links)[0]


# ── Rule 5: undo ────────────────────────────────────────────────────────────

def test_undo_puts_the_name_back_and_the_address_isnt_linked_again() -> None:
    air = Air()
    _hand_over(air)
    assert air.links.undo(A, air.t) is True
    assert air.links.current(A) == A
    air.run(30, each=lambda: air.heard(A))
    air.heard(B)
    air.run(400, each=lambda: air.heard(B))
    assert air.links.current(A) == A and A not in air.links.asks
    assert air.links.undo(A, air.t) is False


def test_undone_and_then_both_heard_at_once_is_proved_wrong_once() -> None:
    air = Air()
    _hand_over(air)
    air.links.undo(A, air.t)

    def both():
        air.heard(A)
        air.heard(B)
    air.run(120, each=both)
    assert air.events.count("label_link_wrong_after_undo") == 1


def test_the_old_address_back_ends_the_link_by_itself() -> None:
    air = Air()
    _hand_over(air)
    # One fresh-looking report isn't enough: HA replays cached history.
    air.heard(A)
    air.poll(1.0)
    assert air.links.current(A) == B
    air.heard(A)
    air.poll(1.0)
    assert air.links.current(A) == A
    assert air.events.count("label_link_old_back") == 1 and B in air.links.refused[A]


def test_taking_the_name_away_ends_its_links_and_answers() -> None:
    air = Air()
    _hand_over(air)
    air.links.refused[A] = [C]
    air.watched = {}
    air.poll()
    assert not air.links.links and A not in air.links.refused


def test_an_address_someone_named_since_ends_the_link() -> None:
    air = Air()
    _hand_over(air)
    air.claimed.add(B)
    air.poll()
    assert air.links.current(A) == A


# ── A restart ───────────────────────────────────────────────────────────────

def test_links_questions_and_answers_survive_a_restart() -> None:
    air = Air()
    _hand_over(air)
    air.links.refused[A] = [C]
    air.links.asks[A] = {"a": C, "why": "gap", "ts": air.t}
    air.links.dismiss_hint(A)
    back = LF.LabelLinks(json.loads(json.dumps(air.links.to_state())))
    assert back.current(A) == B and back.links[A]["path"][0]["by"] == "evidence"
    assert back.asks[A]["a"] == C and back.refused[A] == [C] and A in back.hint_off


@pytest.mark.parametrize("state", [None, {}, {"links": "x", "asks": 3, "refused": [], "moves": None},
                                   {"links": {A: {"path": []}}}, {"links": {A: "x"}}])
def test_a_bad_file_starts_empty(state) -> None:
    links = LF.LabelLinks(state)
    assert links.links == {} and links.asks == {}


# ── Rule 2: the screen, and only the screen ─────────────────────────────────

def _linked(by="evidence") -> LF.LabelLinks:
    return LF.LabelLinks({"links": {A: {"path": [{"a": B, "by": by, "ts": NOON}]}}})


def test_the_screen_gets_one_row_with_the_new_signal_and_the_old_identity() -> None:
    rows = [_row(A, user_label="My Car", padspan_id="ps_a", all_addresses=[A], room="", away=True, last_room="Garage"),
            _row(B, rssi=-55, age_s=2.0, room="Kitchen", x_m=1.0, y_m=2.0, floor_id="main", padspan_id="ps_b",
                 sources=[{"source": "kit", "rssi": -55, "age_s": 2.0}])]
    shown = LF.overlay(rows, _linked())
    assert [r["key"] for r in shown] == [f"ble:{A}"]
    row = shown[0]
    assert (row["user_label"], row["address"], row["all_addresses"], row["padspan_id"]) == ("My Car", A, [A], "ps_a")
    assert (row["rssi"], row["age_s"], row["room"], row["x_m"]) == (-55, 2.0, "Kitchen", 1.0)
    assert "away" not in row and "last_room" not in row
    assert row["label_link"]["address"] == B and row["label_link"]["by"] == "evidence"


def test_the_overlay_leaves_the_rows_it_was_given_alone() -> None:
    rows = [_row(A, user_label="My Car"), _row(B, age_s=2.0)]
    before = json.dumps(rows, sort_keys=True)
    LF.overlay(rows, _linked())
    assert json.dumps(rows, sort_keys=True) == before


def test_a_linked_address_absorbed_into_a_merged_row_is_still_found() -> None:
    rows = [_row(A, user_label="My Car"), _row(C, age_s=3.0, rssi=-44, all_addresses=[C, B])]
    shown = LF.overlay(rows, _linked())
    assert [r["key"] for r in shown] == [f"ble:{A}"] and shown[0]["rssi"] == -44


def test_with_no_row_for_the_new_address_the_named_row_says_where_it_went() -> None:
    shown = LF.overlay([_row(A, user_label="My Car")], _linked())
    assert shown[0]["label_link"]["address"] == B and shown[0]["rssi"] == -80


def test_the_question_sits_on_the_new_addresss_row() -> None:
    links = LF.LabelLinks({"asks": {A: {"a": B, "why": "gap", "ts": NOON}}})
    shown = {r["key"]: r for r in LF.overlay([_row(A, user_label="My Car"), _row(B)], links)}
    assert shown[f"ble:{B}"]["label_ask"] == {"key": f"ble:{A}", "address": B, "why": "gap", "label": "My Car"}
    # And on the named device's own row: the other can be far down a long list.
    assert shown[f"ble:{A}"]["label_asking"] == {"address": B, "why": "gap"}


def test_nothing_to_show_hands_back_the_very_same_list() -> None:
    rows = [_row(A)]
    assert LF.overlay(rows, LF.LabelLinks()) is rows


def test_a_followed_device_can_use_a_link_for_its_row() -> None:
    links = _linked()
    shown = LF.overlay([_row(A), _row(B, age_s=2.0, rssi=-44)], links)
    assert [r["key"] for r in shown] == [f"ble:{A}"] and shown[0]["rssi"] == -44


# ── Rule 7: the report, and what it says to people ──────────────────────────

_EVENTS = ("label_link_linked", "label_link_asked", "label_link_yes", "label_link_no", "label_link_undone",
           "label_link_wrong_after_undo", "label_link_old_back", "label_link_capped", "label_link_held")


def test_the_report_carries_counts_and_nothing_identifying() -> None:
    """step()'s events are the fixed names above, never an address or a label."""
    air = Air()
    _hand_over(air)
    air.links.undo(A, air.t)
    for event in air.events:
        assert event in _EVENTS
    assert not any(":" in e for e in _EVENTS)


# ── Through the builder and the screen copy (snapshot_builder.screen_copy) ──
# The legacy cases read the panel's copy from the command `padspan_ha/live_snapshot`. The engine's screen copy is that
# copy. Their own addresses keep the first octet of A, B and C, which decides an address's shape, with a made-up tail.

NAMED, NEW, OTHER = "4A:00:00:5A:5A:01", "5B:00:00:5A:5A:02", "6C:00:00:5A:5A:03"
SHAPES = ["4A:00:00:5A:5A:01", "0A:00:00:5A:5A:01", "CA:00:00:5A:5A:01"]


def _named_linked(by="evidence") -> LF.LabelLinks:
    return LF.LabelLinks({"links": {NAMED: {"path": [{"a": NEW, "by": by, "ts": NOON}]}}})


class _Store:
    def __init__(self):
        self.saved = None

    async def async_load(self):
        return self.saved

    async def async_save(self, data):
        self.saved = data

    def async_delay_save(self, func, delay):
        self.saved = func()


def _ads(addr, place, name, age, now):
    return [{"address": addr, "name": name, "source": s, "rssi": r, "age_s": age, "last_seen": _iso(now - age),
             "manufacturer_data": {}, "service_data": {}, "service_uuids": [], "connectable": None}
            for s, r in place.items()]


@pytest.fixture
def database(tmp_path):
    """The engine's database, for a store that a build makes itself."""
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _house(monkeypatch, database, *, links=None, labels=None, followed=(), points=(), pins=()):
    """The legacy helper's house, with the engine's empty views of Home Assistant's registries and the engine's
    database. `panel` is the screen copy of a build, which stands in the cache where the engine's build puts it."""
    settings = {"followed_addrs": list(followed), "mac_rotation_bridging": False}
    clock = {"t": NOON}
    hass = SimpleNamespace(data={}, states=SimpleNamespace(async_all=lambda *a: [], get=lambda e: None),
                           config_entries=SimpleNamespace(async_entries=lambda *a: []),
                           areas=ha_views.Areas(), floors=ha_views.Floors(), devices=ha_views.Devices(),
                           entities=ha_views.Entities(), database=database)
    hass.data[DOMAIN] = {
        DATA_SETTINGS: SimpleNamespace(data=settings, get=lambda k, d=None: settings.get(k, d)),
        DATA_OBJECTS: _Labels({NAMED: "My Car"} if labels is None else labels),
        DATA_DEVICE_REGISTRY: _Registry(),
        DATA_CALIBRATION: SimpleNamespace(data={"points": [dict(p) for p in points], "model": {}}),
        DATA_MODEL: SimpleNamespace(beacon_positions_m=lambda: dict(pins)),
        DATA_OBJECT_HISTORY: {},
        "_obj_hist_store": _Store(),
        SB._LABEL_LINKS: links if links is not None else LF.LabelLinks(),
        SB._LABEL_LINKS_STORE: _Store(),
    }
    live = {"ads": []}
    bl = SimpleNamespace(get_snapshot=lambda max_ads=5000, max_age_s=14400: {
        "radios": [{"source": s, "name": s} for s in PLACE],
        "advertisements": sorted([dict(a) for a in live["ads"]], key=lambda a: a["age_s"]),
        "diag": {"ok": True, "errors": []}})
    resolver = PrivateBLEResolver(hass)

    async def _res(_h):
        return resolver

    async def build(at, ads):
        # Set for each build: two houses in one test share the module.
        monkeypatch.setattr(SB, "get_bluetooth_live", lambda _h: bl)
        monkeypatch.setattr(SB, "_get_ble_resolver", _res)
        monkeypatch.setattr(SB.time, "time", lambda: clock["t"])
        clock["t"] = NOON + at
        live["ads"] = ads
        return await SB._build_live_snapshot(hass)

    async def panel(built):
        hass.data[DOMAIN][_DATA_SNAPSHOT_CACHE] = (time.monotonic(), built)
        return await SB.screen_copy(hass)

    return SimpleNamespace(hass=hass, build=build, panel=panel, clock=clock)


def _stored(hass) -> str:
    """Everything that holds calibration or identity, to the byte."""
    dom = hass.data[DOMAIN]
    return json.dumps({"cal": dom[DATA_CALIBRATION].data, "labels": dom[DATA_OBJECTS].labels,
                       "reg": dom[DATA_DEVICE_REGISTRY].devices, "settings": dom[DATA_SETTINGS].data,
                       "history": dom[DATA_OBJECT_HISTORY]}, sort_keys=True, default=str)


POINTS = [{"id": "p1", "device_id": f"ble:{NAMED}", "map_id": "m", "x_frac": 0.25, "y_frac": 0.5, "source": "auto",
           "scanner_readings": [{"source": "kit", "mean_rssi": -50.5, "std_rssi": 1.5}]}]
BOTH = lambda now: _ads(NAMED, PLACE, "My Car", 900.0, now) + _ads(NEW, ELSEWHERE, "My Car", 1.0, now)  # noqa: E731


def _silent_since(root: str, hours: float) -> dict:
    """The first address's history row, as a day's silence finds it."""
    return {f"ble:{root}": {"key": f"ble:{root}", "address": root, "kind": "ble", "user_label": "My Car",
                            "identified": True, "address_type": "random", "name": "My Car",
                            "_last_seen_ts": NOON - hours * 3600.0, "_cache_age_s": 0.0, "sources": {}}}


async def test_a_forced_wrong_link_changes_nothing_the_stores_or_the_presence_poll_see(monkeypatch, database) -> None:
    """NEW is another device entirely, in another part of the house. Run the same
    polls with the wrong link and without: what _live_snapshot hands the presence
    poll, and everything stored, must be the same to the byte."""
    def run_points():
        return [dict(p) for p in POINTS]

    plain = _house(monkeypatch, database, points=run_points())
    wrong = _house(monkeypatch, database, points=run_points(), links=_named_linked())
    for at in (0.0, 10.0, 20.0):
        built_plain = await plain.build(at, BOTH(NOON + at))
        built_wrong = await wrong.build(at, BOTH(NOON + at))
        for built in (built_plain, built_wrong):
            built.pop("generated_at", None)
        assert json.dumps(built_wrong["objects"], sort_keys=True, default=str) == \
            json.dumps(built_plain["objects"], sort_keys=True, default=str)
    assert _stored(wrong.hass) == _stored(plain.hass)

    # The panel's copy does change, and the build it came from doesn't.
    before = json.dumps(built_wrong["objects"], sort_keys=True, default=str)
    shown = await wrong.panel(built_wrong)
    rows = {o["key"]: o for o in shown["objects"]["list"]}
    assert rows[f"ble:{NAMED}"]["label_link"]["address"] == NEW and f"ble:{NEW}" not in rows
    assert json.dumps(built_wrong["objects"], sort_keys=True, default=str) == before
    assert _stored(wrong.hass) == _stored(plain.hass)


async def test_a_real_hand_over_through_the_builder_and_the_panel(monkeypatch, database) -> None:
    """Named NAMED stops, NEW starts in the same place: the screen has one row by evening,
    the history still holds NAMED with its label, and nothing else was told."""
    house = _house(monkeypatch, database)
    now = NOON
    for at in (0.0, 10.0, 20.0, 30.0):
        await house.build(at, _ads(NAMED, PLACE, "My Car", 1.0, NOON + at))
    built = None
    for at in range(40, 400, 10):
        built = await house.build(float(at), _ads(NAMED, PLACE, "My Car", at - 30 + 1.0, NOON + at)
                                  + _ads(NEW, PLACE, "My Car", 1.0, NOON + at))
    links = house.hass.data[DOMAIN][SB._LABEL_LINKS]
    assert links.current(NAMED) == NEW
    assert {o["key"] for o in built["objects"]["list"]} >= {f"ble:{NAMED}", f"ble:{NEW}"}
    shown = await house.panel(built)
    rows = {o["key"]: o for o in shown["objects"]["list"]}
    assert f"ble:{NEW}" not in rows
    assert rows[f"ble:{NAMED}"]["user_label"] == "My Car" and rows[f"ble:{NAMED}"]["age_s"] < 10
    assert rows[f"ble:{NAMED}"]["address"] == NAMED
    assert house.hass.data[DOMAIN][SB._LABEL_LINKS_STORE].saved["links"][NAMED]["path"][0]["a"] == NEW
    assert now == NOON


@pytest.mark.parametrize("root", SHAPES)
@pytest.mark.parametrize("hours", [25.0, 72.0])
async def test_a_moved_name_stays_on_screen_long_after_the_first_address_stops(monkeypatch, database, root, hours) -> None:
    """Labels are stored under the plain address and a row looks itself up as ble:...,
    so a row aged out after a day, and with no row the notes went too for two shapes."""
    state = {"links": {root: {"path": [{"a": NEW, "by": "evidence", "ts": NOON - hours * 3600.0 + 60.0}]}},
             "refused": {root: [OTHER]}, "moves": {root: 1}, "quiet": {root: NOON + 3600.0}}
    links = LF.LabelLinks(json.loads(json.dumps(state)))
    house = _house(monkeypatch, database, links=links, labels={root: "My Car"})
    house.hass.data[DOMAIN][DATA_OBJECT_HISTORY] = _silent_since(root, hours)
    for at in (0.0, 10.0):
        built = await house.build(at, _ads(NEW, PLACE, "My Car", 1.0, NOON + at))
    rows = {o["key"]: o for o in (await house.panel(built))["objects"]["list"]}
    assert f"ble:{NEW}" not in rows, "the new address is folded into the name's row"
    assert rows[f"ble:{root}"]["user_label"] == "My Car" and rows[f"ble:{root}"]["label_link"]["address"] == NEW
    assert links.current(root) == NEW and links.refused[root] == [OTHER] and links.quiet[root] == NOON + 3600.0


async def test_an_open_question_keeps_the_row_it_shows_on(monkeypatch, database) -> None:
    links = LF.LabelLinks({"asks": {NAMED: {"a": NEW, "why": "gap", "ts": NOON - 600.0}}})
    house = _house(monkeypatch, database, links=links)
    house.hass.data[DOMAIN][DATA_OBJECT_HISTORY] = _silent_since(NAMED, 25.0)
    built = await house.build(0.0, _ads(NEW, PLACE, "My Car", 1.0, NOON))
    rows = {o["key"]: o for o in (await house.panel(built))["objects"]["list"]}
    assert rows[f"ble:{NAMED}"]["label_asking"]["address"] == NEW and rows[f"ble:{NEW}"]["label_ask"]["label"] == "My Car"
