# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Sweet Home 3D furniture libraries for Live Aboard (Projects T0389 A225): the bridge's part.

The model libraries are the engine's data, so the engine's file of the same name (engine/padspan_engine/house3d_models.py)
holds each rule of a library: what an archive may hold, its limits, the write and the catalog. This file keeps what is
Home Assistant's. The action padspan_ha.models_import keeps its schema and its access rule here, and it sends the import
to the engine with the command `padspan_ha/house3d_models_import`, which only the bridge sends. The websocket command
`padspan_ha/house3d_models` forwards to the engine. The bridge also serves the models folder at MODELS_URL.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from .const import DOMAIN
from .engine_forward import forward, send
# The engine's part of this module (the engine package's house3d_models.py). Each name stays importable from here,
# for the bridge's other files.
from .engine.padspan_engine.house3d_models import (  # noqa: F401
    IMPORT,
    MODELS_URL,
    models_dir,
    models_for,
)

MODELS_IMPORT_FIELDS = {
    vol.Required("file"): vol.All(vol.Coerce(str), vol.Length(min=1)),
    vol.Optional("library"): vol.All(vol.Coerce(str), vol.Length(min=1, max=64)),
    vol.Optional("dry_run", default=True): bool,
}


def register_services(hass: Any) -> None:
    """padspan_ha.models_import, admin only, with a response. A dry run is the default."""
    from homeassistant.exceptions import HomeAssistantError  # noqa: PLC0415

    from .ws_capture import _require_admin  # noqa: PLC0415

    async def _import(call) -> dict[str, Any]:
        await _require_admin(hass, call)
        data = {key: call.data[key] for key in ("file", "library", "dry_run") if key in call.data}
        # The engine runs the import and gives its report. Phase 3 writes the body of send, which gives the engine's
        # reply (contract/messages.py, Reply).
        reply = await send(hass, IMPORT, data)
        if not reply.ok:
            raise HomeAssistantError(reply.error)
        return reply.result

    try:
        from homeassistant.core import SupportsResponse  # noqa: PLC0415
        kw: dict[str, Any] = {"supports_response": SupportsResponse.OPTIONAL}
    except ImportError:
        kw = {}
    hass.services.async_register(DOMAIN, "models_import", _import, schema=vol.Schema(MODELS_IMPORT_FIELDS), **kw)


async def async_serve(hass: Any) -> None:
    """Serve the models folder at MODELS_URL, made first when it is missing."""
    from .panel import _register_static  # noqa: PLC0415

    folder = models_dir(hass.config.config_dir)
    await hass.async_add_executor_job(lambda: folder.mkdir(parents=True, exist_ok=True))
    await _register_static(hass, folder, url=MODELS_URL)


def _ws_commands() -> tuple:
    from homeassistant.components import websocket_api  # noqa: PLC0415

    @websocket_api.websocket_command({"type": "padspan_ha/house3d_models"})
    @websocket_api.async_response
    async def ws_house3d_models(hass, connection, msg) -> None:
        """Each imported library's catalog, and the URL its files are served at."""
        await forward(hass, connection, msg)

    return (ws_house3d_models,)
