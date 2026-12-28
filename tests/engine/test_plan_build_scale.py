"""Let Claude draw your rooms, piece 3: a plan's scale by one guided measurement.

plan_ai_write.py's scale section (scale_save, scale_undo, settle_scale), the
Measure tool's writer it goes through (ws_fabric.async_write_measured_transform),
ModelStore.async_unset_world_gauge, and ws_plan_ai.py's plan_build_scale_*
commands (design PadspanResearch ai-wizard-design-2026-11-10.md, E.2-E.6, H.1).
test_plan_build.py's synthetic house in the REAL model, maps and calibration
stores, on disk, with one more plan that was never measured: every write is
the real one. No house's plans or data are in the repo.

The writer and the command fabric_map_transform_set are the engine's now (the engine package's ws_fabric.py). The two
cases of the command's own rules, its one writer and a corrupt stored record, are in
tests/engine/test_ws_fabric_placement.py.
"""
from __future__ import annotations
import re
from padspan_engine import plan_ai_write as C


def test_the_words_a_person_reads_say_no_inside_words():
    banned = re.compile(r"\b(anchor|refile|fabric|gauge|transform|placement|proposal)", re.I)
    for code, text in C.SCALE_WORDS.items():
        assert not banned.search(text), code
