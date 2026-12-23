"""The radio model (radio_model.py), the one test (fabric_judge.py) and the one place that makes the model again
(fabric_refresh.py): the owner, 2026-12-11: "Make sure we are not patching everywhere, and that we have a cohesive
strategy around enhancing the location fabric", "You keep not using beacons that are portable properly", "in general
all beacons are portable, except the tv of course".

A made-up house of four rooms and six receivers; beacons of different strengths carried through it. One line per
receiver through all of them cannot say how far a reading is; the stays, each once and with its sender's own strength,
can. The same test judges every change, and the model is made again by itself when the points, a receiver or a wall
changed, and only then.
"""

from __future__ import annotations
import math
import random
from padspan_engine import radio_model as rm
from padspan_engine import room_walk

RX = {"a": (0.5, 0.5), "b": (11.5, 0.5), "c": (0.5, 8.5), "d": (11.5, 8.5), "e": (6.0, 4.5), "f": (6.0, 0.5)}
OFF = {"a": 0.0, "b": -6.0, "c": 4.0, "d": 0.0, "e": -3.0, "f": 2.0}
STRENGTH = {"keys": -50.0, "bag": -68.0, "phone": -59.0, "robot": -56.0}
ROOMS = {n: {"type": "poly", "floor_id": "main", "points_m": [[x, y], [x + 6, y], [x + 6, y + 4.5], [x, y + 4.5]]}
         for n, (x, y) in {"Kitchen": (0, 0), "Hall": (6, 0), "Office": (0, 4.5), "Bedroom": (6, 4.5)}.items()}


def _pt(i, who, x, y, rng, label=None, n=2.2, **kw):
    reads = []
    for s, (rx, ry) in RX.items():
        d = math.sqrt((x - rx) ** 2 + (y - ry) ** 2 + 1.0)
        v = STRENGTH.get(who, -59.0) + OFF[s] - 10 * n * math.log10(d) + rng.gauss(0, 1.2)
        if v > -93:
            reads.append({"source": s, "name": s, "mean_rssi": round(v, 1), "rssi_samples": [v] * 3, "sample_count": 3})
    return {"id": f"{who}{i}", "device_id": who, "label": label or who, "x_m": x, "y_m": y, "floor_id": "main", "room": "",
            "weight": 1.0, "collected_at": f"2026-11-{1 + i % 28:02d}T00:00:00+00:00", "scanner_readings": reads, **kw}


# ── a portable beacon's stay ─────────────────────────────────────────────────

def test_fifty_copies_of_one_stay_are_one_look_at_the_place():
    rng = random.Random(1)
    copies = [_pt(i, "keys", 2.0, 2.0, rng, label="[auto] keys") for i in range(50)]
    (v,) = rm.visits(copies)
    assert len(v["ids"]) == 50 and v["w"] == 1.0 and v["auto"] and not v["robot"]
    # Carried on and set down again: another stay, and the first stays true of its place.
    assert len(rm.visits(copies + [_pt(60, "keys", 8.0, 6.0, rng)])) == 2
    # A beacon heard there only once by a receiver at the edge of its range: not part of the stay.
    copies[0]["scanner_readings"].append({"source": "far", "mean_rssi": -99.0})
    assert "far" not in rm.visits(copies)[0]["rx"]
    # A room walk's points are not where they were heard: never a stay.
    assert rm.visits([{**copies[0], "source": room_walk.SOURCE}]) == []


def test_a_stay_keeps_its_id_as_its_copies_come_and_go_and_weighs_as_it_should():
    rng = random.Random(1)
    copies = [_pt(i, "keys", 2.0, 2.0, rng, label="[auto] keys") for i in range(6)]
    a, b = rm.merged(copies)[0], rm.merged(copies[2:] + [_pt(90, "keys", 2.0, 2.0, rng, label="[auto] keys")])[0]
    assert a["id"] == b["id"] and a["id"].startswith("stay_") and len(a["ids"]) == 6 and a["weight"] == 1.0
    one = rm.merged([copies[0]])[0]
    assert one["id"] == copies[0]["id"] and one["ids"] == [copies[0]["id"]]
    # The robot's passes over one spot share its weight: together they weigh it.
    passes = [{**p, "weight": 0.25} for p in (_pt(i, "robot", 4.0, 4.0, rng, label="[robot] rr_1 x") for i in range(2))]
    assert rm.merged(passes)[0]["weight"] == 0.5 and rm.visits(passes)[0]["w"] == 0.5
