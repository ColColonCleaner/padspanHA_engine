# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard P7: the import preview (ws_house3d_import.house3d_import_preview).

Plan: docs/IDEA_ATLAS_3D_HOUSE.md ("P7 Import"; "Done when": a real .sh3d
imports, declining the preview writes nothing). Held here:
- refused while off and below Pro (as if off), and nothing touched;
- the light-placement gate: any user at the tier, no admin (the room import
  keeps its own admin gate);
- the room import's upload mechanism and limits (base64, 10 MB, its parse
  errors);
- the preview WRITES NOTHING, reads nothing but the upload: every store's
  bytes and the live map are unchanged, and the 3D file is not even loaded;
- words → PadSpan kinds, anything unmatched a box of its size; doors and
  windows by their words, else by their shape;
- the candidates are the 3D file's own shapes (contracts §2, the P1 added
  openings), and the openings pass the server's own check once given a floor.

The cases of the command's gates, its upload and that it writes nothing are in tests/engine/test_ws_house3d_import.py
and tests/engine/test_house3d_import_rules.py, and the cases of the candidates are in
tests/engine/test_house3d_import_commands.py. This file keeps the access rule, the schema and the registration.
"""

from __future__ import annotations

import base64
import inspect
from pathlib import Path

from custom_components.padspan_ha import ws_floorplan_import as WFI
from custom_components.padspan_ha import ws_house3d as W3
from custom_components.padspan_ha import ws_house3d_import as WI
from tests.test_house3d_edit import _on, disk  # noqa: F401  (disk: the on-disk store fixture)
from tests.test_house3d_store import _run
from tests.engine.test_sh3d_furniture import _FURNISHED, _ROOMS, _home, _make_sh3d

_CC = Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha"


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


_FILE = _b64(_make_sh3d(_home(_ROOMS + _FURNISHED)))


def _preview(h, conn, b64: str = _FILE):
    _run(WI.ws_house3d_import_preview(h, conn, {"id": 9, "type": "padspan_ha/house3d_import_preview",
                                                "sh3d_base64": b64}))
    if conn.send_error.called:
        return {"error": conn.send_error.call_args[0][1], "message": conn.send_error.call_args.kwargs.get("message") or conn.send_error.call_args[0][2]}
    return conn.send_result.call_args[0][1]


def _decorators(fn) -> str:
    src = inspect.getsource(inspect.getmodule(fn))
    at = src.index(f"async def {fn.__name__}(")
    return src[src.rindex("@websocket_api.websocket_command(", 0, at):at]


# ═══ refused, and nothing touched ════════════════════════════════════════════

def test_the_light_placement_gate_any_user_no_admin(disk, tmp_path):
    """Making furniture is the light-placement gate inside the Pro-only
    feature (the plan's choice 2), so a non-admin user at Pro previews. The
    room import keeps its own admin gate."""
    assert "require_admin" not in _decorators(WI.ws_house3d_import_preview)
    assert "require_admin" not in _decorators(W3.ws_house3d_edit)
    assert "require_admin" in _decorators(WFI.ws_floorplan_import_sh3d)
    h, conn = _on(tmp_path, admin=False)
    out = _preview(h, conn)
    assert len(out["pieces"]) == 5 and len(out["openings"]) == 2


def test_registered_with_its_schema_beside_the_3d_house_commands():
    assert WI.WS_COMMANDS == (WI.ws_house3d_import_preview,)
    # format: "roomplan" reads a RoomPlan scan instead (0.38.184), only with RoomPlan import on.
    assert {str(k) for k in WI.ws_house3d_import_preview.ws_schema} == {"type", "sh3d_base64", "format"}
    assert WI.ws_house3d_import_preview.ws_schema["type"] == "padspan_ha/house3d_import_preview"
    ws = (_CC / "websocket.py").read_text(encoding="utf-8")
    at = ws.index("from .ws_house3d import WS_COMMANDS as _house3d_commands")
    mine = ws.index("from .ws_house3d_import import WS_COMMANDS as _house3d_import_commands")
    assert at < mine and "for _cmd in _house3d_import_commands:\n        websocket_api.async_register_command(hass, _cmd)" in ws
