# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard P6: people figures and beacon and scanner looks in the 3D file, saved by house3d_edit on the engine's
database.

The cases came from the legacy file tests/test_house3d_figures.py, which called the websocket handler with a
connection and wrote the 3D file to disk through a stand-in for Home Assistant's store. Each case here keeps its legacy
name, its docstring and each assertion that has an engine form. The tracked ids of a beacon and a scanner are made-up
addresses of the form 02:00:00:5A:5A:NN, in place of the legacy case's own.

What stays in the legacy file: the usage report, and the scan of the product's files for each reader of the figures.
"""
from __future__ import annotations

import pytest

from padspan_engine import house3d_builders as B
from tests.engine.house3d_commands import _edit, _engine, _saves, _seed, _stored, database  # noqa: F401


def _figure(**params):
    fig = B.data()["figure"]
    base = {p["key"]: p["def"] for p in fig["params"]}
    base["colors"] = dict(fig["colors"])
    return {"params": {**base, **params}, "origin": "build"}


def _p(kind: str) -> dict:
    """The first FIGURE setting of a type."""
    return next(p for p in B.data()["figure"]["params"] if p["type"] == kind)


_LOOK = {"recipe": {"kind": "tag", "params": {"form": "puck"}, "colors": ["#ffffff"],
                    "width_m": 0.04, "depth_m": 0.04, "height_m": 0.008},
         "library_id": None, "submission_id": None}
_BEACON = "ble:02:00:00:5A:5A:01"
_SCANNER = "02:00:00:5A:5A:02"


# ═══ figures ══════════════════════════════════════════════════════════════════

async def test_a_figure_is_saved_with_its_settings_checked(database, tmp_path):
    engine = _engine(database, tmp_path)
    num = _p("num")
    fig = _figure(**{num["key"]: num["max"] + 5})
    fig["params"]["colors"] = {n: "#ABCDEF" for n in fig["params"]["colors"]}
    out = await _edit(engine, figures={"person.alex": fig})
    saved = out["data"]["figures"]["person.alex"]
    assert saved["origin"] == "build"
    assert saved["params"][num["key"]] == num["max"], "numbers clamped"
    assert set(saved["params"]["colors"].values()) == {"#abcdef"}
    assert saved["params"] == B.clamp_figure(saved["params"]), "what the builders draw"
    assert (await _stored(engine))["figures"] == out["data"]["figures"]


async def test_a_setting_left_out_is_its_default(database, tmp_path):
    engine = _engine(database, tmp_path)
    out = await _edit(engine, figures={"person.jordan": {"params": {}, "origin": "photo"}})
    assert out["data"]["figures"]["person.jordan"]["params"] == B.clamp_figure({})


async def test_a_figure_from_before_the_lifelike_body_stays_simple(database, tmp_path):
    """2026-12-12: a figure can be lifelike (arms, legs, clothes, a walk). One saved before has no word for its body:
    it reads as the simple one it was, and saving it again keeps it so. Only a figure that says lifelike is."""
    engine = _engine(database, tmp_path)
    old = {"height_m": 1.8, "build": "medium", "hair": "short", "glasses": True, "hat": False,
           "colors": {"hair": "#3a2a1a", "skin": "#c8956d", "top": "#224466", "bottom": "#333333"}}
    assert B.clamp_figure(old)["style"] == "simple"
    saved = (await _edit(engine, figures={"person.alex": {"params": old, "origin": "build"}}))["data"]["figures"]["person.alex"]["params"]
    assert saved["style"] == "simple" and {k: saved[k] for k in old if k != "colors"} == {k: v for k, v in old.items() if k != "colors"}
    assert {k: saved["colors"][k] for k in old["colors"]} == old["colors"]
    spec = {p["key"]: p for p in B.data()["figure"]["params"]}
    assert spec["style"]["def"] == "simple" and spec["style"]["fresh"] == "lifelike"


async def test_a_lifelike_figure_keeps_its_clothes(database, tmp_path):
    engine = _engine(database, tmp_path)
    fig = _figure(style="lifelike", top="hoodie", bottom="skirt", beard=True)
    fig["params"]["colors"]["shoes"] = "#FF0000"
    saved = (await _edit(engine, figures={"person.alex": fig}))["data"]["figures"]["person.alex"]["params"]
    assert (saved["style"], saved["top"], saved["bottom"], saved["beard"], saved["colors"]["shoes"]) == ("lifelike", "hoodie", "skirt", True, "#ff0000")
    assert (await _stored(engine))["figures"]["person.alex"]["params"] == saved
    for key, bad in (("style", "real"), ("top", "cape"), ("bottom", "kilt")):
        out = await _edit(engine, figures={"person.alex": _figure(**{key: bad})})
        assert out.get("error") == "invalid" and key in out["message"], key


_BAD_FIGURES = {
    "a key that is not a person": {"light.alex": None},
    "a person with no name": {"person.": None},
    "a person in capitals": {"person.Alex": None},
    "an entry that is not an object": {"person.alex": "tall"},
    "no origin": {"person.alex": {"params": {}}},
    "an origin not photo or build": {"person.alex": {"params": {}, "origin": "library"}},
    "an extra key": {"person.alex": {"params": {}, "origin": "build", "shared": True}},
    "params not an object": {"person.alex": {"params": [], "origin": "build"}},
    "a setting FIGURE does not have": {"person.alex": {"params": {"likeness": "exact"}, "origin": "build"}},
    "a colour for a part FIGURE does not have": {"person.alex": {"params": {"colors": {"nails": "#000000"}},
                                                                  "origin": "build"}},
    "a colour that is not #rrggbb": {"person.alex": {"params": {"colors": {"top": "navy"}}, "origin": "build"}},
}


@pytest.mark.parametrize("why", sorted(_BAD_FIGURES))
async def test_a_bad_figure_is_refused_and_nothing_written(database, tmp_path, monkeypatch, why):
    engine = _engine(database, tmp_path)
    writes = _saves(monkeypatch)
    out = await _edit(engine, figures=_BAD_FIGURES[why])
    assert out.get("error") == "invalid", why
    assert writes == [] and await _stored(engine) is None


@pytest.mark.parametrize("make", ["choice", "num", "bool"])
async def test_wrong_values_for_figure_settings_are_refused(database, tmp_path, monkeypatch, make):
    engine = _engine(database, tmp_path)
    writes = _saves(monkeypatch)
    p = _p(make)
    bad = {"choice": "not-a-choice", "num": "1.8", "bool": "yes"}[make]
    out = await _edit(engine, figures={"person.alex": _figure(**{p["key"]: bad})})
    assert out.get("error") == "invalid" and p["key"] in out["message"]
    assert writes == []


async def test_at_most_fifty_figures(database, tmp_path):
    engine = _engine(database, tmp_path)
    many = {f"person.p{i}": _figure() for i in range(50)}
    assert len((await _edit(engine, figures=many))["data"]["figures"]) == 50
    out = await _edit(engine, figures={"person.one_more": _figure()})
    assert out.get("error") == "invalid" and "50" in out["message"]


async def test_removing_a_figure_removes_all_of_it_and_a_change_keeps_a_newer_padspans_keys(database, tmp_path):
    engine = _engine(database, tmp_path)
    await _seed(engine, {"schema": 1, "figures": {"person.alex": {**_figure(), "pose": "waving"},
                                                  "person.jordan": {**_figure(), "pose": "sitting"}}})
    out = await _edit(engine, figures={"person.alex": None, "person.jordan": _figure()})
    assert "person.alex" not in out["data"]["figures"], "deleting a figure removes its recipe"
    assert out["data"]["figures"]["person.jordan"]["pose"] == "sitting", "what this version doesn't know stays"


async def test_a_figure_whose_person_is_gone_stays_until_removed(database, tmp_path):
    """Nothing on the server removes a figure on its own: the people screen
    shows one whose person is gone as unlinked, with Remove."""
    engine = _engine(database, tmp_path)
    await _edit(engine, figures={"person.visitor": _figure()})
    assert engine.states.get("person.visitor") is None, "the engine's states hold no such person"
    out = await _edit(engine, lights={"light.kitchen": {"z_m": 2.0}})
    assert "person.visitor" in out["data"]["figures"]


# ═══ device looks, beside the 3D editor's heights ═══════════════════════════════

@pytest.mark.parametrize("key", [_BEACON, _SCANNER, "ble:pixel_tag_7", "sensor.hall_motion"])
async def test_a_look_is_saved_by_the_id_padspan_tracks_it_by(database, tmp_path, key):
    engine = _engine(database, tmp_path)
    out = await _edit(engine, devices={key: _LOOK})
    assert out["data"]["devices"][key] == _LOOK


async def test_a_height_and_a_look_are_kept_apart(database, tmp_path):
    engine = _engine(database, tmp_path)
    await _edit(engine, devices={"sensor.hall": {"z_m": 1.5}})
    out = await _edit(engine, devices={"sensor.hall": _LOOK})
    assert out["data"]["devices"]["sensor.hall"] == {"z_m": 1.5, **_LOOK}, "a look keeps the height"
    out = await _edit(engine, devices={"sensor.hall": None})
    assert out["data"]["devices"]["sensor.hall"] == _LOOK, "the editor's reset height keeps the look"
    await _edit(engine, devices={"sensor.hall": {"z_m": 2.0}})
    out = await _edit(engine, devices={"sensor.hall": {"recipe": None}})
    assert out["data"]["devices"]["sensor.hall"] == {"z_m": 2.0}, "removing the look keeps the height"
    out = await _edit(engine, devices={_BEACON: _LOOK})
    out = await _edit(engine, devices={_BEACON: {"recipe": None}})
    assert _BEACON not in out["data"]["devices"], "nothing left: the entry goes"


async def test_the_3d_editors_heights_work_as_before(database, tmp_path):
    engine = _engine(database, tmp_path)
    assert (await _edit(engine, devices={"sensor.t": {"z_m": 1.25}}))["data"]["devices"] == {"sensor.t": {"z_m": 1.25}}
    for bad in ({"sensor.t": {"z_m": 11}}, {"sensor.t": {"z_m": 1, "colour": "red"}}, {"sensor.t": {}},
                {_BEACON: {"z_m": 1.0}}):
        assert (await _edit(engine, devices=bad)).get("error") == "invalid", bad


_BAD_LOOKS = {
    "ids without a recipe": {"sensor.t": {"library_id": "lib_1"}},
    "a removed look with ids": {"sensor.t": {"recipe": None, "submission_id": "sub_1"}},
    "a recipe that is not an object": {"sensor.t": {**_LOOK, "recipe": "puck"}},
    "a kind in capitals": {"sensor.t": {**_LOOK, "recipe": {**_LOOK["recipe"], "kind": "Tag"}}},
    "no colours": {"sensor.t": {**_LOOK, "recipe": {**_LOOK["recipe"], "colors": []}}},
    "a bad colour": {"sensor.t": {**_LOOK, "recipe": {**_LOOK["recipe"], "colors": ["white"]}}},
    "seven colours": {"sensor.t": {**_LOOK, "recipe": {**_LOOK["recipe"], "colors": ["#ffffff"] * 7}}},
    "a size of 0": {"sensor.t": {**_LOOK, "recipe": {**_LOOK["recipe"], "width_m": 0}}},
    "a size over 8 m": {"sensor.t": {**_LOOK, "recipe": {**_LOOK["recipe"], "depth_m": 9}}},
    "a setting that is an object": {"sensor.t": {**_LOOK, "recipe": {**_LOOK["recipe"], "params": {"a": {"b": 1}}}}},
    "a key the recipe doesn't have": {"sensor.t": {**_LOOK, "recipe": {**_LOOK["recipe"], "where": "kitchen"}}},
    "a bad library id": {"sensor.t": {**_LOOK, "library_id": "../../etc"}},
    "a tracked id with a space": {"ble:AA BB": _LOOK},
}


@pytest.mark.parametrize("why", sorted(_BAD_LOOKS))
async def test_a_bad_look_is_refused_and_nothing_written(database, tmp_path, monkeypatch, why):
    engine = _engine(database, tmp_path)
    writes = _saves(monkeypatch)
    assert (await _edit(engine, devices=_BAD_LOOKS[why])).get("error") == "invalid", why
    assert writes == []
