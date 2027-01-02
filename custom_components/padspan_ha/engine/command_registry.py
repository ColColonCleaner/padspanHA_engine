# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The registry of the engine's commands, and the run of one command (CONVERSION_PLAN.md, section 6).

The part of the engine that owns a state registers the handlers that read or
change it:

    commands = CommandRegistry()
    commands.register("padspan_ha/room_rename", rooms.rename)

A handler takes the command's fields and gives the result. It raises
`CommandError` for a command that it refuses. The bridge checks the access
rule and validates the fields before the command reaches the engine. A handler
still reads each field with `field_of`, so a fault in the bridge gives a reply
and never a wrong write.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from .contract import messages

_LOGGER = logging.getLogger(__name__)
PREFIX = "padspan_ha/"
UNKNOWN = "unknown_command"
FAILED = "failed"
INVALID = "invalid_format"  # Home Assistant's code for a command whose fields do not fit its schema

Handler = Callable[[dict[str, Any]], Awaitable[Any]]


class CommandError(Exception):
    """A command that the engine refuses, with its code and its sentence in English.

    `translation_key` names the sentence in the client's catalogs, and `translation_placeholders` holds the values
    in the sentence, such as a room's name. The reply carries both beside the English sentence, so a client says it
    in its own language (contract/messages.py, Reply)."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        translation_key: str = "",
        translation_placeholders: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.translation_key = translation_key
        self.translation_placeholders = dict(translation_placeholders or {})


class CommandRegistry:
    """The commands that one engine serves, each one with its handler."""

    def __init__(self) -> None:
        self._handlers: dict[str, Handler] = {}

    def register(self, name: str, handler: Handler) -> None:
        """Puts a handler under its command's name. One name takes one handler."""
        if not name.startswith(PREFIX):
            raise ValueError(f"a command's name starts with {PREFIX}: {name}")
        if name in self._handlers:
            raise ValueError(f"two handlers for the command {name}")
        self._handlers[name] = handler

    def __contains__(self, name: str) -> bool:
        return name in self._handlers

    async def run(self, name: str, data: dict[str, Any]) -> messages.Reply:
        """Runs one command and gives its reply. A handler that raises costs the engine nothing: the reply says that
        the command failed, and the log holds the error."""
        handler = self._handlers.get(name)
        if handler is None:
            return messages.Reply(ok=False, error=f"the engine has no command {name}", code=UNKNOWN)
        try:
            result = await handler(dict(data))
        except CommandError as err:
            return messages.Reply(
                ok=False,
                error=str(err),
                code=err.code,
                translation_key=err.translation_key,
                translation_placeholders=err.translation_placeholders,
            )
        except Exception as err:  # one command that fails must not stop the engine
            _LOGGER.exception("The command %s failed", name)
            return messages.Reply(ok=False, error=f"{type(err).__name__}: {err}", code=FAILED)
        return messages.Reply(ok=True, result=result)


def field_of(data: dict[str, Any], name: str, kind: type | tuple[type, ...] = str) -> Any:
    """A field that the command needs, of the kind that it needs. A bool is not a number here, although Python treats it
    as an int. The reply for a missing field or a field of another kind says which field it is."""
    value = data.get(name)
    if (isinstance(value, bool) and kind is not bool) or not isinstance(value, kind):
        raise CommandError(INVALID, f"the command needs the field {name}")
    return value
