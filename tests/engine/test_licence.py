# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Which gated features are open in the engine: the input `features` and the gates that read it (licence.py).

The engine holds no licence key. The bridge sends the tier and the add-ons that the key allows, and each gate of the
engine reads that answer under its legacy name. Until the first answer nothing gated is open.
"""
from __future__ import annotations

import pytest

from padspan_engine import inputs, licence
from padspan_engine.const import DOMAIN, FREE_BASICS_FROM_TS
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.storage import db, importer


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield Engine(database=connection, data_dir=tmp_path / "data")
    connection.close()


def test_until_the_bridges_first_answer_nothing_gated_is_open(engine) -> None:
    assert licence.hass_tier(engine) == "free"
    assert licence.hass_tier_at_least(engine, "free") is True
    assert licence.hass_tier_at_least(engine, "bright") is False and licence.hass_tier_at_least(engine, "pro") is False
    assert [name for name in licence.ADDONS if licence.hass_addon_allowed(engine, name)] == []
    assert licence.hass_addon_allowed(engine, "no_such_addon") is False


def test_an_answer_opens_the_tier_and_the_addons_that_it_names_and_no_other(engine) -> None:
    assert inputs.apply(engine, "features", {"tier": "free", "addons": ["insights", "maps"]}) is True
    assert licence.hass_tier(engine) == "free" and licence.hass_tier_at_least(engine, "bright") is False
    assert [name for name in licence.ADDONS if licence.hass_addon_allowed(engine, name)] == ["insights", "maps"]
    # A later answer replaces the earlier one whole: an add-on that it does not name is closed again.
    inputs.apply(engine, "features", {"tier": "bright", "addons": []})
    assert licence.hass_tier_at_least(engine, "bright") is True and licence.hass_tier_at_least(engine, "pro") is False
    assert [name for name in licence.ADDONS if licence.hass_addon_allowed(engine, name)] == []


def test_the_pro_tier_opens_a_known_addon_only_when_the_answer_names_it(engine) -> None:
    """The bridge's rule holds an add-on back from a trial of Pro, so its answer for a trial names each add-on but
    that one. The engine adds no add-on to the answer by itself. A name that is no add-on goes to the Pro tier alone,
    as the legacy rule gives it."""
    named = [name for name in licence.ADDONS if name != "energy"]
    inputs.apply(engine, "features", {"tier": "pro", "addons": named})
    assert licence.hass_tier_at_least(engine, "pro") is True
    assert licence.hass_addon_allowed(engine, "energy") is False
    assert all(licence.hass_addon_allowed(engine, name) for name in named)
    assert licence.hass_addon_allowed(engine, "no_such_addon") is True
    inputs.apply(engine, "features", {"tier": "bright", "addons": named})
    assert licence.hass_addon_allowed(engine, "no_such_addon") is False


@pytest.mark.parametrize("data", [None, [], "pro", {"tier": "gold", "addons": "maps"}, {"tier": None, "addons": [1, None, "warp"]},
                                  {"addons": {"maps": True}}])
def test_a_message_that_is_no_answer_opens_nothing(engine, data) -> None:
    licence.take_input(engine, data)
    assert engine.data[DOMAIN][licence.FEATURES] == {"tier": "free", "addons": [], "has_key": None}
    assert licence.hass_tier(engine) == "free" and not licence.hass_addon_allowed(engine, "maps")
    assert licence.has_key(engine) is None


def test_the_engine_keeps_the_three_values_alone_and_no_key_of_the_message(engine) -> None:
    """The contract's message has three keys. A message with another key, such as a licence key by a fault of the
    bridge, leaves nothing of that key in the engine."""
    assert messages.FEATURES_KEYS == ("tier", "addons", "has_key")
    assert not any(importer.belongs_to_the_bridge(key) for key in messages.FEATURES_KEYS)
    licence.take_input(engine, {"tier": " Pro ", "addons": ["MAPS", "vacuum", "vacuum"], "forensics_license_key": "MADE-UP-KEY",
                                "license_plan": "addons", "has_key": True})
    held = engine.data[DOMAIN][licence.FEATURES]
    assert held == {"tier": "pro", "addons": ["maps", "vacuum"], "has_key": True}, \
        "the checked form: a known tier, known add-ons in ADDONS order, and true or false for the key"
    assert "MADE-UP-KEY" not in repr(engine.data)


def test_whether_the_install_holds_a_key_is_true_or_false_and_unknown_until_an_answer_says_it(engine) -> None:
    """`has_key` is the bridge's answer to one question, and it is no part of a key. A value that is not true or
    false, such as a key's text by a fault of the bridge, counts as no answer, and nothing of it stays."""
    assert licence.has_key(engine) is None and licence.CLOSED["has_key"] is None
    inputs.apply(engine, "features", {"tier": "free", "addons": []})
    assert licence.has_key(engine) is None, "a message of a bridge that sends two values"
    for value in (True, False):
        inputs.apply(engine, "features", {"tier": "free", "addons": [], "has_key": value})
        assert licence.has_key(engine) is value
    inputs.apply(engine, "features", {"tier": "free", "addons": [], "has_key": "MADE-UP-KEY"})
    assert licence.has_key(engine) is None and "MADE-UP-KEY" not in repr(engine.data)
    # A later answer replaces the earlier one whole.
    inputs.apply(engine, "features", {"tier": "free", "addons": [], "has_key": True})
    inputs.apply(engine, "features", {"tier": "free", "addons": []})
    assert licence.has_key(engine) is None


def test_the_gate_of_a_feature_that_was_free_is_open_to_each_install_until_its_addon_is_on_sale(engine, monkeypatch) -> None:
    assert licence.addon_on_sale("maps") is False, "the tests' day is before the moment (conftest)"
    assert licence.hass_addon_gate(engine, "maps") is True and licence.hass_addon_allowed(engine, "maps") is False
    monkeypatch.setattr(licence, "_clock", lambda: float(FREE_BASICS_FROM_TS))
    assert licence.addon_on_sale("maps") is True
    assert licence.hass_addon_gate(engine, "maps") is False, "on sale, and the answer does not name it"
    inputs.apply(engine, "features", {"tier": "free", "addons": ["maps"]})
    assert licence.hass_addon_gate(engine, "maps") is True and licence.hass_addon_gate(engine, "vacuum") is False


def test_the_tests_day_is_before_the_free_basics(engine) -> None:
    """Each engine test reads the licence's moments at the legacy suite's day, so a moved test keeps its answers."""
    assert licence._clock() < FREE_BASICS_FROM_TS and licence.free_basics() is False
    assert (licence.placement_tier(), licence.house3d_tier()) == ("bright", "pro")
