# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The held-out score counts only what it can test (heldout.py, 2026-11-23).

A real house read 4 % rooms right where 32 of its 49 room spots could never
be right: rooms calibrated at one spot, labels that disagree with the drawn
room, a sample that took turns by room, and one-receiver spots that live
tracking never asks k-NN about. What must hold now:
  A. a room with nothing left once its spot is held out is untestable, not wrong;
  B. a spot's true room is the room drawn where it stands (its label only
     without a drawing), and disagreeing labels are counted;
  C. past the cap, each room gets places in proportion to its spots;
  D. a spot heard by fewer than MIN_LIVE_SCANNERS receivers is not tested.
"""

from __future__ import annotations

import math
from pathlib import Path

from custom_components.padspan_ha import heldout as H

ROOT_CC = Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha"

SCANNERS = {"s_a": (1.0, 1.0), "s_b": (9.0, 1.0), "s_c": (5.0, 8.0), "s_d": (1.0, 8.0)}
ROOMS = {"West": (0.0, 0.0, 4.0, 10.0), "East": (4.0, 0.0, 10.0, 10.0)}


def room_at(x: float, y: float, fl: str) -> str:
    for name, (x0, y0, x1, y1) in ROOMS.items():
        if x0 <= x < x1 and y0 <= y < y1:
            return name
    return ""


def _pt(x, y, label, n=0, scanners=None, dev=None):
    sc = scanners or SCANNERS
    rd = [{"source": s, "mean_rssi": round(-40 - 22 * math.log10(max(0.5, math.hypot(x - sx, y - sy))) - 0.3 * n, 2)}
          for s, (sx, sy) in sc.items()]
    p = {"id": f"p{x}_{y}_{n}", "x_m": x, "y_m": y, "floor_id": "f", "room": label, "label": label, "scanner_readings": rd}
    if dev:
        p.update(label=f"[auto] {dev}", device_id=dev)
    return p


def _spread(room, x0, x1, n):
    """n spots spread across a room, 2 m apart."""
    out = []
    for i in range(n):
        x = x0 + 0.5 + (i % 3) * 1.6
        y = 1.0 + (i // 3) * 2.0
        out.append(_pt(round(x, 2), round(y, 2), room, i))
    return out


def test_the_plan_gate_judges_outlines_by_the_spots_own_rooms():
    # An outline drawn over the whole floor must not score every spot right.
    pts = _spread("West", 0.0, 4.0, 6) + _spread("East", 4.5, 9.5, 9)
    everything = lambda x, y, fl: "East"
    drawn = H.evaluate(pts, room_at=everything)
    label = H.evaluate(pts, room_at=everything, truth="label")
    assert drawn["label_disagrees"] > 0
    assert label["knn"]["rooms_right_pc"] < 100
    src = (ROOT_CC / "plan_ai.py").read_text(encoding="utf-8")
    assert src.count('floor_id=floor_id, truth="label")') == 2
