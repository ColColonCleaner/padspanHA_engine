# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The registry of the engine's commands, and what a handler needs to be one (CONVERSION_PLAN.md, section 6).

A module of handlers imports `command`, `CommandError` and `field_of` from here:

    @command("padspan_ha/lost_and_found_forget")
    async def lost_and_found_forget(engine, data): ...

This module imports no module of handlers, and no module that holds a handler imports `commands.py`. So the import
of one module of the engine never depends on which module a program imported first. `commands.py` imports each
module of handlers, and it runs a command.
"""
from __future__ import annotations

from typing import Any, Awaitable, Callable

from .context import Engine

PREFIX = "padspan_ha/"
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
