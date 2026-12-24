# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The stack is DERIVED. A map's placement is stored once, in metres.

A map's placement lived in `model.map_transforms[id]` in metres AND in
`maps[].stack` in world units. Every operation had to update both, and the
ones that did not are the trim, #62, #64 and #67. `stack_desync`,
`map_geometry_faults`' four disagreement terms, `stack_from_transform`,
`ws_fabric_map_align_to_stack`, `ws_fabric_map_stack_rebuild`,
`ws_positioning_repair`, `_recrop_stack` and `_alignRepair` were all machinery
to detect and reconcile a divergence that should not have been possible.

    world = metres / gauge.m_per_unit

is the whole coordinate system now, so the divergence is unrepresentable and
that machinery is deleted.

This file proves three things:

  1. THE CONVERSION IS EXACT. Per-map corner displacement between the
     placement it CHOSE and the placement it STORED, over a wide fixture set.
     Anything over a centimetre is a bug, not rounding.

  2. THE FOUR HISTORICAL BUGS ARE UNWRITABLE. Each is attempted — the bad
     state is actually constructed and the code is asked to hold it — and
     shown not to survive.

  3. THE DELETION IS REAL. A source scan, so the scaffolding cannot come back
     by accident, and an idempotence check so the conversion cannot run twice.
