"""'Set this plan's scale now' after an upload (owner, 2026-11-12), and its quiet reminder.

The server side RUN on test_plan_build_scale.py's synthetic house in the REAL
model and maps stores: the upload marks the plan (never an Outside one), the
hand measurement (one length or two) is read, previewed and saved through
Mapping → Edit → Measure's own writer as a hand measurement (no helper source,
no ledger, nothing for the helper's undo), Later ends it; the counters are
allowed, summed and labelled. The panel side is tests/js/scale_nudge.mjs, run
here: upload → nudge → measure → saved, Later, shown once, the reminder line,
nothing for non-admins, Sample or a wall screen, two lengths that disagree.

The case of Later and of the upload's mark is in tests/engine/test_ws_maps_scale_nudge.py, because the commands
maps_scale_nudge_end and maps_upload are the engine's.

The cases of the preview, the save, a save that cannot go, the first-scale stops and a sketch are in
tests/engine/test_ws_maps_scale_measure.py, and the case of a blank floor is in tests/engine/test_ws_maps_blank_create.py,
because the commands maps_scale_measure and maps_blank_create are the engine's.

The four cases of a room scan are in tests/engine/test_ws_maps_scan_create_part2.py, because the command
maps_scan_create is the engine's.
"""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from custom_components.padspan_ha import plan_ai as A
from custom_components.padspan_ha import telemetry as T
from custom_components.padspan_ha import ws_fabric as F
from custom_components.padspan_ha import ws_maps as WM
from custom_components.padspan_ha.const import DATA_SETTINGS, DOMAIN
from tests.test_house3d_edit import disk  # noqa: F401  (the on-disk store fixture)
from tests.test_plan_build import _call
from tests.test_house3d_store import _run
from tests.test_plan_build_scale import _setup


def await_none(coro):
    return _run(coro)

_ROOT = Path(__file__).resolve().parents[1]
_WWW = _ROOT / "custom_components" / "padspan_ha" / "www" / "padspan-ha"
_NODE = shutil.which("node")

# On the 1000 x 800 plan "n1": half its width is five metres (100 px/m), and half its height is four.
_ACROSS = {"p1": [0.1, 0.5], "p2": [0.6, 0.5], "text": "5 m"}
_DOWN = {"p1": [0.5, 0.1], "p2": [0.5, 0.6], "text": "4 m"}
_DOWN_OFF = {"p1": [0.5, 0.1], "p2": [0.5, 0.6], "text": "5 m"}     # the same 400 px called 5 m: 20 % apart


def _house(monkeypatch, tmp_path, disk, **kw):  # noqa: F811
    h, conn, mdl, ms, cal = _setup(monkeypatch, tmp_path, disk, **kw)
    # No AI, no plan tools: the hand measurement needs none of the helper's switches or Claude.
    h.data[DOMAIN][DATA_SETTINGS].data.update(atlas_3d_ai_task_entity="", ai_plans_enabled=False, ai_plan_build_enabled=False)
    ms.get_map("n1")["scale_nudge"] = True
    return h, conn, mdl, ms, cal


def test_the_save_is_never_the_helpers_to_take_back(monkeypatch, tmp_path, disk):  # noqa: F811
    from custom_components.padspan_ha import ws_plan_ai as WP
    h, conn, mdl, ms, cal = _house(monkeypatch, tmp_path, disk)
    _call(WM.ws_maps_scale_measure, h, conn, map_id="n1", measures=[dict(_ACROSS)], save=True)
    assert not (_run(A.async_get_store(h)).data.get("scale_batches") or {})   # no ledger entry: nothing of the helper's
    out = _call(WP.ws_plan_build_scale_undo, h, conn, map_id="n1", via="wizard")
    assert out["ok"] is False and out["code"] == "nothing_to_undo" and mdl.map_transform("n1")["scale_x_m"] == 10.0


