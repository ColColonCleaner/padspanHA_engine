# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Still things stay where they are (still_watch.py, positioning_stay_put).

A car parked downstairs was shown upstairs for days: its floor was picked afresh every poll from its two loudest
receivers, one swing put it upstairs, and the lead a floor needs to be left again kept it there. Its signal had not
changed all that time.

The cases of the legacy file tests/test_still_watch.py that use the floor simulator or the walk simulator, on their
engine forms tests/engine/floor_sim.py and tests/engine/room_speed_sim.py."""

from __future__ import annotations

import random
from dataclasses import replace

import pytest

from padspan_engine import still_watch as sw
from tests.engine import floor_sim as fs

ON = {"positioning_stay_put": True}


def _changes(v):
    return sum(a != b for a, b in zip(v, v[1:]))


# ── in a house, through real polls ───────────────────────────────────────────

# A thin floor between: at LEVEL_SPOT the main floor is about 3 dB ahead of the one above, as beside a stairwell.
THIN_FLOOR = replace(fs.EVEN, slab=3.0)
LEVEL_SPOT = (4.5, 1.5, "main")


def _walks(settings, house, stays, seeds=range(4), **kw):
    return [fs.walk(fs.coordinator(house, settings), house, stays, seed=s, **kw) for s in seeds]


def test_something_put_down_is_shown_on_its_own_floor_within_minutes_and_stays():
    stays = [(300, (9.0, 6.0, "upper")), (3000, LEVEL_SPOT)]
    was, now = (_walks(st, THIN_FLOOR, stays, noise=1.5) for st in ({}, ON))

    def late(rows):
        return next((r.t - 300 for r in rows if r.t >= 300 and r.floor == "main"), 3000.0)
    assert sum(map(late, now)) < 0.6 * sum(map(late, was))
    assert max(map(late, now)) <= 480
    assert all(_changes([r.floor for r in rows[40:]]) <= 1 for rows in now)
    assert sum(_changes([r.room for r in rows]) for rows in now) < 0.6 * sum(_changes([r.room for r in rows]) for rows in was)


@pytest.mark.parametrize("rest", [300, 2400])
def test_a_real_move_upstairs_shows_as_soon_as_it_did(rest):
    """After five minutes at rest and after forty: the move is noticed, and then everything is as without this."""
    stays = [(rest, (3.0, 2.0, "main")), (300, (9.0, 6.0, "upper"))]

    def late(rows):
        return next(r.t - rest for r in rows if r.t >= rest and r.floor == "upper")
    assert [late(r) for r in _walks(ON, fs.EVEN, stays)] == [late(r) for r in _walks({}, fs.EVEN, stays)]


def test_a_receiver_that_drops_out_moves_nothing_it_did_not_move_before():
    stays, off = [(3600, (4.0, 0.5, "main"))], {"a": (1200, 2400)}
    was, now = (_walks(st, THIN_FLOOR, stays, off=off) for st in ({}, ON))
    for a, b in zip(was, now):
        assert _changes([r.floor for r in b]) <= _changes([r.floor for r in a])
        assert _changes([r.room for r in b]) <= _changes([r.room for r in a])


def test_one_receiver_a_floor_and_no_calibration_points():
    for spot in ((3.0, 5.0, "main"), (8.0, 5.0, "upper")):
        for rows in _walks(ON, fs.ONE_EACH, [(1800, spot)], seeds=range(3)):
            assert {r.floor for r in rows[6:]} == {spot[2]}


def test_a_tag_heard_now_and_then_is_not_placed_afresh_each_time():
    """A tag outside, silent for a minute and a half every three: every time it was heard again its room was cleared and
    found again from whichever receiver heard it first."""
    quiet = [(k * 180 + 200, k * 180 + 290) for k in range(12)]
    was, now = (_walks(st, THIN_FLOOR, [(2400, (4.0, 0.5, "main"))], quiet=quiet) for st in ({}, ON))

    def cleared(rows):
        return sum(a.room is not None and b.room is None for a, b in zip(rows, rows[1:]))
    assert sum(map(cleared, now)) <= 0.4 * sum(map(cleared, was)) and sum(map(cleared, was)) >= 20


def test_gone_for_a_minute_and_back_elsewhere_it_is_placed_afresh():
    stays = [(700, (3.0, 2.0, "main")), (300, (9.0, 6.0, "upper"))]
    for rows in _walks(ON, fs.EVEN, stays, quiet=[(600, 700)]):
        assert next(r.t for r in rows if r.t >= 700 and r.floor == "upper") <= 730


class _LearnedWrong:
    """An adaptive learning store taught by PadSpan's own wrong answers: it is sure the device is in one room upstairs."""

    def __init__(self, room):
        self.room = room

    def maturity(self):
        return 1.0

    def score_rooms(self, ema, source_to_area):
        return {self.room: 0.95}

    def learned_floor_attenuation(self, *_a):
        return None

    def transition_prior(self, *_a):
        return {}

    def observe(self, *_a):
        return None

    def record_transition(self, *_a):
        return None

    record_bounce = record_floor_transition = record_transition


