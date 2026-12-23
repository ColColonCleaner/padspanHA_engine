"""Add data via plans, Stage 1a (plan_ai.py, ws_plan_ai.py; experimental, off
by default; 2026-11): the master switch and its upgrade stamp, the store's
registration, the job (budget, caps, cancel reasons, the restart sweep, the
0-1000 trap), the conflation rules, verdicts and rejects, the counters, and
the hard rule: nothing here writes any store but padspan_ha.plan_ai.
"""
from __future__ import annotations
from padspan_engine import settings_store as SS


def test_the_upgrade_stamp_turns_it_on_where_the_stair_finder_was_once():
    data = {}
    assert SS.ai_plans_stamp(data, {"ai_stairs_enabled": True}) and data == {"ai_plans_enabled": True}
    data = {}
    assert SS.ai_plans_stamp(data, {"ai_stairs_enabled": False}) and data == {"ai_plans_enabled": False}
    data = {}
    assert SS.ai_plans_stamp(data, {}) and data == {"ai_plans_enabled": False}
    # Decided once: a stored choice, either way, is kept; a fresh install (no file) sets nothing (the default is False).
    data = {"ai_plans_enabled": False}
    assert not SS.ai_plans_stamp(data, {"ai_stairs_enabled": True, "ai_plans_enabled": False}) and data["ai_plans_enabled"] is False
    assert not SS.ai_plans_stamp({}, None)