def test_any_first_scale_ends_the_wait_so_a_scale_taken_back_never_brings_it_back(monkeypatch, tmp_path, disk):  # noqa: F811
    """Review 2026-11-11: Measure's Save (and the helper's) ended nothing, so the helper's Undo brought the upload's
    screen back saying the plan "is uploaded". The one writer every first scale comes through ends it."""
    from custom_components.padspan_ha import ws_plan_ai as WP
    h, conn, mdl, ms, cal = _house(monkeypatch, tmp_path, disk)
    _run(F.async_write_measured_transform(h, "n1", {"scale_x_m": 10.0, "scale_y_m": 8.0, "reference_measurements": []}))
    assert "scale_nudge" not in ms.get_map("n1")                     # Mapping → Edit → Measure's write
    h, conn, mdl, ms, cal = _setup(monkeypatch, tmp_path, disk)           # the helper's house, as its own tests set it up
    ms.get_map("n1")["scale_nudge"] = True
    out = _call(WP.ws_plan_build_scale_save, h, conn, map_id="n1", sig="nn", measures=[dict(_ACROSS)], source="guided", via="wizard")
    assert out["ok"] is True and "scale_nudge" not in ms.get_map("n1")   # the helper's
    assert _call(WP.ws_plan_build_scale_undo, h, conn, map_id="n1", via="wizard")["ok"] is True
    assert mdl.map_transform("n1") is None and "scale_nudge" not in ms.get_map("n1")