def test_adaptive_learning_that_learned_a_wrong_floor_does_not_take_a_still_thing_there():
    """A tag on the main floor was shown upstairs a whole evening: in a near tie, adaptive learning voted for the room it
    had learned from that same wrong answer, and the floor followed the room."""
    from padspan_engine.const import DATA_ADAPTIVE, DOMAIN
    share = {}
    for name, settings in (("was", {}), ("now", ON)):
        n = ok = 0
        for seed in range(4):
            coord = fs.coordinator(THIN_FLOOR, {"adaptive_learning_enabled": True, **settings})
            coord.engine.data[DOMAIN][DATA_ADAPTIVE] = _LearnedWrong("upper 10")          # over the spot, with a receiver in it
            coord._room_corroborated = lambda _room: None
            rows = fs.walk(coord, THIN_FLOOR, [(2400, LEVEL_SPOT)], seed=seed)
            n, ok = n + len(rows), ok + sum(r.floor == "main" for r in rows)
        share[name] = ok / n
    assert share["was"] < 0.4 and share["now"] > 0.9


def test_a_settled_devices_room_is_on_its_floor_however_the_room_was_found(monkeypatch):
    """The solve lands in no drawn room this poll, so the strongest receiver names one, and it is the one upstairs."""
    candidate = {}
    for name, settings in (("was", {}), ("now", ON)):
        coord = fs.coordinator(THIN_FLOOR, settings)
        fs.walk(coord, THIN_FLOOR, [(300, LEVEL_SPOT)])
        if settings:
            coord._still[fs.KEY].update(calm=100, floor="main")
            monkeypatch.setattr(sw, "step", lambda *_a: False)
        monkeypatch.setattr(fs.Model, "beacon_room_from_geometry", lambda self, *_a: "")
        s2a, s2f = fs.Model(THIN_FLOOR).get_scanner_mappings()
        now = {s: v for s, v in THIN_FLOOR.heard(*LEVEL_SPOT).items()}
        coord._confirmed_room[fs.KEY] = None if not settings else "main 10"
        coord._smooth_room(fs.KEY, fs.KEY, {fs.KEY: {**now, "g": max(now.values()) + 12.0}}, s2a, 4, 3, s2f)
        candidate[name] = coord._room_floor_of(coord._last_candidate[fs.KEY]["candidate"])
        monkeypatch.undo()
    assert candidate == {"was": "upper", "now": "main"}


# ── nothing is held against what is heard (a review, 2026-12-15) ─────────────

# Three receivers upstairs at one end, two downstairs at the other: a weak tag is never heard by both lots.
APART = fs.House({"a": (11.0, 1.0, "main", 1.5), "b": (11.0, 7.0, "main", 1.5), "e": (1.0, 1.0, "upper", 1.5),
                  "f": (1.0, 7.0, "upper", 1.5), "g": (4.0, 4.0, "upper", 1.5)}, n=3.0, slab=12.0, strength=-72.0)


def _shown_after(rows, t0, spot, rooms):
    from padspan_engine.model_store import room_from_geometry
    want = room_from_geometry(rooms, *spot)
    return next((r.t - t0 for r in rows if r.t >= t0 and r.room == want), 9999.0)


@pytest.mark.parametrize("noise", [1.0, 1.5, 2.5])
def test_a_weak_tag_carried_where_other_receivers_hear_it_is_not_left_behind(noise):
    """Upstairs three receivers heard it, downstairs two others do. With no receiver in common nothing was compared, so
    nothing had changed, and it was shown upstairs for hours."""
    stays = [(900, (1.5, 3.5, "upper")), (3600, (11.0, 3.0, "main"))]

    def late(rows):
        return next((r.t - 900 for r in rows if r.t >= 900 and r.floor == "main"), 9999.0)
    was, now = (sorted(map(late, _walks(st, APART, stays, seeds=range(6), noise=noise))) for st in ({}, ON))
    assert now[-1] <= was[-1] + 20.0 and was[-1] < 200.0, (was, now)