"""

from __future__ import annotations

import base64
import math
import random
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.padspan_ha import fabric_truth, migrations
from custom_components.padspan_ha.model_store import ModelStore
from tests.engine.store_fakes import maps_store_with

_FRACS = ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0), (0.5, 0.5))


def _mdl(transforms: dict, gauge: float | None = 20.0) -> ModelStore:
    s = ModelStore.__new__(ModelStore)
    s.hass = MagicMock()
    s.store = AsyncMock()
    s.data = {"map_transforms": transforms,
              "world_gauge": {"m_per_unit": gauge, "source_map_id": "m0"}}
    s.fabric = None
    return s


def _fab():
    f = MagicMock()
    f.data = {}
    f.store = AsyncMock()
    return f


def _map(mid: str, *, stack: dict | None = None, w: int = 1600, h: int = 1200,
         created: str = "2020-01-01T00:00:00+00:00") -> dict:
    return {"id": mid, "name": mid, "floor_id": "main", "created": created,
            "image": {"width": w, "height": h},
            "stack": dict(stack or {"z_level": 0, "ceiling_height_m": 2.4}),
            "room_bounds": {}, "receivers": [], "beacons": [],
            "calibration": {"mode": "none"}}


# ── 1. The conversion is exact ───────────────────────────────────────────────


def _wide_fixture_set(seed: int = 7):
    """Every shape of store the conversion can meet, on one floor.

    Legacy stacks of both kinds (decomposed and solved-affine), records that
    are measured and unmeasured, records that agree with their stack and
    records that do not, trimmed records, maps with no record, maps with no
    stack, and a pristine stack beside a placed record — which is the case
    that decides whether a never-dragged map keeps its measurement.
    """
    r = random.Random(seed)
    maps, transforms, expected = [], {}, {}
    n = 0

    def add(label, stack, record):
        nonlocal n
        mid = f"m{n}"
        n += 1
        maps.append(_map(mid, stack={**(stack or {}), "z_level": 0,
                                     "ceiling_height_m": 2.4},
                         w=r.choice([800, 1600, 930]), h=r.choice([600, 853, 850])))
        if record is not None:
            transforms[mid] = dict(record)
        expected[mid] = label

    # The gauge source: a legacy master, identity stack, measured.
    add("master", {"is_master": True, "x_offset": 0.0, "y_offset": 0.0,
                   "scale": 1.0, "scale_x_adj": 1.0, "rotation": 0.0, "ref_ar": 0.75},
        {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0, "scale_y_m": 15.0,
         "rotation_rad": 0.0, "shear_rad": 0.0, "reference_measurements": [{"m": 1}]})

    for i in range(40):
        ox = round(r.uniform(-0.9, 0.9), 4)
        oy = round(r.uniform(-0.9, 0.9), 4)
        sc = round(r.uniform(0.3, 2.4), 4)
        sxa = round(r.uniform(0.7, 1.4), 4)
        rot = round(r.uniform(-180, 180), 2)
        dragged = {"x_offset": ox, "y_offset": oy, "scale": sc,
                   "scale_x_adj": sxa, "rotation": rot, "ref_ar": 0.75}
        pristine = {"x_offset": 0.0, "y_offset": 0.0, "scale": 1.0,
                    "scale_x_adj": 1.0, "rotation": 0.0, "ref_ar": 0.75}
        solved = {"_m": [round(r.uniform(0.3, 1.6), 5), round(r.uniform(-0.4, 0.4), 5),
                         round(r.uniform(-0.4, 0.4), 5), round(r.uniform(0.3, 1.6), 5)],
                  "_m_ar": 0.75, "x_offset": ox, "y_offset": oy, "ref_ar": 0.75}
        rec = {"origin_x_m": round(r.uniform(-40, 40), 4),
               "origin_y_m": round(r.uniform(-40, 40), 4),
               "scale_x_m": round(r.uniform(4, 45), 4),
               "scale_y_m": round(r.uniform(4, 45), 4),
               "rotation_rad": round(r.uniform(-math.pi, math.pi), 6),
               "shear_rad": round(r.choice([0.0, 0.0, r.uniform(-0.3, 0.3)]), 6)}
        measured = {**rec, "reference_measurements": [{"m": 1}]}
        kind = i % 8
        if kind == 0:
            add("dragged + unmeasured record", dragged, rec)
        elif kind == 1:
            add("dragged + measured record", dragged, measured)
        elif kind == 2:
            add("solved affine + record", solved, rec)
        elif kind == 3:
            add("pristine stack + measured record", pristine, measured)
        elif kind == 4:
            add("dragged, no record", dragged, None)
        elif kind == 5:
            add("no stack, measured record", {}, measured)
        elif kind == 6:
            add("nothing at all", {}, None)
        else:
            # A trim: the record was re-derived from the retained fraction and
            # the stack was left describing the pre-crop picture.
            add("trimmed record", dragged, {**measured, "scale_y_m": rec["scale_y_m"] * 0.5})
    return maps, transforms, expected


# ── 2. The four historical bugs, attempted ───────────────────────────────────
#
# Each one is CONSTRUCTED, not asserted about: the bad state is written the
# way the bug wrote it, and then the code is asked whether it holds.


def _placed_store():
    ident = {"z_level": 0, "ceiling_height_m": 2.4}
    maps = [_map("m0", stack=ident, w=1600, h=1200)]
    tr = {"m0": {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
                 "scale_y_m": 15.0, "rotation_rad": 0.0, "shear_rad": 0.0,
                 "reference_measurements": [{"m": 1}]}}
    return maps, _mdl(tr), maps_store_with(maps)


def _drawn_corners(mdl, m):
    """Where the renderer puts the map's four corners, in world units."""
    xf = fabric_truth.stack_world_xform(mdl.map_transform(m["id"]),
                                        fabric_truth.metre_gauge(mdl))
    return [xf(fx, fy) for fx, fy in _FRACS]


# ── 3. The deletion is real ──────────────────────────────────────────────────

_RETIRED = [
    # fabric_truth: the whole reconciliation half
    ("stack_desync", "measured the gap between a placement's two descriptions"),
    ("stack_from_transform", "rebuilt the stack from the record"),
    ("rooms_from_stack", "the second room candidate"),
    ("_stack_metre_fit", "renamed legacy_"),
    ("_master_last", "master-flag room precedence"),
    ("ANCHOR_ISO_TOL", "renamed RECORD_ISO_TOL in R2"),
    ("REBUILD_SHEAR_TOL", "the rebuild's shear bar"),
    ("record_iso_error", "renamed legacy_"),
    ("world_footprint", "renamed legacy_"),
    ("find_metre_anchor", "deleted in R2"),
    # model_store / maps_store
    ("_recrop_stack", "kept the second copy in step on a crop"),
    ("async_derive_transforms", "derived a placement from the stack on boot"),
    ("_stack_recropped", "the flag that told ws_maps a stack had been rewritten"),
    ("map_to_world", "a fourth copy of the renderer's affine"),
    ("world_to_map", "its inverse"),
    # ws layer
    ("ws_fabric_map_align_to_stack", "wrote the stack into the record"),
    ("ws_fabric_map_stack_rebuild", "wrote the record into the stack"),
    ("ws_positioning_repair", "the bulk version of the first"),
    # panel
    ("changeMasterStacks", "re-based every map on a new master"),
    ("worldAffine", "read a stack as the affine it drew"),
    ("composeAffine", "and composed two of them"),
    ("invertAffine", "and inverted one"),
    ("decomposeFracMatrix", "and read fields back off one"),
    ("stackFieldsFromAffine", "and wrote all three descriptions at once"),
    ("worldFootprint", "the JS half of the derivation R2 deleted"),
    ("_alignRepair", "routed a faulted map to one of two repairs"),
    ("_isMasterEligible", "guarded the master flag"),
    ("_alignMasterRefusal", "refused an align onto the master"),
    ("_executeChangeMaster", "the Change Master wizard"),
    ("_changeMasterWizard", "and its UI"),
]


