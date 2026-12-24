"""model_get must ship every floor field the frontend sorts or edits by.

This repo has now shipped the same bug three times: a value exists in a store,
the UI has a control for it, and the websocket payload silently drops it, so
the control reads blank or the view sorts wrongly (light positions in f63e099,
the settings schema in issue #58).

For floors the fields are:
  level             the key _ordered_floors stacks by — the Floor Heights
                    table derives its "in use" elevations bottom-up, so a
                    view sorting without it lists them in the wrong order
  floor_to_floor_m  edited directly in that table
  base_elevation_m  the split-level / mezzanine override

The elevation fields come from the ModelStore and must overlay the HA floor
registry, which supplies id/name/level.

The rules on the source of the house model's read and of house_floors, whose body is the engine's
(ws_model.model_get, starter_house.house_floors), are in tests/engine/test_ws_model.py. This file keeps the two rules
that read the integration's own files: the setup's stamp of the start time, and the panel's copy of the model. Each
one reads its file as text, so it runs with no Home Assistant.
"""

from __future__ import annotations

import ast
import re

from tests import product_source


def _function_source(path, name: str) -> tuple[ast.AST, str]:
    """The node and the source text of one top-level function of a file."""
    text = path.read_text(encoding="utf-8")
    node = next(n for n in ast.parse(text).body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name)
    return node, ast.get_source_segment(text, node) or ""


def test_payload_declares_when_ha_started() -> None:
    """2026-09-14: "after a restart of HA, all motion sensors on the
    light map show active". Every restored motion entity's last_changed is
    the boot moment, so the renderer needs to know WHEN that was:
    async_setup stamps it once per process and model_get ships it as
    ha_started_at; the renderer treats a last_changed at or before it as no
    motion event. The bridge's part: async_setup stamps it. The rule that
    model_get ships it is in tests/engine/test_ws_model.py."""
    _node, setup_src = _function_source(product_source.INTEGRATION / "__init__.py", "async_setup")
    assert '.setdefault("started_at"' in setup_src and "utcnow()" in setup_src, (
        "async_setup no longer stamps the boot time the Lights map's restart gate reads"
    )


def test_the_panel_keeps_every_key_model_get_sends() -> None:
    """The panel's copy of the model must not be a whitelist.

    `panel.js _getModel` used to enumerate the keys it kept. It dropped one
    three separate times — origin forwarding, the migration marker, then
    `light_positions_m` and `floor_elevations` — and each time the symptom
    appeared somewhere unrelated (every correctly placed light rendering as
    unplaced). A whitelist there can only fail in one direction and only
    silently, so it is now a spread of the whole response over defaults.

    This asserts on the SHAPE, not on a key list: any key the backend's
    payload names must reach `state.model` without the panel
    having to know it exists. It parses both sides.

    The payload is the dict that the engine's model_get returns (engine/padspan_engine/ws_model.py), which the
    integration's handler sends as it is.
    """
    # Keys the backend actually emits: the top-level entries of the dict that model_get returns.
    node, _src = _function_source(product_source.ENGINE_PACKAGE / "ws_model.py", "model_get")
    returned = [n.value for n in ast.walk(node) if isinstance(n, ast.Return) and isinstance(n.value, ast.Dict)]
    assert len(returned) == 1, "could not find model_get's payload"
    backend_keys = {k.value for k in returned[0].keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}
    assert len(backend_keys) >= 8, backend_keys
    _handler, handler_src = _function_source(product_source.INTEGRATION / "websocket.py", "ws_model_get")
    assert 'connection.send_result(msg["id"], model_get(hass))' in handler_src, "the handler no longer sends model_get's dict as it is"

    panel = (product_source.INTEGRATION / "www" / "padspan-ha" / "panel.js").read_text(encoding="utf-8")
    g = panel[panel.index("async _getModel(){"):]
    g = g[:g.index("this.state._modelLoaded = true;")]

    # The structural property: the response is spread wholesale.
    assert re.search(r"this\.state\.model\s*=\s*\{\s*\.\.\.defaults\s*,\s*\.\.\.", g), (
        "_getModel is enumerating keys again instead of spreading the response — "
        "the next backend field will be silently dropped")
    # And no key the backend sends is being explicitly re-read off `res`
    # one at a time, which is how a whitelist creeps back in.
    picked = set(re.findall(r"res\?\.([a-z_]+)", g))
    assert not picked, f"_getModel picks keys by hand again: {sorted(picked)}"