def test_a_move_the_signal_never_showed_is_not_held_long(monkeypatch):
    """The movement test says nothing at all: steady evidence for RECENT_WINDOWS (a floor) or VOTE_WINDOWS (a room) is enough."""
    real = sw.step

    def deaf(st, readings, noise, alive=None):
        kept = sw.CHANGED
        sw.CHANGED = 1e9
        try:
            return real(st, readings, noise, alive)
        finally:
            sw.CHANGED = kept
    stays = [(900, (3.0, 2.0, "main")), (900, (9.0, 6.0, "upper"))]
    was = _walks({}, fs.EVEN, stays)
    monkeypatch.setattr(sw, "step", deaf)
    for a, b in zip(was, _walks(ON, fs.EVEN, stays)):
        late = [next(r.t - 900 for r in rows if r.t >= 900 and r.floor == "upper") for rows in (a, b)]
        assert late[1] <= late[0] + (sw.RECENT_WINDOWS + 2) * sw.WINDOW_S
    for spot in ((9.0, 6.0, "main"), (1.0, 7.0, "main")):           # another room on the same floor
        stays = [(900, (3.0, 2.0, "main")), (900, spot)]
        for rows in _walks(ON, fs.EVEN, stays, seeds=range(3)):
            assert _shown_after(rows, 900, spot, fs.EVEN.rooms) <= 60 + (sw.VOTE_WINDOWS + 1) * sw.WINDOW_S


def test_one_shown_in_the_wrong_room_by_a_wall_does_not_stay_there():
    """Both put down a step from a wall and first shown on its other side. The room shown won every near tie twice, at the
    wall and again in the votes, so it was the wrong one for an hour."""
    from padspan_engine.model_store import room_from_geometry
    for p, q, seed in (((5.4, 5.4, "main"), (7.7, 3.5, "upper"), 22), ((10.4, 2.5, "upper"), (4.3, 1.4, "main"), 208),
                       ((1.8, 3.2, "main"), (8.0, 1.1, "upper"), 21)):
        want = room_from_geometry(fs.EVEN.rooms, *q)
        rows = [r for r in fs.walk(fs.coordinator(fs.EVEN, ON), fs.EVEN, [(900, p), (1800, q)], seed=seed) if r.t >= 1500]
        assert sum(r.room == want for r in rows) >= 0.5 * len(rows), (q, want)


def test_too_few_receivers_to_judge_a_floor_hold_none(monkeypatch):
    """Two receivers hear it this poll: no floor is worked out, so the one before does not keep its rooms out."""
    coord = fs.coordinator(fs.EVEN, ON)
    fs.walk(coord, fs.EVEN, [(600, (9.0, 6.0, "upper"))])
    st = coord._still[fs.KEY]
    st.update(calm=100, floor="upper")
    monkeypatch.setattr(sw, "step", lambda *_a: False)          # and the movement test has noticed nothing
    s2a, s2f = fs.Model(fs.EVEN).get_scanner_mappings()
    coord._ema_rssi[fs.KEY] = {}
    coord._smooth_room(fs.KEY, fs.KEY, {fs.KEY: {"a": -60.0, "d": -64.0}}, s2a, 4, 3, s2f)
    assert coord._room_floor_of(coord._last_candidate[fs.KEY]["candidate"]) == "main" and coord._still[fs.KEY]["floor"] == ""


