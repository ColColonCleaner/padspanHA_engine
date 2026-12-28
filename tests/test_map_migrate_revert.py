# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Revert migration removed every pin whose label matched a migrated one, so
the target map's own "Kitchen" receiver went with the "Kitchen" that came
over (the migration had told them apart by key and skipped none).

The case of the migration's report by key is in tests/engine/test_ws_maps_delete_migrate.py, because the command
maps_delete_migrate is the engine's."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

_MAPS_JS = (Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha"
            / "www" / "padspan-ha" / "views" / "maps.js")
_NODE = shutil.which("node")


def _strip(items, key, label, labels, keys):
    if _NODE is None:
        pytest.skip("node is not installed")
    src = _MAPS_JS.read_text(encoding="utf-8")
    fn = re.search(r"const _strip = (\(items.*?\n {10}\});", src, re.S).group(1)
    js = (f"const _strip = {fn};\nconsole.log(JSON.stringify(_strip({json.dumps(items)}, "
          f"{key}, {label}, {json.dumps(labels)}, {json.dumps(keys)})));")
    res = subprocess.run([_NODE, "-e", js], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


_RX_KEY = "r => r.source || r.id || ''"
_RX_LABEL = "r => r.label || r.source || r.id || ''"


def test_revert_keeps_the_targets_own_pin_of_the_same_name():
    target = [{"source": "esp_a", "label": "Kitchen"},          # the target's own
              {"source": "esp_b", "label": "Kitchen"},          # came over
              {"label": "Hall"}]                                # came over, no key
    kept = _strip(target, _RX_KEY, _RX_LABEL, ["Kitchen", "Hall"], ["esp_b", ""])
    assert kept == [{"source": "esp_a", "label": "Kitchen"}]


def test_revert_from_a_backend_without_keys_still_strips_by_label():
    kept = _strip([{"source": "esp_b", "label": "Kitchen"}, {"source": "x", "label": "Den"}],
                  _RX_KEY, _RX_LABEL, ["Kitchen"], None)
    assert kept == [{"source": "x", "label": "Den"}]