def test_the_counters_are_allowed_summed_and_labelled():
    # 2026-11-13: the screen is every plan's first scale (D1); at Save, which door it came through (scale_nudge.DOORS).
    doors = ("upload", "setup", "getting_started", "wizard", "reminder", "plans", "stack")
    words = {f"scale_nudge:{k}" for k in ("shown", "first_end", "both_ends", "typed", "refused", "not_to_scale", "per_axis", "measured_one", "measured_two", "later", "reminder_measure")} | {f"scale_nudge:via_{d}" for d in doors}
    assert T.SCALE_NUDGE_EVENTS == words and all(T.event_allowed(e) for e in words)
    if not (_ROOT / "server" / "telemetry_summary.py").is_file():
        pytest.skip("no server/ in this tree (the Bright derivation carries none)")
    spec = importlib.util.spec_from_file_location("telemetry_summary", _ROOT / "server" / "telemetry_summary.py")
    S = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(S)
    assert set(S._SCALE_NUDGE) == words
    js = (_WWW / "views" / "scale_nudge.js").read_text(encoding="utf-8")
    sent = set(re.findall(r'tel\(ctx, "([a-z_]+)"\)', js)) | set(re.findall(r'"(measured_[a-z]+)"', js))
    m = re.search(r"export const DOORS = Object\.freeze\(\[([^\]]*)\]\)", js)
    assert m and tuple(re.findall(r'"([a-z_]+)"', m.group(1))) == doors and 'tel(ctx, "via_" + opts.door)' in js
    sent |= {f"via_{d}" for d in doors}
    assert {f"scale_nudge:{w}" for w in sent} == words
    ib = (_WWW / "views" / "installbase.js").read_text(encoding="utf-8")
    assert all(f"{k}:" in ib for k in ("measured_one", "measured_two", "reminder_measure", *T.SCALE_NUDGE_STEPS, *T.SCALE_NUDGE_SKETCH, *(f"via_{d}" for d in doors))) and 'a === "scale_nudge"' in ib
    # Mapping → Upload's own words (2026-11-15): the panel sends exactly the allowed ones, summed and labelled.
    up = {f"plan_upload:{k}" for k in T.PLAN_UPLOAD_WORDS}
    dr = {f"wizard_draw:{k}" for k in T.WIZARD_DRAW_WORDS}
    rg = {f"rough_plan:{k}" for k in T.ROUGH_PLAN_WORDS + T.ROUGH_PLAN_WALK + T.ROUGH_PLAN_SCAN + T.ROUGH_PLAN_FILE}
    assert T.PLAN_UPLOAD_EVENTS == up and T.WIZARD_DRAW_EVENTS == dr and T.ROUGH_PLAN_EVENTS == rg
    pc = {f"plan_carry:{k}" for k in T.PLAN_CARRY_WORDS}
    fs = {"fit_suggest:shown", "fit_suggest:none"}                # Align's "Suggest a fit"
    assert T.FIT_SUGGEST_EVENTS == fs and 'telemetryEvent("fit_suggest:" + w)' in (_WWW / "views" / "maps.js").read_text(encoding="utf-8")
    assert 'a === "fit_suggest"' in (_WWW / "views" / "installbase.js").read_text(encoding="utf-8")
    assert T.PLAN_CARRY_EVENTS == pc and set(S._PLAN_UPLOAD) == up | dr | rg | pc | fs and all(T.event_allowed(e) for e in up | dr | rg | pc | fs)
    cj = (_WWW / "views" / "plan_carry.js").read_text(encoding="utf-8")
    assert 'tel(ctx, "moved_" + k)' in cj and 'export const KINDS = Object.freeze(["rooms", "receivers", "points", "devices", "walls", "beacons", "zones"]);' in cj
    # held_back_receivers is the server's (plan_carry.carry_apply), never the panel's.
    assert set(re.findall(r'tel\(ctx, "([a-z_]+)"\)', cj)) | {f"moved_{k}" for k in ("rooms", "receivers", "points", "devices", "walls", "beacons", "zones")} \
        | {"held_back_receivers"} == set(T.PLAN_CARRY_WORDS)
    assert all(f"{k}:" in (_WWW / "views" / "installbase.js").read_text(encoding="utf-8") for k in T.PLAN_CARRY_WORDS)
    rj = (_WWW / "views" / "rough_plan.js").read_text(encoding="utf-8")
    sent_rg = set(re.findall(r'tel\(ctx, "([a-z_]+)"\)', rj)) | set(re.findall(r'KINDS = Object\.freeze\(\[([^\]]*)\]', rj)[0].replace('"', "").replace(" ", "").split(","))
    # Words the panel builds: the walk-through's screens ("walk_" + n), a refusal's reason, a scan's kind and walls band.
    assert 'once(ctx, "walk_" + (s.walk + 1))' in rj and 'tel(ctx, "scan_refused_" + (REFUSED[r && r.code] || "unreadable"))' in rj and 'tel(ctx, "scan_walls_" + wallsBand(' in rj
    built = ({f"walk_{n}" for n in range(2, 7)} | {f"scan_refused_{v}" for v in re.findall(r'(?:too_large|unreadable|not_scan|empty|need_size|unknown_room|several_rooms): "([a-z_]+)"', rj)}
             | {f"scan_walls_{b}" for b in re.findall(r'"(1_4|5_12|13_30|gt30)"', rj)} | {"scan_json", "scan_usdz", "scan_dxf"})
    # A scan's kind (2026-12-18: OpenPlan3D's DXF through the scan's own picker): JSON, DXF, else USDZ.
    assert 'tel(ctx, r.file === "json" ? "scan_json" : r.file === "dxf" ? "scan_dxf" : "scan_usdz");' in rj
    sent_rg |= set(re.findall(r'once\(ctx, "([a-z_]+)"\)', rj)) | built
    sent_rg.discard("scan_refused_size") or sent_rg.add("scan_refused_size")
    assert 'tel(ctx, r.placed.fit ? (r.placed.picked ? "scan_placed_picked" : r.placed.fits_both_ways ? "scan_placed_both" : "scan_placed") : "scan_unplaced");' in rj
    sent_rg |= {"scan_placed_picked", "scan_placed_both", "scan_placed", "scan_unplaced"}
    # Rooms on a scanned plan are drawn in the plan editor, which counts them through rough_plan.scanCounted.
    mj0 = (_WWW / "views" / "maps.js").read_text(encoding="utf-8")
    assert "export const scanCounted" in rj and all(f'ROUGH.scanCounted(ctx, "{w}")' in mj0 for w in ("scan_snap", "scan_room_used"))
    sent_rg |= {"scan_snap", "scan_room_used"}
    assert sent_rg == {e.split(":", 1)[1] for e in rg}, sorted(sent_rg ^ {e.split(":", 1)[1] for e in rg})
    assert all(f"{k}:" in ib for k in T.ROUGH_PLAN_WORDS + T.ROUGH_PLAN_WALK + T.ROUGH_PLAN_SCAN + T.ROUGH_PLAN_FILE) and 'a === "rough_plan"' in ib
    mj = (_WWW / "views" / "maps.js").read_text(encoding="utf-8")
    part = mj[mj.index("const _upTel"):mj.index('"Upload & Convert"')]
    sent_up = set(re.findall(r'_upTel\("([a-z_]+)"\)', part)) | set(re.findall(r'"(too_large|bad_picture|failed)"', part))
    assert sent_up == set(T.PLAN_UPLOAD_WORDS), sent_up
    assert all(f"{k}:" in ib for k in T.PLAN_UPLOAD_WORDS) and 'a === "plan_upload"' in ib
    assert set(re.findall(r'telemetryEvent\("wizard_draw:([a-z_]+)"\)', mj)) == set(T.WIZARD_DRAW_WORDS) and 'a === "wizard_draw"' in ib


