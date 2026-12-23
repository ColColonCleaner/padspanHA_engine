"""Unit tests for geo_bridge.py — fabric metres -> lat/long (gap #5 of the
best-in-class roadmap, docs/BEST_IN_CLASS_ROADMAP.md). Pure math, no HA
dependency.
"""
from __future__ import annotations

import math

import pytest

from custom_components.padspan_ha.geo_bridge import (
    accuracy_from_confidence,
    metres_to_latlon,
)

_ONE_DEG_LAT_M = (math.pi / 180.0) * 6_371_000.0  # ~111,195 m


_D = _ONE_DEG_LAT_M
_S37, _C37 = math.sin(math.radians(37)), math.cos(math.radians(37))


def test_north_and_east_are_the_3d_houses_own():
    """One maths for the bearing: geo_bridge.fabric_compass is
    views/fabric_compass.js's fabricCompass, which the 3D house's sun and
    compass and the Settings preview use."""
    import json
    import shutil
    import subprocess
    from pathlib import Path

    from custom_components.padspan_ha.geo_bridge import fabric_compass
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    js = (Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha" / "www" / "padspan-ha"
          / "views" / "fabric_compass.js").as_uri()
    bearings = [0, 37, 90, 137.25, 180, 270, 359.5, -45, 400]
    code = (f"const m = await import({json.dumps(js)}); "
            f"console.log(JSON.stringify({json.dumps(bearings)}.map(b => m.fabricCompass(b))));")
    res = subprocess.run([node, "--input-type=module", "-e", code], capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stderr
    for b, want in zip(bearings, json.loads(res.stdout)):
        north, east = fabric_compass(b)
        assert list(north) == pytest.approx(want["north"], abs=1e-12), b
        assert list(east) == pytest.approx(want["east"], abs=1e-12), b