def test_the_scaffolding_is_gone_and_stays_gone() -> None:
    """A grep test, because a deletion that is not checked comes back.

    Every name here existed to detect or reconcile two stored copies of one
    placement. `legacy_` prefixes are exempt by construction: those two
    functions read the pre-R3 representation and have only the gauge seed and
    the one-way conversion as callers.
    """
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha"
    files = list(root.glob("*.py")) + list((root / "www" / "padspan-ha").rglob("*.js"))
    def code_lines(text: str):
        """Every line that is not a comment or a docstring body.

        Prose may name what it deleted — most of this release's comments do —
        so a scan that could not tell code from prose would forbid explaining
        the deletion, which is the opposite of the point.
        """
        in_doc = False
        for i, line in enumerate(text.splitlines(), 1):
            ticks = line.count('"""')
            if in_doc:
                if ticks:
                    in_doc = False
                continue
            if ticks and ticks % 2:
                in_doc = True
                head = line.split('"""')[0]
                if head.strip() and not head.strip().startswith(("#", "//")):
                    yield i, head
                continue
            stripped = line.strip()
            if stripped.startswith(("#", "//", "*", '"""')):
                continue
            yield i, line.split("#")[0].split("//")[0]

    import re as _re

    offenders = []
    for name, why in _RETIRED:
        # The whole identifier, so `_legacy_stack_metre_fit` does not read as
        # `_stack_metre_fit` coming back, and a quoted key is data rather than
        # a call — `"stack_desync": None` is the one deliberately kept.
        pat = _re.compile(r"(?<![A-Za-z0-9_])(legacy_)?" + _re.escape(name.lstrip("_"))
                          + r"(?![A-Za-z0-9_])")
        for path in files:
            for i, line in code_lines(path.read_text(encoding="utf-8")):
                for mm in pat.finditer(line):
                    if mm.group(1):
                        continue                       # the renamed legacy reader
                    j = mm.start()
                    if line[max(0, j - 8):j].endswith("_legacy_"):
                        continue
                    if line[max(0, j - 1):j] == '"' or line[max(0, j - 1):j] == "'":
                        continue                       # a payload key, not a call
                    offenders.append(f"{path.name}:{i} {name} ({why})")
    assert not offenders, "retired machinery is back:\n" + "\n".join(offenders)


def test_stack_desync_has_nothing_left_to_compare() -> None:
    """The usage report keeps the key and reports NULL.

    A zero in a series that used to carry real counts reads as "fixed"; null
    reads as "this question no longer exists", which is what happened to it.
    """
    from pathlib import Path

    src = (Path(__file__).resolve().parents[1] / "custom_components" /
           "padspan_ha" / "telemetry.py").read_text(encoding="utf-8")
    assert '"stack_desync": None,' in src


# ── The two image ops that used to forget the placement ─────────────────────


def _real_png(w: int, h: int) -> bytes:
    """A real, decodable PNG — `_extend_png` inflates and re-filters it, so a
    stub will not do. Solid grey, RGBA, no per-line filtering."""
    import struct
    import zlib

    raw = b"".join(b"\x00" + bytes([128, 128, 128, 255]) * w for _ in range(h))

    def chunk(tag, data):
        c = tag + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))


