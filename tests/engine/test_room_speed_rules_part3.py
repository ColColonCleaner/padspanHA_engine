"""The rules that make a room change show quickly without a still device
flickering, one at a time (tests/test_room_speed.py measures them together on
a walk). Every clock is explicit: polls are 5 s apart because the test says
so, never because of how fast it runs."""

from __future__ import annotations
from padspan_engine.presence_coordinator import PresenceCoordinator

S2A = {"sa": "A", "sb": "B"}


# ── A replay keeps the recording's time ──────────────────────────────────────

def test_a_replay_runs_on_the_recorded_clock(monkeypatch) -> None:
    from padspan_engine import capture_replay

    seen: list = []
    real = PresenceCoordinator._smooth_room

    def spy(self, *a, **k):
        seen.append(a[8] if len(a) > 8 else k.get("now"))
        return real(self, *a, **k)

    monkeypatch.setattr(PresenceCoordinator, "_smooth_room", spy)
    frames = [{"ts": 100.0 + 5 * i, "o": [{"k": "x", "a": "X", "v": {"sa": -60}, "w": {}}]}
              for i in range(3)]
    capture_replay.replay({"set": {}, "s2a": S2A}, frames)
    assert seen == [105.0, 110.0]
