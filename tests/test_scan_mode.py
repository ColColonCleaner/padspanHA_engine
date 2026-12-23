"""Active vs passive scanning is a THIRD fact, and the other two look like it.

A radio has three independent properties that all sound like "is it on":

    scanning     the scanner is running at all
    connectable  it can open GATT connections to devices
    scan_mode    ACTIVE (transmits SCAN_REQ, reads the SCAN_RSP that comes
                 back) or PASSIVE (listens only)

Only the third says whether the radio transmits. They are routinely confused —
`bluetooth_live.py` itself carried a comment reading "BOTH ACTIVE (connectable
scanners) and PASSIVE (non-connectable)", which conflates two of them, and on
2026-08-25 that comment was taken at face value while wiring the map marker
that shows scan mode.

It was measured on the real install before shipping: of 18 radios, 17 reported
`scan_mode="passive"` with `requested_scan_mode="auto"`, and 16 of those had
`connectable=True`. Keying the marker off `connectable` would have painted
almost every radio as transmitting while not one of them was.

So these tests pin the distinction itself, not just the plumbing.
"""
from __future__ import annotations

import enum
import pathlib
import re

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[1]
_WWW = _ROOT / "custom_components" / "padspan_ha" / "www" / "padspan-ha"


class _Mode(enum.Enum):
    """Stand-in for habluetooth.BluetoothScanningMode."""
    PASSIVE = "passive"
    ACTIVE = "active"
    AUTO = "auto"


class _Scanner:
    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)


@pytest.fixture(scope="module")
def scanning_mode():
    from custom_components.padspan_ha.bluetooth_live import _scanning_mode
    return _scanning_mode


# ── the frontend must key off the right one: the markup itself ──────────────

def test_the_marker_markup_is_right_for_every_radio_state() -> None:
    """Both renderers draw the same radio marker: two rings and a centre dot. The inner ring turns red, and blinks,
    only while the radio is ACTIVELY scanning (scan_mode exactly "active"). `connectable` means 'can open GATT
    connections', NOT 'transmits scan requests': on the maintainer's own install 16 of 18 passive radios are
    connectable. A passive or unknown radio emits no animation node, since every radio on a normal install is passive.
    The text checks of both rules went (T0389): a marker keyed on connectable, or one that takes "auto" for active,
    fails this run.

    `tests/js/radio_scan_mode.mjs` lifts the three expressions the marker is
    built from out of BOTH renderers and evaluates them against every state a
    scanner can be in — active, passive, auto, null, key-absent, offline — then
    asserts the emitted SVG. Source that reads correctly and still emits the
    wrong thing is exactly how the what's-new card took out the Overview tab on
    2026-08-25; a text check would not have caught that either.
    """
    import shutil
    import subprocess

    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")

    script = pathlib.Path(__file__).parent / "js" / "radio_scan_mode.mjs"
    res = subprocess.run(
        [node, str(script), str(_WWW)],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    if res.returncode != 0:
        pytest.fail(f"the radio marker emits the wrong markup:\n{res.stdout}\n{res.stderr[-2000:]}")
    m = re.search(r"(\d+) passed, (\d+) failed", res.stdout)
    assert m, f"harness produced no summary:\n{res.stdout}\n{res.stderr[-1500:]}"
    assert int(m.group(1)) >= 30, f"only {m.group(1)} case(s) ran:\n{res.stdout}"
