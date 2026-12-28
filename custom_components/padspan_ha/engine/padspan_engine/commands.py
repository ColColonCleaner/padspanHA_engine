# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's commands (CONVERSION_PLAN.md, section 6).

A command keeps its legacy name, `padspan_ha/<thing>_<verb>`. The table
`tools/conversion/tables/commands.json` gives each command its side. The
bridge registers each command with Home Assistant, checks the access rule
with the Home Assistant user, and validates the command's fields. A command
of the engine's side then comes to the engine as a COMMAND frame, and the
engine's reply goes back as a REPLY frame.

A handler is the body of the legacy handler. It takes the engine and the
command's fields, and it returns what the legacy handler sent as its result.
Where the legacy handler sent an error, the handler raises `CommandError`
with the legacy code and the legacy sentence.

    @command("padspan_ha/lost_and_found_forget")
    async def lost_and_found_forget(engine, data): ...

The engine does not check the access rule: it does not know the user. It
does not validate the fields against the legacy schema either. A handler
reads each field that it needs, and a field of a wrong kind fails the command
with a reply, never the engine.

`command_registry.py` holds the registry and the three names that a handler
needs. This module imports each module of handlers, so `COMMANDS` is whole
after its import, and it runs a command. Each name of the registry is also a
name of this module, for the engine's process and for the tests.
"""
from __future__ import annotations

import logging
from typing import Any

# Each module of handlers registers its commands at its import. No such module imports this one: each takes
# `command`, `CommandError` and `field_of` from command_registry.py, so the order of the imports decides nothing.
from . import (  # noqa: F401
    area_rename,
    house3d_models,
    house3d_people,
    plan_carry,
    scan_correct,
    setup_checks,
    snapshot_builder,
    ws_adaptive,
    ws_bright_import,
    ws_calibration,
    ws_capture,
    ws_devices,
    ws_diagnostics,
    ws_fabric,
    ws_floorplan_import,
    ws_forensics,
    ws_guests,
    ws_house3d,
    ws_house3d_import,
    ws_house3d_stairs,
    ws_maps,
    ws_model,
    ws_objects,
    ws_occupancy,
    ws_radios,
    ws_settings,
    ws_solver,
    ws_subzones,
    ws_traceback,
    ws_tx_strength,
)
from .command_registry import COMMANDS, INVALID, PREFIX, CommandError, Handler, command, field_of  # noqa: F401
from .const import DATA_LOST_AND_FOUND, DOMAIN
from .context import Engine
from .contract import messages

_LOGGER = logging.getLogger(__name__)
UNKNOWN = "unknown_command"
FAILED = "failed"
NOT_READY = "not_ready"
# Each served command that changes nothing: a command with the class `read` in the commands tables
# (tools/conversion/tables/commands.json and commands-added.json). After each other command that ran, the process
# makes the state of each open prepared topic again (process.py). A test holds this list to the tables.
READS: frozenset[str] = frozenset(PREFIX + name for name in (
    "adaptive_fingerprints_get", "adaptive_status_get", "adverts_held", "auto_diagnostics", "bright_import_status",
    "calibration_beacon_profiles", "calibration_health_check", "calibration_points", "calibration_room_walk_preview",
    "capture_get", "capture_replay", "device_how_known", "device_registry_list", "fabric_truth_candidates",
    "forensics_query", "forensics_stats", "house3d_import_preview", "house3d_models", "house3d_stairs_plans", "insights_get",
    "location_health", "maps_fit_suggest", "maps_image_urls", "object_label_list", "object_names", "objects_held", "plan_carry_list", "positioning_diag",
    "propagation_health", "quiet_errors", "radio_audit", "rooms_overlap", "scan_correct_preview", "subzones_list", "system_critics",
    "traceback_get", "traceback_objects", "tx_strength_from_pin", "tx_strength_get"))


async def run(engine: Engine, name: str, data: dict[str, Any]) -> messages.Reply:
    """Runs one command and gives its reply. A handler that raises costs the engine nothing: the reply says that
    the command failed, and the log holds the error."""
    handler = COMMANDS.get(name)
    if handler is None:
        return messages.Reply(ok=False, error=f"the engine has no command {name}", code=UNKNOWN)
    try:
        result = await handler(engine, dict(data))
    except CommandError as err:
        return messages.Reply(ok=False, error=str(err), code=err.code, translation_key=err.translation_key,
                              translation_placeholders=err.translation_placeholders)
    except Exception as err:  # noqa: BLE001 - one command that fails must not stop the engine
        _LOGGER.exception("The command %s failed", name)
        return messages.Reply(ok=False, error=f"{type(err).__name__}: {err}", code=FAILED)
    return messages.Reply(ok=True, result=result)


@command("padspan_ha/lost_and_found_forget")
async def lost_and_found_forget(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Removes one device's last confirmed room. It is the only way such a record goes."""
    store = engine.data.get(DOMAIN, {}).get(DATA_LOST_AND_FOUND)
    key = field_of(data, "key")
    if store:
        await store.forget(key)
    return {"ok": True}
