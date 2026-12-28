# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The path of each floor plan's picture: padspan_ha/maps_image_urls on the engine, and image_path (ws_maps.py in the
engine package).

The legacy command answers a signed link for each picture. A signed link is for one user and one session, and Home
Assistant signs it, so the bridge signs. The engine's command answers the unsigned path of each picture, versioned on
the picture, and the bridge signs each path for the connection that asks.

The cases of image_path came from tests/test_map_image_privacy.py and tests/test_map_image_url.py, where the function
was in the bridge's map_image_view.py. That file imports the function from the engine's file now. The cases of the
signing, of the picture's view and of the panel stay in the legacy files.
"""
from __future__ import annotations

import ast
from pathlib import Path

from padspan_engine import commands
from padspan_engine import ws_maps as WM
from padspan_engine.const import DATA_MAPS, DOMAIN

from tests.engine.ws_maps_commands import IMAGE_URLS, call, house, opened, put_map, saves  # noqa: F401

_ROOT = Path(__file__).resolve().parents[2]
_VIEW = _ROOT / "custom_components" / "padspan_ha" / "map_image_view.py"


def _map(map_id: str = "a1b2", updated: str = "2026-10-19T08:00:00+00:00") -> dict:
    return {"id": map_id, "updated": updated,
            "image": {"filename": f"{map_id}.png", "sha256": "f00d" * 16}}


# ── the versioned path ────────────────────────────────────────────────────────

def test_the_path_is_versioned_on_the_picture() -> None:
    """Ported. tests/test_map_image_privacy.py, test_the_path_is_versioned_on_the_picture."""
    m = _map()
    assert WM.image_path(m) == "/api/padspan_ha/maps/image/a1b2?v=20261019T0800000"
    # No `updated`: the image's own hash versions it.
    m.pop("updated")
    assert WM.image_path(m) == "/api/padspan_ha/maps/image/a1b2?v=" + ("f00d" * 4)
    # A trim rewrites the PNG in place and bumps `updated`: a new address,
    # so a browser cannot show the pre-edit picture (issue #62).
    assert WM.image_path(_map(updated="a")) != WM.image_path(_map(updated="b"))


def test_no_image_no_path() -> None:
    """Ported. tests/test_map_image_privacy.py, test_no_image_no_path."""
    assert WM.image_path({"id": "x", "image": {}}) is None
    assert WM.image_path({"id": "x"}) is None
    assert WM.image_path({"image": {"filename": "x.png"}}) is None


def test_the_backend_versions_the_link() -> None:
    """Ported. tests/test_map_image_url.py, test_the_backend_versions_the_link. The version (map.updated, else the
    image sha256) is inside the path that the bridge signs."""
    m = {"id": "m1", "updated": "2026-01-01T00:00:00",
         "image": {"filename": "m1.png", "sha256": "ab" * 32}}
    assert "?v=" in WM.image_path(m)
    trimmed = dict(m, updated="2026-01-02T00:00:00")
    assert WM.image_path(trimmed) != WM.image_path(m), (
        "an in-place image rewrite must change the link, or the browser shows the stale picture"
    )
    assert "?v=abab" in WM.image_path({"id": "m1", "image": m["image"]}), "no sha256 fallback"


def test_a_picture_with_no_version_has_the_bare_path() -> None:
    """New. A map with neither `updated` nor a hash gets the path with no version."""
    assert WM.image_path({"id": "m1", "image": {"filename": "m1.png"}}) == "/api/padspan_ha/maps/image/m1"


# ── the command ───────────────────────────────────────────────────────────────

async def test_maps_image_urls_returns_paths_only(house) -> None:
    """Ported in part. tests/test_map_image_privacy.py, test_maps_image_urls_returns_links_only. The legacy answer
    holds `image_urls` alone, with a signed link. The engine's answer holds `image_paths` alone, with the unsigned
    path, and no key `image_urls`, so no client takes a path for a link."""
    put_map(house, _map())
    out = await call(house, IMAGE_URLS)
    assert out == {"image_paths": {"a1b2": "/api/padspan_ha/maps/image/a1b2?v=20261019T0800000"}}
    assert "authSig" not in repr(out)


async def test_maps_without_a_picture_get_no_path(house) -> None:
    """Ported in part. tests/test_map_image_privacy.py, test_maps_without_a_picture_get_no_link, which asks the
    function that signs."""
    put_map(house, {"id": "x", "image": {}})
    put_map(house, _map("b2c3", updated="2026-10-20T09:30:00+00:00"))
    out = await call(house, IMAGE_URLS)
    assert out == {"image_paths": {"b2c3": "/api/padspan_ha/maps/image/b2c3?v=20261020T0930000"}}


async def test_a_changed_picture_gets_a_new_path(house) -> None:
    """Ported in part. tests/test_map_image_privacy.py, test_a_changed_picture_gets_a_new_link, which asks the
    function that signs."""
    m = put_map(house, _map(updated="a"))
    first = (await call(house, IMAGE_URLS))["image_paths"]["a1b2"]
    m["updated"] = "b"
    assert (await call(house, IMAGE_URLS))["image_paths"]["a1b2"] != first


async def test_a_house_with_no_maps_store_or_no_map_answers_no_path(house) -> None:
    """New. The legacy handler answers an empty set for a store that is not there."""
    assert await call(house, IMAGE_URLS) == {"image_paths": {}}
    house.data[DOMAIN].pop(DATA_MAPS)
    assert await call(house, IMAGE_URLS) == {"image_paths": {}}


async def test_the_command_is_a_read_and_writes_no_store(house, monkeypatch) -> None:
    """New. The paths never go into the map records: Diagnostics and the Maps backup write those out whole."""
    m = put_map(house, _map())
    before = repr(m)
    written = saves(monkeypatch)
    assert IMAGE_URLS in commands.READS
    await call(house, IMAGE_URLS)
    assert written == [] and repr(m) == before


# ── the bridge's file ─────────────────────────────────────────────────────────

def test_the_bridges_file_takes_the_path_function_from_the_engine() -> None:
    """New. One definition: map_image_view.py imports image_path from the engine's ws_maps.py under its own name,
    and defines none."""
    tree = ast.parse(_VIEW.read_text(encoding="utf-8"))
    imported = {(alias.name, alias.asname or alias.name) for node in tree.body if isinstance(node, ast.ImportFrom)
                and node.module == "engine.padspan_engine.ws_maps" for alias in node.names}
    assert imported == {("image_path", "image_path")}
    assert "image_path" not in {node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
