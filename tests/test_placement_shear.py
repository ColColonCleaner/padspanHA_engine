# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""σ — the sixth degree of freedom of a map's placement.

A placement is written down as `origin_x_m, origin_y_m, scale_x_m, scale_y_m,
rotation_rad`. Five numbers can only describe a placement whose two axes are
SQUARE to each other, and the renderer draws placements whose axes are not:

  * a Point Align full transform, which solves a raw 2x2 and can shear;
  * a MIRRORED placement, which five fields cannot express at all;
  * any ROTATED placement on an anchor whose two axis scales disagree — the
    world→metre map is then not conformal, so perpendicular world axes come
    out non-perpendicular in metres with no Point Align anywhere near it.

All three were recorded as the nearest square placement. `shear_rad` closes
that: σ is the y axis's lean away from perpendicular, wrapped to (-π, π],

    metres = origin + R(ρ) · [[Sx, -Sy·sin σ], [0, Sy·cos σ]] · frac

which is a QR decomposition with a positive leading diagonal — complete over
the invertible 2x2, so the record now holds every affine the renderer can
draw, exactly rather than approximately. σ = 0 is the five-field arithmetic
unchanged and σ = ±π is a mirror, so neither compatibility nor reflection
needs a flag.

The field was ALREADY REACHING DISK before this: the photo-divorce migration
copies the whole of `legacy_stack_metre_transform`'s output into the record, and
nothing read it. It was written through an `abs()`, so +5° and -5° of lean
both stored +0.087266 — which is why the backfill class at the bottom exists.
"""

from __future__ import annotations

import json
import math
import shutil
import struct
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.padspan_ha import fabric_truth
from custom_components.padspan_ha.model_store import ModelStore
from tests.conftest import seed_world_gauge, migration_backup, maps_store_with


_ROOT = Path(__file__).resolve().parents[1]
_VIEWS = _ROOT / "custom_components" / "padspan_ha" / "www" / "padspan-ha" / "views"
_NODE = shutil.which("node")

_ANCHOR = {"m_per_unit": 20.0}
_FRACS = [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0), (0.5, 0.5), (0.137, 0.911)]


def _store(transforms: dict) -> ModelStore:
    s = ModelStore.__new__(ModelStore)
    s.hass = MagicMock()
    s.store = AsyncMock()
    s.store.async_save = AsyncMock()
    s.data = {"map_transforms": transforms}
    s.fabric = None
    return s


def _affine_map(a: float, b: float, c: float, d: float, mid: str = "m") -> dict:
    """A 1600x1200 map placed by a raw solved affine — the Point Align case."""
    return {"id": mid, "floor_id": "main", "image": {"width": 1600, "height": 1200},
            "stack": {"_m": [a, b, c, d], "_m_ar": 0.75, "ref_ar": 0.75,
                      "x_offset": 0.13, "y_offset": -0.07, "is_master": True}}


def _drawn(m: dict, fx: float, fy: float, anchor: dict = _ANCHOR) -> tuple[float, float]:
    """Where `stack_world_xform` — the shipping renderer — ACTUALLY puts this
    fraction of this map, in metres."""
    k = fabric_truth._gauge_scale(anchor)
    wx, wy = fabric_truth.legacy_stack_world_xform(m["stack"], fabric_truth.image_ar(m))(fx, fy)
    return (wx * k, wy * k)


def _worst_error_m(m: dict, t: dict) -> float:
    s = _store({"m": t})
    return max(math.hypot(*(g - e for g, e in zip(s.map_frac_to_metres(fx, fy, "m"),
                                                  _drawn(m, fx, fy))))
               for fx, fy in _FRACS)


# ── σ = 0 is not a new code path, it is the old one ──────────────────────────

def _todays_frac_to_metres(t: dict, x_frac: float, y_frac: float):
    """`map_frac_to_metres` verbatim as it stood before σ existed.

    Kept in the ORIGINAL statement order, not folded into one expression:
    `ox + (dx·c - dy·s)` and `(ox + dx·c) - dy·s` differ in the last place,
    and the first transcription of this helper did exactly that and reported
    the production code as changed when it was the helper that had.
    """
    ox, oy = float(t.get("origin_x_m", 0)), float(t.get("origin_y_m", 0))
    sx, sy = float(t.get("scale_x_m", 1)), float(t.get("scale_y_m", 1))
    rot = float(t.get("rotation_rad", 0))
    dx = x_frac * sx
    dy = y_frac * sy
    if abs(rot) > 1e-9:
        cos_r = math.cos(rot)
        sin_r = math.sin(rot)
        rx = dx * cos_r - dy * sin_r
        ry = dx * sin_r + dy * cos_r
    else:
        rx, ry = dx, dy
    return (ox + rx, oy + ry)


def _todays_metres_to_frac(t: dict, x_m: float, y_m: float):
    """`metres_to_map_frac` verbatim as it stood before σ existed."""
    ox, oy = float(t.get("origin_x_m", 0)), float(t.get("origin_y_m", 0))
    sx, sy = float(t.get("scale_x_m", 1)), float(t.get("scale_y_m", 1))
    rot = float(t.get("rotation_rad", 0))
    rx, ry = x_m - ox, y_m - oy
    if abs(rot) > 1e-9:
        cos_r, sin_r = math.cos(-rot), math.sin(-rot)
        dx, dy = rx * cos_r - ry * sin_r, rx * sin_r + ry * cos_r
    else:
        dx, dy = rx, ry
    return (dx / sx, dy / sy)


_PLACEMENTS = [
    {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 80.0, "scale_y_m": 60.0, "rotation_rad": 0.0},
    {"origin_x_m": 13.5, "origin_y_m": -7.25, "scale_x_m": 40.0, "scale_y_m": 24.0,
     "rotation_rad": math.radians(7)},
    {"origin_x_m": -3.0, "origin_y_m": 41.0, "scale_x_m": 12.0, "scale_y_m": 55.0,
     "rotation_rad": math.radians(30)},
    {"origin_x_m": 2.0, "origin_y_m": 2.0, "scale_x_m": 18.3472, "scale_y_m": 9.7813,
     "rotation_rad": math.radians(90)},
    {"origin_x_m": -11.0, "origin_y_m": 6.5, "scale_x_m": 33.0, "scale_y_m": 21.0,
     "rotation_rad": math.radians(180)},
    {"origin_x_m": 7.0, "origin_y_m": -2.0, "scale_x_m": 9.0, "scale_y_m": 9.0,
     "rotation_rad": math.radians(-135)},
]


# ── the six fields reproduce what the renderer draws ─────────────────────────

# `_m` columns are world-space, and stack_world_xform stretches every y term
# by `_m_ar` — so a matrix that looks like a 5° shear on paper is not one on
# the floor. These are built backwards from the metre columns they have to
# produce under `_ANCHOR` (isotropic) and `_m_ar` 0.75:
#     col_x_m ∝ (1, 0)                 -> ρ = 0
#     col_y_m ∝ (-sin σ, cos σ)        -> the y axis leaning σ off square
_S5, _C5 = math.sin(math.radians(5.0)), math.cos(math.radians(5.0))
_AFFINES = {
    "5 deg lean": (1.0, -_S5, 0.0, _C5 / 0.75),
    "minus 5 deg lean": (1.0, _S5, 0.0, _C5 / 0.75),
    "mirror": (1.0, 0.0, 0.0, -1.0),
    "mirror at 25 deg": (math.cos(math.radians(25)), math.sin(math.radians(25)),
                         math.sin(math.radians(25)), -math.cos(math.radians(25))),
    "general affine": (1.21, -0.44, 0.37, 0.93),
    "squashed and skewed": (0.62, 0.51, -0.18, 1.34),
}


# ── the JS twins ─────────────────────────────────────────────────────────────

@pytest.mark.skipif(_NODE is None, reason="node is not installed")
def test_the_js_twins_agree_with_python_to_the_micron(tmp_path) -> None:
    """`stack_transform.js` and `traceback.js` convert the same placements the
    backend does. They are separate copies of the same arithmetic — the panel
    draws through them without asking the backend — so a σ the frontend
    ignores is a map drawn in one place and a pin drawn in another.
    """
    for name in ("stack_transform", "wall_geom"):
        src = (_VIEWS / f"{name}.js").read_text(encoding="utf-8")
        src = src.replace("./wall_geom.js${new URL(import.meta.url).search}", "./wall_geom.mjs")
        (tmp_path / f"{name}.mjs").write_text(src, encoding="utf-8")

    # traceback.js is a view module, not importable on its own; lift its
    # _toMetres by text so the check is of the SHIPPING line, not a copy.
    tb = (_VIEWS / "traceback.js").read_text(encoding="utf-8")
    i = tb.index("const _toMetres = (x, y, mid) => {")
    body = tb[i:tb.index("};", i) + 2].replace(
        "const t = transforms[mid]; if (!t) return null;", "const t = TF;")

    cases = []
    for name, mat in sorted(_AFFINES.items()):
        m = _affine_map(*mat)
        t = fabric_truth.legacy_stack_metre_transform(m, _ANCHOR)
        s = _store({"m": t})
        for fx, fy in _FRACS:
            cases.append({"t": t, "f": [fx, fy],
                          "m": list(s.map_frac_to_metres(fx, fy, "m"))})

    (tmp_path / "run.mjs").write_text(
        "import * as S from './stack_transform.mjs';\n"
        f"const CASES = {json.dumps(cases)};\n"
        "let worstF = 0, worstI = 0, worstT = 0;\n"
        "for (const c of CASES) {\n"
        "  const got = S.mapFracToMetres(c.t, c.f[0], c.f[1]);\n"
        "  worstF = Math.max(worstF, Math.hypot(got[0]-c.m[0], got[1]-c.m[1]));\n"
        "  const back = S.metresToMapFrac(c.t, c.m[0], c.m[1]);\n"
        "  worstI = Math.max(worstI, Math.hypot(back[0]-c.f[0], back[1]-c.f[1]));\n"
        "  const TF = c.t;\n"
        f"  {body}\n"
        "  const tb = _toMetres(c.f[0], c.f[1], null);\n"
        "  worstT = Math.max(worstT, Math.hypot(tb[0]-c.m[0], tb[1]-c.m[1]));\n"
        "}\n"
        "console.log(JSON.stringify({worstF, worstI, worstT, n: CASES.length}));\n",
        encoding="utf-8")
    res = subprocess.run([_NODE, str(tmp_path / "run.mjs")], capture_output=True,
                         text=True, encoding="utf-8", timeout=60)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["n"] == len(cases)
    assert out["worstF"] < 1e-9, f"stack_transform.js mapFracToMetres: {out}"
    assert out["worstI"] < 1e-9, f"stack_transform.js metresToMapFrac: {out}"
    assert out["worstT"] < 1e-9, f"traceback.js _toMetres: {out}"


@pytest.mark.skipif(_NODE is None, reason="node is not installed")
def test_the_js_twin_refuses_the_placements_python_refuses(tmp_path) -> None:
    """Agreeing about the arithmetic is not agreeing about the SINGULARITY.

    The matrix has determinant Sx·Sy·cos σ, so σ = ±90° puts both axes on one
    line and the placement covers no area — as singular as a zero scale, and
    refused with it. The test above only compares placements that HAVE an
    inverse, so `metresToMapFrac` losing its `cos σ` guard is invisible to it:
    the panel then divides by ~6e-17 and lays pins out at coordinates of order
    1e16 while the backend correctly answers "no such fraction".
    """
    for name in ("stack_transform", "wall_geom"):
        src = (_VIEWS / f"{name}.js").read_text(encoding="utf-8")
        src = src.replace("./wall_geom.js${new URL(import.meta.url).search}", "./wall_geom.mjs")
        (tmp_path / f"{name}.mjs").write_text(src, encoding="utf-8")

    base = {"origin_x_m": 2.0, "origin_y_m": -3.0, "scale_x_m": 10.0,
            "scale_y_m": 10.0, "rotation_rad": 0.3}
    cases = {
        "quarter turn lean": {**base, "shear_rad": math.pi / 2},
        "quarter turn lean, other way": {**base, "shear_rad": -math.pi / 2},
        "three quarter turn lean": {**base, "shear_rad": 3 * math.pi / 2},
        "zero x scale": {**base, "scale_x_m": 0.0, "shear_rad": 0.2},
        "zero y scale": {**base, "scale_y_m": 0.0, "shear_rad": 0.2},
        # …and one that is NOT singular, so "return null always" fails too.
        "a lean just short of it": {**base, "shear_rad": math.radians(89.0)},
    }
    want = {name: _store({"m": t}).metres_to_map_frac(4.0, 4.0, "m") is None
            for name, t in cases.items()}
    assert sum(want.values()) == len(cases) - 1, "the fixture list is not what it claims"

    (tmp_path / "run.mjs").write_text(
        "import * as S from './stack_transform.mjs';\n"
        f"const CASES = {json.dumps(cases)};\n"
        "const out = {};\n"
        "for (const [k, t] of Object.entries(CASES)) {\n"
        "  const r = S.metresToMapFrac(t, 4.0, 4.0);\n"
        "  out[k] = r === null ? null : r;\n"
        "}\n"
        "console.log(JSON.stringify(out));\n",
        encoding="utf-8")
    res = subprocess.run([_NODE, str(tmp_path / "run.mjs")], capture_output=True,
                         text=True, encoding="utf-8", timeout=60)
    assert res.returncode == 0, res.stderr
    got = json.loads(res.stdout.strip().splitlines()[-1])

    for name in cases:
        assert (got[name] is None) == want[name], (
            f"{name}: python says {'no fraction' if want[name] else 'a fraction'}, "
            f"stack_transform.js says {got[name]}"
        )


# ── the two repair paths carry it instead of refusing it ─────────────────────

# ── the backfill ─────────────────────────────────────────────────────────────

class TestTheShearSignBackfill:
    """`shear_rad` reached disk unsigned. This recovers the sign, once.

    Only from the solved affine `_m`, because that is the only thing that
    still holds it. A map whose matrix has since been nulled — any click on
    ±15°, Scale ±, X-stretch or Reset does that — has no sign to recover, and
    a decomposed stack's apparent lean is the anchor's anisotropy rather than
    the map's placement, so writing it would bake a degraded anchor's error
    into the record permanently.
    """

    @staticmethod
    def _scene(stack_overrides: dict | None = None, stored: dict | None = None):
        master = {"id": "master", "floor_id": "main", "name": "Ground",
                  "image": {"width": 1600, "height": 1200},
                  "stack": {"is_master": True, "scale": 1.0, "scale_x_adj": 1.0,
                            "ref_ar": 0.75, "rotation": 0, "x_offset": 0, "y_offset": 0}}
        skew = _affine_map(*_AFFINES["minus 5 deg lean"], mid="skew")
        skew["name"] = "Skewed"
        skew["stack"]["is_master"] = False
        skew["stack"].update(stack_overrides or {})
        transforms = {
            "master": {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
                       "scale_y_m": 15.0, "rotation_rad": 0.0, "floor_id": "main",
                       "reference_measurements": [{"m": 1}]},
            "skew": {"origin_x_m": 1.0, "origin_y_m": 2.0, "scale_x_m": 5.0,
                     "scale_y_m": 5.0, "rotation_rad": 0.0, "floor_id": "main",
                     **(stored or {})},
        }
        return [master, skew], transforms

    @pytest.mark.asyncio
    async def test_it_recovers_the_sign_from_the_matrix(self) -> None:
        from custom_components.padspan_ha.migrations import _backfill_shear_sign

        maps, transforms = self._scene()
        mdl = _store(transforms)
        anchor = fabric_truth.measure_world_gauge(maps, mdl)
        out = await _backfill_shear_sign(mdl, maps, anchor)
        assert out["shear_signed"] == 1
        sigma = mdl.data["map_transforms"]["skew"]["shear_rad"]
        assert sigma < 0, "the matrix leans the other way; the sign is the point"
        assert abs(sigma) == pytest.approx(math.radians(5.0), abs=1e-4)

    @pytest.mark.asyncio
    async def test_it_completes_the_unsigned_value_already_on_disk(self) -> None:
        """The state a real install is in: `dict(stack_t)` put the magnitude on
        disk through an `abs()`, and nothing has ever read it. A stored value
        whose magnitude matches the matrix while its sign does not is provably
        that `abs()` — no other producer of the field has existed."""
        from custom_components.padspan_ha.migrations import _backfill_shear_sign

        maps, transforms = self._scene(stored={"shear_rad": round(math.radians(5.0), 6)})
        mdl = _store(transforms)
        anchor = fabric_truth.measure_world_gauge(maps, mdl)
        out = await _backfill_shear_sign(mdl, maps, anchor)
        assert out["shear_signed"] == 1
        assert mdl.data["map_transforms"]["skew"]["shear_rad"] < 0

    @pytest.mark.asyncio
    async def test_a_small_wrong_signed_lean_is_repaired_not_waved_through(self) -> None:
        """1e-6 is "are these the same number", not "are these close enough".

        The stored value is compared against the matrix's twice: once to ask
        whether it is already right, and once to ask whether it is this
        codebase's own `abs()` output. Both are IDENTITY questions — no other
        producer of the field has ever existed — so the tolerance is a float
        epsilon and not a physical one, and it has no business tracking any
        of the angular tolerances elsewhere in this file.

        Loosened to 1e-1 it reads a small lean recorded the wrong way round as
        "already signed and already right" and leaves it: up to 0.1 rad of
        wrong-signed lean, which is the metres measured at the bottom.
        """
        from custom_components.padspan_ha.migrations import _backfill_shear_sign

        maps, transforms = self._scene()
        # 2.5°, which is small enough that the stored +σ and the matrix's −σ
        # are 0.087 rad apart — inside a 1e-1 tolerance, and nowhere near 1e-6.
        _s, _c = math.sin(math.radians(2.5)), math.cos(math.radians(2.5))
        maps[1]["stack"]["_m"] = [1.0, _s, 0.0, _c / 0.75]
        mdl = _store(transforms)
        anchor = fabric_truth.measure_world_gauge(maps, mdl)
        sigma = fabric_truth.legacy_stack_metre_transform(maps[1], anchor)["shear_rad"]
        transforms["skew"]["shear_rad"] = round(abs(sigma), 6)
        assert sigma < 0 and 2 * abs(sigma) < 1e-1, (
            "the fixture no longer sits inside the tolerance it is guarding"
        )

        out = await _backfill_shear_sign(mdl, maps, anchor)
        assert out["shear_signed"] == 1, "a wrong-signed lean was waved through"
        assert mdl.data["map_transforms"]["skew"]["shear_rad"] < 0

        # …and the control: a lean this size recorded the wrong way round is
        # worth over a metre on a 15 m axis.
        right = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
                 "scale_y_m": 15.0, "rotation_rad": 0.0, "shear_rad": sigma}
        moved = math.hypot(*(a - b for a, b in zip(
            _store({"m": right}).map_frac_to_metres(1.0, 1.0, "m"),
            _store({"m": {**right, "shear_rad": -sigma}}).map_frac_to_metres(1.0, 1.0, "m"))))
        assert moved > 1.0, f"the unrepaired sign is only worth {moved:.4f} m"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("deg,metres", [(5.0, 4.1036), (20.0, 11.6554),
                                           (30.0, 16.2785)])
    async def test_the_second_tolerance_is_an_identity_check_too(self, deg, metres) -> None:
        """The OTHER 1e-6, and it asks the same identity question.

        `abs(stored - abs(sigma)) > 1e-6` is "is this number our own `abs()`
        output" — the only thing that makes completing it a repair rather than
        an overwrite. Loosened to 1e-1 it says yes to a number this codebase
        never wrote, and replaces it with the matrix's SIGNED lean: a stored
        value sitting just inside the band is flipped to the other side of
        square, so the write is worth about twice the lean plus the tolerance,
        and it is a migration — it runs once, unattended, with the old value
        gone.

        `test_a_small_wrong_signed_lean_is_repaired_not_waved_through` above
        guards the first 1e-6, which fails the other way (a repair skipped).
        This one fails as damage.
        """
        from custom_components.padspan_ha.migrations import _backfill_shear_sign

        maps, transforms = self._scene()
        _s, _c = math.sin(math.radians(deg)), math.cos(math.radians(deg))
        maps[1]["stack"]["_m"] = [1.0, _s, 0.0, _c / 0.75]      # leans -deg
        # A 20 m x 15 m record, so the control below reads in house metres.
        transforms["skew"]["scale_x_m"] = 20.0
        transforms["skew"]["scale_y_m"] = 15.0
        mdl = _store(transforms)
        anchor = fabric_truth.measure_world_gauge(maps, mdl)
        sigma = fabric_truth.legacy_stack_metre_transform(maps[1], anchor)["shear_rad"]
        assert sigma < 0, "the fixture no longer leans the other way"

        # A number no producer in this codebase has ever written: 1e-1 of a
        # radian away from the matrix's magnitude, which is five orders of
        # magnitude outside the identity tolerance that decides.
        stored = round(abs(sigma) + 0.0999, 6)
        mdl.data["map_transforms"]["skew"]["shear_rad"] = stored

        out = await _backfill_shear_sign(mdl, maps, anchor)
        assert out["shear_signed"] == 0, (
            "a stored lean the migration cannot account for was overwritten"
        )
        assert mdl.data["map_transforms"]["skew"]["shear_rad"] == stored

        # …and the control: what that overwrite is worth on this map.
        base = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
                "scale_y_m": 15.0, "rotation_rad": 0.0}
        moved = fabric_truth.placement_disagreement_m(
            {**base, "shear_rad": stored}, {**base, "shear_rad": sigma})
        assert moved == pytest.approx(metres, abs=1e-2), f"{moved:.4f} m"

    @pytest.mark.asyncio
    async def test_it_leaves_a_number_it_cannot_account_for_alone(self) -> None:
        from custom_components.padspan_ha.migrations import _backfill_shear_sign

        maps, transforms = self._scene(stored={"shear_rad": 0.4})
        mdl = _store(transforms)
        anchor = fabric_truth.measure_world_gauge(maps, mdl)
        out = await _backfill_shear_sign(mdl, maps, anchor)
        assert out["shear_signed"] == 0
        assert mdl.data["map_transforms"]["skew"]["shear_rad"] == 0.4

    @pytest.mark.asyncio
    async def test_a_map_whose_matrix_was_nulled_is_counted_not_guessed_at(self) -> None:
        """Reset, ±15°, Scale ± and X-stretch all write `_m: null`, and the map
        keeps no record that it ever had one. A map that HAS a recorded lean
        and no matrix left to sign it is the honest loss in this backfill: it
        is reported, and its unsigned number is left exactly as it was rather
        than guessed at from a decomposed stack that has no lean of its own.
        """
        from custom_components.padspan_ha.migrations import _backfill_shear_sign

        maps, transforms = self._scene(
            stack_overrides={"_m": None, "_m_ar": None, "scale": 1.0,
                             "scale_x_adj": 1.0, "rotation": 20.0},
            stored={"shear_rad": 0.087266})
        mdl = _store(transforms)
        anchor = fabric_truth.measure_world_gauge(maps, mdl)
        out = await _backfill_shear_sign(mdl, maps, anchor)
        assert out == {"shear_signed": 0, "shear_no_matrix": 1, "shear_over_tol": 0}
        assert mdl.data["map_transforms"]["skew"]["shear_rad"] == 0.087266

    @pytest.mark.asyncio
    async def test_an_ordinary_unsheared_map_is_not_reported_as_damage(self) -> None:
        """No matrix AND no recorded lean is not a loss — it is a map that was
        never sheared. Counting those would report every plain floor plan in
        the house as something the backfill could not do."""
        from custom_components.padspan_ha.migrations import _backfill_shear_sign

        maps, transforms = self._scene(
            stack_overrides={"_m": None, "_m_ar": None, "scale": 1.0,
                             "scale_x_adj": 1.0, "rotation": 0.0})
        mdl = _store(transforms)
        anchor = fabric_truth.measure_world_gauge(maps, mdl)
        out = await _backfill_shear_sign(mdl, maps, anchor)
        assert out == {"shear_signed": 0, "shear_no_matrix": 0, "shear_over_tol": 0}
        assert "shear_rad" not in mdl.data["map_transforms"]["skew"]

    @pytest.mark.asyncio
    async def test_it_counts_the_placements_beyond_the_tolerance(self) -> None:
        from custom_components.padspan_ha.migrations import _backfill_shear_sign

        maps, transforms = self._scene()
        mdl = _store(transforms)
        anchor = fabric_truth.measure_world_gauge(maps, mdl)
        out = await _backfill_shear_sign(mdl, maps, anchor)
        assert out["shear_over_tol"] == 1, (
            "5 degrees is 0.087 rad, four times RECORD_ISO_TOL — the owner is "
            "entitled to know how many of their maps are that far off square"
        )

    @staticmethod
    def _fab(marker: list[str] | None = None):
        from custom_components.padspan_ha.fabric_store import FabricStore
        from custom_components.padspan_ha.migrations import MARKER

        fab = FabricStore.__new__(FabricStore)
        fab.hass = MagicMock()
        fab.store = AsyncMock()
        fab.data = {"floors": {}, "history": [], "scanner_positions_m": {},
                    "beacon_positions_m": {}, "rf_barriers_m": []}
        if marker is not None:
            fab.data[MARKER] = marker
        return fab

    @pytest.mark.asyncio
    async def test_the_migration_actually_runs_it(self) -> None:
        """WIRED, not merely callable.

        Every other test in this class calls `_backfill_shear_sign` directly,
        so unhooking step 9 from `async_run_photo_divorce` left all seven of
        them green — and the marker was set from the list of OUTSTANDING steps
        rather than the ones that ran, so a box that skipped the backfill was
        told it had done it. A marker is one-way: every unsigned σ on that
        disk would stay unsigned forever.

        The install here is the one the backfill was written for. It upgraded
        through an earlier release, so PHOTO_DIVORCE is already marked and
        step 1 is not along to rewrite the whole record — the sign has to come
        from step 9 or from nowhere.

        Confirmed as cover by mutation: deleting the `if anchor and SHEAR_SIGN
        in todo:` block from `async_run_photo_divorce` fails this with
        `assert 0 == 1`. And `done |= ran` reverted to `done |= todo` fails
        `test_without_an_anchor_the_step_stays_on_the_todo_list` and
        `test_a_step_whose_store_is_missing_is_not_marked_done` — the marker
        can no longer be set for a step that did not run.
        """
        from custom_components.padspan_ha.migrations import (
            MARKER, PHOTO_DIVORCE, SHEAR_SIGN, async_run_photo_divorce,
        )

        maps, transforms = self._scene(stored={"shear_rad": round(math.radians(5.0), 6)})
        mdl = _store(transforms)
        ms = maps_store_with(maps)
        fab = self._fab([PHOTO_DIVORCE])
        assert mdl.data["map_transforms"]["skew"]["shear_rad"] > 0, "fixture is signed already"

        stats = await async_run_photo_divorce(MagicMock(), mdl, ms, fab, None, migration_backup)

        assert stats["shear_signed"] == 1
        assert mdl.data["map_transforms"]["skew"]["shear_rad"] < 0, (
            "the migration did not run the backfill — the matrix leans the "
            "other way and the record still says it leans this way"
        )
        assert SHEAR_SIGN in fab.data[MARKER]

    @pytest.mark.asyncio
    async def test_without_an_anchor_the_step_stays_on_the_todo_list(self) -> None:
        """A step that could not run has not run. There is no world frame to
        measure a lean against until a map is measured, and installs measure
        their first map some time after they install the release."""
        from custom_components.padspan_ha.fabric_store import FabricStore
        from custom_components.padspan_ha.migrations import (
            MARKER, SHEAR_SIGN, async_run_photo_divorce,
        )

        fab = FabricStore.__new__(FabricStore)
        fab.hass = MagicMock()
        fab.store = AsyncMock()
        fab.data = {"floors": {}, "history": [], "scanner_positions_m": {},
                    "beacon_positions_m": {}, "rf_barriers_m": []}
        ms = maps_store_with([])        # nothing measured — no anchor
        await async_run_photo_divorce(MagicMock(), _store({}), ms, fab, None, migration_backup)
        assert SHEAR_SIGN not in fab.data[MARKER]
        assert MARKER in fab.data and fab.data[MARKER], "the other steps still ran"


# ── a crop keeps the picture it kept ─────────────────────────────────────────

def _sheared_map_and_record(sigma_deg: float = 5.0):
    """A 20 m x 15 m map leaning σ, and the map dict a crop is handed."""
    t = {"origin_x_m": 3.0, "origin_y_m": -1.0, "scale_x_m": 20.0, "scale_y_m": 15.0,
         "rotation_rad": 0.25, "shear_rad": math.radians(sigma_deg), "floor_id": "main",
         "origin_anchored": True,
         "reference_measurements": [{"p1": [0.1, 0.5], "p2": [0.6, 0.5],
                                     "distance_m": 10.0, "px_per_meter": 80.0}]}
    m = {"id": "m", "floor_id": "main", "name": "Ground",
         "image": {"width": 1600, "height": 1200},
         "stack": {"is_master": True, "scale": 1.0, "scale_x_adj": 1.0, "ref_ar": 0.75,
                   "rotation": 0.0, "x_offset": 0.0, "y_offset": 0.0},
         "calibration": {"mode": "manual", "px_per_meter": 80.0, "reference_points": []},
         "receivers": [], "beacons": []}
    return m, t


# ── the rebuild refuses a lean it cannot write down ──────────────────────────

# ── a payload that does not mention σ has not restated it ────────────────────

_SHEARED_RECORD = {"origin_x_m": 4.0, "origin_y_m": 5.0, "scale_x_m": 10.0,
                   "scale_y_m": 10.0, "rotation_rad": 0.3, "shear_rad": -0.1161,
                   "floor_id": "main", "origin_anchored": True}


_FIVE_FIELD_SAVE = {"origin_x_m": 4.0, "origin_y_m": 5.0, "scale_x_m": 10.5,
                    "scale_y_m": 10.5, "rotation_rad": 0.3, "floor_id": "main"}


@pytest.mark.asyncio
async def test_the_five_field_save_survives_the_endpoint_it_is_posted_to() -> None:
    """Save Scale posts to `padspan_ha/fabric_map_transform_set`, and not one
    test in this suite named that endpoint.

    Everything above measures `async_set_map_transform` directly, so the whole
    rule was defeatable by a single `transform.setdefault("shear_rad", 0)` in
    the handler between the button and the store — a line that reads like
    defaulting a missing key and squares up every sheared map on the box, with
    nothing looking at it.
    """
    from custom_components.padspan_ha.const import DATA_MODEL, DOMAIN
    from custom_components.padspan_ha.ws_fabric import ws_fabric_map_transform_set

    mdl = _store({"m": dict(_SHEARED_RECORD)})
    hass = MagicMock()
    hass.data = {DOMAIN: {DATA_MODEL: mdl}}
    conn = MagicMock()
    await ws_fabric_map_transform_set(
        hass, conn, {"id": 1, "map_id": "m", "transform": dict(_FIVE_FIELD_SAVE)})

    conn.send_error.assert_not_called()
    assert mdl.data["map_transforms"]["m"]["shear_rad"] == pytest.approx(-0.1161), (
        "the endpoint straightened the map on the way through"
    )


# ── the panel that shows two placements disagreeing ──────────────────────────

# The record leans one way and the stack leans the other. It used to lean
# -0.0873 against a stack saying radians(-5) = -0.0872665 — the SAME NUMBER to
# four decimal places, and both assertions below passed only on `approx`'s
# default 1e-6 relative tolerance. A panel whose whole job is to show two
# placements disagreeing was being proved able to show two that agree.
_PANEL_SYSTEM_SIGMA = 0.31


# ── the two migration steps write σ under opposite conditions, on purpose ────

class TestWhoMayWriteSigmaDuringTheUpgrade:
    """Step 1 of the migration copies a SIGNED σ onto every disagreeing map.
    Step 9 refuses to write σ onto a map that has no solved matrix of its own.

    Read as one policy about one field, that looks like a contradiction. They
    are not one policy, because they are not the same operation:

      * Step 1 REPLACES a placement that provably disagrees with the stack.
        Its output has to be internally consistent with what the renderer
        draws, and a map placed by a solved affine really does lean, so the
        lean really is part of where the map is drawn. Storing five of the six
        fields is the record R1 exists to stop.
      * Step 9 EDITS one field of a record that is otherwise trusted, and
        re-derives nothing afterwards. A σ it did not read off the map's own
        matrix would move every pin on that map without repairing anything.

    THE RULE, written down once: σ is written WHOLE-RECORD, or from the map's
    OWN matrix. It is never inferred onto a record in place.

    R2 removed the case that made this hardest to state. Step 9's old reason
    was that a decomposed stack's σ is "the ANCHOR's anisotropy showing
    through a rotation" — a lean the world frame invented, which step 1 had to
    store (the renderer really drew it) and step 9 had to refuse (it was not
    the map's). One gauge cannot invent one: see
    `test_the_gauge_cannot_manufacture_shear_at_any_rotation`. So the two
    fixtures below are different maps rather than two readings of one, and
    step 9's refusal is now about a map with no matrix, full stop.

    Only installs that have never run photo-divorce are affected either way.
    """

    # A 5° lean, as a solved affine. The columns are [1, 0] and
    # [-sin 5°, cos 5°] — a real Point Align result, not a frame artefact.
    _LEAN_RAD = math.radians(5.0)

    @classmethod
    def _leaning_scene(cls):
        """A map genuinely placed with a lean, beside a well-formed master.

        Point Align wrote the matrix, so the lean is the map's own placement
        and step 1 has to carry it into the record it replaces.
        """
        lean = cls._LEAN_RAD
        master = {"id": "master", "floor_id": "main", "name": "Ground",
                  "image": {"width": 1600, "height": 1200},
                  "stack": {"is_master": True, "scale": 1.0, "scale_x_adj": 1.0,
                            "ref_ar": 0.75, "rotation": 0, "x_offset": 0, "y_offset": 0}}
        turned = {"id": "turned", "floor_id": "main", "name": "Turned",
                  "image": {"width": 1600, "height": 1200},
                  # stack_world_xform's affine branch reads the world
                  # columns as (a, ar·c) and (b, ar·d), so the y column is
                  # divided by ar to come out at the lean asked for.
                  "stack": {"_m": [0.6, -0.6 * math.sin(lean),
                                   0.0, 0.6 * math.cos(lean) / 0.75],
                            "_m_ar": 0.75, "ref_ar": 0.75,
                            "x_offset": 0.2, "y_offset": 0.1}}
        transforms = {
            "master": {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
                       "scale_y_m": 15.0, "rotation_rad": 0.0,
                       "floor_id": "main", "reference_measurements": [{"m": 1}]},
            # Nowhere near the stack — so step 1 repairs it rather than
            # counting it already correct.
            "turned": {"origin_x_m": 40.0, "origin_y_m": 40.0, "scale_x_m": 5.0,
                       "scale_y_m": 5.0, "rotation_rad": 0.0, "floor_id": "main"},
        }
        return [master, turned], transforms

    @staticmethod
    def _decomposed_scene():
        """The same shape with a plain rotated stack and NO matrix.

        This is the fixture that used to carry a degraded anchor, and it is
        kept because it is the map step 9 must leave alone: no matrix, no sign
        to recover. What has changed is that its stack no longer yields a lean
        at all, so there is nothing left to refuse.
        """
        master = {"id": "master", "floor_id": "main", "name": "Ground",
                  "image": {"width": 1600, "height": 1200},
                  "stack": {"is_master": True, "scale": 1.0, "scale_x_adj": 1.0,
                            "ref_ar": 0.75, "rotation": 0, "x_offset": 0, "y_offset": 0}}
        turned = {"id": "turned", "floor_id": "main", "name": "Turned",
                  "image": {"width": 1600, "height": 1200},
                  "stack": {"is_master": False, "scale": 0.6, "scale_x_adj": 1.0,
                            "ref_ar": 0.75, "rotation": 30.0,
                            "x_offset": 0.2, "y_offset": 0.1}}
        transforms = {
            "master": {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
                       "scale_y_m": 15.0, "rotation_rad": 0.0,
                       "floor_id": "main", "reference_measurements": [{"m": 1}]},
            "turned": {"origin_x_m": 40.0, "origin_y_m": 40.0, "scale_x_m": 5.0,
                       "scale_y_m": 5.0, "rotation_rad": 0.0, "floor_id": "main"},
        }
        return [master, turned], transforms

    @pytest.mark.asyncio
    async def test_step_1_writes_it_because_it_is_replacing_the_whole_record(self) -> None:
        from custom_components.padspan_ha.migrations import (
            MARKER, SHEAR_SIGN, async_run_photo_divorce,
        )

        maps, transforms = self._leaning_scene()
        mdl = _store(transforms)
        seed_world_gauge(mdl, maps)
        ms = maps_store_with(maps)
        # SHEAR_SIGN pre-marked: step 1 is the only thing that may write σ here.
        fab = TestTheShearSignBackfill._fab([SHEAR_SIGN])
        anchor = fabric_truth.measure_world_gauge(maps, mdl)
        assert anchor["source_map_id"] == "master", anchor
        # The lean under test is the MAP's, from its own solved matrix.
        assert abs(fabric_truth.legacy_stack_metre_transform(
            maps[1], anchor)["shear_rad"]) == pytest.approx(self._LEAN_RAD, abs=1e-6)

        # Where the LEGACY renderer drew it, captured BEFORE the run: step 13
        # converts the stack into the record and then deletes it, so after the
        # migration there is no legacy stack left to ask.
        drawn = [_drawn(maps[1], fx, fy, anchor) for fx, fy in _FRACS]

        stats = await async_run_photo_divorce(MagicMock(), mdl, ms, fab, None, migration_backup)
        assert "Turned" in stats["maps_repaired"]
        assert SHEAR_SIGN in fab.data[MARKER] and stats["shear_signed"] == 0, (
            "step 9 ran after all — this test is not measuring step 1")

        t = mdl.data["map_transforms"]["turned"]
        assert t["shear_rad"] != 0.0, "step 1 stored five of the six fields"
        # ...and the direction is the point: the repaired record puts the map
        # where the renderer draws it.
        with_sigma = max(math.hypot(*(g - e for g, e in zip(
            _store({"turned": t}).map_frac_to_metres(fx, fy, "turned"), d)))
            for (fx, fy), d in zip(_FRACS, drawn))
        five = {k: v for k, v in t.items() if k != "shear_rad"}
        without = max(math.hypot(*(g - e for g, e in zip(
            _store({"turned": five}).map_frac_to_metres(fx, fy, "turned"), d)))
            for (fx, fy), d in zip(_FRACS, drawn))
        # 6.3e-05 m with it, 0.47 m without — four orders of magnitude, and
        # the wrong one is most of a metre off on a 12 m map.
        assert with_sigma < 1e-3 < 0.1 < without, (with_sigma, without)

    @pytest.mark.asyncio
    async def test_step_9_leaves_a_map_with_no_matrix_alone(self) -> None:
        """The other half of the rule. An in-place edit may only take σ from
        the map's own matrix, and this map has none — so its record keeps
        whatever it already said.

        And there is nothing for it to have taken: with one gauge the rotated
        decomposed stack yields σ = 0 exactly, where a degraded anchor used to
        hand it a lean the map did not have.
        """
        from custom_components.padspan_ha.migrations import _backfill_shear_sign

        maps, transforms = self._decomposed_scene()
        mdl = _store(transforms)
        seed_world_gauge(mdl, maps)
        anchor = fabric_truth.measure_world_gauge(maps, mdl)
        assert fabric_truth.legacy_stack_metre_transform(maps[1], anchor)["shear_rad"] == 0.0
        out = await _backfill_shear_sign(mdl, maps, anchor)
        assert out["shear_signed"] == 0
        assert "shear_rad" not in mdl.data["map_transforms"]["turned"]
