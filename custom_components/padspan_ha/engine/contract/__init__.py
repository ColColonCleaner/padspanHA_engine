# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The contract: each message between the bridge and the engine, and between the client and the bridge.

Every module here imports the standard library only, so the bridge can import
it as a subpackage and the engine as `padspan_engine.contract`. A message
crosses the process boundary as encoded bytes, never as a pickle.

CONTRACT_VERSION changes when a message changes in a way that an older reader
cannot take: a removed field, or a field with a new meaning. A new field with
a default is not such a change.
"""

from __future__ import annotations

CONTRACT_VERSION = 1
