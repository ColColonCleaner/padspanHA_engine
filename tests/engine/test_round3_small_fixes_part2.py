# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Round 3 small fixes (2026-10-12): Traceback distance, Forensics count and
search race, scene rules, dump_devices, deleting a PadSpan device."""

from __future__ import annotations

from padspan_engine import commands
from padspan_engine.const import DATA_FORENSICS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.forensics_store import ForensicsStore
from padspan_engine.storage import db, stored


async def test_forensics_search_iterates_a_copy(tmp_path) -> None:
    """The query ran in the executor over the live dict the 60 s tick adds
    to and deletes from: "changed size during iteration", Search failed.

    A read of the first entry's sessions adds an address to the recorder, as a tick does in the middle of a query.
    The query still answers with each address that the recorder held at its start."""
    class _Ticks(dict):
        """An entry of the recorder. The first read of its sessions adds one more address, and a later read adds none."""

        def get(self, key, default=None):
            if key == "sessions":
                recorder.addrs.setdefault("02:00:00:5A:5A:03", {"sessions": [[1, 5, -70, ["hall"]]], "name": ""})
            return super().get(key, default)

    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    try:
        engine = Engine(database=connection, data_dir=tmp_path / "data")
        recorder = ForensicsStore(engine)
        recorder.addrs = {"02:00:00:5A:5A:01": _Ticks(sessions=[[1, 5, -60, ["den"]]], name=""),
                          "02:00:00:5A:5A:02": {"sessions": [[2, 4, -65, ["den"]]], "name": ""}}
        engine.data[DOMAIN] = {DATA_FORENSICS: recorder}
        reply = await commands.run(engine, "padspan_ha/forensics_query", {"from_ts": 0, "to_ts": 10})
        assert reply.ok, (reply.code, reply.error)
        assert [r["address"] for r in reply.result["recorded"]] == ["02:00:00:5A:5A:01", "02:00:00:5A:5A:02"]
        assert len(recorder.addrs) == 3, "the recorder changed during the query"
    finally:
        stored.Store.waiting.clear()
        connection.close()
