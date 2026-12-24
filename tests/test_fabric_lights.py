"""Light placements are fabric, in metres — not points on a photo.

A light's position used to live inside a map: {map_id, x, y} in that photo's
fraction space. Re-placing the photo moved the light, and a floor with no
floor plan could not have placed lights at all.

The seven cases that run the commands fabric_light_position_set and fabric_light_remove are in
tests/engine/test_ws_fabric_lights.py. The helpers `_fab`, `_mdl` and `_hass` stay here for the legacy files that
import them.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from custom_components.padspan_ha.const import DATA_MODEL, DOMAIN
from custom_components.padspan_ha.fabric_store import FabricStore
from custom_components.padspan_ha.migrations import _convert_lights
from custom_components.padspan_ha.model_store import ModelStore


def _fab() -> FabricStore:
    f = FabricStore.__new__(FabricStore)
    f.hass = MagicMock()
    f.store = AsyncMock()
    f.store.async_save = AsyncMock()
    f.data = {"floors": {}, "history": [], "scanner_positions_m": {},
              "beacon_positions_m": {}, "rf_barriers_m": [], "light_positions_m": {}}
    return f


def _mdl(transforms: dict | None = None) -> ModelStore:
    m = ModelStore.__new__(ModelStore)
    m.hass = MagicMock()
    m.store = AsyncMock()
    m.store.async_save = AsyncMock()
    m.data = {"map_transforms": transforms or {}}
    m.fabric = None
    return m


def _hass(mdl, *, pro: bool = True):
    """Light placement is PadSpan Pro editing; the tests here exercise the
    placement itself, so they carry a licence unless told not to."""
    from types import SimpleNamespace
    from custom_components.padspan_ha.const import DATA_SETTINGS
    h = MagicMock()
    settings = SimpleNamespace(data={"forensics_license_key": "PSPAN-TEST" if pro else ""})
    h.data = {DOMAIN: {DATA_MODEL: mdl, DATA_SETTINGS: settings}}
    return h


def test_the_panel_copies_every_key_the_model_payload_sends() -> None:
    """Superseded by tests/test_model_get_floor_payload.py::
    test_the_panel_keeps_every_key_model_get_sends.

    This used to check that every key `model_get` sends appeared BY NAME in
    `_getModel`'s whitelist. The whitelist dropped a key three separate times,
    so it was replaced with a spread of the whole response — which makes
    "named in the whitelist" the wrong property to assert. The structural
    guard checks the spread is still there and that no `res?.key` picking has
    crept back. One rule, one place; this stub is kept so a grep for the old
    name still lands somewhere that explains where it went.
    """
    from tests.test_model_get_floor_payload import test_the_panel_keeps_every_key_model_get_sends

    test_the_panel_keeps_every_key_model_get_sends()


def test_the_backend_shape_vocabulary_is_the_renderers() -> None:
    """The list this replaced (rect, pill, octagon, star, bulb…) was a
    vocabulary the frontend had never drawn; it would have turned every
    'bar' strip and 'pendant' into a circle on the way in. The backend
    accepts exactly what views/light_codes.js LIGHT_SHAPES offers."""
    import re
    from pathlib import Path
    from custom_components.padspan_ha.model_store import LIGHT_PIN_SHAPES
    js = (Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha"
          / "www" / "padspan-ha" / "views" / "light_codes.js").read_text(encoding="utf-8")
    block = js[js.index("export const LIGHT_SHAPES = ["):]
    block = block[:block.index("];")]
    front = re.findall(r'\["([a-z_]+)",', block)
    assert front, "could not read LIGHT_SHAPES from light_codes.js"
    assert set(front) == set(LIGHT_PIN_SHAPES), (sorted(front), sorted(LIGHT_PIN_SHAPES))


def test_the_backend_type_override_vocabulary_is_the_choosers() -> None:
    """Same discipline as the shapes: the Pro type-override chooser
    (LIGHT_TYPE_OVERRIDES in light_codes.js) and the backend whitelist
    (const.LIGHT_TYPE_OVERRIDE_KINDS) are two lists, and two lists drift —
    the shape chooser once gained 'line' while the whitelist didn't, and
    the save silently reverted to Auto. 'auto' is the chooser's word for
    'no override' and is never stored, so it is the one legitimate difference."""
    import re
    from pathlib import Path
    from custom_components.padspan_ha.const import LIGHT_TYPE_OVERRIDE_KINDS
    js = (Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha"
          / "www" / "padspan-ha" / "views" / "light_codes.js").read_text(encoding="utf-8")
    block = js[js.index("export const LIGHT_TYPE_OVERRIDES = ["):]
    block = block[:block.index("];")]
    front = set(re.findall(r'\["([a-z_]+)",', block))
    assert front, "could not read LIGHT_TYPE_OVERRIDES from light_codes.js"
    assert front - {"auto"} == set(LIGHT_TYPE_OVERRIDE_KINDS), (sorted(front), sorted(LIGHT_TYPE_OVERRIDE_KINDS))
    assert "auto" in front