@pytest.mark.skipif(_NODE is None, reason="node is not installed")
def test_the_panel_harness():
    res = subprocess.run([_NODE, str(_ROOT / "tests" / "js" / "scale_nudge.mjs"), str(_WWW)], capture_output=True, text=True, timeout=180)
    lines = [ln for ln in res.stdout.splitlines() if ln.startswith("{")]
    assert lines, f"the harness itself failed:\n{res.stderr[-3000:]}"
    out = json.loads(lines[-1])
    assert out["cases"] and not out["failures"], json.dumps(out["failures"], indent=1)


# ── A picture that is not to scale, and no picture at all (2026-11-16) ──────────────────────────────────────────────
def test_the_report_says_where_plans_came_from_and_how_far_each_kind_got():
    """Owner, 2026-11-16: "no maps means not purchasing": env.plans, words only, and the summary sets it against the tier."""
    P = lambda mid, kind=None, rooms=False, rx=False, floor="main": {"id": mid, "floor_id": floor, **({"kind": kind} if kind else {}),  # noqa: E731
                                                                      "room_bounds": {"A": {}} if rooms else {}, "receivers": [{"id": "r"}] if rx else []}
    sc = {"scale_x_m": 10.0, "scale_y_m": 8.0}
    maps = [P("a"), P("b", rooms=True), P("c", "scan", rooms=True, rx=True), P("d", "sketch"), P("e", "blank", rx=True), P("o", floor="__outside__", rooms=True),
            P("f"), P("g"), P("h")]
    tf = {"b": sc, "c": sc, "e": sc, "o": sc, "d": {"scale_x_m": 0}}
    got = T.plan_sources(maps, tf)
    assert got == {"picture": "rooms", "picture_n": "4_plus", "scan": "full", "scan_n": "1", "sketch": "unscaled", "sketch_n": "1", "blank": "receivers", "blank_n": "1"}
    assert T.plan_sources([], {}) == {} and T.plan_sources(None, None) == {} and T.plan_sources([P("o", floor="__outside__")], {}) == {}
    assert T.plan_sources([P("x", "something else")], {"x": sc}) == {"picture": "scaled", "picture_n": "1"}
    base = {"install_id": "", "env": {"plans": got}}
    T.assert_shareable(base)
    for bad in ({"picture": "nearly"}, {"house": "full"}, {"picture_n": "9"}, {}, {"picture": "full", "picture_n": 3}):
        with pytest.raises(ValueError, match="env.plans"):
            T.assert_shareable({"install_id": "", "env": {"plans": bad}})
    if not (_ROOT / "server" / "telemetry_summary.py").is_file():
        pytest.skip("no server/ in this tree (the Bright derivation carries none)")
    spec = importlib.util.spec_from_file_location("telemetry_summary", _ROOT / "server" / "telemetry_summary.py")
    S = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(S)
    assert tuple(S._PLAN_SOURCES) == T.PLAN_SOURCES and tuple(S._PLAN_STAGES) == T.PLAN_STAGES
    latest = {"i1": {"tier": "free", "env": {"plans": {"picture": "unscaled", "picture_n": "1"}}}, "i2": {"tier": "pro", "env": {"plans": got}},
              "i3": {"tier": "free", "env": {}}, "i4": {"tier": "trial", "env": {"plans": {"scan": "rooms", "scan_n": "1"}}}}
    text = "\n".join(S.plans_section(latest))
    assert "installs saying where their plans came from: 3 of 4" in text
    rows = {ln.split()[0]: ln.split()[1:] for ln in text.splitlines() if ln.strip().split()[:1] and ln.strip().split()[0] in ("picture", "scan", "sketch", "blank")}
    assert rows["picture"] == ["2", "1", "0", "0", "1", "0"] and rows["scan"] == ["2", "0", "0", "0", "1", "1"]
    tiers = [ln for ln in text.splitlines() if ln.strip().startswith(("none told", "unscaled", "rooms", "full"))]
    assert any(ln.split() == ["none", "told", "1", "0", "0"] for ln in tiers) and any(ln.split() == ["full", "0", "1", "0"] for ln in tiers), tiers
