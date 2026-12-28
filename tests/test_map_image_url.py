"""Map image URLs must come through the one helper, and be versioned.

A map's PNG is overwritten in place whenever it is trimmed, rotated or
replaced (MapsStore.async_replace_image writes the same filename), while the
stored width/height change to the new pixel dimensions. So the filename alone
is not a stable identity for the image contents: a URL without a version
query lets the browser serve the CACHED PRE-EDIT picture, which the SVG views
then stretch into the new viewBox with preserveAspectRatio="none".

That is exactly issue #62 — a trimmed floor plan came back as the full
untrimmed blueprint squashed into the trimmed map's shape, with calibration
pins and beacons apparently "off the map". The coordinates were fine; the
picture behind them was stale.

The buster existed in maps.js and was independently re-implemented five more
times there, while calibration.js, overview.js and settings.js built the path
bare and were broken. One helper now owns it (panel.js mapImageUrl); this
test fails the build if a bare path or a hand-rolled copy comes back.

Since 0.38.143 the images are served only to a logged-in user, through a link
the backend signs (map_image_view.py). The version moved with it: it sits
inside the signed link, because anything appended to a signed link breaks
its signature.
"""

from __future__ import annotations

from pathlib import Path

_WWW = Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha" / "www"
_PANEL = _WWW / "padspan-ha" / "panel.js"
# The old public path, and the new private one: neither is built in the browser.
_MAPS_PATHS = ("/local/padspan_ha/maps/", "/api/padspan_ha/maps/image")


def _js_files() -> list[Path]:
    return [p for p in _WWW.rglob("*.js") if "/lib/" not in p.as_posix()]


def test_only_the_helper_builds_map_image_urls():
    """No view may construct a map image URL from a path."""
    offenders: list[str] = []
    for path in _js_files():
        src = path.read_text(encoding="utf-8", errors="replace")
        for maps_path in _MAPS_PATHS:
            at = src.find(maps_path)
            if at != -1:
                offenders.append(f"{path.name}:{src.count(chr(10), 0, at) + 1}")
    assert not offenders, (
        "map image URL built in the browser — it would be unsigned (so refused) "
        "or unversioned (so stale after a trim); use ctx.helpers.mapImageUrl(map) "
        f"instead: {offenders}"
    )


def test_helper_hands_out_the_signed_link():
    """The helper returns the backend's signed link and builds nothing. tests/js/map_image_urls.mjs lifts the helper,
    the map list read and the renewal from panel.js (T0389): the list sets the links, new signatures are swapped in,
    and a changed picture reads the map list again (issue #62), or waits mid-edit in Mapping. A helper that builds a
    path, or a renewal that skips a changed picture, fails a case."""
    import json
    import shutil
    import subprocess

    import pytest
    src = _PANEL.read_text(encoding="utf-8", errors="replace")
    # The links arrive from maps_list and maps_image_urls, and nothing else sets them.
    assert src.count("_mapImageUrls = ") == 4, "declared once, set by maps_list and by the renewal (in full, or kept per map mid-edit)"
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    res = subprocess.run([node, str(Path(__file__).parent / "js" / "map_image_urls.mjs"), str(_WWW / "padspan-ha")],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    lines = [ln for ln in res.stdout.strip().splitlines() if ln.startswith("{")]
    assert lines, res.stderr[-3000:]
    out = json.loads(lines[-1])
    assert len(out["cases"]) == 6 and not out["failures"], out


# The case that the backend versions the link is in tests/engine/test_ws_maps_image_urls.py: the function of the
# path is in the engine's ws_maps.py.


def test_helper_is_exposed_to_views():
    """Views reach the helper through ctx.helpers — it must be wired in."""
    src = _PANEL.read_text(encoding="utf-8", errors="replace")
    helpers = src[src.index("      helpers: {"):]
    assert "mapImageUrl," in helpers[:600], "mapImageUrl is not exposed on ctx.helpers"