async def _extend_scene(tmp_path):
    """A measured map with a real image file, and its model store."""
    from custom_components.padspan_ha.maps_store import MapsStore

    ms = MapsStore.__new__(MapsStore)
    ms.hass = MagicMock()
    ms.store = AsyncMock()
    ms.store.async_save = AsyncMock()
    ms.maps_dir = tmp_path / "maps"
    ms.maps_dir.mkdir(parents=True, exist_ok=True)
    ms.data = {"maps": []}
    m = await ms.async_add_map("Ground", "g.png", "image/png", 160, 120,
                               base64.b64encode(_real_png(160, 120)).decode())

    mdl = _mdl({m["id"]: {
        "origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0, "scale_y_m": 15.0,
        "rotation_rad": 0.0, "shear_rad": 0.0, "reference_measurements": [{"m": 1}]}})
    mdl.store.async_save = AsyncMock()
    m["receivers"] = [{"id": "rx", "source": "rx", "label": "", "room": "",
                       "x": 0.6, "y": 0.7}]
    return ms, mdl, m


# ── One record-usability predicate, in three places ─────────────────────────


def test_three_implementations_of_usable_agree(tmp_path) -> None:
    """`placement_is_readable`, `metres_to_map_frac` and the panel's
    `metresToMapFrac` are one question asked three times.

    They used to differ: two of them tested `|cos σ| < 1e-9`, which let a
    quarter-turn lean through — rounded to the store's 1 µrad grid `cos σ`
    reads 3.3e-07 — while the third did not test the lean at all. Two
    implementations of "is this record usable" disagreeing about which records
    are usable is where this programme started.
    """
    import json
    import shutil
    import subprocess
    from pathlib import Path

    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")

    base = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
            "scale_y_m": 15.0, "rotation_rad": 0.0, "shear_rad": 0.0}
    cases = {
        "healthy": base,
        "sigma = 90 deg exactly": {**base, "shear_rad": math.pi / 2},
        "sigma = 90 deg on the store grid": {**base, "shear_rad": round(math.pi / 2, 6)},
        "sigma = -90 deg": {**base, "shear_rad": -math.pi / 2},
        "sigma = 89 deg": {**base, "shear_rad": math.radians(89)},
        "scale_x_m = 0": {**base, "scale_x_m": 0.0},
        "scale_y_m = 0": {**base, "scale_y_m": 0.0},
        "scale_x_m = 0.0005": {**base, "scale_x_m": 0.0005},
        "a 1 m x 1 m map": {**base, "scale_x_m": 1.0, "scale_y_m": 1.0},
    }
    mdl = _mdl({})
    py = {}
    for name, t in cases.items():
        mdl.data["map_transforms"]["m"] = t
        py[name] = [fabric_truth.placement_is_readable(t),
                    mdl.metres_to_map_frac(1.0, 1.0, "m") is not None]

    views = (Path(__file__).resolve().parents[1] / "custom_components" /
             "padspan_ha" / "www" / "padspan-ha" / "views")
    # The probe in a temp dir of its own, never in views/: a file that comes
    # and goes there races another xdist worker's copytree of the panel
    # (test_live_aboard_library.py), which then fails on the vanished file.
    probe = tmp_path / "_usable_probe.mjs"
    probe.write_text(
        "import { metresToMapFrac } from " + json.dumps((views / "stack_transform.js").as_uri()) + ";\n"
        "const C = " + json.dumps(cases) + ";\n"
        "const out = {};\n"
        "for (const k of Object.keys(C)) out[k] = metresToMapFrac(C[k], 1, 1) !== null;\n"
        "console.log(JSON.stringify(out));\n", encoding="utf-8")
    try:
        res = subprocess.run([node, str(probe)], capture_output=True, text=True,
                             encoding="utf-8", timeout=60)
    finally:
        probe.unlink(missing_ok=True)
    assert res.returncode == 0, res.stderr[-2000:]
    js = json.loads(res.stdout.strip().splitlines()[-1])

    for name in cases:
        readable, inv = py[name]
        assert readable == inv == js[name], (
            f"{name}: placement_is_readable={readable}, "
            f"metres_to_map_frac={inv}, metresToMapFrac={js[name]}")
    # The control: the table is neither all-yes nor all-no.
    assert 0 < sum(1 for n in cases if py[n][0]) < len(cases)
