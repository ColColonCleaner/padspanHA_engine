# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's database: its two scripts, and the code that opens, writes, reads and migrates it (docs/05_SQLITE_RULES.md).

- `connection` opens each connection and sets its pragmas.
- `database_file` creates, checks and copies a database file.
- `migrations` brings a file to the schema version of this engine.
- `configuration_changes` records what each act changes, and `undo` undoes acts.
- `snapshots` creates and deletes the snapshots, and `restore` checks the file at the start and restores a snapshot.
- `database` holds the one writer, the readers and the open batch. All other engine code uses only this module.
"""
