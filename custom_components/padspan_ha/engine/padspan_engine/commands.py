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

A handler here is the body of the legacy handler. It takes the engine and the
command's fields, and it returns what the legacy handler sent as its result.
Where the legacy handler sent an error, the handler raises `CommandError`
with the legacy code and the legacy sentence.

    @command("padspan_ha/lost_and_found_forget")
    async def lost_and_found_forget(engine, data): ...

The engine does not check the access rule: it does not know the user. It
does not validate the fields against the legacy schema either. A handler
reads each field that it needs, and a field of a wrong kind fails the command
with a reply, never the engine.
"""
from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable

from .const import DATA_LOST_AND_FOUND, DOMAIN
from .context import Engine
from .contract import messages

_LOGGER = logging.getLogger(__name__)
PREFIX = "padspan_ha/"
UNKNOWN = "unknown_command"
FAILED = "failed"
NOT_READY = "not_ready"
INVALID = "invalid_format"          # Home Assistant's code for a command whose fields do not fit its schema

Handler = Callable[[Engine, dict[str, Any]], Awaitable[Any]]
COMMANDS: dict[str, Handler] = {}


class CommandError(Exception):
    """A command that the engine refuses, with the code and the sentence that the legacy handler sent.

    A refusal with a value in its sentence takes the fields of `const.refusal`, as the legacy handler gave them to
    Home Assistant's `send_error`:

        raise CommandError("not_found", **refusal("{room} is not a room on the map.", room=name))

    The reply then holds the template and the values beside the English sentence (contract/messages.py, Reply)."""

    def __init__(self, code: str, message: str, *, translation_key: str = "", translation_domain: str = "",
                 translation_placeholders: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.translation_key = translation_key
        # The domain is the integration's own in each refusal, and the bridge adds it. The argument stands here so
        # that a handler can pass the whole result of `const.refusal`.
        self.translation_placeholders = dict(translation_placeholders or {})


def command(name: str) -> Callable[[Handler], Handler]:
    """Registers a handler under its command's name."""
    if not name.startswith(PREFIX):
        raise ValueError(f"a command's name starts with {PREFIX}: {name}")

    def _register(handler: Handler) -> Handler:
        if name in COMMANDS:
            raise ValueError(f"two handlers for the command {name}")
        COMMANDS[name] = handler
        return handler

    return _register


def field_of(data: dict[str, Any], name: str, kind: type | tuple[type, ...] = str) -> Any:
    """A field that the command needs, of the kind that it needs. The bridge validates the fields first, so a fault
    here is a fault of the bridge, and the reply says which field it is."""
    value = data.get(name)
    if isinstance(value, bool) and kind is not bool or not isinstance(value, kind):
        raise CommandError(INVALID, f"the command needs the field {name}")
    return value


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


# Each module of handlers registers its commands at its import. The import stands at the end of this module, because
# each such module imports `command`, `CommandError` and `field_of` from here, and those names exist only from here on.
from . import (  # noqa: E402, F401
    setup_checks,
    snapshot_builder,
    ws_adaptive,
    ws_calibration,
    ws_capture,
    ws_devices,
    ws_diagnostics,
    ws_guests,
    ws_model,
    ws_objects,
    ws_radios,
    ws_solver,
    ws_tx_strength,
)
