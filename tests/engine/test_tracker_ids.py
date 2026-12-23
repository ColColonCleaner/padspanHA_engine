# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The unique id of PadSpan's tracker entity for a thing (tracker_ids.py).

An entity keeps its history and each automation by its unique id, so these cases fix the id's form and the order of
the sources of its key. The legacy entity file takes both functions from the engine's module.
"""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

from padspan_engine.const import DATA_DEVICE_REGISTRY, DOMAIN
from padspan_engine.tracker_ids import _stable_uid_key, tracker_unique_id

LEGACY_ENTITY_FILE = Path(__file__).resolve().parents[2] / "custom_components" / "padspan_ha" / "device_tracker.py"


class Registry:
    """PadSpan's own device registry, with the two calls that the rule makes."""

    def __init__(self, entries: dict[str, dict], by_key: dict[str, str]) -> None:
        self._entries, self._by_key = entries, by_key

    def get(self, padspan_id: str) -> dict | None:
        return self._entries.get(padspan_id)

    def resolve(self, key: str) -> str | None:
        return self._by_key.get(key)


def _engine(registry: Registry | None = None) -> SimpleNamespace:
    return SimpleNamespace(data={DOMAIN: {DATA_DEVICE_REGISTRY: registry}} if registry is not None else {})


def test_a_key_that_is_stable_already_stays_and_a_changing_key_takes_the_things_lasting_id() -> None:
    registry = Registry({"ps_1": {"label": "Example Phone"}, "ps_2": {}}, {"ble:02:00:00:5A:5A:02": "ps_1", "ble:02:00:00:5A:5A:03": "ps_9"})
    engine = _engine(registry)
    for stable in ("irk:00112233", "ibeacon:example", "entity:device_tracker.example_phone"):
        assert _stable_uid_key(engine, stable, {"padspan_id": "ps_1", "canonical_id": "other"}) == stable
    # The thing's own id, when PadSpan's registry holds it. An entry that holds nothing counts as not held.
    assert _stable_uid_key(engine, "ble:02:00:00:5A:5A:01", {"padspan_id": "ps_1", "canonical_id": "c-1"}) == "ps_1"
    assert _stable_uid_key(engine, "ble:02:00:00:5A:5A:01", {"padspan_id": "ps_2", "canonical_id": "c-1"}) == "c-1"
    # Then the id that the registry gives for the key, when it holds that id.
    assert _stable_uid_key(engine, "ble:02:00:00:5A:5A:02", {"canonical_id": "c-2"}) == "ps_1"
    assert _stable_uid_key(engine, "ble:02:00:00:5A:5A:03", {"canonical_id": "c-3"}) == "c-3"
    # Then the canonical id, and at last the key itself. With no registry the same two.
    assert _stable_uid_key(engine, "ble:02:00:00:5A:5A:04", {}) == "ble:02:00:00:5A:5A:04"
    assert _stable_uid_key(_engine(), "ble:02:00:00:5A:5A:02", {"padspan_id": "ps_1", "canonical_id": "c-2"}) == "c-2"


def test_the_unique_id_has_its_legacy_form() -> None:
    assert tracker_unique_id("irk:00112233") == "padspan_ha__irk_00112233__tracker"
    assert tracker_unique_id("entity:device_tracker.example phone/a") == "padspan_ha__entity_device_tracker.example_phone_a__tracker"
    assert tracker_unique_id("ps_1") == "padspan_ha__ps_1__tracker"


def test_the_legacy_entity_file_takes_both_functions_from_the_engines_module() -> None:
    tree = ast.parse(LEGACY_ENTITY_FILE.read_text(encoding="utf-8"))
    defined = {node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    assert not defined & {"_stable_uid_key", "tracker_unique_id"}, "the entity file defines a unique id function again"
    imported = {alias.name for node in tree.body if isinstance(node, ast.ImportFrom) and (node.module or "").endswith("tracker_ids")
                for alias in node.names}
    assert imported == {"_stable_uid_key", "tracker_unique_id"}
