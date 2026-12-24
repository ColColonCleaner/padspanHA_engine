# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard P2, Furnish: furniture in the 3D file (house3d_edit's pieces).

Plan: docs/IDEA_ATLAS_3D_HOUSE.md on the live-aboard branch ("Data", "Undoing
it", P2's "Done when"). 2026-10-04: "unable to place furniture on the
level I want, add a drop raise feature to move between floors and height in
room". A piece is saved with the rest of the editor's draft, in one write, or
not at all. Held here:
- refused while off and below Pro, the light-placement gate (any user);
- checked on the way in (contracts §2): the id, the recipe, the floor, x/y,
  z (its height in the room) and rotation, the device link, a cap of 1000;
- tolerant: an unknown kind, param or key is kept, and a floor since deleted;
- "Remove all furniture": admin, a backup first, the other sections kept;
- registration: a backup carries the furniture, a restore of an older backup
  with no furniture keeps it, a factory reset empties it, store version 1,
  and saving furniture changes no other file's bytes.
"""

from __future__ import annotations

import copy
import datetime as dt
import math

import pytest

from padspan_engine import clock
from padspan_engine import house3d_store as H

_SOFA = {"id": "fur_1a2b3c4d", "recipe": {"kind": "sofa", "params": {"seats": 3, "arms": "slim", "legs": "tapered"},
                                          "colors": ["#5b6b7a", "#c8b89a"],
                                          "width_m": 2.2, "depth_m": 0.9, "height_m": 0.8},
         "origin": "build", "label": "", "library_id": None, "submission_id": None,
         "floor_id": "main", "x_m": 3.412, "y_m": 1.25, "z_m": 0.0, "rotation": 90.0,
         "entity_id": None, "entity_reg_id": None}
_STAMP = "2026-01-15T12:00:00+00:00"          # the tests' utcnow (conftest)


@pytest.fixture(autouse=True)
def _fixed_clock(monkeypatch):
    """The legacy suite's conftest gave Home Assistant's utcnow this time. The engine's store reads clock.utcnow."""
    monkeypatch.setattr(clock, "utcnow", lambda: dt.datetime(2026, 1, 15, 12, 0, 0, tzinfo=dt.timezone.utc))


def _sofa(**kw) -> dict:
    p = copy.deepcopy(_SOFA)
    p.update(kw)
    return p


def _recipe(**kw) -> dict:
    return _sofa(recipe={**_SOFA["recipe"], **kw})


def _pieces(*ps: dict) -> dict:
    return {"pieces": {p["id"]: p for p in ps}}


# ═══ checked on the way in ════════════════════════════════════════════════════

_BAD = {
    "an id that is not fur_ + 8 hex": {"pieces": {"fur_1": _sofa(id="fur_1")}},
    "an id in capitals": {"pieces": {"fur_1A2B3C4D": _sofa(id="fur_1A2B3C4D")}},
    "an id with a newline after it": {"pieces": {"fur_1a2b3c4d\n": _sofa(id="fur_1a2b3c4d\n")}},
    "an id of another kind": {"pieces": {"win_1a2b3c4d": _sofa(id="win_1a2b3c4d")}},
    "an id that is not its key": {"pieces": {"fur_1a2b3c4d": _sofa(id="fur_00000000")}},
    "a piece that is a list": {"pieces": {"fur_1a2b3c4d": [1, 2]}},
    "no recipe": {"pieces": {"fur_1a2b3c4d": {k: v for k, v in _SOFA.items() if k != "recipe"}}},
    "a recipe that is text": _pieces(_sofa(recipe="sofa")),
    "no kind": _pieces(_sofa(recipe={k: v for k, v in _SOFA["recipe"].items() if k != "kind"})),
    "an empty kind": _pieces(_recipe(kind=" ")),
    "a kind of 41 characters": _pieces(_recipe(kind="k" * 41)),
    "a kind with a control character": _pieces(_recipe(kind="so\x00fa")),
    "params that are a list": _pieces(_recipe(params=[3])),
    "41 params": _pieces(_recipe(params={f"p{i}": 1 for i in range(41)})),
    "a param that is an object": _pieces(_recipe(params={"seats": {"n": 3}})),
    "a param that is a list": _pieces(_recipe(params={"seats": [3]})),
    "a param that is null": _pieces(_recipe(params={"seats": None})),
    "a param of 61 characters": _pieces(_recipe(params={"arms": "a" * 61})),
    "a param name of 41 characters": _pieces(_recipe(params={"p" * 41: 1})),
    "a param that is not a number": _pieces(_recipe(params={"seats": math.nan})),
    "a param too big for a float": _pieces(_recipe(params={"seats": 10 ** 400})),
    "colours that are text": _pieces(_recipe(colors="#5b6b7a")),
    "seven colours": _pieces(_recipe(colors=["#5b6b7a"] * 7)),
    "a colour by name": _pieces(_recipe(colors=["red"])),
    "a colour of five digits": _pieces(_recipe(colors=["#5b6b7"])),
    "a colour not hex": _pieces(_recipe(colors=["#gggggg"])),
    "a width under 1 mm": _pieces(_recipe(width_m=0.0009)),
    "a depth over 8 m": _pieces(_recipe(depth_m=8.01)),
    "no height": _pieces(_sofa(recipe={k: v for k, v in _SOFA["recipe"].items() if k != "height_m"})),
    "a size that is true": _pieces(_recipe(width_m=True)),
    "details that are a list": _pieces(_recipe(details=["seating"])),
    "an origin not on the list": _pieces(_sofa(origin="shop")),
    "a label of 61 characters": _pieces(_sofa(label="L" * 61)),
    "a label that is a number": _pieces(_sofa(label=7)),
    "no floor": {"pieces": {"fur_1a2b3c4d": {k: v for k, v in _SOFA.items() if k != "floor_id"}}},
    "an empty floor": _pieces(_sofa(floor_id="  ")),
    "a floor id of 65 characters": _pieces(_sofa(floor_id="f" * 65)),
    "no x": {"pieces": {"fur_1a2b3c4d": {k: v for k, v in _SOFA.items() if k != "x_m"}}},
    "an x past 10 km": _pieces(_sofa(x_m=10_000.5)),
    "a y that is infinite": _pieces(_sofa(y_m=math.inf)),
    "an x that is text": _pieces(_sofa(x_m="3.4")),
    "a height under the floor": _pieces(_sofa(z_m=-0.01)),
    "a height over 20 m": _pieces(_sofa(z_m=20.01)),
    "a rotation that is not a number": _pieces(_sofa(rotation=math.nan)),
    "an entity id in capitals": _pieces(_sofa(entity_id="Light.Lamp")),
    "an entity id with no domain": _pieces(_sofa(entity_id="lamp")),
    "an entity registry id with a space": _pieces(_sofa(entity_reg_id="a b")),
    "a library id that is a number": _pieces(_sofa(library_id=5)),
    "a piece of 9000 characters": _pieces(_sofa(notes="n" * 9000)),
}


def test_a_rug_keeps_its_real_thickness():
    """The least size is a millimetre, as the library's and the builders': a
    12 mm rug is kept 12 mm thick, never raised to 5 cm."""
    out = H.apply_edit(H.empty(), _pieces(_recipe(kind="rug", width_m=2.0, depth_m=1.4, height_m=0.012),
                                          _sofa(id="fur_00000001", recipe=_recipe(height_m=0.001)["recipe"])))
    assert out["pieces"]["fur_1a2b3c4d"]["recipe"]["height_m"] == 0.012
    assert out["pieces"]["fur_00000001"]["recipe"]["height_m"] == 0.001


def test_a_good_piece_is_tidied_and_stamped():
    out = H.apply_edit(H.empty(), _pieces(
        _sofa(rotation=-15, label="  Mum's\x07 old couch \n", x_m=3.41249, z_m=0.4,
              recipe={**_SOFA["recipe"], "colors": ["#5B6B7A"], "kind": " sofa "},
              entity_id="light.lounge_lamp", entity_reg_id="0123456789abcdef0123456789abcdef",
              updated_at="1999-01-01T00:00:00+00:00"),
        _sofa(id="fur_00000001", rotation=725.5), _sofa(id="fur_00000002", rotation=359.9999)))["pieces"]
    p = out["fur_1a2b3c4d"]
    assert p["rotation"] == 345.0 and out["fur_00000001"]["rotation"] == 5.5 and out["fur_00000002"]["rotation"] == 0.0
    assert p["label"] == "Mum's old couch", "control characters stripped, then trimmed"
    assert p["x_m"] == 3.412 and p["z_m"] == 0.4, "kept to the millimetre"
    assert p["recipe"]["colors"] == ["#5b6b7a"] and p["recipe"]["kind"] == "sofa"
    assert p["updated_at"] == _STAMP, "the server stamps it"
    assert p["entity_id"] == "light.lounge_lamp" and p["entity_reg_id"] == "0123456789abcdef0123456789abcdef"


def test_what_a_piece_leaves_out_takes_its_default():
    out = H.apply_edit(H.empty(), {"pieces": {"fur_1a2b3c4d": {
        "recipe": {"kind": "lamp", "width_m": 0.4, "depth_m": 0.4, "height_m": 1.6}, "floor_id": "main",
        "x_m": 1, "y_m": 2}}})["pieces"]["fur_1a2b3c4d"]
    assert out == {"id": "fur_1a2b3c4d", "recipe": {"kind": "lamp", "params": {}, "colors": [], "width_m": 0.4,
                                                    "depth_m": 0.4, "height_m": 1.6},
                   "label": "", "floor_id": "main", "origin": "build", "x_m": 1.0, "y_m": 2.0, "z_m": 0.0,
                   "rotation": 0.0, "updated_at": _STAMP, "library_id": None, "submission_id": None,
                   "entity_reg_id": None, "entity_id": None}


def test_an_unknown_kind_param_or_key_is_kept_and_a_deleted_floor_is_accepted():
    """Contracts §1: unknown kinds and params are kept (an unknown kind is
    drawn as a box); the library's details sheet rides along; a floor that no
    longer exists is accepted (the plan)."""
    p = _sofa(recipe={"kind": "hammock_chair", "params": {"sway": 0.2, "rope": "jute", "tassels": True},
                      "colors": ["#aa8844"], "width_m": 1.0, "depth_m": 1.0, "height_m": 2.0,
                      "details": {"category": "seating", "title": "Hanging chair"}, "material": "rope"},
              floor_id="a_floor_since_deleted", from_the_future={"k": 1})
    out = H.apply_edit(H.empty(), _pieces(p))["pieces"]["fur_1a2b3c4d"]
    assert out["recipe"]["kind"] == "hammock_chair" and out["recipe"]["params"] == p["recipe"]["params"]
    assert out["recipe"]["details"] == {"category": "seating", "title": "Hanging chair"}
    assert out["recipe"]["material"] == "rope" and out["from_the_future"] == {"k": 1}
    assert out["floor_id"] == "a_floor_since_deleted"


def test_at_most_1000_pieces():
    full = {**H.empty(), "pieces": {f"fur_{i:08x}": _sofa(id=f"fur_{i:08x}") for i in range(H.MAX_PIECES)}}
    with pytest.raises(H.EditError, match="at most"):
        H.apply_edit(full, _pieces(_sofa(id="fur_ffffffff")))
    moved = H.apply_edit(full, _pieces(_sofa(id="fur_00000000", x_m=9.0)))
    assert moved["pieces"]["fur_00000000"]["x_m"] == 9.0, "at the cap, moving one still saves"


def test_a_set_keeps_what_the_file_had_that_it_does_not_know_and_a_removal_takes_it_all():
    have = {**H.empty(), "pieces": {"fur_1a2b3c4d": {**_sofa(), "glow_profile": "warm"},
                                    "fur_00000001": {**_sofa(id="fur_00000001"), "note": "n"}}}
    out = H.apply_edit(have, {"pieces": {"fur_1a2b3c4d": _sofa(x_m=5.0), "fur_00000001": None}})["pieces"]
    assert out["fur_1a2b3c4d"]["x_m"] == 5.0 and out["fur_1a2b3c4d"]["glow_profile"] == "warm"
    assert "fur_00000001" not in out, "a removed piece goes whole"
