# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""What the device names review found (2026-11-02), held."""

from __future__ import annotations

import struct

import pytest

from padspan_engine import ble_enrichment as BE
from padspan_engine import device_tables as DT


# ── 3. A service owner isn't a maker ──────────────────────────────────────────

@pytest.fixture
def tables():
    DT.load_tables()


def test_location_trackers_format_isnt_apple_s(tables) -> None:
    o = BE.enrich_object({"service_data": {"0000fcb2-0000-1000-8000-00805f9b34fb": "0x01"}})
    assert o["company_name"] is None and o.get("service_owner") is None


# ── 9. A damaged table falls back, once ───────────────────────────────────────

def _with_table(monkeypatch, tmp_path, raw: bytes) -> list:
    was = DT._loaded, DT._companies, DT._members, DT._mac
    (tmp_path / "mac_makers.bin").write_bytes(raw)
    monkeypatch.setattr(DT, "_DATA", tmp_path)
    DT._loaded, DT._companies, DT._members, DT._mac = False, {}, {}, None
    return was


@pytest.mark.parametrize("counts", [(10, 2**31, 0, 0), (10, 2**32 - 1, 2**32 - 1, 2**32 - 1), (2**32 - 1, 1, 0, 0), (10, 1000, 0, 0)])
def test_a_bad_header_count_is_refused_not_allocated(monkeypatch, tmp_path, counts) -> None:
    was = _with_table(monkeypatch, tmp_path, DT._MAC_MAGIC + struct.pack("<IIII", *counts) + b"x" * 40)
    try:
        DT.load_tables()
        assert DT._loaded and DT._mac is None and DT.address_maker("F0:18:98:00:00:00") is None
    finally:
        DT._loaded, DT._companies, DT._members, DT._mac = was


def test_whatever_a_file_raises_there_is_one_try(monkeypatch, tmp_path) -> None:
    was = _with_table(monkeypatch, tmp_path, b"x")
    reads = []

    class _Boom:
        def __init__(self, raw):
            reads.append(1)
            raise OverflowError("cannot fit")

    monkeypatch.setattr(DT, "_MacTable", _Boom)
    try:
        DT.load_tables()
        DT.load_tables()
        assert DT._loaded and len(reads) == 1
    finally:
        DT._loaded, DT._companies, DT._members, DT._mac = was


def test_a_damaged_name_index_answers_nothing_and_doesnt_stop_the_pass(monkeypatch) -> None:
    class _Bad:
        def lookup(self, addr):
            raise IndexError("array index out of range")

    monkeypatch.setattr(DT, "_mac", _Bad())
    assert DT.address_maker("F0:18:98:00:00:00") is None
