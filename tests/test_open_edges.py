# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Open edges: rooms with no wall between them (a loft, one big open space).

An open edge, or no barrier at all, already lets signal through: the solver
and the coverage map add up the attenuation of the barriers a ray crosses
and nothing else. What was missing was the tool, and one rule:

  store   _norm_barrier: an open wall saved from now on is 0 dB. One stored
          at 6 dB by an old path stays until it is saved again (the owner,
          2026-11-02: no heal at startup); the railing stamp doesn't save it.
          A rewritten barrier keeps its place in the list (the first barrier
          wins an overlap in the 3D house).
  stamp   async_stamp_barrier_rails: only the rail key, on the stored record
  tool    Mapping → Edit → Signal walls: "Open edge: tap a room edge" writes
          an Open (0 dB) barrier along the stretch shared with the room next
          door, or the whole edge with no neighbour, rail "none"; a shared edge
          is marked once; a signal wall there is replaced only on a confirm;
          "Open all edges" does a room and "Remove open edges" takes it back
          (tests/js/open_edges.mjs)
  help    the barrier help and the Live Aboard editor say so, in four languages

The two commands of the tool, fabric_rf_barrier_rails_stamp and fabric_open_edges_apply, are the engine's now (the
engine package's ws_fabric.py). Their two cases are in tests/engine/test_ws_fabric_walls.py.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from custom_components.padspan_ha import telemetry as T

ROOT = Path(__file__).resolve().parents[1]
WWW = ROOT / "custom_components" / "padspan_ha" / "www" / "padspan-ha"


def test_the_tool_s_counts_are_a_closed_family_with_plain_names():
    ib = (WWW / "views" / "installbase.js").read_text(encoding="utf-8")
    for k in T.OPEN_EDGE_ACTIONS:
        assert T.event_allowed(f"open_edge:{k}")
        assert re.search(rf'\b{k}: "Open edges: ', ib), k
    assert T.event_allowed("rail_stamped:glass") and T.event_allowed("rail_stamped:none")
    assert 'if (a === "rail_stamped")' in ib
    assert not T.event_allowed("open_edge:Kitchen") and not T.event_allowed("rail_stamped:auto")


def test_the_tool_s_numbers_are_the_3d_house_s():
    geom = (WWW / "views" / "wall_geom.js").read_text(encoding="utf-8")
    house = (WWW / "views" / "live_aboard_house.js").read_text(encoding="utf-8")
    num = lambda text, pat: float(re.search(pat, text).group(1))  # noqa: E731
    assert num(geom, r"const SHARE_M = ([\d.]+)") == num(house, r"const SHARE_TOL = ([\d.]+)")
    assert num(geom, r"const STUB_M = ([\d.]+)") == num(house, r"const STUB_M = ([\d.]+)")
    wall = num(house, r"export const EXT_T = ([\d.]+)") / 2 + num(house, r"const BAR_TOL = ([\d.]+)")
    assert num(geom, r"const WALL_M = ([\d.]+)") == pytest.approx(wall)
    for deg in (r"SHARE_COS = Math\.cos\((\d+) \* Math\.PI", r"BAR_COS = Math\.cos\((\d+) \* Math\.PI"):
        assert re.search(deg, house), deg
    assert num(geom, r"const SHARE_COS = Math\.cos\((\d+) \*") == num(house, r"SHARE_COS = Math\.cos\((\d+) \*")
    assert num(geom, r"const ALONG_COS = Math\.cos\((\d+) \*") == num(house, r"BAR_COS = Math\.cos\((\d+) \*")


def _bar(**kw):
    return {"name": "Open edge — Loft", "floor_id": "upper", "points_m": [[0, 0], [4, 0]], **kw}


@pytest.fixture(scope="module")
def got() -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    r = subprocess.run([node, str(ROOT / "tests" / "js" / "open_edges.mjs"), str(ROOT).replace("\\", "/")],
                       capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("prefix", ["render:", "tools:", "stage:", "tap:", "all:", "stretch:", "wall:", "busy:", "remove:",
                                    "labels:", "corners:", "refusal:", "rail:", "geom:"])
def test_the_tool_writes_the_edge_itself_once(got, prefix) -> None:
    mine = {k: v for k, v in got.items() if k.startswith(prefix)}
    assert mine, (prefix, sorted(got))
    bad = {k: v for k, v in mine.items() if not v["ok"]}
    assert not bad, json.dumps(bad, indent=2, ensure_ascii=False)


def test_the_help_says_an_open_edge_already_lets_signal_through() -> None:
    line = "An open edge, or no wall drawn at all, already lets signal through for positioning and coverage"
    assert line in (WWW / "help_content.js").read_text(encoding="utf-8")
    assert line in (WWW / "views" / "maps.js").read_text(encoding="utf-8")
    hint = "No wall between two rooms? Mark that edge open in Mapping → Edit → Signal walls"
    assert hint in (WWW / "help_content.js").read_text(encoding="utf-8")
    assert hint in (WWW / "views" / "live_aboard_edit.js").read_text(encoding="utf-8")
    for lang in ("de", "fr", "nl"):
        keys = json.loads((WWW / "i18n" / lang / "help.json").read_text(encoding="utf-8"))
        assert any(line in k for k in keys), lang
        assert any(hint in k for k in keys), lang
