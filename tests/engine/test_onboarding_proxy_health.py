# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""New installs and deaf proxies (0.38.165).

  1. A brand-new install starts with the iPhone setup steps on; every
     install from before keeps what it had (off by default), whatever its
     settings file looks like.
  2. A new install's time to its first room and first calibration point,
     as buckets, once, in the opt-in report; never for an older install.
  3. A proxy that suddenly hears far fewer advertisements than it usually
     does: no alarm on normal noise or an emptied room, a drop seen, and
     cleared on recovery; nothing in a healthy house's snapshot.
"""
from __future__ import annotations
import random
from padspan_engine import proxy_health as ph


# ═══ 3. a proxy that goes deaf ═══════════════════════════════════════════════

_ADDRS = [f"dev{i}" for i in range(12)]


def _minute(h: ph.AdvertRateHealth, t: float, rates: dict[str, float], addrs=_ADDRS) -> list[str]:
    """One minute in which each scanner hears every address `rate` times."""
    for src, rate in rates.items():
        for a in addrs:
            for _ in range(max(0, round(rate))):
                h.note(src, a)
    return h.tick(t)


def _house(minutes, rate_fn, seed=1):
    rnd = random.Random(seed)
    h = ph.AdvertRateHealth()
    h.tick(0.0)
    fired: list[tuple[int, str]] = []
    lows: list[set] = []
    for m in range(1, minutes + 1):
        for src in _minute(h, m * 60.0, {s: r * rnd.uniform(0.6, 1.4) for s, r in rate_fn(m).items()}):
            fired.append((m, src))
        lows.append(h.low_sources())
    return fired, lows


def test_normal_noise_never_fires():
    fired, lows = _house(600, lambda m: {"a": 20, "b": 8, "c": 30})
    assert not fired and not any(lows)


def test_an_emptied_room_is_not_a_deaf_radio():
    # Fewer devices around "a" (its rate per address unchanged) — not a drop.
    h = ph.AdvertRateHealth()
    h.tick(0.0)
    for m in range(1, 200):
        addrs = _ADDRS if m < 60 else _ADDRS[:3]
        h.note("x", "y")    # a scanner with too few addresses is never judged
        assert not _minute(h, m * 60.0, {"a": 20, "b": 10}, addrs=addrs)
    assert not h.low_sources()


def test_a_drop_fires_after_ten_minutes_and_clears_on_recovery():
    fired, lows = _house(200, lambda m: {"a": 20 * (0.09 if 100 <= m < 150 else 1), "b": 10, "c": 15})
    assert fired == [(109, "a")]
    assert all("a" not in s for s in lows[:108]) and all(s == {"a"} for s in lows[108:150])
    assert not lows[155]          # three minutes back over 60% of usual


def test_a_house_wide_quiet_spell_is_no_ones_fault():
    fired, _ = _house(200, lambda m: {s: r * (0.09 if 100 <= m < 150 else 1) for s, r in {"a": 20, "b": 10}.items()})
    assert not fired


def test_a_single_scanner_house_never_fires_and_warm_up_is_respected():
    fired, _ = _house(200, lambda m: {"a": 20 * (0.05 if m > 100 else 1)})
    assert not fired
    fired, _ = _house(80, lambda m: {"a": 20 * (0.05 if m > 15 else 1), "b": 10})
    assert all(m >= ph.WARMUP_MIN + ph.LOW_MINUTES for m, _ in fired), "judged before its baseline was learned"


def test_a_gap_between_snapshots_is_not_judged():
    h = ph.AdvertRateHealth()
    h.tick(0.0)
    for _ in range(3):
        h.note("a", "x")
    assert h.tick(1000.0) == [] and not h._sc


def test_a_week_with_no_snapshot_keeps_memory_bounded_and_still_judges():
    # No panel open for a week: tick() is never called, phones rotate their
    # addresses every minute. The minute must close inside note().
    rnd = random.Random(4)
    h = ph.AdvertRateHealth()
    h.tick(0.0)
    biggest = 0
    week = 7 * 24 * 60
    for m in range(week):
        t0 = m * 60.0
        deaf = m >= week - 60
        for src, rate in (("a", 4), ("b", 3), ("c", 3)):
            for k in range(15):
                addr = f"{src}-{m}-{k}"            # a fresh address every minute
                for r in range(1 if (deaf and src == "a") else rate):
                    h.note(src, addr, t0 + 1.0 + k + r * 0.1)
        biggest = max(biggest, max(len(v) for v in h._addrs.values()))
    assert biggest <= 15 + 1, biggest              # one minute's addresses, never a week's
    assert set(h._addrs) <= {"a", "b", "c"} and len(h._pending) <= ph.MAX_PENDING
    assert h.low_sources() == {"a"}                  # the drop was seen without a snapshot
    assert h.tick(week * 60.0) == ["a"] and h.tick(week * 60.0 + 1) == []


def test_a_busy_minute_keeps_at_most_max_addrs_per_scanner():
    h = ph.AdvertRateHealth()
    h.tick(0.0)
    for i in range(ph.MAX_ADDRS + 500):
        h.note("a", f"x{i}", 1.0)
    h.note("a", "x0", 2.0)                            # a kept address still counts
    assert len(h._addrs["a"]) == ph.MAX_ADDRS and h._count["a"] == ph.MAX_ADDRS + 1
