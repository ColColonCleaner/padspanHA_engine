# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard's Strip tool: where an LED strip or a string of lights really
goes, in the 3D file (house3d_edit's lights[<entity id>].run).

2026-10-05: "Need to build a tool for better height and area placement
for string lights ... a step farther for Sims." A run is a light's polyline
(2 to 64 points, x and y on its floor, h above it), which way it shines, a
loop or not, on a piece of furniture or not, and a string's swag and bulb
spacing. Held here:
- checked strictly on the way in: the points, their bounds, each stretch at
  least 5 cm, at most 100 m in all, the face, the piece's id, sag, spacing,
  loop and the stretches that are only wire (gaps);
- owned with the light's height and kind: the editor's entry is its whole, so
  leaving the run out removes it, and a newer key beside it is kept;
- an older PadSpan (0.38.99) owns only the height and the kind: its saves
  keep the run (the owned-keys merge), so nothing of a run is lost there;
- a piece removed (in the same save, or by "Remove all furniture") takes no
  strip with it: the run stays where it was, as plain points;
- a run on a piece that is not there is refused.
"""

from __future__ import annotations

import copy
import json
import math

import pytest

from custom_components.padspan_ha import house3d_store as H
from tests.test_house3d_edit import _edit, _file, _on, _seed, disk  # noqa: F401
from tests.test_house3d_pieces import _clear, _sofa
from tests.test_house3d_store import _capture_backups  # noqa: F401

_RUN = {"pts": [[1.0, 0.02, 1.4], [3.5, 0.02, 1.4], [3.5, 2.0, 1.4]], "face": "down", "loop": False}
_LOOP = {"pts": [[0.02, 0.02, 2.5], [5.98, 0.02, 2.5], [5.98, 4.98, 2.5], [0.02, 4.98, 2.5]], "face": "up", "loop": True,
         "gaps": [2]}
_STRING = {"pts": [[0.0, 0.0, 2.4], [4.0, 0.0, 2.4], [4.0, 3.0, 2.2]], "face": "room", "loop": False,
           "sag_m": 0.3, "spacing_m": 0.4}


def _set(entry: dict, base: dict | None = None) -> dict:
    return H.apply_edit(base or H.empty(), {"lights": {"light.a": entry}})


# ═══ checked on the way in ════════════════════════════════════════════════════

@pytest.mark.parametrize("run", [_RUN, _LOOP, _STRING, {**_RUN, "piece": "fur_1a2b3c4d"}])
def test_a_good_run_is_kept_as_sent(run):
    base = {**H.empty(), "pieces": {"fur_1a2b3c4d": _sofa()}}
    out = _set({"kind": "string" if "sag_m" in run else "undercab", "run": copy.deepcopy(run)}, base)
    assert out["lights"]["light.a"]["run"] == run


def test_a_bad_run_writes_nothing(disk, tmp_path):  # noqa: F811
    _seed(tmp_path, {**H.empty(), "lights": {"light.a": {"run": _RUN}}})
    before = _file(tmp_path).read_bytes()
    h, conn = _on(tmp_path)
    out = _edit(h, conn, lights={"light.a": {"run": {**_RUN, "face": "sideways"}}, "light.b": {"z_m": 1.0}})
    assert "error" in out and "face must be one of" in out["message"], out
    assert _file(tmp_path).read_bytes() == before


# ═══ an older PadSpan (0.38.99) ═══════════════════════════════════════════════
# 0.38.99's editor reads only z_m and kind of a light (live_aboard_draft.js
# ownedOf) and its server owns only those two (_LIGHT_OWNED): every key it does
# not own is kept by the owned-keys merge. So what it sends — a height, a kind,
# both, or null for "back to PadSpan's guess" — never touches a run. The
# entries below are exactly what 0.38.99's Heights tool sends.

def _light_entry_0_38_99(k: str, v: dict) -> dict:
    """0.38.99's own check of a light's entry, word for word."""
    if not v or set(v) - frozenset(("z_m", "kind")):
        raise H.EditError(f"{k}: a light has a height {{z_m}} and/or a kind {{kind}}")
    out = {}
    if "z_m" in v:
        out["z_m"] = H._num(v["z_m"], 0.0, H.HEIGHT_MAX_M, f"{k} z_m")
    if "kind" in v:
        if not isinstance(v["kind"], str) or not H._KIND.fullmatch(v["kind"]):
            raise H.EditError(f"{k}: kind must be a short word (a-z, 0-9 and _)")
        out["kind"] = v["kind"]
    return out


@pytest.fixture
def server_0_38_99(monkeypatch):
    """This server with 0.38.99's rules for a light: it owns z_m and kind only."""
    monkeypatch.setattr(H, "_LIGHT_OWNED", frozenset(("z_m", "kind")))
    monkeypatch.setattr(H, "_light_entry", _light_entry_0_38_99)


# ═══ on a piece of furniture ══════════════════════════════════════════════════

def test_piece_point_is_the_pieces_own_frame():
    p = _sofa(x_m=2.0, y_m=1.0, z_m=0.5, rotation=90.0)
    # across (cos, sin) = (0, 1) and to the front (-sin, cos) = (-1, 0) at 90°.
    assert H.piece_point(p, [1.0, 0.0, 0.2]) == [2.0, 2.0, 0.7]
    assert H.piece_point(p, [0.0, 0.5, 0.0]) == [1.5, 1.0, 0.5]
    assert H.piece_point(_sofa(x_m=0, y_m=0, z_m=0, rotation=0.0), [0.3, -0.2, 1.0]) == [0.3, -0.2, 1.0]


def test_a_piece_removed_in_the_same_save_leaves_its_run_where_it_was():
    sofa = _sofa(x_m=2.0, y_m=1.0, z_m=0.0, rotation=90.0)
    base = H.apply_edit({**H.empty(), "pieces": {sofa["id"]: sofa}},
                        {"lights": {"light.a": {"kind": "undercab", "run": {**_RUN, "piece": sofa["id"]}}}})
    out = H.apply_edit(base, {"pieces": {sofa["id"]: None}})
    run = out["lights"]["light.a"]["run"]
    assert "piece" not in run and run["face"] == "down" and run["loop"] is False
    assert run["pts"] == [H.piece_point(sofa, p) for p in _RUN["pts"]]
    assert out["lights"]["light.a"]["kind"] == "undercab"


def test_remove_all_furniture_leaves_the_runs_on_pieces_where_they_were(disk, tmp_path, monkeypatch):  # noqa: F811
    from custom_components.padspan_ha import ws_backup

    async def _bk(hass, note, keys):
        return "bk_1"

    monkeypatch.setattr(ws_backup, "_auto_backup", _bk)
    sofa = _sofa(x_m=3.0, y_m=2.0, z_m=0.4, rotation=180.0)
    data = {**H.empty(), "pieces": {sofa["id"]: sofa},
            "lights": {"light.a": {"kind": "tv", "run": {**_RUN, "piece": sofa["id"]}}, "light.b": {"run": _LOOP}}}
    _seed(tmp_path, data)
    h, _ = _on(tmp_path, admin=True)
    assert _clear(h, only="pieces") == {"cleared": True, "backup_id": "bk_1"}
    disk_now = json.loads(_file(tmp_path).read_text(encoding="utf-8"))["data"]
    assert disk_now["pieces"] == {}
    assert disk_now["lights"]["light.a"]["run"]["pts"] == [H.piece_point(sofa, p) for p in _RUN["pts"]]
    assert "piece" not in disk_now["lights"]["light.a"]["run"] and disk_now["lights"]["light.b"] == {"run": _LOOP}


def test_saved_through_house3d_edit_and_read_back(disk, tmp_path):  # noqa: F811
    h, conn = _on(tmp_path)
    out = _edit(h, conn, lights={"light.deck_string": {"kind": "string", "run": _STRING}})
    assert "error" not in out, out
    on_disk = json.loads(_file(tmp_path).read_text(encoding="utf-8"))["data"]
    assert on_disk["lights"]["light.deck_string"] == {"kind": "string", "run": _STRING}