def test_weak_tags_show_their_moves_about_as_soon_as_without_it():
    """Thirty moves of tags so weak that most spots have no receiver in common."""
    weak, late = replace(fs.EVEN, strength=-78.0), {"was": [], "now": []}
    for seed in range(30):
        rng = random.Random(seed * 101 + 7)
        p, q = ((rng.uniform(0.5, 11.5), rng.uniform(0.5, 7.5), rng.choice(weak.floors)) for _ in range(2))
        both = {n: fs.walk(fs.coordinator(weak, st), weak, [(900, p), (600, q)], seed=seed) for n, st in (("was", {}), ("now", ON))}
        shown = {n: _shown_after(rows, 900, q, weak.rooms) for n, rows in both.items()}
        if 0.0 < shown["was"] < 600.0:
            for n, v in shown.items():
                late[n].append(v)
    was, now = sorted(late["was"]), sorted(late["now"])
    n = len(was)
    assert n >= 10 and now[n // 2] <= was[n // 2] + 20.0, (was, now)
    assert sum(b - a > 60.0 for a, b in zip(late["was"], late["now"])) <= 0.2 * n, (late["was"], late["now"])


@pytest.mark.parametrize("poll_s", [5.0, 10.0])
def test_it_holds_in_time_whatever_the_poll(poll_s):
    """The same still phone, polled every five seconds or every ten: settled nearly always, and hardly ever moved."""
    from tests.engine import room_speed_sim as sim
    n, on, rooms = 0, 0, {"was": 0, "now": 0}
    for name, settings in (("was", {}), ("now", ON)):
        for seed in range(2):
            def look(t, coord, _bl):
                nonlocal n, on
                st = coord._still.get(sim.PHONE.address)
                if st and t > 300:
                    n, on = n + 1, on + sw.settled(st)
            rows = sim.run_walk(sim.PHONE, seed, settings=settings, fabric=True, stays=[sim.Stay("Bedroom", 6.5, 6.0, 2400)],
                                poll_s=poll_s, on_poll=look)
            rooms[name] += _changes([r for t, r in rows.shown if t > 120])
    assert on / n > 0.85 and rooms["now"] <= 0.5 * rooms["was"] and rooms["was"] >= 4


def test_settling_takes_as_long_whatever_the_room_change_delay():
    for delay in (10, 40, 300):
        coord = fs.coordinator(fs.EVEN, {**ON, "room_change_delay_s": delay})
        fs.walk(coord, fs.EVEN, [(400, (3.0, 2.0, "main"))], seed=3)
        assert coord._still[fs.KEY]["window"] * 10.0 == sw.WINDOW_S
    assert [sw.window_polls(s) for s in (1.0, 5.0, 10.0, 15.0, 60.0)] == [40, 8, 4, 3, 3]


def _with_learning(coord):
    from padspan_engine.const import DATA_ADAPTIVE, DOMAIN
    ad = _LearnedWrong("nowhere")
    ad.filed = []
    ad.observe = lambda room, *_a: ad.filed.append(room)
    coord.engine.data[DOMAIN][DATA_ADAPTIVE] = ad
    coord._room_corroborated = lambda _room: None
    # The solver gives `sure_room` by its name. A stand-in that takes no named value raises an error, the solver's
    # handler catches it, and no room is filed whatever the solver decides.
    coord._adaptive_obs_quality_ok = lambda *_a, **_named: True
    return ad


def test_while_a_room_is_held_its_own_confidence_is_shown_and_nothing_is_learned():
    """The votes name the hall, the den is held: the den had the hall's share of them, 0.75, and its readings."""
    coord = fs.coordinator(fs.EVEN, {**ON, "adaptive_learning_enabled": True})
    ad = _with_learning(coord)
    rows = fs.walk(coord, fs.EVEN, [(600, (3.0, 2.0, "main"))], seed=2)
    den, hall = rows[-1].room, next(r for r in fs.EVEN.rooms if r.startswith("main") and r != rows[-1].room)
    st = coord._still[fs.KEY]
    st.update(calm=100)
    st["votes"].extend([den] * 8)
    coord._room_votes[fs.KEY].extend([den, hall, hall, hall])
    coord._adaptive_last_obs.clear()
    ad.filed.clear()
    s2a, s2f = fs.Model(fs.EVEN).get_scanner_mappings()
    heard = {s: v for s, v in fs.EVEN.heard(3.0, 2.0, "main").items()}
    real = coord.engine.data["padspan_ha"]["model"]
    real.beacon_room_from_geometry = lambda *_a: hall
    coord._spatial_smooth_xy.clear()
    coord._room_centroids = {}
    coord._room_centroids = real.room_centroids_m()
    coord._floor_rooms = {"main": {r: g for r, g in fs.EVEN.rooms.items() if r == hall}, "upper": {}}
    assert coord._smooth_room(fs.KEY, fs.KEY, {fs.KEY: heard}, s2a, 4, 3, s2f) == den          # held
    assert coord._room_confidence[fs.KEY] <= 0.25 and ad.filed == []


def test_nothing_is_learned_of_the_shown_room_while_what_is_heard_says_another():
    """The den has three of the four votes, so its confidence passes the bound for learning. What is heard at this
    poll says the hall, so no reading of the den is filed."""
    coord = fs.coordinator(fs.EVEN, {**ON, "adaptive_learning_enabled": True})
    ad = _with_learning(coord)
    rows = fs.walk(coord, fs.EVEN, [(600, (3.0, 2.0, "main"))], seed=2)
    den, hall = rows[-1].room, next(r for r in fs.EVEN.rooms if r.startswith("main") and r != rows[-1].room)
    st = coord._still[fs.KEY]
    st.update(calm=100)
    st["votes"].extend([den] * 8)
    coord._room_votes[fs.KEY].extend([den, den, den, den])
    coord._adaptive_last_obs.clear()
    ad.filed.clear()
    s2a, s2f = fs.Model(fs.EVEN).get_scanner_mappings()
    heard = dict(fs.EVEN.heard(3.0, 2.0, "main"))
    real = coord.engine.data["padspan_ha"]["model"]
    real.beacon_room_from_geometry = lambda *_a: hall
    coord._spatial_smooth_xy.clear()
    coord._room_centroids = real.room_centroids_m()
    coord._floor_rooms = {"main": {r: g for r, g in fs.EVEN.rooms.items() if r == hall}, "upper": {}}
    assert coord._smooth_room(fs.KEY, fs.KEY, {fs.KEY: heard}, s2a, 4, 3, s2f) == den
    assert coord._last_candidate[fs.KEY]["candidate"] == hall
    assert coord._room_confidence[fs.KEY] >= 0.7 and ad.filed == []


def test_a_room_that_is_gone_is_not_held():
    coord = fs.coordinator(fs.EVEN, ON)
    rows = fs.walk(coord, fs.EVEN, [(900, (3.0, 2.0, "main"))], seed=2)
    old = rows[-1].room
    coord._still[fs.KEY].update(calm=100)
    renamed = {("Study" if r == old else r): g for r, g in fs.EVEN.rooms.items()}
    house = replace(fs.EVEN)
    model = coord.engine.data["padspan_ha"]["model"]
    model.h = type("Renamed", (), {**{k: getattr(house, k) for k in ("receivers", "floors", "slab", "n", "strength", "walls")},
                                   "rooms": renamed, "base": house.base})()
    later = fs.walk(coord, house, [(200, (3.0, 2.0, "main"))], seed=4)
    assert next(r.t for r in later if r.room == "Study") <= 60


def test_off_is_the_default_and_leaves_no_trace():
    from padspan_engine.settings_store import DEFAULT_SETTINGS
    assert DEFAULT_SETTINGS["positioning_stay_put"] is False
    coord = fs.coordinator(fs.EVEN)
    fs.walk(coord, fs.EVEN, [(300, (3.0, 2.0, "main"))])
    assert coord._still == {} and coord._floor_house is None
    coord = fs.coordinator(fs.EVEN, ON)
    fs.walk(coord, fs.EVEN, [(300, (3.0, 2.0, "main"))])
    assert list(coord._still) == [fs.KEY]
    coord._evict_object(fs.KEY)
    assert coord._still == {}


def test_the_floor_held_is_the_shown_rooms_own():
    """A room with no receiver in it: _device_floor still names the floor the device was on before."""
    coord = fs.coordinator(fs.EVEN, ON)
    coord._floor_rooms = {"main": {"Garage": {}}, "upper": {"Loft": {}}}
    coord._confirmed_room["dev"], coord._device_floor["dev"] = "Garage", "upper"
    src = [("a", 0.0, 0.0, -70.0, "main"), ("b", 0.0, 0.0, -72.0, "main"), ("e", 0.0, 0.0, -68.0, "upper"), ("f", 0.0, 0.0, -70.0, "upper")]
    assert coord._select_floor("dev", src, "upper") == "upper"
    assert coord._judged_floor("dev", src, "upper", sw.fresh(4)) == "main"


def test_outdoors_is_left_as_it_is():
    """The loudest receivers are outside: the floor is the ordinary rule's, and a settled floor keeps no outdoor room out."""
    coord = fs.coordinator(fs.EVEN, ON)
    coord._floor_rooms = {"main": {"Den": {}}, "__outside__": {"Shed": {}}}
    coord._confirmed_room["dev"] = "Den"
    st = {**sw.fresh(4), "calm": 100, "floor": "main"}
    src = [("o", 0.0, 0.0, -50.0, "__outside__"), ("p", 0.0, 0.0, -55.0, "__outside__"), ("a", 0.0, 0.0, -80.0, "main"), ("b", 0.0, 0.0, -82.0, "main")]
    assert coord._judged_floor("dev", src, "main", st) == coord._select_floor("dev", src, "main") == "__outside__"
    assert st["floor"] == "" and not st["looks"]
